from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

from ..db import Repo


def make_deliver(repo: Repo):
    host = os.getenv("SMTP_HOST")
    if not host:
        return None
    port = int(os.getenv("SMTP_PORT", "587"))
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM", user or "no-reply@disha.local")

    def deliver(user_id: str, n: dict) -> None:
        if n.get("priority") != 1 and not (repo.get_settings(user_id) or {}).get("email_all"):
            return
        account = repo.get_user(user_id)
        if not account:
            return
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = sender, account["email"], f"DISHA: {n['title']}"
        msg.set_content(f"{n['body']}\n\nOpen DISHA to see details. This is educational guidance, not financial advice.")
        with smtplib.SMTP(host, port, timeout=15) as s:
            s.starttls()
            if user:
                s.login(user, password or "")
            s.send_message(msg)

    return deliver
