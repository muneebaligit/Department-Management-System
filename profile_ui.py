"""
profile_ui.py
The student's own profile (Profile page of the student dashboard).
  render_student_profile(viewer, username)  one student: header, key numbers and tabs
                                            (Attendance, Information, Results)
What each role sees is decided in queries.get_student_overview(): a student only themselves. Nothing here
re-checks it, a profile that is not allowed simply comes back empty.
"""

import html

import streamlit as st

from queries import get_student_overview
from shared_ui import (
    SHORTAGE_LIMIT, esc, html_table, kpi, empty_state, pill, pct_bar, alert, status_pill, tone_for,
)


# ---------------------------------------------------------------- pieces

def _info_rows(pairs):
    """Label / value lines for an information card."""
    return "".join(f"<div class='info-row'><span>{html.escape(label)}</span><b>{esc(value)}</b></div>"
                   for label, value in pairs)


def _grade_tone(grade: str) -> str:
    grade = (grade or "").strip().upper()
    if grade.startswith("A"):
        return "ok"
    if grade[:1] in ("B", "C"):
        return "warn"
    return "bad"


def _header(profile):
    name = profile["full_name"] or profile["username"]
    meta = [f"Reg. no {html.escape(str(profile['reg_no']))}"]
    if profile.get("section"):
        meta.append(f"Section {html.escape(str(profile['section']))}")
    for key in ("programme", "term"):
        if profile.get(key):
            meta.append(html.escape(str(profile[key])) if key == "programme" else f"Term {html.escape(str(profile[key]))}")
    with st.container(border=True):
        st.markdown(
            f"<div class='profile-head'><div class='profile-avatar'>{html.escape(name.strip()[:1].upper())}</div>"
            f"<div class='profile-main'><div class='profile-name'>{html.escape(name)}</div>"
            f"<div class='profile-meta'>{''.join(f'<span>{m}</span>' for m in meta)}</div></div></div>",
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------ tabs

def _tab_attendance(attendance):
    if not attendance:
        empty_state("No attendance records yet", "This student is not enrolled in any course here.", icon="check")
        return
    rows = [
        [f"<span class='strong'>{esc(a['course_name'])}</span>", esc(a["teacher_name"]),
         a["lectures_attended"], a["total_lectures"] - a["lectures_attended"], a["total_lectures"],
         pct_bar(a["percent"]), status_pill(a["percent"])]
        for a in attendance
    ]
    with st.container(border=True):
        html_table(["Course", "Teacher", "Attended", "Absent", "Total lectures", "Attendance", "Status"], rows,
                   ["l", "l", "r", "r", "r", "l", "l"])


def _degrees_card(degrees):
    with st.container(border=True):
        st.markdown("#### Degrees")
        if not degrees:
            empty_state("No degree records on file yet")
            return
        rows = [
            [f"<span class='strong'>{esc(d['degree_level'])}</span>", esc(d["degree_name"]),
             pill(esc(d["verification_status"]), "ok" if str(d["verification_status"]).lower() == "verified" else "warn"),
             esc(d["remarks"])]
            for d in degrees
        ]
        html_table(["Level", "Degree", "Status", "Remarks"], rows)


def _tab_information(profile, role, degrees):
    if role == "Teacher":
        personal = [("Registration no", profile["reg_no"]), ("Roll no", profile["roll_no"]),
                    ("Student name", profile["full_name"]), ("Section", profile["section"])]
        academic = [("Programme", profile["programme"]), ("Term", profile["term"])]
    else:
        personal = [("Registration no", profile["reg_no"]), ("Roll no", profile["roll_no"]),
                    ("Student name", profile["full_name"]), ("Father name", profile["father_name"]),
                    ("CNIC", profile["cnic"]), ("University email", profile["approved_email"])]
        academic = [("CGPA", profile["cgpa"]), ("Programme", profile["programme"]), ("Term", profile["term"]),
                    ("Section", profile["section"]), ("Earned credit hours", profile["credit_earned"]),
                    ("Attempted credit hours", profile["credit_attempted"]),
                    ("Accepted credit hours", profile["credit_accepted"])]
    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.markdown("#### Personal information")
            st.markdown(_info_rows(personal), unsafe_allow_html=True)
    with right:
        with st.container(border=True):
            st.markdown("#### Academic information")
            st.markdown(_info_rows(academic), unsafe_allow_html=True)
    if role != "Teacher":
        st.write("")
        _degrees_card(degrees)


def _tab_results(results):
    if not results:
        empty_state("No results on record yet", "The result card appears here once marks are entered.", icon="book")
        return
    headers = ["Course ID", "Course title", "Teacher", "Cr", "Mid", "Sess.", "Final", "Total", "Grade", "Pts"]
    for term in sorted({r["term"] for r in results}):
        with st.container(border=True):
            st.markdown(f"#### Term {esc(term)}")
            rows = [
                [esc(r["course_code"]), esc(r["course_title"]), esc(r["teacher_name"]), esc(r["course_credits"]),
                 esc(r["mid_term"]), esc(r["sessional"]), esc(r["final_marks"]), esc(r["total_marks"]),
                 pill(esc(r["grade"]), _grade_tone(r["grade"])), esc(r["points"])]
                for r in results if r["term"] == term
            ]
            html_table(headers, rows, ["l", "l", "l", "r", "r", "r", "r", "r", "c", "r"])


# --------------------------------------------------------------- profile

def render_student_profile(viewer, student_username):
    """The profile of one student, as far as this viewer may see it."""
    data = get_student_overview(viewer, student_username)
    if data is None:
        alert("error", "You are not allowed to open this student's profile.")
        return

    role = viewer.get("role")
    profile, attendance = data["profile"], data["attendance"]
    count = len(attendance)
    overall = sum(a["percent"] for a in attendance) / count if count else 0.0
    below = sum(1 for a in attendance if a["percent"] < SHORTAGE_LIMIT)
    missed = sum(a["total_lectures"] - a["lectures_attended"] for a in attendance)

    _header(profile)

    st.write("")
    cols = st.columns(4)
    kpi(cols[0], "Courses", count, caption="in your classes" if role == "Teacher" else "this semester", icon="book")
    kpi(cols[1], f"Courses below {SHORTAGE_LIMIT}%", below, caption=f"of {count}" if count else None,
        icon="alert", tone="bad" if below else "ok")
    kpi(cols[2], "Lectures missed", missed, caption="across these courses", icon="calendar",
        tone=tone_for(overall) if count else None)
    if role == "Teacher":
        kpi(cols[3], "Section", profile.get("section") or "—", icon="users")
    else:
        kpi(cols[3], "CGPA", profile.get("cgpa") or "—", caption=profile.get("programme") or None, icon="check")

    st.write("")
    labels = ["Attendance", "Information"] + (["Results"] if role != "Teacher" else [])
    tabs = dict(zip(labels, st.tabs(labels)))
    with tabs["Attendance"]:
        _tab_attendance(attendance)
    with tabs["Information"]:
        _tab_information(profile, role, data["degrees"])
    if "Results" in tabs:
        with tabs["Results"]:
            _tab_results(data["results"])
