"""
tasks_ui.py
Coursework pages (the database side is tasks_data.py): a subject has weeks, and in each week the teacher posts
assignments, quizzes and labs. Teacher and student see the same Moodle-like task page.
"""
from datetime import datetime, time, timedelta

import streamlit as st

from constants import pk_now
from queries import get_teacher_courses, get_student_attendance, get_all_courses
from shared_ui import esc, pill, html_table, page_header, empty_state, alert, kpi, icon_svg
from tasks_data import (
    STAMP, list_tasks, get_submissions, create_task, delete_task, grade_submission, submit_work,
    remove_submission, get_file, course_weeks, current_week_no, week_text,
)

KIND_TONE = {"Assignment": "muted", "Quiz": "warn", "Lab": "ok"}
KIND_ICON = {"Assignment": "book", "Quiz": "check", "Lab": "briefcase"}


# ---------------------------------------------------------------- small helpers

def _parse(text):
    return datetime.strptime(text, STAMP)


def _short(text):          # 14 Nov 2026, 09:37 PM
    return _parse(text).strftime("%d %b %Y, %I:%M %p")


def _full(text):           # Saturday, 14 November 2026, 12:00 AM
    return _parse(text).strftime("%A, %d %B %Y, %I:%M %p")


def _count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _span(delta):
    """'14 days 3 hours', '2 hours 5 minutes' ..."""
    minutes = int(abs(delta.total_seconds()) // 60)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        parts = [_count(days, "day")] + ([_count(hours, "hour")] if hours else [])
    else:
        parts = ([_count(hours, "hour")] if hours else []) + ([_count(mins, "minute")] if mins else [])
    return " ".join(parts) or "less than a minute"


def _kind_pill(kind):
    return pill(kind, KIND_TONE.get(kind, "muted"))


def _overview(weeks, tasks, current):
    rows = []
    for w in weeks:
        mine = [t for t in tasks if t["week_no"] == w["no"]]
        name = f"<span class='strong'>Week {w['no']}</span>" + (f" {pill('Current week', 'ok')}" if w["no"] == current else "")
        counts = [sum(1 for t in mine if t["kind"] == kind) or "—" for kind in ("Assignment", "Quiz", "Lab")]
        rows.append([name, esc(week_text(w)), *counts])
    html_table(["Week", "Dates", "Assignments", "Quizzes", "Labs"], rows, ["l", "l", "r", "r", "r"])


# ------------------------------------------------- the task page (both roles)

def _task_head(user, task):
    """Breadcrumb, title, opened / due, instructions and the task file."""
    week = next((w for w in course_weeks(task["course_id"]) if w["no"] == task["week_no"]), None)
    dates = f" ({week_text(week)})" if week else ""
    st.markdown(f"<div class='subtle-text' style='font-size:0.82rem;'>{esc(task['course_name'])} / "
                f"Week {task['week_no']}{dates} / {esc(task['title'])}</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div style='display:flex; align-items:center; gap:12px; margin:0.4rem 0;'>"
        f"<div class='kpi-icon'>{icon_svg(KIND_ICON.get(task['kind'], 'book'))}</div>"
        f"<div style='font-size:1.4rem; font-weight:700;'>{esc(task['title'])}</div>{_kind_pill(task['kind'])}</div>"
        f"<div class='subtle-text' style='font-size:0.88rem; margin-bottom:0.6rem;'><b>Opened:</b> {esc(_full(task['created_at']))}"
        f" &nbsp;&nbsp; <b>Due:</b> {esc(_full(task['due_at']))} &nbsp;&nbsp; <b>Marks:</b> {task['total_marks']:g}</div>",
        unsafe_allow_html=True)
    if task["description"]:
        st.markdown(task["description"])
    if task["file_name"]:
        found = get_file(user, "task", task["id"])
        if found:
            st.download_button(f"{found[0]}", found[1], file_name=found[0], icon=":material/download:",
                               key=f"tk_file_{task['id']}")
            st.caption(f"Posted {_short(task['created_at'])}")


def _status_table(task, sub):
    """The Moodle-like 'Submission status' table. sub: submission_id, file_name, submitted_at, marks, feedback."""
    now, due, kind = pk_now(), _parse(task["due_at"]), task["kind"]
    done, graded = bool(sub["submission_id"]), sub["marks"] is not None
    rows = []
    if done:
        sent = _parse(sub["submitted_at"])
        gap = due - sent
        rows.append(("Submission status", "Submitted for grading", "ok"))
    else:
        rows.append(("Submission status", "No submission", "bad" if now > due else None))
    rows.append(("Grading status", "Graded" if graded else "Not graded", "ok" if graded else None))
    if graded:
        rows.append(("Grade", f"<b>{sub['marks']:g} / {task['total_marks']:g}</b>", "ok"))
    if done:
        early = gap.total_seconds() >= 0
        rows.append(("Time remaining", f"{kind} was submitted {_span(gap)} {'early' if early else 'late'}",
                     "ok" if early else "bad"))
        rows.append(("Last modified", esc(_full(sub["submitted_at"])), None))
        rows.append(("File submissions", f"{esc(sub['file_name'])}<br><span class='subtle-text'>"
                                         f"{esc(_short(sub['submitted_at']))}</span>", None))
    else:
        left = due - now
        if left.total_seconds() >= 0:
            rows.append(("Time remaining", f"{_span(left)} remaining", None))
        else:
            rows.append(("Time remaining", f"{kind} is overdue by {_span(left)}", "bad"))
    rows.append(("Comment from teacher", esc(sub["feedback"]), None))

    body = ""
    for label, value, tone in rows:
        tint = f" style='background: color-mix(in srgb, var(--{tone}) 16%, transparent) !important;'" if tone else ""
        body += f"<tr><td class='strong' style='width:28%;'>{label}</td><td{tint}>{value}</td></tr>"
    st.markdown(f"<div class='table-wrap'><table class='data-table'><tbody>{body}</tbody></table></div>",
                unsafe_allow_html=True)


# ------------------------------------------------------------------ teacher

def _post_form(user, course_id, week, has_tasks):
    version = st.session_state.get("tk_version", 0)
    key = f"{course_id}_{week['no']}_{version}"
    default_due = max(week["end"], pk_now().date() + timedelta(days=1))

    with st.expander(f"Post in Week {week['no']}", expanded=not has_tasks):
        with st.form(f"tk_form_{key}", border=False):
            kind = st.radio("Type", ["Assignment", "Quiz", "Lab"], horizontal=True, key=f"tk_kind_{key}")
            title = st.text_input("Title", key=f"tk_title_{key}")
            description = st.text_area("Instructions (optional)", key=f"tk_desc_{key}")
            col_marks, col_date, col_time = st.columns(3)
            total_marks = col_marks.number_input("Total marks", min_value=1.0, value=10.0, step=1.0, key=f"tk_marks_{key}")
            due_date = col_date.date_input("Due date", value=default_due, key=f"tk_date_{key}")
            due_time = col_time.time_input("Due time", value=time(23, 59), key=f"tk_time_{key}")
            upload = st.file_uploader("Task file (PDF or Word, at most 5 MB, optional)", key=f"tk_up_{key}")
            posted = st.form_submit_button("Post", type="primary")

        if not posted:
            return
        due = datetime.combine(due_date, due_time)
        if due <= pk_now():
            alert("error", "The due date and time must be in the future.")
            return
        ok, message = create_task(user, course_id, week["no"], kind, title, description, total_marks, due,
                                  upload.name if upload else "", upload.getvalue() if upload else b"")
        if ok:
            st.session_state.tk_flash = message
            st.session_state.tk_version = version + 1
            st.rerun()
        else:
            alert("error", message)


def _grade_box(user, task, rows):
    submitted = {r["submission_id"]: r for r in rows if r["submission_id"]}
    if not submitted:
        empty_state("No submission yet", "Uploaded work will appear here.", icon="inbox")
        return

    sid = st.selectbox("Open a student's work", list(submitted), key=f"tk_student_{task['id']}",
                       format_func=lambda i: f"{submitted[i]['reg_no']} · {submitted[i]['full_name']}")
    row = submitted[sid]
    if row["is_late"] and row["marks"] is None:
        alert("warning", "This work was submitted LATE.")
    st.markdown("**Submission status**")
    _status_table(task, row)
    found = get_file(user, "submission", sid)
    if found:
        st.download_button(f"Download {found[0]}", found[1], file_name=found[0], icon=":material/download:",
                           key=f"tk_sub_dl_{sid}")

    st.markdown("**Grade**")
    with st.form(f"tk_grade_form_{sid}", border=False):
        marks = st.number_input(f"Marks (out of {task['total_marks']:g})", min_value=0.0,
                                max_value=float(task["total_marks"]), step=0.5,
                                value=float(row["marks"] or 0.0), key=f"tk_g_marks_{sid}")
        feedback = st.text_area("Comment (optional)", value=row["feedback"] or "", key=f"tk_g_fb_{sid}")
        saved = st.form_submit_button("Save grade", type="primary")
    if saved:
        ok, message = grade_submission(user, sid, marks, feedback)
        if ok:
            st.session_state.tk_flash = message
            st.rerun()
        else:
            alert("error", message)


def _task_detail(user, task):
    with st.container(border=True):
        _task_head(user, task)
        with st.expander("Delete this task"):
            st.caption("This also deletes every submission of the task.")
            sure = st.checkbox("Yes, delete it", key=f"tk_sure_{task['id']}")
            if st.button("Delete task", key=f"tk_del_{task['id']}"):
                if not sure:
                    alert("error", "Tick the box first.")
                else:
                    ok, message = delete_task(user, task["id"])
                    if ok:
                        st.session_state.tk_flash = message
                        st.rerun()
                    else:
                        alert("error", message)

    rows = get_submissions(user, task["id"])
    with st.container(border=True):
        st.markdown(f"#### Submissions · {task['submitted']} of {task['enrolled']}")
        if not rows:
            empty_state("No student enrolled", icon="users")
            return
        table = []
        for r in rows:
            if not r["submission_id"]:
                state = pill("Not submitted", "muted")
            else:
                state = pill("Late", "bad") if r["is_late"] else pill("On time", "ok")
            marks = f"{r['marks']:g} / {task['total_marks']:g}" if r["marks"] is not None else "—"
            table.append([esc(r["reg_no"]), f"<span class='strong'>{esc(r['full_name'])}</span>", esc(r["section"]),
                          state, esc(_short(r["submitted_at"]) if r["submitted_at"] else ""), marks])
        html_table(["Reg. No", "Student", "Section", "Status", "Submitted", "Marks"], table,
                   ["l", "l", "l", "l", "l", "r"])
        st.write("")
        _grade_box(user, task, rows)


def render_teacher_tasks(user):
    page_header("Coursework", "Assignments, quizzes and labs, week by week. Post them, then see the uploads and grade them.")

    flash = st.session_state.pop("tk_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    courses = get_teacher_courses(user["username"])
    if not courses:
        empty_state("No courses assigned yet", "You can post coursework once the HOD gives you a course.", icon="book")
        return

    labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    course_id = st.selectbox("Subject", list(labels), format_func=labels.get, key="tk_course")
    weeks = course_weeks(course_id)
    tasks = [t for t in list_tasks(user) if t["course_id"] == course_id]
    current = current_week_no(course_id)

    with st.container(border=True):
        st.markdown("#### Weeks")
        _overview(weeks, tasks, current)

    names = {w["no"]: f"Week {w['no']} · {week_text(w)}" + (" · current week" if w["no"] == current else "") for w in weeks}
    start = min(max(current, 1), weeks[-1]["no"])
    week_no = st.selectbox("Open a week", list(names), format_func=names.get, index=list(names).index(start),
                           key=f"tk_week_{course_id}")
    week = next(w for w in weeks if w["no"] == week_no)

    week_tasks = [t for t in tasks if t["week_no"] == week_no]
    if week_tasks:
        by_id = {t["id"]: t for t in week_tasks}
        task_id = st.selectbox("Task", list(by_id), key=f"tk_pick_{course_id}_{week_no}",
                               format_func=lambda i: f"{by_id[i]['kind']} · {by_id[i]['title']} · due {_short(by_id[i]['due_at'])}")
        _task_detail(user, by_id[task_id])
    else:
        empty_state("Nothing posted in this week yet", "Use the form below to post the first one.", icon="book")

    st.write("")
    _post_form(user, course_id, week, bool(week_tasks))


# ------------------------------------------------------------------ student

def _my_sub(t):
    return {"submission_id": t["submission_id"], "file_name": t["my_file"], "submitted_at": t["submitted_at"],
            "is_late": t["is_late"], "marks": t["marks"], "feedback": t["feedback"]}


def _my_status(t):
    if t["marks"] is not None:
        return pill("Graded", "ok")
    if not t["submission_id"]:
        return pill("Missing", "bad") if _parse(t["due_at"]) < pk_now() else pill("Not submitted", "muted")
    return pill("Late", "bad") if t["is_late"] else pill("Submitted", "ok")


def _my_table(tasks):
    rows = []
    for t in sorted(tasks, key=lambda t: (t["week_no"], t["due_at"])):
        marks = f"{t['marks']:g} / {t['total_marks']:g}" if t["marks"] is not None else "—"
        rows.append([f"Week {t['week_no']}", _kind_pill(t["kind"]), f"<span class='strong'>{esc(t['title'])}</span>",
                     esc(_short(t["due_at"])), _my_status(t), marks])
    html_table(["Week", "Type", "Title", "Due", "Status", "Marks"], rows, ["l", "l", "l", "l", "l", "r"])


def _student_task(user, t):
    sub = _my_sub(t)
    done, graded = bool(sub["submission_id"]), sub["marks"] is not None
    edit_key = f"st_edit_{t['id']}"
    version = st.session_state.get(f"st_ver_{t['id']}", 0)

    with st.container(border=True):
        _task_head(user, t)

        if graded:
            pass                                            # graded work cannot be changed any more
        elif done and not st.session_state.get(edit_key):
            col_edit, col_remove, _ = st.columns([1, 1, 3])
            if col_edit.button("Edit submission", key=f"st_editbtn_{t['id']}"):
                st.session_state[edit_key] = True
                st.rerun()
            if col_remove.button("Remove submission", key=f"st_remove_{t['id']}"):
                ok, message = remove_submission(user, t["id"])
                if ok:
                    st.session_state.tk_flash = message
                    st.rerun()
                else:
                    alert("error", message)
        else:
            if pk_now() > _parse(t["due_at"]):
                alert("warning", "The due time has passed. You can still upload, but it will be marked LATE.")
            with st.form(f"st_form_{t['id']}_{version}", border=False):
                upload = st.file_uploader("Your solution (at most 5 MB)", key=f"st_file_{t['id']}_{version}")
                go = st.form_submit_button("Save submission", type="primary")
            if done and st.button("Cancel", key=f"st_cancel_{t['id']}"):
                st.session_state[edit_key] = False
                st.rerun()
            if go:
                if upload is None:
                    alert("error", "Choose a file first.")
                else:
                    ok, message, _late = submit_work(user, t["id"], upload.name, upload.getvalue())
                    if ok:
                        st.session_state[edit_key] = False
                        st.session_state[f"st_ver_{t['id']}"] = version + 1
                        st.session_state.tk_flash = message
                        st.rerun()
                    else:
                        alert("error", message)

        if done and sub["is_late"] and not graded:
            alert("warning", "You submitted this work LATE, after the due time.")
        st.markdown("**Submission status**")
        _status_table(t, sub)
        if done:
            mine = get_file(user, "submission", t["submission_id"])
            if mine:
                st.download_button(f"Download my upload ({mine[0]})", mine[1], file_name=mine[0],
                                   icon=":material/download:", key=f"st_my_{t['id']}")


def render_student_tasks(user):
    page_header("Coursework", "Your assignments, quizzes and labs, week by week. "
                              "Download the task, solve it and upload your work here.")
    flash = st.session_state.pop("tk_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    courses = get_student_attendance(user["username"])
    if not courses:
        empty_state("No subject yet", "You are not enrolled in any course here.", icon="book")
        return
    labels = {c["course_id"]: c["course_name"] for c in courses}
    course_id = st.selectbox("Subject", list(labels), format_func=labels.get, key="st_course")
    weeks = course_weeks(course_id)
    tasks = [t for t in list_tasks(user) if t["course_id"] == course_id]
    current = current_week_no(course_id)

    graded = [t for t in tasks if t["marks"] is not None]
    pending = sum(1 for t in tasks if not t["submission_id"])
    got, out = sum(t["marks"] for t in graded), sum(t["total_marks"] for t in graded)
    cols = st.columns(3)
    kpi(cols[0], "Tasks posted", len(tasks), icon="book")
    kpi(cols[1], "Not submitted", pending, caption="still to upload", icon="alert", tone="bad" if pending else "ok")
    kpi(cols[2], "Marks so far", f"{got:g} / {out:g}" if graded else "—", caption=f"{len(graded)} graded", icon="check")

    st.write("")
    with st.container(border=True):
        st.markdown("#### Weeks")
        _overview(weeks, tasks, current)

    if tasks:
        st.write("")
        with st.container(border=True):
            st.markdown("#### All coursework")
            _my_table(tasks)

    names = {w["no"]: f"Week {w['no']} · {week_text(w)}" + (" · current week" if w["no"] == current else "") for w in weeks}
    start = min(max(current, 1), weeks[-1]["no"])
    st.write("")
    week_no = st.selectbox("Open a week", list(names), format_func=names.get, index=list(names).index(start),
                           key=f"st_week_{course_id}")

    week_tasks = sorted((t for t in tasks if t["week_no"] == week_no), key=lambda t: t["due_at"])
    if not week_tasks:
        empty_state("Nothing posted in this week yet", "Your teacher has not posted anything for this week.", icon="book")
    for t in week_tasks:
        _student_task(user, t)

# ---------------------------------------------------------------------- HOD

def _hod_summary(courses, tasks):
    rows = []
    for c in courses:
        mine = [t for t in tasks if t["course_id"] == c["course_id"]]
        expected = sum(t["enrolled"] for t in mine)
        rows.append([f"<span class='strong'>{esc(c['course_name'])}</span>", len(mine),
                     f"{sum(t['submitted'] for t in mine)} / {expected}",
                     sum(t["late"] for t in mine), sum(t["graded"] for t in mine)])
    html_table(["Subject", "Tasks", "Submitted", "Late", "Graded"], rows, ["l", "r", "r", "r", "r"])


def _hod_task_detail(user, task):
    with st.container(border=True):
        _task_head(user, task)

    rows = get_submissions(user, task["id"])
    with st.container(border=True):
        st.markdown(f"#### Submissions · {task['submitted']} of {task['enrolled']}")
        if not rows:
            empty_state("No student enrolled", icon="users")
            return
        table = []
        for r in rows:
            if not r["submission_id"]:
                state = pill("Not submitted", "muted")
            else:
                state = pill("Late", "bad") if r["is_late"] else pill("On time", "ok")
            marks = f"{r['marks']:g} / {task['total_marks']:g}" if r["marks"] is not None else "—"
            table.append([esc(r["reg_no"]), f"<span class='strong'>{esc(r['full_name'])}</span>", esc(r["section"]),
                          state, esc(_short(r["submitted_at"]) if r["submitted_at"] else ""), marks])
        html_table(["Reg. No", "Student", "Section", "Status", "Submitted", "Marks"], table,
                   ["l", "l", "l", "l", "l", "r"])

        submitted = {r["submission_id"]: r for r in rows if r["submission_id"]}
        if submitted:
            st.write("")
            sid = st.selectbox("Open a student's work", list(submitted), key=f"hd_student_{task['id']}",
                               format_func=lambda i: f"{submitted[i]['reg_no']} · {submitted[i]['full_name']}")
            _status_table(task, submitted[sid])
            found = get_file(user, "submission", sid)
            if found:
                st.download_button(f"Download {found[0]}", found[1], file_name=found[0], icon=":material/download:",
                                   key=f"hd_dl_{sid}")


def render_hod_tasks(user):
    page_header("Coursework", "Assignments, quizzes and labs of your department, week by week. "
                              "You can look at everything here; only the teachers post and grade.")
    courses = get_all_courses(user.get("department_id"))
    if not courses:
        empty_state("No courses yet", "Coursework appears here once courses and teachers are added.", icon="book")
        return
    tasks = list_tasks(user)

    submitted = sum(t["submitted"] for t in tasks)
    expected = sum(t["enrolled"] for t in tasks)
    late = sum(t["late"] for t in tasks)
    waiting = submitted - sum(t["graded"] for t in tasks)
    cols = st.columns(4)
    kpi(cols[0], "Tasks posted", len(tasks), caption="assignments, quizzes and labs", icon="book")
    kpi(cols[1], "Submissions", f"{submitted} / {expected}", caption="uploaded of expected", icon="inbox")
    kpi(cols[2], "Late submissions", late, caption="after the due time", icon="alert", tone="bad" if late else "ok")
    kpi(cols[3], "Waiting for grading", waiting, caption="uploaded, not graded yet", icon="check",
        tone="warn" if waiting else "ok")

    st.write("")
    with st.container(border=True):
        st.markdown("#### Subjects")
        _hod_summary(courses, tasks)

    labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    st.write("")
    course_id = st.selectbox("Subject", list(labels), format_func=labels.get, key="hd_course")
    weeks = course_weeks(course_id)
    mine = [t for t in tasks if t["course_id"] == course_id]
    current = current_week_no(course_id)

    with st.container(border=True):
        st.markdown("#### Weeks")
        _overview(weeks, mine, current)

    names = {w["no"]: f"Week {w['no']} · {week_text(w)}" + (" · current week" if w["no"] == current else "") for w in weeks}
    start = min(max(current, 1), weeks[-1]["no"])
    week_no = st.selectbox("Open a week", list(names), format_func=names.get, index=list(names).index(start),
                           key=f"hd_week_{course_id}")

    week_tasks = [t for t in mine if t["week_no"] == week_no]
    if not week_tasks:
        empty_state("Nothing posted in this week yet", "The teacher has not posted anything for this week.", icon="book")
        return
    by_id = {t["id"]: t for t in week_tasks}
    task_id = st.selectbox("Task", list(by_id), key=f"hd_pick_{course_id}_{week_no}",
                           format_func=lambda i: f"{by_id[i]['kind']} · {by_id[i]['title']} · due {_short(by_id[i]['due_at'])}")
    _hod_task_detail(user, by_id[task_id])