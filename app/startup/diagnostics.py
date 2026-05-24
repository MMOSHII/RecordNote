from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict


@dataclass
class StartupLogger:
    verbose: bool = True

    def _emit(self, level: str, message: str, **data: Any) -> None:
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        payload: Dict[str, Any] = {
            "ts": stamp,
            "level": level,
            "message": message,
        }
        if data:
            payload.update(data)
        line = json.dumps(payload, ensure_ascii=False, default=str)
        print(line, flush=True)

    def step(self, message: str, **data: Any) -> None:
        self._emit("STEP", message, **data)

    def info(self, message: str, **data: Any) -> None:
        self._emit("INFO", message, **data)

    def success(self, message: str, **data: Any) -> None:
        self._emit("SUCCESS", message, **data)

    def warning(self, message: str, **data: Any) -> None:
        self._emit("WARNING", message, **data)

    def error(self, message: str, **data: Any) -> None:
        self._emit("ERROR", message, **data)


def sanitize_environment_summary(summary: Dict[str, Any]) -> Dict[str, Any]:
    redacted = dict(summary)
    for key in list(redacted.keys()):
        if "token" in key.lower() or "secret" in key.lower() or "key" in key.lower():
            redacted[key] = "***"
    return redacted
