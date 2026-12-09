"""
layout.py
Shared dashboard chrome. render_sidebar() draws a proper labelled sidebar:
profile block (avatar + name) on top, main nav, then an "Account" group
(Notifications, Change Password) and Logout.

Icons are Streamlit's built-in Material icons, so every icon has the same
style and automatically turns white (no PNG files / base64 needed). Needs a recent Streamlit
(pip install -U streamlit) because st.button(icon=...) is used.
Used by the Student, Teacher and HOD dashboards.
"""

import base64
import html
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

BOTTOM_ITEMS = ["Notifications", "Change Password"]

# label -> Material icon. Unknown labels get a plain dot icon.
NAV_ICONS = {
    "Home": ":material/home:",
    "Student Services": ":material/support_agent:",
    "Courses": ":material/menu_book:",
    "Attendance": ":material/fact_check:",
    "Analytics": ":material/bar_chart:",
    "Timetable": ":material/calendar_month:",
    "Coursework": ":material/assignment:",
    "Results": ":material/grading:",
    "Fees": ":material/payments:",
    "Announcements": ":material/campaign:",
    "Academic Planning": ":material/event_note:",
    "Notifications": ":material/notifications:",
    "Change Password": ":material/lock:",
    "Problem Reports": ":material/feedback:",
    "Profile": ":material/person:",
    "Logout": ":material/logout:",
    "Departments & HODs": ":material/apartment:",
    "Teachers": ":material/groups:",
    "Students": ":material/school:",
}

SIDEBAR_WIDTH = "272px"

# the university logo for the brand block (a missing file just means no logo)
try:
    LOGO_B64 = base64.b64encode((Path(__file__).parent / "riphah_logo.png").read_bytes()).decode("ascii")
except OSError:
    LOGO_B64 = ""

SIDEBAR_CSS = f"""
<style>
[data-testid="stSidebar"][aria-expanded="true"] {{
    width: {SIDEBAR_WIDTH} !important;
    min-width: {SIDEBAR_WIDTH} !important;
    max-width: {SIDEBAR_WIDTH} !important;
}}
/* On a wide screen the sidebar is the main menu: no collapse arrow, so it can't be hidden by accident */
@media (min-width: 992px) {{
    [data-testid="stSidebarCollapseButton"] {{
        display: none !important;
    }}
}}
[data-testid="stSidebarUserContent"] {{
    padding: 1.2rem 0.9rem !important;
}}
[data-testid="stSidebar"] .stButton,
[data-testid="stSidebar"] [data-testid="stButton"] {{
    width: 100%;
}}
/* newer Streamlit sizes a button's wrapper to its content, which made width: 100% useless */
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(> .stButton),
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(> [data-testid="stButton"]) {{
    width: 100% !important;
}}
[data-testid="stSidebar"] button[kind] {{
    width: 100% !important;
    height: 44px !important;
    min-height: 44px !important;
    padding: 0 14px !important;
    border-radius: 10px !important;
    justify-content: flex-start !important;
    text-align: left !important;
}}
[data-testid="stSidebar"] button[kind] p {{
    font-size: 0.9rem;
    font-weight: 500;
    margin: 0;
    white-space: nowrap;
    display: flex;
    align-items: center;
    width: 100%;
}}
/* labels start at the left; the markdown part takes the rest of the row so the pill can sit at the right edge */
[data-testid="stSidebar"] button[kind] > div,
[data-testid="stSidebar"] button[kind] > div > span {{
    width: 100%;
    justify-content: flex-start !important;
    text-align: left;
}}
[data-testid="stSidebar"] button[kind] [data-testid="stMarkdownContainer"] {{ flex: 1 1 auto; }}
/* unread count on Notifications: the number is written as `3` in the button label, drawn as a pill at the right */
[data-testid="stSidebar"] button[kind] p code {{
    margin-left: auto;
    min-width: 22px;
    padding: 1px 7px;
    border-radius: 999px;
    background: #E5484D !important;
    color: #FFFFFF !important;
    font-size: 0.72rem;
    font-weight: 700;
    line-height: 1.4;
    text-align: center;
}}
[data-testid="stSidebar"] button[kind] {{ transition: background-color 0.15s ease; }}
/* the open page: lighter fill and a white edge on the left */
[data-testid="stSidebar"] button[kind="primary"] {{
    background: rgba(255, 255, 255, 0.20) !important;
    box-shadow: inset 3px 0 0 #FFFFFF !important;
}}
[data-testid="stSidebar"] button[kind="primary"] p {{ font-weight: 700; }}
.sb-profile {{
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 12px;
    margin-bottom: 0.5rem;
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.12);
}}
.sb-avatar {{
    width: 44px;
    height: 44px;
    flex: 0 0 44px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.30);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.1rem;
    font-weight: 700;
}}
.sb-name {{ font-weight: 600; font-size: 0.95rem; line-height: 1.25; }}
.sb-sub  {{ font-size: 0.75rem; opacity: 0.85; }}
.sb-group {{
    font-size: 0.68rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase;
    opacity: 0.75; margin: 1.1rem 0 0.35rem 8px;
}}
.sb-brand {{
    display: flex; align-items: center; gap: 12px; padding: 0 4px 1.1rem 4px;
    margin-bottom: 1rem; border-bottom: 1px solid rgba(255, 255, 255, 0.18);
}}
.sb-logo {{
    width: 40px; height: 40px; flex: 0 0 40px; border-radius: 10px; background: #FFFFFF;
    display: grid; place-items: center;
}}
.sb-logo img {{ width: 28px; height: 28px; object-fit: contain; }}
.sb-brand-name {{ font-weight: 700; font-size: 0.95rem; line-height: 1.15; }}
.sb-brand-sub {{ font-size: 0.7rem; opacity: 0.8; }}
.sb-id {{ font-size: 0.7rem; opacity: 0.7; letter-spacing: 0.02em; }}
</style>
"""


def _slug(label: str) -> str:
    return label.lower().replace(" ", "_")


def go_to(label: str):
    """Opens a page. Used by the sidebar, the top bar bell and the search (always as an on_click callback)."""
    st.session_state.active_section = label
    st.session_state.pop("notif_new", None)  # the 'New' marks belong to one visit of Notifications
    st.session_state.close_sidebar = True    # on a phone the open sidebar would cover the page just chosen


def _close_sidebar_on_phone():
    """Closes the sidebar when the window is phone-sized (laptops keep it open). Runs once, right after a page is chosen."""
    components.html(
        """<script>
        const host = window.parent;
        if (host.innerWidth < 768) {
            const button = host.document.querySelector('[data-testid="stSidebarCollapseButton"] button');
            if (button) button.click();
        }
        </script>""",
        height=0,
    )


def _logout():
    keep = {k: st.session_state[k] for k in ("theme", "theme_switch") if k in st.session_state}
    st.session_state.clear()          # nothing of this user is left for the next one (open forms, searches ...)
    st.session_state.update(keep)     # except the light / dark choice
    st.session_state.role = None
    st.session_state.user = None
    st.session_state.active_section = None


def render_sidebar(sections: list, user: dict, bottom_items=None) -> str:
    """
    sections: list of labels for the main nav buttons (icons come from NAV_ICONS).
    bottom_items: the 'Account' group (default: Notifications + Change Password); pass [] for none.
    Then Logout.
    Returns the currently active section's label.
    """
    bottom = BOTTOM_ITEMS if bottom_items is None else bottom_items

    # First visit, or a section left over from a previous login (e.g. after
    # logout, or another role's page) -> start on this role's first section.
    valid = set(sections) | set(bottom)
    if st.session_state.get("active_section") not in valid:
        st.session_state.active_section = sections[0]

    unread = st.session_state.get("unread", 0)   # counted once per page run, by the top bar

    def nav_button(label):
        is_active = st.session_state.active_section == label
        # Notifications carries the unread count: "Notifications `3`" (the backticks make the pill)
        shown = f"{label} `{unread}`" if label == "Notifications" and unread else label
        # on_click runs BEFORE the rerun, so one click = one script run
        # (the old st.rerun() made every click run the whole page twice).
        st.button(
            shown,
            key=f"nav_{_slug(label)}",
            icon=NAV_ICONS.get(label, ":material/circle:"),
            type="primary" if is_active else "secondary",
            on_click=go_to,
            args=(label,),
        )

    display_name = user.get("full_name") or user.get("username") or "User"
    initial = html.escape(display_name.strip()[:1].upper())
    role = user.get("role", "")
    if role == "Student":
        sub = f"Student · Section {user['section']}" if user.get("section") else "Student"
    elif role == "HOD":
        sub = "Head of Department"
    else:
        sub = role
    ident = user.get("registration_no") or user.get("roll_no") or ""

    with st.sidebar:
        st.markdown(SIDEBAR_CSS, unsafe_allow_html=True)
        logo = f"<img src='data:image/png;base64,{LOGO_B64}' alt=''>" if LOGO_B64 else ""
        st.markdown(
            f"<div class='sb-brand'><div class='sb-logo'>{logo}</div>"
            f"<div><div class='sb-brand-name'>Department Portal</div>"
            f"<div class='sb-brand-sub'>Riphah International University</div></div></div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            f"<div class='sb-profile'>"
            f"<div class='sb-avatar'>{initial}</div>"
            f"<div><div class='sb-name'>{html.escape(display_name)}</div>"
            f"<div class='sb-sub'>{html.escape(sub)}</div>"
            f"<div class='sb-id'>{html.escape(ident)}</div></div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        for label in sections:
            nav_button(label)

        if bottom:
            st.markdown("<div class='sb-group'>Account</div>", unsafe_allow_html=True)
            for label in bottom:
                nav_button(label)

        st.divider()
        st.button("Logout", key="nav_logout", icon=NAV_ICONS["Logout"], on_click=_logout)
        if st.session_state.pop("close_sidebar", False):
            _close_sidebar_on_phone()

    return st.session_state.active_section
