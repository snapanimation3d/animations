"""Run the exact Episode TTS + Whisper alignment + SFX pipeline 100% offline using local HF cache snapshots."""
import os
import subprocess
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT / "scripts"))

import tts_generate

tts_generate.QWEN3_WORKER = Path(__file__).resolve().parent / "qwen3_offline_worker.py"
tts_generate.WHISPER_ALIGNER = Path(__file__).resolve().parent / "whisper_offline_align.py"

if __name__ == "__main__":
    # Pass CLI args directly through to tts_generate.main(), then invoke sfx_generate.py
    tts_generate.main()
    # Extract --out-dir from sys.argv
    out_dir = None
    for i, a in enumerate(sys.argv):
        if a == "--out-dir" and i + 1 < len(sys.argv):
            out_dir = Path(sys.argv[i + 1])
    if out_dir is not None:
        subprocess.run(
            [
                sys.executable,
                str(STUDIO_ROOT / "scripts" / "sfx_generate.py"),
                "--timeline", str(out_dir / "timeline.json"),
                "--narration", str(out_dir / "narration.wav"),
                "--out-dir", str(out_dir),
            ],
            check=True,
        )
