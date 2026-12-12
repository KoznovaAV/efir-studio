"""Build the offline listening interface and level-matched WAV from experiment reports."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil

from benchmark_inputs import CASES, EXTENSION, QUICK
from prepare_blind import PEAK_LIMIT, TARGET_LUFS, ffmpeg, levels

HERE = Path(__file__).resolve().parent
FULL_VOICES = {"ru_alexandr", "ru_m5", "denis", "irina"}
LABELS = {"denis": "Piper · Denis", "irina": "Windows · Microsoft Irina Desktop"}


def label_for(engine, voice):
    if voice in LABELS:
        return LABELS[voice]
    return ("Silero" if engine == "silero" else "TeraTTSv2") + " · " + voice


def inputs(report):
    for engine in ("piper", "sapi", "silero", "tera"):
        measurements = report / f"{engine}.json"
        if not measurements.is_file():
            continue
        rows = json.loads(measurements.read_text(encoding="utf-8"))["cases"]
        recheck = report / "manual-recheck" / f"{engine}.json"
        if recheck.is_file():
            corrected = json.loads(recheck.read_text(encoding="utf-8"))["cases"]
            for row in corrected:
                row["file"] = "manual-recheck/" + row["file"]
            rows = [row for row in rows if row["mode"] != "manual"] + corrected
        addition = report / "quick-addition" / f"{engine}.json"
        if addition.is_file():
            for row in json.loads(addition.read_text(encoding="utf-8"))["cases"]:
                row["file"] = "quick-addition/" + row["file"]
                rows.append(row)
        for row in rows:
            if not row.get("error") and row["mode"] in {"auto", "raw", "manual"}:
                yield {"path": report / row["file"], "label": label_for(engine, row["voice"]),
                       "voice": row["voice"], "arm": row["mode"], "case": row["case"]}


def build(report, output, program):
    if output.exists():
        raise FileExistsError(output)
    rows = list(inputs(report))
    if not rows:
        raise ValueError("No successful benchmark measurements")
    stamp = sha256()
    for row in rows:
        stamp.update(sha256(row["path"].read_bytes()).digest())
    identity = stamp.hexdigest()[:16]
    random.Random(identity).shuffle(rows)
    output.mkdir(parents=True)
    (output / "wav").mkdir()
    scratch = output / "staging"
    scratch.mkdir()

    def measure(item):
        index, row = item
        path = scratch / f"{index:04}.wav"
        ffmpeg(program, "-i", str(row["path"]), "-map", "0:a:0", "-map_metadata", "-1",
               "-ac", "1", "-ar", "48000", "-c:a", "pcm_f32le", str(path))
        loudness, peak = levels(program, path)
        return index, path, row, loudness, peak

    def convert(item):
        index, standardized, row, loudness, _ = item
        asset = f"wav/{index:04}.wav"
        target = output / asset
        ffmpeg(program, "-i", str(standardized), "-map_metadata", "-1", "-af",
               f"volume={target_lufs - loudness:.6f}dB", "-c:a", "pcm_s16le", str(target))
        achieved, peak = levels(program, target)
        if abs(achieved - target_lufs) > 0.25 or peak > PEAK_LIMIT:
            raise ValueError(f"Level check failed for {row['path']}: {achieved}, {peak}")
        standardized.unlink()
        return row["case"], {
            "id": f"ef-{index:04}", "file": asset, "arm": row["arm"], "label": row["label"],
            "voice": row["voice"], "quick": row["case"] in QUICK or row["arm"] == "manual",
            "full": row["voice"] in FULL_VOICES, "lufs": achieved, "dbtp": peak,
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        measured = list(pool.map(measure, enumerate(rows, start=1)))
        target_lufs = min(TARGET_LUFS, *(loudness + PEAK_LIMIT - peak - 0.2
                                         for _, _, _, loudness, peak in measured))
        variants = list(pool.map(convert, measured))
    scratch.rmdir()
    cases = [{"id": key, "text": text, "group": EXTENSION.get(key, {}).get("group", "исходный тест"),
              "samples": [sample for case, sample in variants if case == key]} for key, text in CASES.items()]
    data = {"id": identity, "cases": cases, "target_lufs": target_lufs}
    (output / "catalog.js").write_text("window.EFIR_VOICES = " + json.dumps(
        data, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")
    for name in ("listening.html", "listening.js", "voice-lab.css", "voice-selection.html", "voice-selection.js"):
        shutil.copyfile(HERE / name, output / name)
    print(f"{len(variants)} WAV; common loudness {target_lufs:.2f} LUFS. {output / 'listening.html'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    build(args.report, args.output, args.ffmpeg)


if __name__ == "__main__":
    main()
