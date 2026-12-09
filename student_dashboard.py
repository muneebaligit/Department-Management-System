"""
student_dashboard.py
Student view. Sidebar: Home, Profile, Student Services, Courses, Coursework, Fees, Academic Planning,
plus Notifications. Home shows attendance rings and the weekly timetable; Profile is
the student's own profile (a student can open no one else's).
"""

import streamlit as st
from constants import pk_now
from queries import (
    get_student_attendance, get_timetable, get_student_profile, submit_problem_report, get_problem_reports,
    get_courses_with_content,
)
from shared_ui import (
    SHORTAGE_LIMIT, theme_colors, esc, html_table, short_name, status_color, ring_grid, page_header, empty_state, pill, alert,
    render_timetable_grid, render_notices, render_course_details, render_change_password,
)
from layout import render_sidebar
from profile_ui import render_student_profile
from mailer import send_problem_report
from ai_roadmap import render_ai_roadmap
from tasks_ui import render_student_tasks
from fees_ui import render_student_fees

SECTIONS = ["Home", "Profile", "Student Services", "Courses", "Coursework", "Fees", "Academic Planning"]


def render(user: dict):
    c = theme_colors()
    section = render_sidebar(SECTIONS, user)

    if section == "Home":
        _render_home(user, get_student_attendance(user["username"]), c)
    elif section == "Profile":
        page_header("My Profile", "Your attendance, information and results.")
        render_student_profile(user, user["username"])
    elif section == "Student Services":
        _render_student_services(user, get_student_attendance(user["username"]))
    elif section == "Courses":
        page_header("Courses", "Detail and outline of each course.")
        render_course_details(get_courses_with_content(user.get("department_id")))
    elif section == "Coursework":
        render_student_tasks(user)
    elif section == "Fees":
        render_student_fees(user)
    elif section == "Academic Planning":
        _render_academic_planning(user)
    elif section == "Notifications":
        render_notices(user)
    elif section == "Change Password":
        render_change_password(user)


# ------------------------------------------------------ Academic Planning

def _has_roadmap(user):
    """The AI roadmap is written for the Artificial Intelligence programme: students of other programmes do not see it."""
    return "artificial intelligence" in str(user.get("programme") or "").lower()


def _render_academic_planning(user):
    timetable = get_timetable(user.get("department_id"), user.get("section"))
    if not _has_roadmap(user):
        page_header("Academic Planning", "The weekly timetable of your section.")
        render_timetable_grid(theme_colors(), timetable)
        return

    page_header("Academic Planning", "Your AI learning roadmap and the weekly timetable of your section.")
    tab_roadmap, tab_timetable = st.tabs(["AI Roadmap", "Weekly Timetable"])
    with tab_roadmap:
        render_ai_roadmap()
    with tab_timetable:
        render_timetable_grid(theme_colors(), timetable)


# --------------------------------------------------------- Student Services

def _render_student_services(user, attendance):
    page_header("Student Services", "Your attendance report and problem reports. "
                                    "Your information, degrees and results are on the Profile page.")

    tab_leave, tab_problem = st.tabs(["Leave Status Report", "Report a Problem"])
    with tab_leave:
        _render_leave_status_report(attendance)
    with tab_problem:
        _render_report_a_problem(user)


def _render_leave_status_report(attendance):
    """'Leave Status Report' is the university's name for attendance."""
    st.markdown("#### Leave Status Report")
    st.write("")
    if not attendance:
        empty_state("No attendance records found yet", icon="check")
        return

    rows = [
        [esc(a["course_id"]), esc(a["course_name"]), esc(a.get("teacher_name")),
         esc(a["total_lectures"]), esc(a["lectures_attended"]),
         esc(a["total_lectures"] - a["lectures_attended"]),
         f"<b>{a['attendance_percent']:.0f}%</b>"]
        for a in attendance
    ]
    html_table(["Course ID", "Course Name", "Teacher", "Total Lec.", "Present", "Absent", "Attendance"], rows,
               ["l", "l", "l", "r", "r", "r", "r"])


def _render_report_a_problem(user):
    st.markdown("#### Report a Problem")
    st.write("")

    with st.form("report_problem_form", clear_on_submit=True):
        message = st.text_area("Describe the issue", placeholder="What's going wrong?")
        submitted = st.form_submit_button("Submit Report")
        if submitted:
            if message.strip():
                if submit_problem_report(user["username"], message):
                    # The report is saved for the HOD (Problem Reports page). The email is only a
                    # copy: if it cannot be sent, the reason goes to the terminal, not to the student.
                    with st.spinner("Submitting..."):
                        sent, reason = send_problem_report(user, get_student_profile(user["username"]), message)
                    if not sent:
                        print(f"Problem report email not sent: {reason}")
                    alert("success", "Your report has been submitted to the department. You can follow its status below.")
                else:
                    alert("error", "Something went wrong — please try again.")
            else:
                alert("error", "Please describe the issue before submitting.")

    st.write("")
    past = get_problem_reports(user["username"])
    if past:
        st.markdown("**Your Past Reports**")
        for p in past:
            with st.container(border=True):
                st.markdown(
                    f"<span class='subtle-text'>{esc(p['submitted_at'])}</span> "
                    f"{pill(esc(p['status']), 'warn' if p['status'] == 'Open' else 'ok')}",
                    unsafe_allow_html=True,
                )
                st.markdown(p["message"])


# ------------------------------------------------------- Needs attention

def _subject_forecast(attendance):
    """
    One row per subject, most urgent first.
    held = lectures held so far, attended = lectures the student attended.

      if present next : (attended + 1) / (held + 1)
      if absent next  : attended / (held + 1)

    Urgency = how many lectures can still be missed while staying at the minimum attendance (limit):
      spare = (attended - limit x held) / limit     (negative = already below the minimum)
    """
    limit = SHORTAGE_LIMIT / 100
    rows = []
    for a in attendance:
        held = a["total_lectures"]
        attended = a["lectures_attended"]
        if held <= 0:
            continue

        rows.append({
            "name": a["course_name"],
            "attended": attended,
            "held": held,
            "now": attended / held * 100,
            "if_present": (attended + 1) / (held + 1) * 100,
            "if_absent": attended / (held + 1) * 100,
            "spare": (attended - limit * held) / limit,
        })

    rows.sort(key=lambda x: (x["spare"], x["now"]))
    return rows


def _pct(value, arrow=""):
    """A percentage coloured like the rings (green / amber / red)."""
    return f"<b style='color:{status_color(value)};'>{arrow}{value:.1f}%</b>"


def _render_needs_attention(attendance):
    forecast = _subject_forecast(attendance)
    if not forecast:
        return False

    with st.container(border=True):
        st.markdown("#### Needs Attention")
        rows = [
            [esc(x["name"]), f"{x['attended']} of {x['held']}", _pct(x["now"]),
             _pct(x["if_present"], "▲ "), _pct(x["if_absent"], "▼ ")]
            for x in forecast
        ]
        html_table(["Subject", "Attended", "Now", "If present next", "If absent next"], rows,
                   ["l", "r", "r", "r", "r"])
    return True


# ---------------------------------------------------------------- Home

def _render_home(user, attendance, c):
    now = pk_now()
    first_name = (user.get("full_name") or user["username"]).split()[0]  # usernames are first names, so this is the name to greet

    page_header(
        f"Welcome back, {first_name}",
        f"{now.strftime('%A, %B %d, %Y')} · Roll No {user['roll_no']}"
        f"{' · Section ' + user['section'] if user.get('section') else ''}",
    )

    timetable = get_timetable(user.get("department_id"), user.get("section")) or []

    if attendance and _render_needs_attention(attendance):
        st.write("")

    _render_attendance_overview(attendance)
    st.write("")
    render_timetable_grid(c, timetable)


def _render_attendance_overview(attendance):
    with st.container(border=True):
        st.markdown("#### Attendance Overview")
        st.write("")

        if not attendance:
            empty_state("No attendance records found yet", icon="check")
            return

        ring_grid([
            (a["attendance_percent"], short_name(a["course_name"]), a["course_name"], f"{a['total_lectures']} Classes")
            for a in attendance
        ])
