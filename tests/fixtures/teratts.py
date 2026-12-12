"""Deterministic WAV source used in place of neural model inference in CI."""

from array import array
import math
import sys
import wave

RATE = 44100


def load_model(path, *, threads, provider):
    assert threads == 4 and provider == "CPUExecutionProvider"
    return path


def generate_speech(model, text, voice, *, seed):
    assert model.is_dir() and text.startswith("<ru>") and text.endswith("</ru>")
    frequency = {"ru_m5": 390, "ru_f2": 510}[voice] + seed % 7
    result = array("h")
    for index in range(RATE // 2):
        t = index / RATE
        envelope = min(1.0, t * 70, (.5 - t) * 70)
        result.append(round(15000 * envelope * math.sin(math.tau * (frequency * t + 85 * t * t))))
    return result


def write_wav(path, samples):
    if sys.byteorder != "little":
        samples = array("h", samples)
        samples.byteswap()
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())


def clear_session_cache():
    pass
