"""vision_main.py — Dedicated standalone entry point for Product B: VISION.

Ensures VISION identifies itself as VISION, launches with isolated config/data
paths when configured via VISION_DATA_DIR / VISION_CONFIG_FILE, and delegates
to the unified application main loop without depending on standalone
JARVIS-Mark-LVII/.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from core import brand

# Keep VISION runtime identity explicit; default config stays independent when
# VISION_CONFIG_FILE is set (otherwise uses this directory's own config/).
os.environ.setdefault("VISION_PRODUCT_NAME", brand.PRODUCT_NAME)


def startup_banner() -> str:
    return f"{brand.STARTUP_STATUS}\n{brand.STARTUP_GREETING}\n{brand.DEVELOPER_CREDIT}"


if __name__ == "__main__":
    print(startup_banner())
    import main
    main.main()
