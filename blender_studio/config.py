"""Central configuration & locked paths for the Blender 4.5 LTS Shorts pipeline."""
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
BLENDER_DIR = STUDIO_ROOT / "tools" / "blender"
BLENDER_EXE = BLENDER_DIR / "blender.exe"

ASSETS_DIR = STUDIO_ROOT / "assets"
CHARACTERS_DIR = ASSETS_DIR / "characters"
MOTIONS_DIR = ASSETS_DIR / "motions"
PROPS_DIR = ASSETS_DIR / "props"

EPISODES_DIR = STUDIO_ROOT / "episodes"
BUILD_DIR = STUDIO_ROOT / "build"
OUTPUT_DIR = STUDIO_ROOT / "output"

# Locked permanent voice (100% local Qwen3-TTS Full-ICL + LavaEnhance2 48kHz + MKH 416 EQ)
DEFAULT_VOICE = {
    "engine": "qwen3_clone",
    "name": "kyoko_scottish_mkh416",
    "seed": 2028,
}

# Standard character roster (official .pmx paths relative to CHARACTERS_DIR)
CHARACTER_ROSTER = {
    "hu_tao": CHARACTERS_DIR / "hu_tao" / "胡桃.pmx",
    "hu_tao_barefoot": CHARACTERS_DIR / "hu_tao" / "胡桃_barefoot.pmx",
    "furina": CHARACTERS_DIR / "furina" / "【芙宁娜】.pmx",
    "belle": CHARACTERS_DIR / "belle" / "铃.pmx",
    "yoimiya": CHARACTERS_DIR / "yoimiya" / "宵宫.pmx",
}

# Render presets for RTX 4080 + Eevee Next
RENDER_PRESETS = {
    "qa": {
        "width": 360,
        "height": 640,
        "fps": 12,
        "samples": 8,
        "crf": 26,
    },
    "preview": {
        "width": 540,
        "height": 960,
        "fps": 24,
        "samples": 16,
        "crf": 22,
    },
    "final": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "samples": 16,
        "crf": 18,
    },
    "thumb_vertical": {
        "width": 1080,
        "height": 1920,
        "samples": 32,
    },
    "thumb_horizontal": {
        "width": 1280,
        "height": 720,
        "samples": 32,
    },
}
