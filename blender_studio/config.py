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

# Standard character roster (all 31 approved HoYoverse characters + Hu Tao barefoot variant)
CHARACTER_ROSTER = {
    # Genshin Impact (7 + barefoot variant)
    "hu_tao": CHARACTERS_DIR / "hu_tao" / "胡桃.pmx",
    "hu_tao_barefoot": CHARACTERS_DIR / "hu_tao" / "胡桃_barefoot.pmx",
    "amber": CHARACTERS_DIR / "amber" / "安柏.pmx",
    "chiori": CHARACTERS_DIR / "chiori" / "千织.pmx",
    "furina": CHARACTERS_DIR / "furina" / "【芙宁娜】.pmx",
    "mona": CHARACTERS_DIR / "mona" / "莫娜.pmx",
    "yae_miko": CHARACTERS_DIR / "yae_miko" / "八重神子.pmx",
    "yoimiya": CHARACTERS_DIR / "yoimiya" / "宵宫.pmx",
    # Honkai: Star Rail (12)
    "bronya": CHARACTERS_DIR / "bronya" / "布洛妮娅 1.0.pmx",
    "fugue": CHARACTERS_DIR / "fugue" / "星穹铁道—忘归人.pmx",
    "guinaifen": CHARACTERS_DIR / "guinaifen" / "星穹铁道—桂乃芬.pmx",
    "himeko": CHARACTERS_DIR / "himeko" / "Himeko" / "姬子2.0.pmx",
    "lingsha": CHARACTERS_DIR / "lingsha" / "霊砂.pmx",
    "march_7th": CHARACTERS_DIR / "march_7th" / "三月七 1.0.pmx",
    "qingque": CHARACTERS_DIR / "qingque" / "青雀（分桦）.pmx",
    "saber": CHARACTERS_DIR / "saber" / "Saber.pmx",
    "silver_wolf": CHARACTERS_DIR / "silver_wolf" / "银狼.pmx",
    "sushang": CHARACTERS_DIR / "sushang" / "李素裳1.0.pmx",
    "tingyun": CHARACTERS_DIR / "tingyun" / "停云.pmx",
    "topaz": CHARACTERS_DIR / "topaz" / "═╨┼┴.pmx",
    # Zenless Zone Zero (12)
    "anby": CHARACTERS_DIR / "anby" / "安比.pmx",
    "astra_yao": CHARACTERS_DIR / "astra_yao" / "耀嘉音.pmx",
    "belle": CHARACTERS_DIR / "belle" / "铃.pmx",
    "burnice": CHARACTERS_DIR / "burnice" / "柏妮思.pmx",
    "ellen": CHARACTERS_DIR / "ellen" / "艾莲.pmx",
    "grace": CHARACTERS_DIR / "grace" / "格莉丝.pmx",
    "koleda": CHARACTERS_DIR / "koleda" / "珂雷妲.pmx",
    "lucia": CHARACTERS_DIR / "lucia" / "卢西娅.pmx",
    "miyabi": CHARACTERS_DIR / "miyabi" / "Hoshimi Miyabi" / "Hoshimi Miyabi.pmx",
    "seed": CHARACTERS_DIR / "seed" / "Seed.pmx",
    "sweety": CHARACTERS_DIR / "sweety" / "Sweety" / "红豆.pmx",
    "yidhari": CHARACTERS_DIR / "yidhari" / "Yidhari.pmx",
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
