"""Prepare a blind listening pack from previously generated, lossless WAV files."""

import argparse
import csv
import json
import math
from pathlib import Path
import random
import re
import secrets
import subprocess
import tempfile


TARGET_LUFS = -24.0
PEAK_LIMIT = -2.0


def load_cases():
    directory = Path(__file__).resolve().parent
    corpus = json.loads((directory / "corpus.json").read_text(encoding="utf-8"))
    originals = json.loads((directory / corpus["baseline"]).read_text(encoding="utf-8"))
    cases = dict(originals)
    for case in corpus["cases"]:
        if case["id"] in cases:
            raise ValueError(f"Duplicate case: {case['id']}")
        cases[case["id"]] = case["text"]
    return cases


def ffmpeg(program, *args):
    result = subprocess.run(
        [program, "-hide_banner", "-nostdin", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return result.stderr


def levels(program, path):
    output = ffmpeg(
        program, "-i", str(path), "-map", "0:a:0", "-af",
        "aformat=channel_layouts=mono,loudnorm=print_format=json", "-f", "null", "-",
    )
    matches = re.findall(r'\{\s*"input_i"\s*:[^}]+\}', output)
    if not matches:
        raise ValueError(f"FFmpeg did not measure loudness: {path}")
    result = json.loads(matches[-1])
    loudness, peak = float(result["input_i"]), float(result["input_tp"])
    if not all(map(math.isfinite, (loudness, peak))):
        raise ValueError(f"Cannot match loudness for silence or a very short clip: {path}")
    return loudness, peak


def prepare(args):
    cases = load_cases()
    selected = args.cases or list(cases)
    unknown = set(selected).difference(cases)
    if unknown or len(selected) != len(set(selected)):
        raise ValueError(f"Invalid or duplicate case selection: {selected}")
    names = [name for name, _ in args.source]
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("Specify at least two distinctly named sources")
    if args.output.exists():
        raise ValueError(f"Output already exists: {args.output}")
    sources = []
    for name, directory in args.source:
        for case in selected:
            path = Path(directory) / f"{case}.wav"
            if not path.is_file():
                raise ValueError(f"Missing {name} source for {case}: {path}")
            sources.append((name, case, path))

    rng = random.Random(args.seed) if args.seed is not None else secrets.SystemRandom()
    rng.shuffle(sources)
    with tempfile.TemporaryDirectory(prefix="tts-blind-", dir=args.output.parent) as stage:
        root = Path(stage) / "pack"
        (root / "blind").mkdir(parents=True)
        inputs = []
        for index, (name, case, path) in enumerate(sources, 1):
            standardized = Path(stage) / f"input-{index}.wav"
            ffmpeg(args.ffmpeg, "-i", str(path), "-map", "0:a:0", "-map_metadata", "-1",
                   "-ac", "1", "-ar", "48000", "-c:a", "pcm_f32le", str(standardized))
            inputs.append((name, case, standardized, *levels(args.ffmpeg, standardized)))
        target = min(TARGET_LUFS, *(loudness + PEAK_LIMIT - peak - 0.2
                                    for _, _, _, loudness, peak in inputs))

        private = []
        with (root / "blind" / "scores.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["clip", "case", "reference", "naturalness_1_5", "diction_1_5",
                             "prosody_1_5", "intonation_1_5", "announcer_1_5", "stress_heard",
                             "number_heard", "critical_error", "notes"])
            for index, (name, case, path, loudness, _) in enumerate(inputs, 1):
                clip = f"{index:03d}.wav"
                output = root / "blind" / clip
                ffmpeg(args.ffmpeg, "-i", str(path), "-map_metadata", "-1", "-af",
                       f"volume={target - loudness:.6f}dB", "-c:a", "pcm_s16le", str(output))
                measured, peak = levels(args.ffmpeg, output)
                if abs(measured - target) > 0.25 or peak > PEAK_LIMIT:
                    raise ValueError(f"Loudness or peak check failed for {name} {case}")
                writer.writerow([clip, case, cases[case]])
                private.append({"clip": clip, "case": case, "source": name,
                                "lufs": measured, "dbtp": peak})

        (root / "manifest-private.json").write_text(
            json.dumps({"target_lufs": target, "clips": private}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        root.rename(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--source", nargs=2, metavar=("LABEL", "WAV_DIR"), action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", help="Restrict the pack to a set of case IDs")
    parser.add_argument("--seed", type=int, help="Optional private seed for reproducing the ordering")
    args = parser.parse_args()
    try:
        prepare(args)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
