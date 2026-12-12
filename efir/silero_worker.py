"""Run the pinned local Silero runtime in its own Python process."""

from importlib.metadata import version
import sys
import wave


def synthesize(model_path, destination, voice, sample_rate):
    if version("torch") != "2.7.1+cpu" or version("silero-stress") != "1.5":
        raise RuntimeError("Unexpected Silero runtime versions")
    import torch
    from silero_stress import load_accentor

    accent = load_accentor()
    torch.set_num_threads(4)
    model = torch.package.PackageImporter(model_path).load_pickle("tts_models", "model")
    model.to(torch.device("cpu"))
    text = accent(sys.stdin.read().strip())
    with torch.inference_mode():
        audio = model.apply_tts(text=text, speaker=voice, sample_rate=sample_rate)
    pcm = (audio.detach().float().clamp(-1, 1) * 32767).to(torch.int16).contiguous().clone()
    with wave.open(destination, "wb") as output:
        output.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        output.writeframes(bytes(pcm.untyped_storage()))


if __name__ == "__main__":
    model_path, destination, voice, sample_rate = sys.argv[1:]
    synthesize(model_path, destination, voice, int(sample_rate))
