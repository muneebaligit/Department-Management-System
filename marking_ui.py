"""
marking_ui.py
Student attendance: ONE section. The teacher gets two cards, the HOD only the second one.
  1. Mark Attendance   (teacher only) a card for every course the teacher takes (a theory course or a lab) that has a
                       lecture today and whose lecture has started:
                       a Present / Absent switch per student and a Save button under it. Once saved the
                       card is minimised (not hidden) and can be opened again to change something.
                       When no lecture is on, the card shows the coming lecture (date and time) instead.
  2. All Students      the attendance of every student of a course (percent, bar, status) with an Edit
                       button that turns the numbers into boxes, to fix lectures attended / total by hand.
Saving, the totals and the activity log are done in queries (permission checked there): only a teacher marks, and
only the course they take themselves. The theory teacher marks the theory days and the lab teacher the lab days;
both count in the same (theory) course, which is what the second card shows. The teacher and the HOD can both
edit the numbers. What the teacher saves is in the
database at once, so every other page (students, HOD, profiles) shows it the next time it is drawn.
The marking part is a fragment: flipping a switch only redraws that part of the page, not the whole dashboard.
"""

from datetime import datetime

import streamlit as st

from constants import pk_now
from queries import (
    PRESENT, ABSENT, get_todays_courses, get_marking_sheet, save_daily_attendance, get_next_lectures,
    get_today_status, get_course_attendance, update_course_attendance, get_audit_log,
)
from shared_ui import esc, pill, pct_bar, status_pill, html_table, alert, empty_state, tt_label


def _slots_text(course):
    texts = [f"Section {s['section']} {tt_label(s['start_time'])} – {tt_label(s['end_time'])}" for s in course["slots"]]
    return " · ".join(dict.fromkeys(texts))   # the same slot is named once


def _status_pill(status):
    return pill(status, "ok" if status == PRESENT else "bad")


def _status_cell(status):
    return f"<div class='edit-cell pill-cell'>{_status_pill(status)}</div>"


# ------------------------------------------------------------ mark attendance

def _version(course_id):
    return st.session_state.get(f"mk_ver_{course_id}", 0)   # new value after every save: the switches reload


def _block(user, course, sheet, now):
    """One course: a minimised card once saved, an open one while there is something to mark."""
    sid, name = course["source_id"], course["course_name"]
    students, marked = sheet["students"], sheet["marked"]
    if not students:
        with st.container(border=True):
            st.markdown(f"**{name}**")
            empty_state("No students enrolled", "No student is enrolled in this course yet.", icon="users")
        return

    saved_present = sum(1 for s in students if s["status"] == PRESENT)
    if marked:
        by = f" by {sheet['marked_by']}" if sheet["marked_by"] else ""
        label = (f"**{name}** · :green[Saved {sheet['marked_at'][11:16]}{by}] · "
                 f"Present {saved_present} · Absent {len(students) - saved_present}")
        icon = ":material/check_circle:"
    else:
        label = f"**{name}** · :orange[Not saved yet]"
        icon = ":material/edit_note:"

    version = _version(sid)
    with st.expander(label, expanded=not marked, icon=icon):
        st.markdown(f"<div class='mk-meta' style='margin:0 0 0.5rem 0;'>{esc(_slots_text(course))}</div>",
                    unsafe_allow_html=True)
        counts = st.empty()

        widths = [1.7, 3, 0.9, 1.1, 1.3]
        cols = st.columns(widths)
        for col, text in zip(cols, ["Reg. No", "Student", "Section", "Present", "Today"]):
            col.markdown(f"<div class='edit-head'>{text}</div>", unsafe_allow_html=True)

        picks = {}
        for s in students:
            cols = st.columns(widths, vertical_alignment="center")
            cols[0].markdown(f"<div class='edit-cell'>{esc(s['reg_no'])}</div>", unsafe_allow_html=True)
            cols[1].markdown(f"<div class='edit-cell strong'>{esc(s['full_name'])}</div>", unsafe_allow_html=True)
            cols[2].markdown(f"<div class='edit-cell'>{esc(s['section'])}</div>", unsafe_allow_html=True)
            on = cols[3].toggle(f"{s['full_name']} present", value=s["status"] != ABSENT,
                                key=f"mk_{sid}_{s['username']}_{version}", label_visibility="collapsed")
            picks[s["username"]] = PRESENT if on else ABSENT
            cols[4].markdown(_status_cell(picks[s["username"]]), unsafe_allow_html=True)

        present = sum(1 for status in picks.values() if status == PRESENT)
        counts.markdown(f"{pill(f'Present {present}', 'ok')} {pill(f'Absent {len(picks) - present}', 'bad' if len(picks) - present else 'muted')}",
                        unsafe_allow_html=True)

        st.write("")
        if st.button("Save changes" if marked else "Save attendance", key=f"mk_save_{sid}", type="primary",
                     icon=":material/check:"):
            ok, message = save_daily_attendance(user, {sid: picks}, now)
            if ok:
                st.session_state.mk_flash = message
                st.session_state[f"mk_ver_{sid}"] = version + 1
                st.rerun()   # the whole page: the numbers below and everywhere else change, the card minimises
            else:
                alert("error", message)


@st.fragment
def _marking(user):
    st.markdown("<span class='mk-root'></span>", unsafe_allow_html=True)   # tells styles.py this wrapper is not a card
    now = pk_now()
    for course in get_todays_courses(user, now):
        if not course["started"]:
            continue
        sheet = get_marking_sheet(user, course["source_id"], now)
        if sheet is not None:
            _block(user, course, sheet, now)


def _coming_lecture(user, now):
    """Shown instead of the marking cards while no lecture is on: the next lecture, with its date and time."""
    upcoming = get_next_lectures(user, now)
    with st.container(border=True):
        if not upcoming:
            empty_state("No lectures in the timetable", "The coming lecture appears here once classes are added.",
                        icon="calendar")
            return
        day = datetime.strptime(upcoming[0]["date"], "%Y-%m-%d")
        gap = (day.date() - now.date()).days
        when = {0: "Today", 1: "Tomorrow"}.get(gap, f"In {gap} days")
        st.markdown(
            f"<div class='mk-head'><div><div class='mk-title'>Coming lecture</div>"
            f"<div class='mk-meta'>{day.strftime('%A, %d %B %Y')} · {tt_label(upcoming[0]['start_time'])}</div></div>"
            f"<div class='mk-state'>{pill(when, 'warn')}</div></div>"
            f"<div class='mk-meta' style='margin-bottom:0.6rem;'>Attendance can be marked once the lecture starts.</div>",
            unsafe_allow_html=True)
        html_table(
            ["Time", "Subject", "Section", "Room"],
            [[f"<span style='white-space:nowrap;'>{esc(tt_label(r['start_time']))} – {esc(tt_label(r['end_time']))}</span>",
              f"<span class='strong'>{esc(r['course_name'])}</span>", esc(r["section"]), esc(r["room"])]
             for r in upcoming],
        )


def render_mark_attendance(user):
    """Card 1: today's marking cards, or the coming lecture while no lecture is on."""
    flash = st.session_state.pop("mk_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    now = pk_now()
    st.markdown("#### Mark Attendance")
    if any(c["started"] for c in get_todays_courses(user, now)):
        st.markdown(f"<p class='subtle-text' style='margin:-0.4rem 0 0.8rem 0; font-size:0.85rem;'>"
                    f"Today's lectures · {now.strftime('%A, %B %d')}. Switch a student off to mark Absent, then save.</p>",
                    unsafe_allow_html=True)
        _marking(user)
    else:
        _coming_lecture(user, now)


# ----------------------------------------------------- all students + editing

def _start_edit(course_id):
    st.session_state["ov_edit"] = course_id


def _stop_edit():
    st.session_state.pop("ov_edit", None)
    st.session_state["ov_ver"] = st.session_state.get("ov_ver", 0) + 1   # drop the unsaved numbers


def _edit_form(user, course, rows):
    """The numbers as boxes: total lectures of the course and lectures attended by every student."""
    cid = course["course_id"]
    version = st.session_state.get("ov_ver", 0)
    with st.form(f"ov_form_{cid}_{version}", border=False):
        total = st.number_input("Total lectures so far", min_value=0, step=1, value=int(course["total_lectures"]),
                                key=f"ov_total_{cid}_{version}")
        widths = [1.7, 2.6, 0.8, 1.5, 1.9]
        head = st.columns(widths)
        for col, text in zip(head, ["Reg. No", "Student", "Section", "Attended", "Attendance now"]):
            col.markdown(f"<div class='edit-head'>{text}</div>", unsafe_allow_html=True)

        entered = {}
        for r in rows:
            cols = st.columns(widths, vertical_alignment="center")
            cols[0].markdown(f"<div class='edit-cell'>{esc(r['reg_no'])}</div>", unsafe_allow_html=True)
            cols[1].markdown(f"<div class='edit-cell strong'>{esc(r['full_name'])}</div>", unsafe_allow_html=True)
            cols[2].markdown(f"<div class='edit-cell'>{esc(r['section'])}</div>", unsafe_allow_html=True)
            entered[r["student_username"]] = cols[3].number_input(
                "Attended", min_value=0, step=1, value=int(r["lectures_attended"]),
                key=f"ov_att_{cid}_{r['student_username']}_{version}", label_visibility="collapsed")
            cols[4].markdown(pct_bar(float(r["attendance_percent"])), unsafe_allow_html=True)
        saved = st.form_submit_button("Save changes", type="primary")

    st.button("Cancel", key="ov_cancel", on_click=_stop_edit)

    if saved:
        too_many = [name for name, n in entered.items() if n > total]
        if too_many:
            alert("error", f"Attended lectures cannot be more than the total ({int(total)}). Check: {', '.join(too_many)}.")
            return
        ok, message = update_course_attendance(user, cid, int(total), {name: int(n) for name, n in entered.items()})
        if ok:
            st.session_state.ov_flash = message
            _stop_edit()
            st.rerun()
        else:
            alert("error", message)


def render_overview(user, courses, now=None):
    """Card 2: every student's attendance in a course, with an Edit button."""
    now = now or pk_now()
    flash = st.session_state.pop("ov_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    by_id = {c["course_id"]: c for c in courses}
    if len(by_id) > 1:
        if st.session_state.get("ov_course") not in by_id:
            st.session_state.pop("ov_course", None)   # the key lets the top-bar search open a given course

        def label(course_id):
            course = by_id[course_id]
            teacher = f" — {course['teacher_name']}" if course.get("teacher_name") else ""
            return f"{course['course_name']}{teacher}"

        course = by_id[st.selectbox("Course", list(by_id), format_func=label, key="ov_course")]
    else:
        course = courses[0]
    cid = course["course_id"]

    rows = get_course_attendance(cid)
    editing = st.session_state.get("ov_edit") == cid
    last = get_audit_log(user.get("department_id"), target=cid, limit=1)
    last_line = f"Last change: {last[0]['at']} by {last[0]['actor']}" if last else "No changes recorded yet"

    with st.container(border=True):
        top = st.columns([5, 1.2], vertical_alignment="top")
        top[0].markdown(
            f"#### All Students · Attendance\n\n<span class='subtle-text' style='font-size:0.82rem;'>"
            f"{esc(course['course_name'])} · {int(course['total_lectures'])} lectures so far · {esc(last_line)}</span>",
            unsafe_allow_html=True)
        if rows and not editing:
            top[1].button("Edit", key="ov_edit_btn", icon=":material/edit:", on_click=_start_edit, args=(cid,))

        if not rows:
            empty_state("No students enrolled", "No student is enrolled in this course yet.", icon="users")
            return
        if editing:
            _edit_form(user, course, rows)
            return

        needle = st.text_input("Search", placeholder="Name or reg. no", key="ov_search").strip().lower()
        today = get_today_status(cid, now) or None

        view = [r for r in rows if not needle or needle in r["full_name"].lower() or needle in str(r["reg_no"]).lower()]
        if not view:
            empty_state("No students match this search", icon="users")
            return
        headers = ["Reg. No", "Student", "Section", "Lectures", "Attendance", "Status"] + (["Today"] if today else [])
        table = []
        for r in view:
            percent = float(r["attendance_percent"])
            row = [esc(r["reg_no"]), f"<span class='strong'>{esc(r['full_name'])}</span>", esc(r["section"]),
                   f"{r['lectures_attended']} / {int(course['total_lectures'])}", pct_bar(percent), status_pill(percent)]
            if today:
                status = today.get(r["student_username"].lower())
                row.append(_status_pill(status) if status else "—")
            table.append(row)
        html_table(headers, table)


def render_attendance_page(user, courses):
    """
    The whole student-attendance section. A teacher: card 1 (mark today's lecture) on top, card 2 (every
    student's attendance, with Edit) under it. The HOD: card 2 only, to see and fix the numbers.
    """
    if not courses:
        if user.get("role") == "HOD":
            empty_state("No courses yet", "Attendance appears here once courses and students are added.", icon="book")
        else:
            empty_state("No attendance to take", "Courses with attendance appear here once the HOD assigns them to you.",
                        icon="book")
        return
    if user.get("role") == "Teacher":
        render_mark_attendance(user)
        st.write("")
    render_overview(user, courses)
