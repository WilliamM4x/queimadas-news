"""Envio de newsletter por e-mail via SMTP (Gmail App Password / institucional) ou Resend API."""

from __future__ import annotations

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import json
import os
import smtplib
import urllib.request


def send_email_smtp(subject: str, html_body: str, plain_body: str) -> None:
    """Envia e-mail HTML + texto plano usando SMTP (ex.: smtp.gmail.com:587)."""
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    sender = os.environ.get("EMAIL_FROM", user).strip()
    recipients_raw = os.environ.get("EMAIL_TO", "").strip()

    if not (user and password and recipients_raw):
        raise RuntimeError("Configure SMTP_USER, SMTP_PASS e EMAIL_TO para envio via SMTP.")

    recipients = [r.strip() for r in recipients_raw.split(",") if r.strip()]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=25) as server:
            server.login(user, password)
            server.sendmail(sender, recipients, msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=25) as server:
            server.starttls()
            server.login(user, password)
            server.sendmail(sender, recipients, msg.as_string())


def send_email_resend(subject: str, html_body: str) -> None:
    """Alternativa moderna via Resend API (RESEND_API_KEY)."""
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("EMAIL_FROM", "Queimadas News <onboarding@resend.dev>").strip()
    recipients = [r.strip() for r in os.environ.get("EMAIL_TO", "").split(",") if r.strip()]
    if not (api_key and recipients):
        raise RuntimeError("Configure RESEND_API_KEY e EMAIL_TO para envio via Resend.")

    payload = json.dumps(
        {
            "from": sender,
            "to": recipients,
            "subject": subject,
            "html": html_body,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "QueimadasFogoNews/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Resend API retornou status {resp.status}")


def dispatch_email(subject: str, html_body: str, plain_body: str) -> str:
    """Seleciona automaticamente Resend ou SMTP conforme variáveis de ambiente configuradas."""
    if os.environ.get("RESEND_API_KEY", "").strip():
        send_email_resend(subject, html_body)
        return "resend"
    if os.environ.get("SMTP_USER", "").strip() and os.environ.get("SMTP_PASS", "").strip():
        send_email_smtp(subject, html_body, plain_body)
        return "smtp"
    return "skipped"
