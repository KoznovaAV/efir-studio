"""Measure acoustic pitch and verify prepared homograph text without using ASR."""

from collections import defaultdict
import json
import re
import sys
import warnings
import wave

from benchmark_inputs import EXTENSION, MANUAL, overrides
from run_benchmark import REPORT, RUNTIME, disable_online_calls


def read(name, root=REPORT):
    return json.loads((root / f"{name}.json").read_text(encoding="utf-8"))


def sound_pitch(path):
    import numpy as np

    with wave.open(str(path), "rb") as file:
        if file.getsampwidth() != 2:
            raise ValueError(f"Expected PCM16 WAV: {path}")
        signal = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").astype(np.float64)
        rate = file.getframerate()
        signal = signal.reshape(-1, file.getnchannels()).mean(axis=1) / 32768
    step = max(1, rate // 8000)
    signal = signal[:len(signal) // step * step].reshape(-1, step).mean(axis=1)
    rate /= step
    window = round(.045 * rate)
    hop = round(.02 * rate)
    first, last = round(rate / 420), round(rate / 55)
    values = []
    gate = max(.004, np.max(np.abs(signal)) * .035)
    for offset in range(0, len(signal) - window, hop):
        frame = signal[offset:offset + window]
        frame = frame - frame.mean()
        if np.sqrt(np.mean(frame * frame)) < gate:
            continue
        correlation = np.correlate(frame, frame, "full")[window - 1:]
        energy = np.r_[0, np.cumsum(frame * frame)]
        lag = np.arange(first - 1, last + 2)
        norm = np.sqrt(energy[window - lag] * (energy[window] - energy[lag]))
        scores = correlation[lag] / np.maximum(1e-12, norm)
        indices = np.flatnonzero((scores[1:-1] >= scores[:-2]) & (scores[1:-1] > scores[2:])) + 1
        if len(indices):
            limit = max(.69, scores[indices].max() * .91)
            candidates = indices[scores[indices] >= limit]
            if len(candidates):
                values.append(rate / lag[candidates[0]])
    return values


def marked_token(text, token):
    for piece in re.findall(r"[+а-яёА-ЯЁ]+", text):
        if piece.replace("+", "").casefold() == token.casefold():
            return piece.casefold()
    return None


def expected(case):
    text = next(iter(overrides(case).values()))
    return re.sub(r"(.)\u0301", r"+\1", text).casefold()


def accent_trials():
    sys.path.insert(0, str(RUNTIME / "tera"))
    import teratts

    root = RUNTIME / "tera"
    accentizer = teratts.load_ruaccent(workdir=root / "ruaccent")
    indexer = teratts.UnicodeIndexer(root / "unicode_indexer.json")
    records = []
    rerun = REPORT / "manual-recheck"
    for engine in ("silero", "tera"):
        rows = read(engine)["cases"]
        if engine == "tera":
            rows = [row for row in rows if row["mode"] != "manual"] + read(engine, rerun)["cases"]
        main = "ru_alexandr" if engine == "silero" else "ru_m5"
        for row in rows:
            if row["voice"] != main or row["mode"] not in {"raw", "auto", "manual"}:
                continue
            case = row["case"]
            if engine == "tera":
                with warnings.catch_warnings(record=True):
                    text = teratts.normalize_input_text(row["effective"], indexer)
                    text = teratts.expand_tagged_numbers(text)
                    text = teratts._skip_unsupported_characters(text, indexer)
                    text = teratts.add_russian_stress(text, None if row["mode"] == "raw" else accentizer)
            else:
                text = row["effective"]
            data = {"engine": engine, "case": case, "mode": row["mode"], "text_before_encoder": text}
            if case in MANUAL and case.startswith("H"):
                data["expected"] = expected(case)
                data["observed"] = marked_token(text, EXTENSION[case]["token"])
                data["marked_correctly"] = data["observed"] == data["expected"]
            records.append(data)
    return records


def profiles():
    import numpy as np

    labels = {
        "piper": ("Piper", "1.8.0/ru_RU-denis-medium", "commercial-unverified"),
        "sapi": ("Windows SAPI", "Microsoft Irina Desktop / Windows 26300", "system-evaluation"),
        "silero": ("Silero CIS", "v5_cis_base_nostress + Stress 1.5", "MIT"),
        "tera": ("TeraTTSv2", "4c3bf2eb / distilled RU", "OpenRAIL-M + attribution; runtime redistribution unresolved"),
    }
    male = {"ru_alexandr", "ru_igor", "ru_m5", "ru_m1", "denis"}
    female = {"ru_zhadyra", "ru_oksana", "ru_f1", "ru_f2", "irina"}
    result = []
    for engine, (name, model, license_mode) in labels.items():
        quantitative = read(engine)
        stats = quantitative["stats"]
        measurements = defaultdict(list)
        samples = {}
        cases = quantitative["cases"]
        addition = REPORT / "quick-addition"
        if (addition / f"{engine}.json").is_file():
            cases += [{**row, "file": "quick-addition/" + row["file"]}
                      for row in read(engine, addition)["cases"]]
        for row in cases:
            if row["mode"] == "auto" and row["case"] in {"T01", "D02", "P04"} and not row.get("error"):
                voice = row["voice"]
                path = REPORT / row["file"]
                measurements[voice].extend(sound_pitch(path))
                if row["case"] == "T01":
                    samples[voice] = row["file"]
        for voice in stats["inventory"]:
            f0 = measurements.get(voice)
            result.append({"id": f"{engine}/{voice}", "name": "Microsoft Irina Desktop" if voice == "irina" else voice,
                           "engine": name, "model_version": model, "language": "ru-RU",
                           "presentation": ("female" if voice in female else "male" if voice in male else None),
                           "presentation_source": ("candidate labeling; listener confirmation pending"
                                                   if voice in male | female else None),
                           "pitch_f0_hz": round(float(np.median(f0)), 1) if f0 else None,
                           "pitch_frames": len(f0 or []),
                           "indicative_peak_ram_mib": round(stats["peak_ram_bytes"] / 2**20, 1),
                           "license": license_mode, "speed_control": {"piper": "length_scale", "sapi": "Rate",
                                                                     "silero": "SSML prosody", "tera": "duration_scale"}[engine],
                           "prosody_control": "SSML documented; exact profile unverified" if engine == "silero" else None,
                           "stress_control": "plus before vowel" if engine in {"silero", "tera"} else None,
                           "availability": "sampled" if voice in samples else "installed-inventory",
                           "sample_file": samples.get(voice), "human_evaluation": None,
                           "perceived_age": None, "timbre": None, "diction": None, "naturalness": None,
                           "speaking_manner": None, "expressiveness": None,
                           "role_suitability": dict.fromkeys((
                               "narrator", "host", "announcer", "male_character", "female_character",
                               "older_character", "young_character", "comic_character", "robot", "fantasy",
                               "dialogue", "storytelling",
                           ))})
    return result


if __name__ == "__main__":
    disable_online_calls()
    for name, records in (("pronunciation-text", accent_trials()), ("voice-inventory", profiles())):
        (REPORT / f"{name}.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
