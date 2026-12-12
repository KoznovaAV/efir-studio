"""Plan an original short film and run generation in the local media environment."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

from .project import EfirError, FPS
from .render import Renderer
from .store import new_folder

CAMERAS = ("intercom", "walk", "watch", "turn", "portrait")
SPEAKERS = ("operator", "radio", "visitor")
VOICES = ("ru_m5", "ru_f2")
EMOTIONS = ("calm", "uneasy", "urgent")
SOUNDS = ("hum", "steps", "radio", "impact")
PROFILES = ("illustrated", "surveillance")
META_SPEECH = re.compile(r"(?i)\b(?:следующ\w*\s+(?:сцен\w*|кадр\w*)|(?:сцен\w*|кадр\w*)\s+следующ\w*)\b")
SPEAKER_LABEL = re.compile(r"(?i)^\s*(?:диспетчер|оператор|голос|рация|охранник|диктор)\s*:")


def film_duration(prompt):
    match = re.search(r"(?i)\b(\d{1,3})\s*(?:секунд\w*|сек\.?|с)\b", prompt)
    seconds = int(match[1]) if match else 40
    if not 10 <= seconds <= 60:
        raise EfirError("Для локального ролика задайте длительность от 10 до 60 секунд.")
    return seconds


def shot_count(seconds):
    return max(3, min(9, round(seconds / 5.8)))


def apply_voice_preference(plan, prompt):
    """Set the two sides of an explicitly single-voice story deterministically."""
    female = re.search(r"(?i)\bru_f2\b|\bженск[а-яё]*\s+(?:голос|тембр)", prompt)
    male = re.search(r"(?i)\bru_m5\b|\bмужск[а-яё]*\s+(?:голос|тембр)", prompt)
    if bool(female) == bool(male):
        return
    voice = "ru_f2" if female else "ru_m5"
    shared = re.search(
        r"(?i)\b(?:один|одним|одного)\s+(?:(?:женск|мужск)[а-яё]*\s+)?голос[а-яё]*\b"
        r"|\bтем же голосом\b|\bдвойник\w*\b", prompt,
    )
    for scene in plan["scenes"]:
        if scene["speaker"] == "operator" or shared:
            scene["voice_id"] = voice


def film_schema(count):
    fields = {"title": {"type": "string", "minLength": 1, "maxLength": 80},
              "speech": {"type": "string", "minLength": 1, "maxLength": 160}}
    for key, options in (("camera", CAMERAS), ("speaker", SPEAKERS), ("voice_id", VOICES),
                         ("emotion", EMOTIONS), ("sound", SOUNDS)):
        fields[key] = {"type": "string", "enum": list(options)}
    return {"type": "object", "additionalProperties": False, "required": ["title", "scenes"], "properties": {
        "title": fields["title"], "scenes": {"type": "array", "minItems": count, "maxItems": count, "items": {
            "type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}},
    }}


def validate_film(data, seconds, profile):
    if type(seconds) is not int or not 10 <= seconds <= 60 or profile not in PROFILES:
        raise EfirError("Неверная длительность или стиль фильма.")
    if not isinstance(data, dict) or set(data) != {"title", "scenes"}:
        raise EfirError("Ollama вернул неполный сценарий.")

    def checked_text(value, limit):
        if (not isinstance(value, str) or not 1 <= len(value.strip()) <= limit
                or any(ord(char) < 32 for char in value.strip())):
            raise EfirError("Сценарий содержит пустое или слишком длинное поле.")
        return value.strip()

    count = shot_count(seconds)
    if not isinstance(data["scenes"], list) or len(data["scenes"]) != count:
        raise EfirError(f"Нужно ровно {count} сцен. Повторите генерацию.")
    scenes = []
    required = {"title", "speech", "camera", "speaker", "voice_id", "emotion", "sound"}
    for index, scene in enumerate(data["scenes"]):
        if not isinstance(scene, dict) or set(scene) != required:
            raise EfirError("В сценарии отсутствуют параметры сцены.")
        for key, allowed in (("camera", CAMERAS), ("speaker", SPEAKERS), ("voice_id", VOICES),
                             ("emotion", EMOTIONS), ("sound", SOUNDS)):
            if scene[key] not in allowed:
                raise EfirError(f"Сценарий содержит неизвестный параметр {key}.")
        speech = checked_text(scene["speech"], 160)
        if META_SPEECH.search(speech) or SPEAKER_LABEL.search(speech):
            raise EfirError("В реплику попала монтажная ремарка. Повторите генерацию.")
        frames = seconds * FPS * (index + 1) // count - seconds * FPS * index // count
        scenes.append({**scene, "speech": speech, "title": checked_text(scene["title"], 80), "frames": frames})
    return {"title": checked_text(data["title"], 80), "seconds": seconds, "profile": profile, "scenes": scenes}


def check_film_prompt(prompt):
    prompt = prompt.strip()
    if not prompt or len(prompt) > 4000:
        raise EfirError("Введите промпт длиной до 4000 символов.")
    return prompt, film_duration(prompt)


def plan_film(engine, prompt):
    prompt, seconds = check_film_prompt(prompt)
    profile = "surveillance" if re.search(r"(?i)камер[а-яё]* наблюд|cctv|реалистич", prompt) else "illustrated"
    count = shot_count(seconds)
    model = engine.model if ":" in engine.model else engine.model + ":latest"
    tags = engine.request("/api/tags")
    models = tags.get("models") if isinstance(tags, dict) else None
    if not isinstance(models, list) or not any(
        isinstance(item, dict) and item.get("name") == model and not item.get("remote_host")
        and isinstance(item.get("size"), (int, float)) and item["size"] > 0 for item in models
    ):
        raise EfirError("Для создания ролика нужна установленная локальная модель Ollama.")
    words = max(4, int(seconds / count * 1.5))
    last_error = None
    for attempt in range(2):
        response = engine.request("/api/chat", {
            "model": model, "stream": False, "think": False, "keep_alive": 0,
            "format": film_schema(count),
            "options": {"num_ctx": 4096, "num_predict": 1900, "temperature": .42, "seed": 333 + attempt},
            "messages": [
                {"role": "system", "content": (
                    f"Напиши оригинальный русский хоррор длиной {seconds} секунд, ровно {count} сцен. "
                    "Место действия: подземный служебный коридор, стены, двери и переговорное устройство. "
                    "Соблюдай просьбу пользователя в рамках этой локации. Дай завязку, усложнение и развязку. "
                    "Каждая сцена должна продолжать предыдущую. Используй оригинальные имена и персонажей. "
                    f"speech содержит только одну реплику персонажа, обычно от {max(3, words-2)} до {words+2} слов. "
                    "Используй полные разговорные фразы. Сюжетные события и улики передавай репликами, "
                    "чтобы дикторский текст занимал большинство времени ролика. "
                    "Числа пиши словами. В speech никогда не включай названия сцен, имена говорящих перед двоеточием, "
                    "указания режиссёру, скобки и фразы про следующую сцену. title — название кадра. "
                    "camera: intercom крупно панель, walk движение вперёд, watch остановка и силуэт вдали, "
                    "turn быстрый поворот, portrait крупный персонаж. speaker: operator диспетчер, "
                    "radio голос по рации, visitor другой персонаж. voice_id: ru_m5 мужской тембр, "
                    "ru_f2 женский тембр. Назначь голос согласно промпту. Если рация повторяет голос "
                    "главного героя, используй тот же voice_id. emotion: calm, uneasy, urgent. "
                    "sound: hum гул, steps шаги, radio короткая помеха, impact резкий шум. "
                    "Подбирай камеру и звук под действие реплики. Используй движение камеры хотя бы в одной сцене."
                    " Если тревога нарастает, меняй emotion от calm к uneasy и затем urgent."
                )},
                {"role": "user", "content": prompt},
            ],
        })
        try:
            data = json.loads(response["message"]["content"])
            plan = validate_film(data, seconds, profile)
        except (KeyError, TypeError, ValueError, EfirError) as error:
            last_error = error
        else:
            apply_voice_preference(plan, prompt)
            plan["planner"] = model
            return plan
    raise EfirError(f"Не удалось получить сценарий короткого ролика: {last_error}")


def media_runtime():
    repo = Path(__file__).resolve().parents[1]
    runtime = repo / ".efir-local/tts-research"
    python = Path(os.environ.get("EFIR_CINEMA_PYTHON", str(runtime / "tera-venv/Scripts/python.exe"))).resolve()
    tera = Path(os.environ.get("EFIR_TERA_ROOT", str(runtime / "tera"))).resolve()
    if not python.is_file() or not (tera / "teratts.py").is_file() or not (tera / "models/vocoder.onnx").is_file():
        raise EfirError("Для ролика нужен локальный русский CPU-профиль TeraTTSv2. Смотрите инструкцию AI-профиля.")
    return repo, python, tera


def generate_film(engine, prompt, *, progress, parent=None):
    repo, python, tera = media_runtime()
    binary = Renderer().ffmpeg
    progress("Qwen3 пишет сценарий ролика…")
    plan = plan_film(engine, prompt)
    parent = Path(parent) if parent is not None else repo / "workspace/films"
    destination = parent / f"{uuid4().hex[:12]}"
    with new_folder(destination) as stage:
        plan_path = stage / "script.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(repo), "PYTHONUTF8": "1",
               "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
               "EFIR_FFMPEG": str(Path(binary).resolve())}
        command = [str(python), "-B", "-m", "efir.cinema_worker", str(stage), str(tera)]
        startup = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        with tempfile.TemporaryFile() as errors:
            with subprocess.Popen(command, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=errors,
                                  encoding="utf-8", errors="replace", **startup) as worker:
                for line in worker.stdout:
                    if line.startswith("EFIR_PROGRESS "):
                        progress(line.removeprefix("EFIR_PROGRESS ").strip())
                code = worker.wait()
            if code:
                errors.seek(0)
                last = errors.read().decode("utf-8", errors="replace").strip().splitlines()
                detail = last[-1][:320] if last else f"код {code}"
                raise EfirError(f"Не удалось создать ролик: {detail}")
        if not (stage / "film.mp4").is_file() or not (stage / "project.sqlite").is_file():
            raise EfirError("Локальный сборщик не сохранил MP4 и проект.")
    return destination.resolve()
