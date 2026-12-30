"""core/brand.py — Centralized VISION product identity & attribution constants.

Product A (standalone legacy assistant): JARVIS Mark LVII + AirControl.
Product B (this unified application):    VISION (JARVIS + ULTRON + Personal Intelligence).

Upstream licensing & attribution MUST remain preserved alongside VISION credits.
"""
from __future__ import annotations

PRODUCT_NAME = "VISION"
PRODUCT_TAGLINE = "AI Desktop Assistant"
STARTUP_STATUS = "VISION ONLINE"
STARTUP_GREETING = "At your service. For you, always ready, sir."
DEVELOPER_CREDIT = "Developed by Akhil Jojo"
DEVELOPER_GITHUB = "https://github.com/akhiljojo00-blip"
FOOTER_CREDIT = "DEVELOPED BY AKHIL JOJO"

UPSTREAM_CREDITS = (
    "Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · "
    "Design inspired by OpenUltron & Nūs Companion (Apache 2.0) · "
    "Real-time interaction concepts inspired by OpenAI Skydive"
)
ABOUT_LINE = f"{PRODUCT_NAME} — {DEVELOPER_CREDIT} ({DEVELOPER_GITHUB}) · {UPSTREAM_CREDITS}"
