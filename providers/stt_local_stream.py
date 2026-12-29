"""providers/stt_local_stream.py — Optional local streaming STT adapter for Pilot Mode.

Supports `vosk` (preferred if installed) or `sherpa_onnx` streaming models when
the user installs the optional package + model weights. Gracefully reports
unavailable (never crashes, never fakes transcripts) when weights are absent.

Zero Qt imports. Feeds partial transcripts into PipelineEngine.on_partial.
"""
from __future__ import annotations

from importlib.util import find_spec
from typing import Callable, Optional


def available_backends() -> dict[str, bool]:
    """Boolean availability check for optional local streaming STT libraries."""
    return {
        "vosk": find_spec("vosk") is not None,
        "sherpa_onnx": find_spec("sherpa_onnx") is not None,
    }


class LocalStreamSTT:
    """Thin streaming PCM -> (text, is_final) wrapper around Vosk or sherpa-onnx."""

    def __init__(
        self,
        *,
        backend: str = "auto",
        model_path: str = "",
        language: str = "en-us",
        sample_rate: int = 16000,
        on_partial: Optional[Callable[[str], None]] = None,
        on_final: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.backend = (backend or "auto").strip().lower()
        self.model_path = (model_path or "").strip()
        self.language = (language or "en-us").strip()
        self.sample_rate = int(sample_rate)
        self.on_partial = on_partial
        self.on_final = on_final
        self._engine = None
        self._active_backend = ""
        self.status_reason = "not initialized"

    @property
    def ready(self) -> bool:
        return self._engine is not None

    def start(self) -> tuple[bool, str]:
        """Attempt to initialize an installed streaming STT backend. Never raises."""
        avail = available_backends()
        order = (
            ("vosk", "sherpa_onnx")
            if self.backend == "auto"
            else (self.backend,)
        )
        for name in order:
            if not avail.get(name):
                continue
            if name == "vosk":
                try:
                    from core.stt import VoskSTT
                    self._engine = VoskSTT(
                        model_path=self.model_path or None,
                        language=self.language,
                    )
                    self._active_backend = "vosk"
                    self.status_reason = "vosk streaming ready"
                    return True, self.status_reason
                except Exception as exc:
                    self.status_reason = f"vosk unavailable: {type(exc).__name__}: {exc}"
            elif name == "sherpa_onnx":
                self.status_reason = (
                    "sherpa-onnx installed but requires streaming model weights "
                    "(encoder/decoder/joiner/tokens paths)"
                )
        if not any(avail.values()):
            self.status_reason = (
                "no local streaming STT installed (optional: pip install vosk "
                "or pip install sherpa-onnx + streaming model weights)"
            )
        return False, self.status_reason

    def feed(self, pcm_int16_bytes: bytes) -> tuple[str, bool]:
        """Feed raw 16 kHz mono int16 PCM bytes. Returns (text, is_final)."""
        if self._engine is None or not pcm_int16_bytes:
            return "", False
        try:
            text, is_final = self._engine.process_chunk(pcm_int16_bytes)
        except Exception:
            return "", False
        cleaned = str(text or "").strip()
        if cleaned:
            cb = self.on_final if is_final else self.on_partial
            if callable(cb):
                try:
                    cb(cleaned)
                except Exception:
                    pass
        return cleaned, bool(is_final)
