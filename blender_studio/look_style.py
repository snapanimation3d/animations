"""Global visual look-style registry for Antigravity Blender Studio.

Allows switching cleanly between looks via `--style <name>` or `AGY_LOOK_STYLE=<name>`
WITHOUT overwriting or editing scene/shader code:
  - `sunlit_anime` (default): Original sunlit Makoto Shinkai / AoT S1 anime mall look.
  - `witness_noir`: Love, Death + Robots 'The Witness' (Alberto Mielgo) painterly
                    neon-noir Hong Kong look with directional brushwork, wet-sheen
                    procedural textures, chromatic aberration, and bespoke neon assets.
"""
from __future__ import annotations

import os

VALID_LOOK_STYLES = ("sunlit_anime", "witness_noir")
_ACTIVE_STYLE: str | None = None


def get_look_style() -> str:
    global _ACTIVE_STYLE
    if _ACTIVE_STYLE is not None:
        return _ACTIVE_STYLE
    env = os.environ.get("AGY_LOOK_STYLE", "sunlit_anime").strip().lower()
    return env if env in VALID_LOOK_STYLES else "sunlit_anime"


def set_look_style(style: str) -> str:
    global _ACTIVE_STYLE
    s = str(style or "sunlit_anime").strip().lower()
    if s not in VALID_LOOK_STYLES:
        raise ValueError(f"Unknown look style '{style}'. Expected one of {VALID_LOOK_STYLES}.")
    _ACTIVE_STYLE = s
    os.environ["AGY_LOOK_STYLE"] = s
    return s


def is_witness_noir() -> bool:
    return get_look_style() == "witness_noir"
