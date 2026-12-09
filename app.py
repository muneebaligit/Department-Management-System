"""
app.py
Main entry point. Handles the top bar + theme, role selection, login, and session
routing to the Student, Teacher and HOD dashboards.
The role-selection and login screens live in auth_ui.py.
"""
import os
import database

if not os.path.exists(database.DB_NAME):      # first run on a fresh server: build the demo database
    import seed_data
    seed_data.run_seed()
    import admin_fees, fees_data
    with database.get_connection() as _conn:
        _dept = _conn.execute("SELECT id FROM departments LIMIT 1").fetchone()[0]
    admin_fees.set_settings(_dept, None, "F26", program_id=fees_data.get_settings(_dept)["fee_program_id"])
    admin_fees.generate_vouchers(_dept)       # so the Fees pages are not empty
    
from auth_ui import show_role_selection, show_login_form, show_first_password_screen
from styles import inject_css
from topbar import top_bar
import student_dashboard
import teacher_dashboard
import hod_dashboard
import streamlit as st

from queries import account_flags


st.set_page_config(
    page_title="Department Management System",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="auto",
)

# ---- Session state ----
if "role" not in st.session_state:
    st.session_state.role = None
if "user" not in st.session_state:
    st.session_state.user = None

# ---- An account the admin has turned off is signed out at its next click ----
_active, _must_change = account_flags(st.session_state.user) if st.session_state.user is not None else (True, False)
if not _active:
    st.session_state.clear()
    st.session_state["signed_out_notice"] = "This account has been turned off. Please contact the department office."
    st.rerun()

# ---- A password the admin set must be replaced before anything else ----
if _must_change:
    inject_css(st.session_state.get("theme", "light"))
    show_first_password_screen(st.session_state.user)
    st.stop()

# ---- Sticky top bar + theme (applies to every screen) ----
_first_section = {
    "Student": student_dashboard.SECTIONS[0],
    "Teacher": teacher_dashboard.SECTIONS[0],
    "HOD": hod_dashboard.SECTIONS[0],
}
if st.session_state.user is not None and st.session_state.get("active_section") is None:
    st.session_state.active_section = _first_section.get(st.session_state.user["role"])
_page = st.session_state.get("active_section") if st.session_state.user is not None else None

current_theme = top_bar(_page, st.session_state.user)
inject_css(current_theme)


def route_to_dashboard():
    user = st.session_state.user
    if user["role"] == "Student":
        student_dashboard.render(user)
    elif user["role"] == "Teacher":
        teacher_dashboard.render(user)
    else:
        hod_dashboard.render(user)
    st.markdown("<div class='app-footer'>Department Management System · Riphah International University, Faisalabad</div>",
                unsafe_allow_html=True)


# ---- Main flow ----
if st.session_state.user is not None:
    route_to_dashboard()
elif st.session_state.role is not None:
    show_login_form(st.session_state.role)
else:
    _notice = st.session_state.pop("signed_out_notice", None)
    if _notice:
        st.warning(_notice)
    show_role_selection()
