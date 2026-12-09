"""
mailer.py
Sends the department system's emails:
  - a student's problem report, to the department contact address
  - the "forgot password" code, to the email linked to the account (account_emails.py)

Settings live in .streamlit/secrets.toml (see README.md) so the
email password is never written inside the code:

    [smtp]
    host = "smtp.gmail.com"
    port = 587
    username = "sender@gmail.com"
    password = "app-password"
    report_to = "contact@riphahfsd.edu.pk"   # optional, this is the default
"""

import smtplib
from email.message import EmailMessage

import streamlit as st

from constants import pk_now

DEFAULT_REPORT_TO = "contact@riphahfsd.edu.pk"


def _settings():
    """Returns the [smtp] settings, or None if secrets.toml is missing/incomplete."""
    try:
        cfg = dict(st.secrets["smtp"])
    except Exception:
        return None
    if not all(cfg.get(k) for k in ("host", "username", "password")):
        return None
    return cfg


def email_is_configured() -> bool:
    """True when the [smtp] settings are in place, so emails can be sent."""
    return _settings() is not None


def _deliver(cfg: dict, msg: EmailMessage):
    """Sends one prepared message. Returns (True, "") on success or (False, reason)."""
    port = int(cfg.get("port", 587))
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(cfg["host"], port, timeout=15)
        else:
            server = smtplib.SMTP(cfg["host"], port, timeout=15)
            server.starttls()
        with server:
            server.login(cfg["username"], cfg["password"])
            server.send_message(msg)
        return True, ""
    except smtplib.SMTPAuthenticationError:
        return False, "the sender email or password was rejected"
    except (smtplib.SMTPException, OSError) as e:
        return False, f"could not reach the mail server ({type(e).__name__})"


def send_problem_report(user: dict, profile: dict | None, message: str):
    """Emails the report. Returns (True, "") on success or (False, reason)."""
    cfg = _settings()
    if cfg is None:
        return False, "email is not set up yet (add the [smtp] settings in .streamlit/secrets.toml)"

    profile = profile or {}
    name = user.get("full_name") or user.get("username")
    roll_no = profile.get("roll_no") or user.get("roll_no") or "-"
    student_email = profile.get("approved_email")

    msg = EmailMessage()
    msg["Subject"] = f"Problem report from {name} ({roll_no})"
    msg["From"] = cfg["username"]
    msg["To"] = cfg.get("report_to") or DEFAULT_REPORT_TO
    if student_email:
        msg["Reply-To"] = student_email  # replying goes straight to the student
    msg.set_content(
        f"Student: {name}\n"
        f"Roll No: {roll_no}\n"
        f"Programme: {profile.get('programme') or '-'}\n"
        f"Student email: {student_email or '-'}\n"
        f"Sent: {pk_now().strftime('%Y-%m-%d %H:%M')}\n"
        f"\n"
        f"Problem:\n{message.strip()}\n"
    )

    return _deliver(cfg, msg)


def send_reset_code(to_email: str, role: str, username: str, name: str, code: str, minutes: int):
    """Emails the 6-digit password reset code of one account. Returns (True, "") on success or (False, reason)."""
    cfg = _settings()
    if cfg is None:
        return False, "email is not set up yet (add the [smtp] settings in .streamlit/secrets.toml)"

    msg = EmailMessage()
    msg["Subject"] = f"Password reset code for {name} ({role})"
    msg["From"] = cfg["username"]
    msg["To"] = to_email
    msg.set_content(
        f"Password reset code for the Department Management System\n"
        f"\n"
        f"Account: {role} - {name} (login ID: {username})\n"
        f"Code:    {code}\n"
        f"\n"
        f"It is valid for {minutes} minutes and works only once.\n"
        f"Give it only to the owner of this account. If nobody asked for it, ignore this email: "
        f"the password has not been changed.\n"
    )

    return _deliver(cfg, msg)
