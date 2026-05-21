from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.stt_errors import STTProviderError


class BaseSTTProvider(ABC):
    name: str = "base"
    is_local: bool = False

    @abstractmethod
    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        raise NotImplementedError

    def healthcheck(self, *, config: Dict[str, Any]) -> tuple[bool, str]:
        return True, "ok"

    @staticmethod
    def _write_single_speaker_json(json_path: str, text: str, language: Optional[str] = None) -> None:
        normalized = (text or "").strip()
        payload = [
            {
                "start": 0.0,
                "end": 0.0,
                "speaker": 0,
                "whisper": [{"start": 0.0, "end": 0.0, "text": normalized}] if normalized else [],
                "text": normalized,
                "meta": {
                    "language": language,
                },
            }
        ]
        path = Path(json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    @staticmethod
    def _require(value: Optional[str], *, provider: str, field_name: str) -> str:
        if not value:
            raise STTProviderError(
                provider=provider,
                message=f"{provider} requires '{field_name}' to be configured.",
                status_code=400,
                retryable=False,
            )
        return value
