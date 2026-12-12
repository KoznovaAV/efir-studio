"""Local CPU speech adapters."""

import os
from pathlib import Path
import shutil
import subprocess
import time
import wave

from .project import EfirError, digest_file


def run_synthesis(command, text, destination, *, cancel, timeout, label):
    environment = {**os.environ, "PYTHONUTF8": "1"}
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, env=environment, **options) as process:
        deadline = time.monotonic() + timeout
        payload = (" ".join(text.splitlines()) + "\n").encode("utf-8")
        try:
            while True:
                if cancel.is_set():
                    raise EfirError("Озвучка отменена.")
                if time.monotonic() >= deadline:
                    raise EfirError(f"{label} превысил время синтеза.")
                try:
                    process.communicate(input=payload, timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    if process.returncode:
        raise EfirError(f"{label} завершился с кодом {process.returncode}. Проверьте версию и голос.")
    try:
        with wave.open(str(destination), "rb") as audio:
            if not audio.getnframes() or len(audio.readframes(audio.getnframes())) != (
                    audio.getnframes() * audio.getnchannels() * audio.getsampwidth()):
                raise wave.Error("Invalid PCM data")
    except (wave.Error, EOFError, OSError) as error:
        raise EfirError(f"{label} не создал корректный WAV.") from error


class Piper:
    def __init__(self, executable, model, *, speed=1.0, version, timeout=120):
        self.executable = shutil.which(executable)
        self.model = Path(model).resolve()
        config = self.model.with_suffix(".onnx.json")
        if not self.executable or self.model.suffix != ".onnx" or not self.model.is_file() or not config.is_file():
            raise EfirError("Укажите Piper и локальные файлы голоса .onnx и .onnx.json.")
        if not 0.5 <= speed <= 2 or not version.strip():
            raise EfirError("Укажите версию Piper и скорость от 0,5 до 2.")
        self.timeout = timeout
        self.recipe = {"engine": "piper-cpu", "engine_version": version, "voice": self.model.stem,
                       "model_sha256": digest_file(self.model), "config_sha256": digest_file(config), "speed": speed}

    @classmethod
    def configured(cls, speed=None):
        try:
            speed = float(os.environ.get("EFIR_PIPER_SPEED", "1")) if speed is None else speed
        except ValueError as error:
            raise EfirError("EFIR_PIPER_SPEED должна быть числом от 0,5 до 2.") from error
        return cls(os.environ.get("EFIR_PIPER", "piper"), os.environ.get("EFIR_PIPER_MODEL", ""),
                   version=os.environ.get("EFIR_PIPER_VERSION", ""), speed=speed)

    def synthesize(self, text, destination, *, cancel):
        if cancel.is_set():
            raise EfirError("Озвучка отменена.")
        if (digest_file(self.model) != self.recipe["model_sha256"]
                or digest_file(self.model.with_suffix(".onnx.json")) != self.recipe["config_sha256"]):
            raise EfirError("Голос изменился после постановки задачи.")
        command = [self.executable, "-m", str(self.model), "-f", str(destination),
                   "--length-scale", str(1 / self.recipe["speed"]), "--sentence-silence", "0.15"]
        run_synthesis(command, text, destination, cancel=cancel, timeout=self.timeout, label="Piper")


class Silero:
    def __init__(self, python, model):
        self.python = shutil.which(python)
        self.model = Path(model).resolve()
        if not self.python or not self.model.is_file():
            raise EfirError("Для Silero укажите Python локального окружения и файл модели CIS Base.")
        self.stress = Path(self.python).parent.parent / "Lib/site-packages/silero_stress/data/accentor.pt"
        if not self.stress.is_file():
            raise EfirError("Для Silero требуется русский Silero Stress 1.5 в локальном окружении Windows.")
        self.recipe = {"engine": "silero-cpu", "engine_version": "1", "voice": "ru_zhadyra",
                       "model": "v5_cis_base_nostress", "model_sha256": digest_file(self.model),
                       "stress_version": "1.5", "stress_sha256": digest_file(self.stress),
                       "torch_version": "2.7.1+cpu", "sample_rate": 48000}

    @classmethod
    def configured(cls):
        return cls(os.environ.get("EFIR_SILERO_PYTHON", ""), os.environ.get("EFIR_SILERO_MODEL", ""))

    def synthesize(self, text, destination, *, cancel):
        if cancel.is_set():
            raise EfirError("Озвучка отменена.")
        if (digest_file(self.model) != self.recipe["model_sha256"]
                or digest_file(self.stress) != self.recipe["stress_sha256"]):
            raise EfirError("Модель или акцентатор Silero изменились после постановки задачи.")
        worker = Path(__file__).with_name("silero_worker.py")
        command = [self.python, "-B", str(worker), str(self.model), str(destination),
                   self.recipe["voice"], str(self.recipe["sample_rate"])]
        run_synthesis(command, text, destination, cancel=cancel, timeout=120, label="Silero")


def configured(engine=None):
    engine = engine or os.environ.get("EFIR_TTS", "piper-cpu")
    if engine == "silero-cpu":
        return Silero.configured()
    if engine == "piper-cpu":
        return Piper.configured()
    raise EfirError(f"Неизвестный движок озвучки: {engine}.")
