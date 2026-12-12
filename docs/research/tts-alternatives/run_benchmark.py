"""Generate local TTS comparison WAV and measurements with preinstalled engines."""

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import replace
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time
import wave

from benchmark_inputs import CASES, MANUAL, QUICK, apply_overrides, normalized, overrides

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RUNTIME = REPO / ".efir-local" / "tts-research"
REPORT = REPO / "reports" / "tts-voice-study"
SEED = 333
STARTED = time.perf_counter()


class MemoryCounters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t)
        for name in ("peak", "working", "paged_peak", "paged", "nonpaged_peak",
                     "nonpaged", "pagefile", "pagefile_peak")
    ]


def peak_ram():
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    get_handle = ctypes.windll.kernel32.GetCurrentProcess
    get_handle.restype = wintypes.HANDLE
    memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
    memory_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    if not memory_info(get_handle(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.peak


def disable_online_calls():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")

    def blocked(*_args, **_kwargs):
        raise RuntimeError("The experiment requires local resources only")

    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.getaddrinfo = blocked


@contextmanager
def gpu_sampler(path):
    args = ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-lms", "1000"]
    with path.open("w", encoding="ascii") as output:
        try:
            process = subprocess.Popen(args, stdout=output, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            yield
            return
        try:
            yield
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait()


def wav_info(path):
    with wave.open(str(path), "rb") as clip:
        frames = clip.getnframes()
        raw = clip.readframes(frames)
        if frames == 0 or not any(raw) or len(raw) != frames * clip.getsampwidth() * clip.getnchannels():
            raise ValueError("Empty, silent or truncated WAV")
        return {"duration_s": frames / clip.getframerate(), "rate": clip.getframerate(),
                "bytes": path.stat().st_size}


def tasks(engine, voices, full_voice):
    for voice in voices:
        if voice == full_voice:
            for mode in ("auto", "raw"):
                for case in CASES:
                    yield voice, mode, case
        else:
            for case in QUICK:
                yield voice, "auto", case
    if engine in {"silero", "tera"}:
        for case in MANUAL:
            yield full_voice, "manual", case
        yield full_voice, "repeat", "P03"


def row_for(voice, mode, case):
    path = REPORT / "original" / voice / mode / f"{case}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    return {"voice": voice, "mode": mode, "case": case, "file": path.relative_to(REPORT).as_posix(),
            "submitted": CASES[case] if mode == "raw" else normalized(case)}


def silero():
    import torch
    from silero_stress import load_accentor

    model = torch.package.PackageImporter(
        str(RUNTIME / "silero" / "v5_cis_base_nostress.pt")
    ).load_pickle("tts_models", "model")
    model.to(torch.device("cpu"))
    split = time.perf_counter()
    accent = load_accentor()
    stress_seconds = time.perf_counter() - split
    torch.set_num_threads(4)
    speakers = tuple(str(speaker) for speaker in model.speakers if str(speaker).startswith("ru_"))
    priority = ("ru_alexandr", "ru_kermen", "ru_zhadyra", "ru_oksana")
    voices = [voice for voice in priority if voice in speakers]
    if not voices:
        raise RuntimeError(f"Cannot find requested voices in {speakers}")

    def render(row, destination):
        text, mode = row["submitted"], row["mode"]
        if mode != "raw":
            accent_start = time.perf_counter()
            text = accent(text)
            row["accent_s"] = time.perf_counter() - accent_start
        if mode == "manual":
            text = apply_overrides(text, overrides(row["case"]), remove_model_marks=True)
        row["effective"] = text
        audio = model.apply_tts(text=text, speaker=row["voice"], sample_rate=48000)
        with wave.open(str(destination), "wb") as output:
            output.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            pcm = (audio.detach().float().clamp(-1, 1) * 32767).to(torch.int16).contiguous()
            output.writeframes(bytes(pcm.untyped_storage()))

    return voices, speakers, render, {"torch": version("torch"), "stress": version("silero-stress"),
                                      "accent_load_s": stress_seconds, "threads": torch.get_num_threads()}


def tera():
    sys.path.insert(0, str(RUNTIME / "tera"))
    import teratts

    directory = RUNTIME / "tera"
    model = teratts.load_model(directory, provider="CPUExecutionProvider", threads=4)
    voices = [voice for voice in ("ru_m5", "ru_m1", "ru_f1", "ru_f2")
              if (directory / "styles" / voice).is_dir()]
    raw_model = replace(model, accentizer=None)

    def render(row, destination):
        engine = raw_model if row["mode"] == "raw" else model
        text = row["submitted"]
        if row["mode"] == "manual":
            # Tera skips automatic stress for a span that contains any '+'.
            # Accentuate the entire span first, then apply the user's correction.
            text = model.accentizer.process_all(text)
            text = apply_overrides(text, overrides(row["case"]), remove_model_marks=True)
        row["effective"] = f"<ru>{text}</ru>"
        samples = teratts.generate_speech(engine, row["effective"], row["voice"], seed=SEED)
        teratts.write_wav(destination, samples)

    return voices, voices, render, {"onnxruntime": version("onnxruntime"),
                                    "transformers": version("transformers"), "seed": SEED,
                                    "threads": 4, "provider": "CPUExecutionProvider"}


def piper():
    from piper import PiperVoice, SynthesisConfig

    model = PiperVoice.load(REPO / ".efir-local/ai/voices/denis/ru_RU-denis-medium.onnx")
    configuration = SynthesisConfig(length_scale=1, normalize_audio=False)

    def render(row, destination):
        row["effective"] = row["submitted"]
        with wave.open(str(destination), "wb") as output:
            model.synthesize_wav(row["submitted"], output, syn_config=configuration)

    return ["denis"], ["denis"], render, {"piper": version("piper-tts"), "provider": "CPUExecutionProvider"}


def sapi():
    voice = "irina"
    rows = [row_for(*item) for item in tasks("sapi", [voice], voice)]
    request = REPORT / "sapi-request.json"
    request.write_text(json.dumps([
        {"text": row["submitted"], "output": str(REPORT / row["file"])} for row in rows
    ], ensure_ascii=False), encoding="utf-8")
    start = time.perf_counter()
    result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-File",
                             str(HERE / "sapi_probe.ps1"), "-Request", str(request)],
                            capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("oem", errors="replace"))
    elapsed = time.perf_counter() - start
    stats = json.loads(result.stdout)
    for row, timing in zip(rows, stats.pop("timings"), strict=True):
        row["effective"] = row["submitted"]
        row.update(timing)
        if not row["error"]:
            row.update(wav_info(REPORT / row["file"]))
    return rows, [voice], {"wall_s": elapsed, **stats}


def run(engine, *, smoke, arm=None, quick_voice=None):
    cpu_start = time.process_time()
    start = time.perf_counter()
    voices, inventory, render, environment = {"silero": silero, "tera": tera, "piper": piper}[engine]()
    load = time.perf_counter() - start
    print(f"{engine} load {load:.3f}s, voices {voices}", flush=True)
    rows = []
    if quick_voice and quick_voice not in inventory:
        raise ValueError(f"Voice is not registered in this model: {quick_voice}")
    selection = ((quick_voice, "auto", case) for case in QUICK) if quick_voice else tasks(engine, voices, voices[0])
    for voice, mode, case in selection:
        if arm and mode != arm:
            continue
        if smoke and case not in {"T01", "H05"}:
            continue
        row = row_for(voice, mode, case)
        destination = REPORT / row["file"]
        staging = destination.with_suffix(".staged.wav")
        begin = time.perf_counter()
        try:
            render(row, staging)
            row.update(wav_info(staging))
            staging.replace(destination)
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"
        fin = time.perf_counter()
        row["seconds"] = fin - begin
        rows.append(row)
        if case in {"T01", "P03"} or row.get("error") and len(rows) <= 3:
            print(f"{voice} {mode} {case} ({row['seconds']:.2f}s) {row.get('error', '')}", flush=True)
    return rows, inventory, {"load_s": load, "wall_s": time.perf_counter() - STARTED,
                             "peak_ram_bytes": peak_ram(), "cpu_s": time.process_time() - cpu_start,
                             **environment}


def main():
    global REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("piper", "sapi", "silero", "tera"))
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--arm", choices=("manual",), help="Recheck manual corrections in a separate result set")
    parser.add_argument("--quick-voice", help="Profile one additional voice in the quick subset")
    args = parser.parse_args()
    if args.arm and args.engine not in {"silero", "tera"}:
        parser.error("The manual test requires Silero or Tera")
    if args.quick_voice and (args.engine not in {"silero", "tera"} or args.arm or args.smoke):
        parser.error("An additional quick voice requires Silero or Tera and no other filter")
    if args.smoke:
        REPORT /= "smoke"
    if args.arm:
        REPORT /= "manual-recheck"
    if args.quick_voice:
        REPORT /= "quick-addition"
    REPORT.mkdir(parents=True, exist_ok=True)
    disable_online_calls()
    log = REPORT / f"{args.engine}-gpu.csv"
    with gpu_sampler(log):
        rows, inventory, stats = sapi() if args.engine == "sapi" else run(
            args.engine, smoke=args.smoke, arm=args.arm, quick_voice=args.quick_voice,
        )
    ok = [row for row in rows if not row.get("error")]
    readings = [int(line.strip()) for line in log.read_text(encoding="ascii").splitlines()
                if line.strip().isdigit()]
    stats.update({"gpu_initial_mib": readings[0] if readings else None,
                  "gpu_peak_mib": max(readings) if readings else None,
                  "gpu_samples": len(readings), "inventory": inventory,
                  "successful": len(ok), "attempted": len(rows), "audio_bytes": sum(r["bytes"] for r in ok)})
    if ok:
        stats["rtf_median"] = statistics.median(r["seconds"] / r["duration_s"] for r in ok)
    (REPORT / f"{args.engine}.json").write_text(json.dumps(
        {"stats": stats, "cases": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
