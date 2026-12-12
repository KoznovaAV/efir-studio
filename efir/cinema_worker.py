"""Build a local film in EFIR using the Tera CPU environment."""

import importlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import numpy as np

from efir import cinema_visual as visual
from efir.jobs import Queue, run_one
from efir.project import EfirError, FPS, digest_file
from efir.store import StudioProject, export_file

FFMPEG = os.environ.get("EFIR_FFMPEG", "ffmpeg")
RATE = 48000
CAMERA_SHOT = {"intercom": 0, "walk": 1, "watch": 2, "turn": 3, "portrait": 0}
TEMPO = {"calm": (1.0, 1.0), "uneasy": (1.03, 1.024), "urgent": (1.115, 1.045)}


def progress(text):
    print(f"EFIR_PROGRESS {text}", flush=True)


def ffmpeg(*args, cwd=None):
    result = subprocess.run([FFMPEG, "-nostdin", "-v", "error", *map(str, args)],
                            cwd=cwd, capture_output=True)
    if result.returncode:
        raise EfirError(result.stderr.decode("utf-8", errors="replace").strip()[-900:])
    return result.stdout


def save_wav(path, samples):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        output.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def voice(backend, engine, scene, raw, number):
    text = scene["speech"]
    if scene["emotion"] == "urgent" and text.endswith("."):
        text = text[:-1] + "!"
    speaker = scene.get("voice_id", "ru_f2" if scene["speaker"] == "visitor" else "ru_m5")
    seed = 333 + number
    samples = backend.generate_speech(engine, f"<ru>{text}</ru>", speaker, seed=seed)
    backend.write_wav(raw, samples)
    tempo, pitch = TEMPO[scene["emotion"]]
    radio = scene["speaker"] == "radio"
    delay = min(.42, scene["frames"] / FPS * .085)
    ceiling = scene["frames"] / FPS - delay - .15
    tempo = max(tempo, len(samples) / 44100 / ceiling * 1.025)
    if tempo > 1.43:
        raise EfirError(f"Реплика в сцене «{scene['title']}» слишком длинная. Попросите более короткие реплики.")
    band = "highpass=f=240,lowpass=f=3200" if radio else "highpass=f=70"
    fx = f"rubberband=tempo={tempo}:pitch={pitch},{band},acompressor=threshold=-16dB:ratio=2.2"
    output = ffmpeg("-i", raw, "-af", fx, "-ac", 1, "-ar", RATE, "-f", "s16le", "-")
    data = np.frombuffer(output, dtype="<i2").astype("float32") / 32768
    start = round(delay * RATE)
    frames = scene["frames"] * RATE // FPS
    if start + len(data) > frames:
        raise EfirError(f"Реплика не помещается в сцену «{scene['title']}».")
    padded = np.zeros(frames, dtype="float32")
    padded[start:start + len(data)] = data
    return padded, {"offset_s": delay, "voice_s": len(data)/RATE, "voice": speaker,
                    "tempo": round(tempo, 4), "pitch": pitch, "seed": seed}


def render_scene(scene, profile, path, samples):
    shot = CAMERA_SHOT[scene["camera"]]
    frames = scene["frames"]
    duration = frames / FPS
    block = RATE // FPS
    command = [FFMPEG, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size",
               f"{visual.W}x{visual.H}", "-framerate", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264",
               "-threads", "3", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(path)]
    with tempfile.TemporaryFile() as error_stream:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=error_stream) as process:
            try:
                for index in range(frames):
                    t = index / FPS
                    source = visual.frame(shot, t, duration)
                    if profile == "illustrated":
                        amplitude = float(np.sqrt(np.mean(samples[index*block:(index+1)*block]**2)))
                        visible = (scene["speaker"] != "radio"
                                   and (scene["camera"] in {"portrait", "intercom", "watch"}
                                        or scene["speaker"] == "visitor"))
                        if visible:
                            identity = "operator" if scene["voice"] == scene["lead_voice"] else "visitor"
                            source = visual.illustrated(source, t, identity, scene["emotion"],
                                                        close=scene["camera"] == "portrait", amplitude=amplitude)
                        else:
                            source = (source // 17) * 17
                    process.stdin.write(source.tobytes())
            except BrokenPipeError:
                pass
            finally:
                process.stdin.close()
            if process.wait():
                error_stream.seek(0)
                raise EfirError(error_stream.read().decode("utf-8", errors="replace").strip()[-900:])


def scene_sound(scene, seed):
    duration = scene["frames"] / FPS
    rng = np.random.default_rng(seed)
    t = np.arange(scene["frames"] * RATE // FPS) / RATE
    grain = np.interp(t*200, np.arange(math.ceil(duration*200)+1),
                      rng.standard_normal(math.ceil(duration*200)+1))
    signal = .043 * np.sin(2*math.pi*52*t) + .017*grain

    def placement(when, pulse):
        offset = round(when * RATE)
        available = min(len(pulse), len(signal)-offset)
        if available > 0:
            signal[offset:offset+available] += pulse[:available]

    effect = scene["sound"]
    if effect in ("steps", "impact"):
        local = np.arange(round(.31*RATE)) / RATE
        scrape = np.interp(local*1220, np.arange(380), rng.standard_normal(380))
        low = np.sin(2*math.pi*(81-85*local)*local)*np.exp(-local*23)
        foot = (.56*low+.22*scrape*np.exp(-local*35))*np.minimum(1, local*350)
        steps = np.arange(.31, duration-.17, .61) if effect == "steps" else [min(1.15, duration*.32)]
        for moment in steps:
            placement(moment, foot)
            placement(moment+.102, foot*.22)
    if effect == "radio" or scene["speaker"] == "radio":
        local = np.arange(round(.16*RATE)) / RATE
        hiss = (.17*rng.standard_normal(len(local))+.19*np.sin(2*math.pi*740*local))*np.exp(-local*28)
        placement(.09, hiss)
    return signal*np.clip(t/.075, 0, 1)*np.clip((duration-t)/.11, 0, 1)


def ass_time(seconds):
    cs = round(seconds*100)
    seconds, centis = divmod(cs, 100)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}.{centis:02}"


def write_captions(path, scenes):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 360
PlayResY: 640
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H00F8F7F2,&H00FFFFFF,&H00151B20,&H7010171A,-1,0,0,0,100,100,0,0,1,2.8,1.1,2,22,22,86,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    origin = 0
    for scene in scenes:
        words = scene["speech"].split()
        groups = [" ".join(words[index:index+4]) for index in range(0, len(words), 4)]
        total = sum(len(group) for group in groups)
        start = origin + scene["offset_s"]
        for group in groups:
            end = start + scene["voice_s"] * len(group)/total
            safe = group.replace("\\", "／").replace("{", "(").replace("}", ")")
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{safe}")
            start = end
        origin += scene["frames"]/FPS
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def verify_audio(movie, takes, duration):
    checked = ffmpeg("-i", movie, "-map", "0:a:0", "-ac", 1, "-ar", RATE, "-f", "s16le", "-")
    mix = np.frombuffer(checked, dtype="<i2").astype("float32") / 32768
    if len(mix)/RATE < duration-.10:
        raise EfirError("В итоговом MP4 обрывается аудиодорожка.")
    correlations = []
    start = 0
    for index, take in enumerate(takes, 1):
        # Select a voiced window so the test distinguishes narration from ambient audio.
        size = RATE // 5
        windows = take[:len(take)//size*size].reshape(-1, size)
        voiced = int(np.argmax(np.sum(windows**2, axis=1)))
        expected = windows[voiced, ::4]
        origin = start + voiced*size
        best = 0
        for shift in range(-240, 241, 8):
            segment = mix[origin+shift:origin+shift+size:4]
            if len(segment) == len(expected):
                energy = np.linalg.norm(segment)*np.linalg.norm(expected)
                if energy:
                    best = max(best, float(np.dot(segment, expected)/energy))
        if best < .7:
            raise EfirError(f"В экспортированной сцене {index} не подтверждена голосовая дорожка.")
        correlations.append(round(best, 4))
        start += len(take)
    return correlations


def build(stage, release):
    plan_path = stage / "script.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    sources = stage / "sources"
    sources.mkdir()
    project = StudioProject.create(stage, plan["title"])
    sys.path.insert(0, str(release))
    backend = importlib.import_module("teratts")
    progress("TeraTTSv2 загружает локальную модель озвучки…")
    engine = backend.load_model(release, threads=4, provider="CPUExecutionProvider")
    takes = []
    total = len(plan["scenes"])
    for index, scene in enumerate(plan["scenes"], start=1):
        progress(f"Озвучка {index}/{total} · {scene['title']}")
        samples, settings = voice(backend, engine, scene, sources / f"take-{index}.wav", index)
        scene.update(settings)
        takes.append(samples)
    del engine
    backend.clear_session_cache()
    lead = next((scene["voice"] for scene in plan["scenes"] if scene["speaker"] == "operator"),
                plan["scenes"][0]["voice"])
    bed = []
    for index, (scene, samples) in enumerate(zip(plan["scenes"], takes, strict=True), start=1):
        progress(f"Рендер {index}/{total} · {scene['title']}")
        video, audio = sources / f"shot-{index}.mp4", sources / f"voice-{index}.wav"
        scene["lead_voice"] = lead
        render_scene(scene, plan["profile"], video, samples)
        save_wav(audio, samples)
        project.add(title=scene["title"], speech=scene["speech"], caption=scene["speech"], frames=scene["frames"],
                    visual=project.import_media(video), voice=project.import_media(audio, voice=True),
                    notes=f"TeraTTSv2 · {scene['voice']} · {scene['camera']} · {scene['sound']}")
        bed.append(scene_sound(scene, 333+index))
    ambient = sources / "sound.wav"
    save_wav(ambient, np.concatenate(bed))
    project.background = project.import_media(ambient, voice=True)
    project.save("Создан фильм по промпту")
    progress("EFIR сводит кадры, реплики и звуки…")
    jobs = Queue(project)
    ident = jobs.enqueue("export")
    if run_one(project) != ident:
        raise EfirError("Не удалось запустить экспорт фильма.")
    job = next(row for row in jobs.jobs() if row["id"] == ident)
    if job["state"] != "succeeded":
        raise EfirError(job["error"] or "Экспорт фильма прерван.")
    mux = export_file(project, json.loads(job["result"]))
    captions = stage / "captions.ass"
    write_captions(captions, plan["scenes"])
    movie = stage / "film.mp4"
    progress("Добавляю крупные субтитры и проверяю MP4…")
    ffmpeg("-i", mux, "-vf", "ass=captions.ass", "-map", "0:v:0", "-map", "0:a:0",
           "-c:v", "libx264", "-threads", 4, "-preset", "veryfast", "-crf", 19,
           "-c:a", "copy", "-movflags", "+faststart", movie, cwd=stage)
    correlations = verify_audio(movie, takes, plan["seconds"])
    for scene in plan["scenes"]:
        scene["duration_s"] = scene["frames"] / FPS
    plan["export"] = {"file": movie.name, "sha256": digest_file(movie), "audio_verified": True,
                      "voice_correlation": correlations}
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
