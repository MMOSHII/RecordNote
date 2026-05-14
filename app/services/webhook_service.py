from __future__ import annotations

import hashlib
import hmac
import json
import traceback
import urllib.request
from typing import Any, Dict

from app.core.config import RuntimeConfigService


class WebhookService:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service

    def fire(self, url: str, payload: Dict[str, Any]) -> None:
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers: Dict[str, str] = {
                "Content-Type": "application/json",
                "User-Agent": "RecordNote-Webhook/1.0",
            }
            webhook_secret = self._config_service.snapshot().webhook_secret
            if webhook_secret:
                signature = hmac.new(
                    webhook_secret.encode("utf-8"),
                    body,
                    hashlib.sha256,
                ).hexdigest()
                headers["X-RecordNote-Signature"] = f"sha256={signature}"
            request = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=10):
                pass
        except Exception:
            traceback.print_exc()
            print(f"[WEBHOOK] WARNING: failed to deliver webhook to {url}", flush=True)
