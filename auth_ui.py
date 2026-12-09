"""
auth_ui.py
Modern role-selection and sign-in screens. Colours come from THEMES in
styles.py (same purple as the dashboards), and the CSS is injected only
while these two screens are visible, so styles.py and the dashboards are
not touched.

Design idea: every role is an ID badge (lanyard slot, campus band, avatar).
"""

from pathlib import Path

import streamlit as st

from auth import (
    choose_new_password,
    verify_login, get_lock_seconds, lock_message, MAX_FAILED_LOGINS, LOCK_MINUTES,
    request_reset_code, check_reset_code, reset_password_with_code, SHARED_EMAIL, CODE_VALID_MINUTES,
)
from mailer import email_is_configured
from styles import THEMES
from shared_ui import alert

# next to this file, so the logo is found wherever `streamlit run` is started from
LOGO = str(Path(__file__).parent / "riphah_logo.png")


def show_logo(width):
    """Shows the university logo if the file is there; skips quietly otherwise (e.g. before it has
    been added yet), so a missing logo never crashes the role-selection, sign-in or admin screens."""
    if Path(LOGO).exists():
        st.image(LOGO, width=width)

# Light-mode colours taken from the reference dashboard
LIGHT_BG = "#F5F5F5"
LIGHT_CARD = "#FFFFFF"

# What the first box of the sign-in form asks for, per role (the account is found by any of these)
ID_LABEL = {
    "Student": "Roll no, email or username",
    "Teacher": "Username or email",
    "HOD": "Username or email",
}

# ---- Role details (edit the wording here) ----
ROLES = {
    "HOD": {
        "icon": "🎓",
        "title": "Head of Department",
        "about": "Review the department, its faculty and attendance.",
    },
    "Teacher": {
        "icon": "📘",
        "title": "Teacher",
        "about": "Take attendance and follow your classes and timetable.",
    },
    "Student": {
        "icon": "🧑‍🎓",
        "title": "Student",
        "about": "See your courses, attendance and results.",
    },
}

AUTH_CSS = """
/* ---------- page background ---------- */
body, .stApp { background-color: var(--a-bg) !important; }

/* ---------- heading ---------- */
.auth-masthead { text-align: center; margin: 0.6rem 0 1.8rem; }
.auth-title {
  font-weight: 800;
  font-size: clamp(1.8rem, 3.6vw, 2.6rem);
  line-height: 1.1;
  letter-spacing: -0.02em;
  color: var(--a-text);
}
.auth-help { margin-top: 0.5rem; color: var(--a-sub); }
.auth-fine { margin-top: 1.6rem; text-align: center; font-size: 0.88rem; color: var(--a-sub); }

/* ---------- logo: transparent in light mode, white plate in dark mode, centred ---------- */
.st-key-authlogo { align-items: center; margin-bottom: 0.5rem; }
.st-key-authlogo [data-testid="stImage"] { display: flex; flex-direction: column; align-items: center; }
.st-key-authlogo [data-testid="stImage"] img {
  padding: 8px 14px;
  border-radius: 12px;
  background: var(--a-logo-bg);
  box-shadow: var(--a-logo-shadow);
}

/* ---------- ID badge ---------- */
[class*="st-key-authcard_pick_"] { padding: 0 1.6rem 1.6rem; }
[class*="st-key-authcard_"] {
  position: relative;
  overflow: hidden;
  padding: 0 1.4rem 1.4rem;
  border: 0;
  border-radius: 18px;
  background: linear-gradient(to bottom, #5a49c6 0, var(--a-accent) 80px, var(--a-card) 80px);
  box-shadow: var(--a-shadow);
  gap: 0.6rem;
}
/* lanyard slot */
[class*="st-key-authcard_"]::before {
  content: "";
  position: absolute;
  top: 14px;
  left: 50%;
  width: 54px;
  height: 9px;
  margin-left: -27px;
  border-radius: 999px;
  background: var(--a-bg);
  box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.35);
}
.badge-top { height: 80px; }
.badge-avatar {
  position: relative;
  width: 68px;
  height: 68px;
  margin: -34px auto 12px;
  display: grid;
  place-items: center;
  font-size: 1.9rem;
  border-radius: 50%;
  background: var(--a-bg);
  border: 4px solid var(--a-card);
}
/* same height for every badge: the title and the text reserve room for two lines each, so the
   three Sign in buttons always sit on one line */
.badge-name {
  display: flex; align-items: center; justify-content: center;
  min-height: 2.9rem; text-align: center; font-weight: 700; font-size: 1.2rem; line-height: 1.2; color: var(--a-text);
}
.badge-text { min-height: 4.2rem; margin: 0.2rem 0 0.8rem; text-align: center; font-size: 0.9rem; line-height: 1.5; color: var(--a-sub); }

/* login card: logo + form in ONE white card (thin purple strip on top, no band) */
[class*="st-key-authcard_login_"] {
  padding: 1.6rem;
  background: linear-gradient(to bottom, #5a49c6 0, var(--a-accent) 6px, var(--a-card) 6px);
}
[class*="st-key-authcard_login_"]::before { display: none; }
.login-title { text-align: center; font-weight: 700; font-size: 1.3rem; line-height: 1.2; color: var(--a-text); }
.login-sub { margin: 0.3rem 0 0.9rem; text-align: center; font-size: 0.92rem; color: var(--a-sub); }

/* sign-in buttons: purple gradient, white text (form buttons use their own kind) */
[class*="st-key-authcard_"] button[kind="primary"],
[class*="st-key-authcard_"] button[kind="primaryFormSubmit"] {
  background: linear-gradient(135deg, var(--a-accent), var(--a-hover)) !important;
  border: none !important;
  border-radius: 10px;
  font-weight: 700;
}
[class*="st-key-authcard_"] button[kind="primary"] *,
[class*="st-key-authcard_"] button[kind="primaryFormSubmit"] * { color: #ffffff !important; }
[class*="st-key-authcard_"] button[kind="primaryFormSubmit"]:hover {
  box-shadow: 0 6px 18px color-mix(in srgb, var(--a-accent) 35%, transparent);
  transform: translateY(-2px);
}

/* role cards: one hover response and one entrance (badges hang into place) */
[class*="st-key-authcard_"] { transform-origin: 50% 0; transition: transform 0.2s ease, box-shadow 0.2s ease; }
[class*="st-key-authcard_pick_"] { animation: hang 0.9s cubic-bezier(0.2, 0.7, 0.3, 1) backwards; }
[class*="st-key-authcard_pick_"]:hover { transform: translateY(-4px); box-shadow: var(--a-shadow-hover); }
.st-key-authcard_pick_Teacher { animation-delay: 0.1s; }
.st-key-authcard_pick_Student { animation-delay: 0.2s; }
@keyframes hang {
  0%   { opacity: 0; transform: rotate(-5deg) translateY(-10px); }
  35%  { opacity: 1; transform: rotate(3deg); }
  65%  { transform: rotate(-1.5deg); }
  100% { transform: rotate(0deg); }
}
@media (prefers-reduced-motion: reduce) {
  [class*="st-key-authcard_pick_"] { animation: none; }
  [class*="st-key-authcard_"] { transition: none; }
}
[data-testid="stForm"] { border: 0 !important; padding: 0 !important; background: transparent !important; }

/* what the system offers, as plain facts under the heading */
.auth-chips { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin-top: 0.9rem; }
.auth-chip {
  padding: 4px 12px; border-radius: 999px; font-size: 0.8rem; font-weight: 600;
  color: var(--a-sub); background: var(--a-card); border: 1px solid var(--a-border);
}

/* sign-in card: fields, labels and the note under the form */
[class*="st-key-authcard_login_"] [data-testid="stWidgetLabel"] p { font-size: 0.85rem; font-weight: 600; color: var(--a-text); }
[class*="st-key-authcard_login_"] [data-baseweb="input"] { border-radius: 10px; }
[class*="st-key-authcard_login_"] [data-baseweb="input"]:focus-within {
  border-color: var(--a-accent) !important; box-shadow: 0 0 0 3px color-mix(in srgb, var(--a-accent) 22%, transparent);
}
.login-note { margin: 0.2rem 0 0.4rem; text-align: center; font-size: 0.8rem; color: var(--a-sub); }
"""


# Login page only: flat (no blur / glow) soft purple circles so the page doesn't look empty
LOGIN_BG_CSS = """
.stApp {
  --a-tint: color-mix(in srgb, var(--a-accent) 9%, transparent);
  background-image:
    radial-gradient(circle 340px at 3% 8%, var(--a-tint) 99%, transparent 100%),
    radial-gradient(circle 440px at 97% 96%, var(--a-tint) 99%, transparent 100%),
    radial-gradient(circle 130px at 92% 16%, var(--a-tint) 99%, transparent 100%),
    radial-gradient(circle 90px at 8% 88%, var(--a-tint) 99%, transparent 100%) !important;
}
[class*="st-key-authcard_login_"] { margin-top: 4vh; }
"""


def _inject_auth_css(extra_css=""):
    theme = st.session_state.get("theme", "light")
    c = THEMES[theme]

    if theme == "light":
        # reference dashboard: page #F5F5F5, boxes #FFFFFF, very soft shadow
        bg, card = LIGHT_BG, LIGHT_CARD
        shadow = "0 2px 12px rgba(0, 0, 0, 0.10)"
        shadow_hover = "0 8px 22px rgba(0, 0, 0, 0.14)"
        logo_bg, logo_shadow = "transparent", "none"
    else:
        bg, card = c["bg"], c["card_bg"]
        shadow = "0 2px 12px rgba(0, 0, 0, 0.35)"
        shadow_hover = "0 8px 22px rgba(0, 0, 0, 0.50)"
        logo_bg, logo_shadow = "#ffffff", shadow

    variables = (
        f"--a-bg: {bg}; --a-card: {card}; --a-text: {c['text']}; "
        f"--a-sub: {c['subtext']}; --a-accent: {c['accent']}; --a-hover: {c['accent_hover']}; "
        f"--a-border: {c['border']}; --a-shadow: {shadow}; --a-shadow-hover: {shadow_hover}; "
        f"--a-logo-bg: {logo_bg}; --a-logo-shadow: {logo_shadow};"
    )
    st.markdown(f"<style>:root {{ {variables} }}\n{AUTH_CSS}\n{extra_css}</style>", unsafe_allow_html=True)


def _badge_header(icon, title, text):
    """Top part of an ID badge: coloured band, avatar, title, one line of text."""
    return (
        "<div class='badge-top'></div>"
        f"<div class='badge-avatar'>{icon}</div>"
        f"<div class='badge-name'>{title}</div>"
        f"<div class='badge-text'>{text}</div>"
    )


def show_role_selection():
    _inject_auth_css()

    # keep the three badges a sensible width on a wide screen
    _, middle, _ = st.columns([0.6, 5, 0.6])
    with middle:
        with st.container(key="authlogo"):
            show_logo(125)
        st.markdown(
            "<div class='auth-masthead'>"
            "<div class='auth-title' role='heading' aria-level='1'>Department Management System</div>"
            "<div class='auth-help'>Pick your role to sign in. Each role opens its own workspace.</div>"
            "<div class='auth-chips'><span class='auth-chip'>Daily attendance</span>"
            "<span class='auth-chip'>Coursework and results</span><span class='auth-chip'>Timetable and announcements</span></div>"
            "</div>",
            unsafe_allow_html=True,
        )

        cols = st.columns(3, gap="large")
        for col, (role, info) in zip(cols, ROLES.items()):
            with col:
                with st.container(key=f"authcard_pick_{role}"):
                    st.markdown(
                        _badge_header(info["icon"], info["title"], info["about"]),
                        unsafe_allow_html=True,
                    )
                    if st.button(f"Sign in as {role}", key=f"select_{role}", width="stretch", type="primary"):
                        st.session_state.role = role
                        st.rerun()

        st.markdown(
            "<div class='auth-fine'>Trouble signing in? Contact the department office.</div>",
            unsafe_allow_html=True,
        )


def show_login_form(role):
    _inject_auth_css(LOGIN_BG_CSS)
    info = ROLES[role]

    # "Forgot password" state: None = normal sign-in, otherwise {"role", "stage", "username", "email", "code"}
    reset = st.session_state.get("reset")
    if reset and reset["role"] != role:
        reset = None

    _, middle, _ = st.columns([1.2, 1, 1.2])
    with middle:
        with st.container(key=f"authcard_login_{role}"):
            with st.container(key="authlogo"):
                show_logo(150)

            if reset:
                _show_reset_flow(role, info, reset)
            else:
                _show_sign_in(role, info)


def _show_sign_in(role, info):
    st.markdown(
        f"<div class='login-title'>{info['icon']} {info['title']} sign-in</div>"
        "<div class='login-sub'>Use the login ID and password from your department.</div>",
        unsafe_allow_html=True,
    )

    # shown once, e.g. after a successful password reset
    notice = st.session_state.pop("login_notice", None)
    if notice:
        alert("success", notice)

    username = st.text_input(ID_LABEL[role], key=f"{role}_username")

    # Password + button are in a form, so pressing Enter signs in
    with st.form(f"{role}_login_form"):
        password = st.text_input(
            "Password", type="password", placeholder="Enter your password", key=f"{role}_password"
        )
        login_clicked = st.form_submit_button("Sign in", width="stretch", type="primary")

    if login_clicked:
        if not username or not password:
            alert("error", "Enter both your login ID and password.")
        else:
            user_record = verify_login(role, username, password)
            if user_record is None:
                seconds_left = get_lock_seconds(role, username)
                if seconds_left > 0:
                    alert("error", lock_message(seconds_left))
                else:
                    alert("error", f"No {role} account matches these details. Check your username and password. "
                               f"If they are right, the account may have been turned off: ask the department office.")
            else:
                user_record["role"] = role
                st.session_state.user = user_record
                st.rerun()

    st.markdown(f"<div class='login-note'>After {MAX_FAILED_LOGINS} wrong passwords the account is locked "
                f"for {LOCK_MINUTES} minutes.</div>", unsafe_allow_html=True)

    if st.button("Forgot password?", key=f"forgot_{role}", width="stretch"):
        st.session_state.reset = {"role": role, "stage": "ask", "username": "", "email": "", "code": ""}
        st.rerun()

    if st.button("Choose a different role", key=f"back_{role}", width="stretch"):
        st.session_state.role = None
        st.rerun()


def _show_reset_flow(role, info, reset):
    """
    Forgot password, in three steps. The same message is shown whether or not the account exists.
      ask  -> the person types their username or their email (one is enough); a 6-digit code is emailed to the
              email linked to that account
      code -> they type the code and press Next
      new  -> they choose a new password; the password of that account changes
    """
    st.markdown(f"<div class='login-title'>{info['icon']} Reset your password</div>", unsafe_allow_html=True)
    start_again = {"role": role, "stage": "ask", "username": "", "email": "", "code": ""}

    if reset["stage"] == "ask":
        st.markdown(
            "<div class='login-sub'>Enter your username or your email (one is enough). A 6-digit code is sent to "
            "the email linked to your account. If that is the department admin's email, ask the admin for the code."
            "</div>",
            unsafe_allow_html=True,
        )
        with st.form(f"{role}_reset_ask_form"):
            username = st.text_input("Username", key=f"{role}_reset_username")
            email = st.text_input("Email", key=f"{role}_reset_email")
            send_clicked = st.form_submit_button("Send code", width="stretch", type="primary")

        if send_clicked:
            if not username.strip() and not email.strip():
                alert("error", "Enter your username or your email.")
            elif not email_is_configured():
                alert("error", "Email is not set up yet, so a code cannot be sent. Please tell the admin.")
            else:
                with st.spinner("Sending..."):
                    problem = request_reset_code(role, username, email)
                if problem == SHARED_EMAIL:
                    alert("error", "More than one account uses this email. Please type your username too.")
                else:
                    st.session_state.reset = {"role": role, "stage": "code", "username": username.strip(),
                                              "email": email.strip(), "code": ""}
                    st.rerun()

    elif reset["stage"] == "code":
        st.markdown(
            f"<div class='login-sub'>A 6-digit code was sent (valid for {CODE_VALID_MINUTES} minutes). "
            f"Enter it below and press Next.</div>",
            unsafe_allow_html=True,
        )
        with st.form(f"{role}_reset_code_form"):
            code = st.text_input("6-digit code", max_chars=6, key=f"{role}_reset_code")
            next_clicked = st.form_submit_button("Next", width="stretch", type="primary")

        if next_clicked:
            if not code.strip():
                alert("error", "Enter the 6-digit code.")
            else:
                ok, message = check_reset_code(role, reset["username"], reset["email"], code)
                if ok:
                    st.session_state.reset = {**reset, "stage": "new", "code": code.strip()}
                    st.rerun()
                else:
                    alert("error", message)

        if st.button("Did not get a code? Start again", key=f"reset_again_{role}", width="stretch"):
            st.session_state.reset = start_again
            st.rerun()

    else:
        st.markdown("<div class='login-sub'>The code is correct. Choose a new password.</div>", unsafe_allow_html=True)
        with st.form(f"{role}_reset_new_form"):
            new_password = st.text_input("New password", type="password", key=f"{role}_reset_new")
            confirm = st.text_input("Confirm new password", type="password", key=f"{role}_reset_confirm")
            change_clicked = st.form_submit_button("Change password", width="stretch", type="primary")

        if change_clicked:
            if not new_password or not confirm:
                alert("error", "Fill in both password boxes.")
            elif new_password.strip() != confirm.strip():
                alert("error", "The two passwords do not match.")
            else:
                ok, message = reset_password_with_code(role, reset["username"], reset["email"], reset["code"], new_password)
                if ok:
                    st.session_state.login_notice = message
                    st.session_state.reset = None
                    st.rerun()
                else:
                    alert("error", message)

        if st.button("Start again", key=f"reset_again_{role}", width="stretch"):
            st.session_state.reset = start_again
            st.rerun()

    if st.button("Back to sign in", key=f"reset_back_{role}", width="stretch"):
        st.session_state.reset = None
        st.rerun()


def _sign_out():
    st.session_state.clear()


def show_first_password_screen(user):
    """The first thing a person sees when the admin set their password: they must choose their own before anything else."""
    _inject_auth_css(LOGIN_BG_CSS)
    _, middle, _ = st.columns([1.2, 1, 1.2])
    with middle:
        with st.container(key="authcard_first_password"):
            with st.container(key="authlogo"):
                show_logo(150)
            st.markdown(
                "<div class='login-title'>🔑 Choose your own password</div>"
                "<div class='login-sub'>The password you signed in with was set by the department office. "
                "Choose a new one that only you know.</div>",
                unsafe_allow_html=True,
            )
            with st.form("first_password_form", border=False):
                new = st.text_input("New password", type="password", key="first_password_new")
                confirm = st.text_input("Confirm new password", type="password", key="first_password_confirm")
                save = st.form_submit_button("Save and continue", type="primary", width="stretch")
            if save:
                if not new or not confirm:
                    alert("error", "Please fill in both boxes.")
                elif new.strip() != confirm.strip():
                    alert("error", "The two new passwords do not match.")
                else:
                    ok, message = choose_new_password(user["role"], user["username"], new)
                    if ok:
                        st.rerun()
                    else:
                        alert("error", message)
            st.button("Sign out", key="first_password_signout", on_click=_sign_out, width="stretch")
