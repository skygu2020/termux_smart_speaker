#!/usr/bin/env python3
"""Independent Hojo-TTS-Light-40M V2 smoke test for Termux/Android."""

from __future__ import annotations
import argparse, json, math, platform, resource, sys, time, wave
from pathlib import Path

MODEL_FILES = (
    "Hojo-TTS-Light-40M-llm.onnx",
    "Hojo-TTS-Light-40M-fine_local.onnx",
    "Hojo-TTS-Light-40M-decoder.onnx",
    "Hojo-TTS-Light-40M-voice.npz",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
)

def peak_rss_mb() -> float:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value / (1024.0 if sys.platform != "darwin" else 1024.0 * 1024.0)

def write_wav(path: Path, samples, sample_rate: int) -> None:
    import numpy as np
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if audio.size == 0:
        raise RuntimeError("The model returned an empty waveform.")
    if not np.isfinite(audio).all():
        raise RuntimeError("The generated waveform contains NaN or infinity.")
    peak = float(np.max(np.abs(audio)))
    if peak < 1e-6:
        raise RuntimeError("The generated waveform is silent (near-zero amplitude).")
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())

def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models-dir", default="./hojo-models")
    p.add_argument("--download", action="store_true", help="Download the official model bundle from Hugging Face if needed")
    p.add_argument("--output-dir", default="./hojo-test-output")
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--zh-voice", default="hojo_zh_f_01")
    p.add_argument("--en-voice", default="hojo_en_f_01")
    p.add_argument("--zh-text", default="你好，今天天气不错。我们来测试一下中文语音合成效果。")
    p.add_argument("--en-text", default="Hello. This is a short test of Hojo text to speech.")
    p.add_argument("--skip-zh", action="store_true")
    p.add_argument("--skip-en", action="store_true")
    return p.parse_args()

def main() -> int:
    args = parse_args()
    if args.threads < 1 or (args.skip_zh and args.skip_en):
        print("[ERROR] Invalid thread count or both tests skipped.", file=sys.stderr)
        return 2

    models_dir = Path(args.models_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if args.download:
        try:
            from huggingface_hub import snapshot_download
        except Exception as exc:
            print(f"[ERROR] --download requires huggingface_hub: {exc}", file=sys.stderr)
            return 2
        print("[DOWNLOAD] Fetching HojoAI/Hojo-TTS-Light-40M-V2 ...", flush=True)
        try:
            snapshot_download(
                repo_id="HojoAI/Hojo-TTS-Light-40M-V2",
                local_dir=str(models_dir),
                allow_patterns=list(MODEL_FILES),
            )
        except Exception as exc:
            print(f"[ERROR] Model download failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    missing = [name for name in MODEL_FILES if not (models_dir / name).is_file()]
    if missing:
        print(f"[ERROR] Hojo model bundle is incomplete: {models_dir}", file=sys.stderr)
        for name in missing:
            print(f"  missing: {name}", file=sys.stderr)
        print("Download HojoAI/Hojo-TTS-Light-40M-V2 into this directory.", file=sys.stderr)
        return 2

    print("=== Hojo-TTS-Light-40M V2 / Termux smoke test ===", flush=True)
    print(f"Python: {sys.version.split()[0]}", flush=True)
    print(f"Platform: {platform.platform()} / {platform.machine()}", flush=True)
    print(f"Models: {models_dir}", flush=True)
    print(f"Threads: {args.threads}", flush=True)

    try:
        import numpy as np
        import onnx
        import onnxruntime as ort
        import tokenizers
    except Exception as exc:
        print(f"[ERROR] Missing or unusable Python dependency: {exc}", file=sys.stderr)
        print("Required imports: numpy, onnx, onnxruntime, tokenizers.", file=sys.stderr)
        print("On Termux, use the native python-onnxruntime package, not a Linux manylinux wheel.", file=sys.stderr)
        return 2

    print(f"NumPy: {np.__version__}", flush=True)
    print(f"ONNX: {onnx.__version__}", flush=True)
    print(f"ONNX Runtime: {ort.__version__}", flush=True)
    print(f"Tokenizers: {tokenizers.__version__}", flush=True)
    print(f"ORT providers: {ort.get_available_providers()}", flush=True)
    if int(np.__version__.split(".", 1)[0]) >= 2:
        print("[WARN] Upstream 40M requirements specify NumPy < 2; continuing as a compatibility probe.", flush=True)
    if "CPUExecutionProvider" not in ort.get_available_providers():
        print("[ERROR] ONNX Runtime has no CPUExecutionProvider.", file=sys.stderr)
        return 2

    sys.path.insert(0, str(Path(__file__).resolve().parent / "third_party" / "hojo-tts-light-40m"))
    try:
        from onnx_model import HojoTTSLightOnnx
    except Exception as exc:
        print(f"[ERROR] Could not import the vendored upstream Hojo runtime: {exc}", file=sys.stderr)
        return 2

    report = {
        "model": "Hojo-TTS-Light-40M-V2",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "onnx": onnx.__version__,
        "onnxruntime": ort.__version__,
        "providers": ort.get_available_providers(),
        "threads": args.threads,
        "models_dir": str(models_dir),
        "tests": [],
    }

    print("[LOAD] Creating ONNX sessions; BF16 graphs are promoted to FP32 by the upstream runtime.", flush=True)
    load_start = time.perf_counter()
    try:
        tts = HojoTTSLightOnnx(str(models_dir), num_threads=args.threads)
    except Exception as exc:
        print(f"[FAIL] Model initialization failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        report["load_error"] = f"{type(exc).__name__}: {exc}"
        report["peak_rss_mb"] = peak_rss_mb()
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1
    load_seconds = time.perf_counter() - load_start
    print(f"[LOAD] OK in {load_seconds:.2f}s; voices={len(tts.available_voices)}; peak RSS={peak_rss_mb():.1f} MiB", flush=True)
    report["model_load_seconds"] = load_seconds
    report["available_voices"] = tts.available_voices

    tests = []
    if not args.skip_zh:
        tests.append(("zh", args.zh_voice, args.zh_text))
    if not args.skip_en:
        tests.append(("en", args.en_voice, args.en_text))

    failed = False
    for lang, voice, text in tests:
        print(f"[{lang.upper()}] voice={voice} text={text}", flush=True)
        if voice not in tts.available_voices:
            print(f"[FAIL] Voice ID not found: {voice}", file=sys.stderr)
            report["tests"].append({"language": lang, "voice": voice, "ok": False, "error": "unknown voice"})
            failed = True
            continue
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        try:
            audio = tts.generate(text, voice=voice)
            wall_seconds = time.perf_counter() - wall_start
            cpu_seconds = time.process_time() - cpu_start
            audio_samples = int(np.asarray(audio).size)
            audio_seconds = audio_samples / int(tts.sample_rate)
            if audio_samples == 0 or not math.isfinite(audio_seconds) or audio_seconds <= 0:
                raise RuntimeError("Generated waveform has invalid length.")
            output_path = output_dir / f"{lang}_{voice}.wav"
            write_wav(output_path, audio, int(tts.sample_rate))
            peak = float(np.max(np.abs(np.asarray(audio, dtype=np.float32))))
            item = {
                "language": lang, "voice": voice, "ok": True, "output": str(output_path),
                "sample_rate": int(tts.sample_rate), "samples": audio_samples,
                "audio_seconds": audio_seconds, "wall_seconds": wall_seconds,
                "cpu_seconds": cpu_seconds, "rtf": wall_seconds / audio_seconds,
                "peak": peak, "peak_rss_mb": peak_rss_mb(),
            }
            report["tests"].append(item)
            print(f"[OK] {output_path}", flush=True)
            print(f"     {audio_samples} samples / {audio_seconds:.2f}s audio; wall={wall_seconds:.2f}s; "
                  f"CPU={cpu_seconds:.2f}s; RTF={wall_seconds / audio_seconds:.3f}; "
                  f"peak RSS={peak_rss_mb():.1f} MiB", flush=True)
        except Exception as exc:
            print(f"[FAIL] {type(exc).__name__}: {exc}", file=sys.stderr)
            report["tests"].append({"language": lang, "voice": voice, "ok": False,
                                    "error": f"{type(exc).__name__}: {exc}"})
            failed = True

    report["peak_rss_mb"] = peak_rss_mb()
    report["success"] = not failed and all(item.get("ok") for item in report["tests"])
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[REPORT] {report_path}", flush=True)
    print("[RESULT] " + ("PASS" if report["success"] else "FAIL"), flush=True)
    return 0 if report["success"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
