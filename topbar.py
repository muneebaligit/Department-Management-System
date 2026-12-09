import html

import streamlit as st

from layout import go_to
from queries import get_search_index, get_unread_count, get_student_overview

SEARCH_KEY = "tb_search"
PLACEHOLDERS = {"HOD": "Search students, courses, teachers", "Teacher": "Search your students and courses"}


def _open_result():
    """on_change of the search box: open the picked result, then empty the box."""
    key = st.session_state.get(SEARCH_KEY)
    st.session_state[SEARCH_KEY] = None
    user = st.session_state.get("user")
    if not key or not user:
        return
    entry = next((e for e in get_search_index(user) if e["key"] == key), None)
    if entry is None:
        return
    go_to("Attendance")
    if entry["kind"] == "student":
        st.session_state["ov_search"] = entry["reg_no"]          # the student, in the All Students card
        courses = [a["course_id"] for a in (get_student_overview(user, entry["student"]) or {}).get("attendance", [])]
        if courses and st.session_state.get("ov_course") not in courses:
            st.session_state["ov_course"] = courses[0]           # a course this student is in, so the search finds them
    else:
        st.session_state["ov_course"] = entry["course_id"]       # the course, in the All Students card


def _open_notifications():
    go_to("Notifications")


def top_bar(page=None, user=None, brand="Department Portal") -> str:
    """
    page = label of the open section, or None on the role / login screens (brand and Dark switch only).
    user = the logged-in user, for the search and the bell.
    """
    if "theme" not in st.session_state:
        st.session_state.theme = "light"

    role = (user or {}).get("role")
    entries = get_search_index(user) if page and user else []
    has_bell = bool(page and role in ("Student", "Teacher"))
    unread = get_unread_count(user) if has_bell else 0
    st.session_state["unread"] = unread     # the sidebar shows the same number (one database read per page run)

    crumb = f"<span class='tb-sep'>/</span><span class='tb-page'>{html.escape(page)}</span>" if page else ""
    widths = [6] + ([2.6] if entries else []) + ([0.5] if has_bell else []) + [1.3]

    with st.container(key="topbar" if page else "topbar_plain"):
        slots = iter(st.columns(widths, vertical_alignment="center"))
        next(slots).markdown(
            f"<div class='tb-title'><span class='tb-brand'>{html.escape(brand)}</span>{crumb}</div>",
            unsafe_allow_html=True,
        )
        if entries:
            with next(slots):
                labels = {e["key"]: e["label"] for e in entries}
                st.selectbox(
                    "Search", list(labels), index=None, format_func=labels.get, key=SEARCH_KEY,
                    placeholder=PLACEHOLDERS.get(role, "Search"), label_visibility="collapsed",
                    on_change=_open_result,
                )
        if has_bell:
            with next(slots):
                st.button(
                    f"`{unread}`" if unread else "​",  # the backticks draw the number as a red pill
                    key="tb_bell_unread" if unread else "tb_bell", icon=":material/notifications:",
                    help=f"{unread} unread" if unread else "Notifications", on_click=_open_notifications,
                )
        with next(slots):
            is_dark = st.toggle("Dark mode", value=(st.session_state.theme == "dark"), key="theme_switch")
    st.session_state.theme = "dark" if is_dark else "light"
    return st.session_state.theme
