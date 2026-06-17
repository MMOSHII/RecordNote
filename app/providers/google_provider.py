from __future__ import annotations


class GoogleProvider:
    def verify_oauth_token(self, token: str, client_id: str) -> str:
        from google.oauth2 import id_token as google_id_token
        from google.auth.transport import requests as google_requests

        idinfo = google_id_token.verify_oauth2_token(token, google_requests.Request(), client_id)
        return str(idinfo["sub"])
