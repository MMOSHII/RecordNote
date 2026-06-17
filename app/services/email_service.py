from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage


class EmailService:
    def __init__(
        self,
        *,
        smtp_host: str,
        smtp_port: int,
        smtp_user: str,
        smtp_pass: str,
        smtp_from: str,
        app_base_url: str,
        reset_token_expires_minutes: int,
        logger: logging.Logger,
    ):
        self._smtp_host = smtp_host
        self._smtp_port = smtp_port
        self._smtp_user = smtp_user
        self._smtp_pass = smtp_pass
        self._smtp_from = smtp_from
        self._app_base_url = app_base_url
        self._reset_token_expires_minutes = reset_token_expires_minutes
        self._logger = logger

    async def send_password_reset(self, email: str, reset_token: str) -> None:
        reset_url = f"{self._app_base_url}/reset-password?token={reset_token}"
        if not self._smtp_host:
            self._logger.info(
                "auth.reset_email_fallback",
                extra={"event": "auth.reset_email_fallback", "email": email, "reset_url": reset_url},
            )
            return

        msg = EmailMessage()
        msg["Subject"] = "Reset your Audio Intelligence password"
        msg["From"] = self._smtp_from
        msg["To"] = email
        msg.set_content(
            f"Hello,\n\n"
            f"You requested a password reset for your Audio Intelligence account.\n\n"
            f"Click the link below to set a new password (valid for {self._reset_token_expires_minutes} minutes):\n\n"
            f"{reset_url}\n\n"
            f"If you did not request this, you can safely ignore this email.\n"
        )
        msg.add_alternative(
            f"""
            <p>Hello,</p>
            <p>You requested a password reset for your Audio Intelligence account.</p>
            <p><a href=\"{reset_url}\">Reset my password</a></p>
            <p>This link expires in {self._reset_token_expires_minutes} minutes.</p>
            <p>If you did not request this, you can safely ignore this email.</p>
            """,
            subtype="html",
        )

        await asyncio.to_thread(self._send_message, msg)

    def _send_message(self, msg: EmailMessage) -> None:
        try:
            with smtplib.SMTP(self._smtp_host, self._smtp_port) as server:
                server.ehlo()
                server.starttls()
                if self._smtp_user and self._smtp_pass:
                    server.login(self._smtp_user, self._smtp_pass)
                server.send_message(msg)
        except Exception:
            self._logger.exception("auth.reset_email_send_failed", extra={"event": "auth.reset_email_send_failed"})
