from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class SecurityValidationError(Exception):
    error_type: str = "prompt_injection_detected"
    message: str = "Potential unsafe prompt detected. Your request was blocked for security reasons."
    status_code: int = 422

    def to_payload(self) -> Dict[str, Any]:
        return {
            "success": False,
            "error": {
                "type": self.error_type,
                "message": self.message,
            },
        }
