"""
hod_dashboard.py
HOD view, laid out like a real department head's workspace.

Sidebar: Home, Attendance, Coursework, Analytics, Fees, Timetable, Announcements, Problem Reports.
  Home             department overview: key numbers, today's classes, latest
                   announcements, attendance by course, students with a shortage
  Analytics        three plain blocks: the overall numbers, how each course is doing, and the students who
                   are below the minimum (with the fine)
  Attendance       Student attendance (every student's attendance, editable; the teachers mark the days) and
                   Faculty attendance (only the HOD edits it). A lab's attendance counts in its theory course.
  Timetable        weekly view of each section + add / edit / remove a class (only the HOD changes it)
  Announcements    post and delete notices for teachers and students
  Fees             who has paid and who is overdue in the department (read only: the admin issues vouchers and records payments)
  Problem Reports  problems students reported; the HOD marks them Open / Resolved
Everything is saved to the shared database, so teachers and students see the
change on their next refresh.
"""

import plotly.graph_objects as go
import streamlit as st
from tasks_ui import render_hod_tasks

from constants import DAY_ORDER, START_TIMES, END_TIMES, pk_now
from queries import (
    get_all_courses, get_all_attendance, get_department_stats, get_timetable, get_sections, replace_timetable,
    get_announcements, post_announcement, delete_announcement,
    get_all_problem_reports, set_problem_report_status, get_faculty_marked_today, set_faculty_lectures,
)
from shared_ui import (
    SHORTAGE_LIMIT, GOOD_LIMIT, theme_colors, esc, html_table, kpi, page_header, empty_state, pill, pct_bar, alert,
    attendance_frame, tone_for, render_course_table, render_shortage_table, render_today_classes,
    render_latest_announcements, render_timetable_grid, render_change_password,
)
from marking_ui import render_attendance_page
from export_data import attendance_workbook
from fees_ui import render_hod_fees
from layout import render_sidebar

SECTIONS = ["Home", "Attendance", "Coursework", "Analytics", "Fees", "Timetable", "Announcements", "Problem Reports"]

def render(user: dict):
    c = theme_colors()
    section = render_sidebar(SECTIONS, user, bottom_items=["Change Password"])

    if section == "Home":
        _render_home(user)
    elif section == "Attendance":
        _render_attendance(user)
    elif section == "Coursework":
        render_hod_tasks(user)
    elif section == "Analytics":
        _render_analytics(user)
    elif section == "Fees":
        render_hod_fees(user)
    elif section == "Timetable":
        _render_timetable(user, c)
    elif section == "Announcements":
        _render_announcements(user)
    elif section == "Problem Reports":
        _render_reports(user)
    elif section == "Change Password":
        render_change_password(user)


# ---------------------------------------------------------------- Home

def _render_home(user):
    now = pk_now()
    role_line = "Head of Department"
    if user.get("department"):
        role_line += f" · {user['department']}"
    page_header(f"Welcome back, {user['full_name']}", f"{now.strftime('%A, %B %d, %Y')} · {role_line}")

    department = user.get("department_id")
    df = attendance_frame(get_all_attendance(department))
    stats = get_department_stats(department)
    open_reports = sum(1 for r in get_all_problem_reports(department) if r["status"] == "Open")
    at_risk = int(df.loc[df["percent"] < SHORTAGE_LIMIT, "student_username"].nunique()) if not df.empty else 0

    cols = st.columns(4)
    split = " · ".join(f"Section {name}: {count}" for name, count in stats.get("sections", {}).items())
    kpi(cols[0], "Students", stats["students"], caption=split or None, icon="users")
    kpi(cols[1], "Faculty", stats["teachers"], caption=f"{stats['courses']} courses", icon="briefcase")
    kpi(cols[2], f"Students below {SHORTAGE_LIMIT}%", at_risk, caption="in at least one course",
        icon="alert", tone="bad" if at_risk else "ok")
    kpi(cols[3], "Open problem reports", open_reports, caption="waiting for the HOD",
        icon="inbox", tone="warn" if open_reports else "ok")

    st.write("")
    # Six columns (time, subject, section, teacher, room, faculty): side by side with the announcements the
    # table was too narrow, so the Room column was cut off, so it gets the full width.
    render_today_classes(get_timetable(user.get("department_id")) or [], now, show_section=True,
                         faculty_marked=get_faculty_marked_today(department))
    st.write("")
    render_latest_announcements(user.get("department_id"))

    st.write("")
    with st.container(border=True):
        st.markdown("#### Attendance by Course")
        render_course_table(get_all_courses(department), df)

    st.write("")
    with st.container(border=True):
        st.markdown("#### Students with Attendance Shortage")
        render_shortage_table(df)


# ---------------------------------------------------------- Attendance

def _render_attendance(user):
    page_header(
        "Attendance",
        "Fix student attendance when needed and look after faculty attendance.",
    )
    tab_students, tab_faculty = st.tabs(["Student attendance", "Faculty attendance"])
    with tab_students:
        render_attendance_page(user, get_all_courses(user.get("department_id")))
    with tab_faculty:
        _faculty_attendance(user)


def _faculty_attendance(user):
    """The teachers' own attendance: marked automatically, and only the HOD can correct it."""
    st.markdown(
        "<p class='subtle-text'>A teacher is marked present automatically when they open their dashboard on a "
        "class day. Teachers cannot change these numbers — only the HOD can, here.</p>",
        unsafe_allow_html=True,
    )
    courses = get_all_courses(user.get("department_id"))
    version = st.session_state.get("fac_version", 0)

    with st.container(border=True):
        with st.form(f"faculty_form_{version}", border=False):
            widths = [3, 2.4, 1.2, 1.6, 1.3]
            head = st.columns(widths)
            for col, text in zip(head, ["Course", "Teacher", "Total lectures", "Lectures held", "Attendance"]):
                col.markdown(f"<div class='edit-head'>{text}</div>", unsafe_allow_html=True)

            entered = {}
            for course in courses:
                total = int(course["total_lectures"])
                held = int(course["lectures_held"] if course["lectures_held"] is not None else total)
                cols = st.columns(widths, vertical_alignment="center")
                cols[0].markdown(f"<div class='edit-cell strong'>{esc(course['course_name'])}</div>", unsafe_allow_html=True)
                cols[1].markdown(f"<div class='edit-cell'>{esc(course['teacher_name'])}</div>", unsafe_allow_html=True)
                cols[2].markdown(f"<div class='edit-cell'>{total}</div>", unsafe_allow_html=True)
                entered[course["course_id"]] = cols[3].number_input(
                    "Lectures held", min_value=0, max_value=total, step=1, value=min(held, total),
                    key=f"fac_{course['course_id']}_{version}", label_visibility="collapsed",
                )
                percent = held / total * 100 if total else 0
                cols[4].markdown(pill(f"{percent:.0f}%", tone_for(percent)), unsafe_allow_html=True)
            saved = st.form_submit_button("Save faculty attendance", type="primary")

    if saved:
        problems = []
        for course in courses:
            held = int(course["lectures_held"] if course["lectures_held"] is not None else course["total_lectures"])
            if int(entered[course["course_id"]]) != held:
                ok, message = set_faculty_lectures(user, course["course_id"], int(entered[course["course_id"]]))
                if not ok:
                    problems.append(f"{course['course_name']}: {message}")
        if problems:
            alert("error", " ".join(problems))
        else:
            st.session_state.fac_version = version + 1
            st.toast("Faculty attendance saved.", icon=":material/check_circle:")
            st.rerun()


# ------------------------------------------------------------ Timetable

OTHER = "other"  # a class that is not one of the courses (e.g. a skill session)


def _subject_for(course):
    """Subject text for a course. Labs are written 'Name (Lab)', like the printed timetable."""
    name = course["course_name"]
    return f"{name[:-4]} (Lab)" if name.endswith(" Lab") else name


def _pick(options, value):
    """Index of value in options (0 if it is not there)."""
    return options.index(value) if value in options else 0


def _class_fields(key, course_ids, course_labels, defaults):
    """The input boxes for one class. Returns what was entered."""
    c1, c2, c3 = st.columns(3)
    day = c1.selectbox("Day", DAY_ORDER, index=_pick(DAY_ORDER, defaults["day"]), key=f"{key}_day")
    start = c2.selectbox("From", START_TIMES, index=_pick(START_TIMES, defaults["start"]), key=f"{key}_start")
    end = c3.selectbox("To", END_TIMES, index=_pick(END_TIMES, defaults["end"]), key=f"{key}_end")
    course_id = st.selectbox(
        "Course", course_ids, index=_pick(course_ids, defaults["course_id"]),
        format_func=course_labels.get, key=f"{key}_course",
    )

    subject, teacher = "", ""
    if course_id == OTHER:
        o1, o2 = st.columns(2)
        subject = o1.text_input("Activity name", value=defaults["subject"], key=f"{key}_subject")
        teacher = o2.text_input("Led by", value=defaults["teacher"], key=f"{key}_teacher")
    room = st.text_input("Room", value=defaults["room"], key=f"{key}_room")

    return {"day": day, "start": start, "end": end, "course_id": course_id,
            "subject": subject, "teacher": teacher, "room": room}


def _row_from_fields(values, courses_by_id, current):
    """
    One timetable row for replace_timetable(). A course fills in the subject and teacher.
    If the course is already on the timetable, its subject / teacher are written the same
    way as there (e.g. 'Sehrish Ramzan', not 'Mam Sehrish Ramzan'), so a teacher never
    appears under two spellings.
    """
    if values["course_id"] == OTHER:
        course_id = None
        subject, teacher = values["subject"].strip(), values["teacher"].strip()
    else:
        course_id = values["course_id"]
        same_course = next((e for e in current if e["course_id"] == course_id), None)
        subject = same_course["subject"] if same_course else _subject_for(courses_by_id[course_id])
        teacher = same_course["teacher_name"] if same_course else courses_by_id[course_id]["teacher_name"]
    return {
        "day": values["day"], "start_time": values["start"], "end_time": values["end"],
        "subject": subject, "teacher_name": teacher, "room": values["room"].strip(), "course_id": course_id,
    }


def _save_timetable(user, rows, version, section):
    ok, message = replace_timetable(user, rows, section)
    if ok:
        st.session_state.tt_flash = message
        st.session_state.tt_version = version + 1
        st.rerun()
    else:
        alert("error", message)


def _render_timetable(user, c):
    page_header(
        "Timetable",
        "Each section has its own timetable. After you save, the teachers and the students of that section see it.",
    )

    flash = st.session_state.pop("tt_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    sections = get_sections(user.get("department_id"))
    if not sections:
        empty_state("No sections yet", "Your department has no section yet, so there is no timetable to show.", icon="calendar")
        return
    section = st.radio("Section", sections, horizontal=True, format_func=lambda s: f"Section {s}", key="tt_section")
    current = [dict(e) for e in (get_timetable(user.get("department_id"), section) or [])]
    render_timetable_grid(c, current, title=f"Weekly Timetable · Section {section}")

    courses = get_all_courses(user.get("department_id"), with_labs=True)
    courses_by_id = {x["course_id"]: x for x in courses}
    course_ids = [x["course_id"] for x in courses] + [OTHER]
    course_labels = {x["course_id"]: f"{x['course_name']} — {x['teacher_name']}" for x in courses}
    course_labels[OTHER] = "Other activity (not a course)"
    version = st.session_state.get("tt_version", 0)

    st.write("")
    with st.container(border=True):
        st.markdown(f"#### Manage Classes · Section {section}")
        tab_add, tab_edit = st.tabs(["Add a class", "Edit or remove a class"])

        with tab_add:
            blank = {"day": DAY_ORDER[0], "start": START_TIMES[0], "end": END_TIMES[0],
                     "course_id": course_ids[0], "subject": "", "teacher": "", "room": ""}
            values = _class_fields(f"add_{section}_{version}", course_ids, course_labels, blank)
            if st.button("Add class", type="primary", key=f"add_btn_{section}_{version}"):
                if values["course_id"] == OTHER and not (values["subject"].strip() and values["teacher"].strip()):
                    alert("error", "Enter the activity name and who leads it.")
                else:
                    _save_timetable(user, current + [_row_from_fields(values, courses_by_id, current)], version, section)

        with tab_edit:
            if not current:
                empty_state("No classes yet", "Add the first class in the other tab.", icon="calendar")
            else:
                def describe(i):
                    e = current[i]
                    return f"{e['day']} · {e['start_time']} – {e['end_time']} · {e['subject']}"

                chosen = st.selectbox("Class", range(len(current)), format_func=describe,
                                      key=f"edit_pick_{section}_{version}")
                e = current[chosen]
                existing = {"day": e["day"], "start": e["start_time"], "end": e["end_time"],
                            "course_id": e["course_id"] if e["course_id"] in courses_by_id else OTHER,
                            "subject": e["subject"], "teacher": e["teacher_name"], "room": e["room"]}
                values = _class_fields(f"edit_{section}_{version}_{chosen}", course_ids, course_labels, existing)

                b1, b2, _ = st.columns([1, 1, 3])
                if b1.button("Save changes", type="primary", key=f"save_btn_{section}_{version}_{chosen}"):
                    if values["course_id"] == OTHER and not (values["subject"].strip() and values["teacher"].strip()):
                        alert("error", "Enter the activity name and who leads it.")
                    else:
                        updated = list(current)
                        updated[chosen] = _row_from_fields(values, courses_by_id, current)
                        _save_timetable(user, updated, version, section)
                if b2.button("Delete class", key=f"del_btn_{section}_{version}_{chosen}"):
                    _save_timetable(user, current[:chosen] + current[chosen + 1:], version, section)


# -------------------------------------------------------- Announcements

def _delete(user, announcement_id):
    delete_announcement(user, announcement_id)


def _render_announcements(user):
    page_header("Announcements", "A notice posted here appears in the Notifications of every teacher and student.")

    with st.container(border=True):
        with st.form("announcement_form", clear_on_submit=True):
            message = st.text_area("Message", placeholder="Write the notice here…")
            if st.form_submit_button("Post announcement", type="primary"):
                ok, info = post_announcement(user, message)
                if ok:
                    st.toast(info, icon=":material/check_circle:")
                else:
                    alert("error", info)

    notes = get_announcements(user.get("department_id"), 50)
    st.write("")
    st.markdown(f"**Posted announcements** ({len(notes)})")
    if not notes:
        empty_state("No announcements yet", "Post the first notice above.", icon="inbox")
    for note in notes:
        with st.container(border=True):
            st.markdown(
                f"**{esc(note['posted_by'])}** · <span class='subtle-text'>{esc(note['posted_at'])}</span>",
                unsafe_allow_html=True,
            )
            st.markdown(note["message"])
            st.button("Delete", key=f"del_{note['id']}", on_click=_delete, args=(user, note["id"]))


# ------------------------------------------------------ Problem reports

def _set_status(user, report_id, status):
    set_problem_report_status(user, report_id, status)


def _render_reports(user):
    page_header(
        "Problem Reports",
        "Problems students reported from their portal. Mark a report Resolved once it is dealt with; the student sees the status.",
    )

    reports = get_all_problem_reports(user.get("department_id"))
    open_count = sum(1 for r in reports if r["status"] == "Open")

    counts = {"Open": open_count, "Resolved": len(reports) - open_count, "All": len(reports)}

    wanted = st.selectbox(
        "Show",
        list(counts),
        format_func=lambda k: f"{k} ({counts[k]})",
        key="reports_filter"
    )

    shown = [r for r in reports if wanted == "All" or r["status"] == wanted]

    if not shown:
        empty_state("No reports here", icon="inbox")
    for r in shown:
        is_open = r["status"] == "Open"
        with st.container(border=True):
            st.markdown(
                f"**{esc(r['student_name'])}** · {esc(r.get('reg_no') or r.get('roll_no'))} · "
                f"<span class='subtle-text'>{esc(r['submitted_at'])}</span> "
                f"{pill(esc(r['status']), 'warn' if is_open else 'ok')}",
                unsafe_allow_html=True,
            )
            st.markdown(r["message"])
            st.button(
                "Mark as resolved" if is_open else "Reopen", key=f"report_{r['id']}",
                on_click=_set_status, args=(user, r["id"], "Resolved" if is_open else "Open"),
            )


# ---------------------------------------------------------------- Analytics (HOD only)

FINE_PER_CREDIT_HOUR = 1000         
FONT = "Inter, 'Segoe UI', system-ui, -apple-system, Arial, sans-serif"




def _render_analytics(user):
    page_header("Analytics", "A simple picture of attendance: the overall numbers, how each course is doing, "
                             "and which students are below the minimum.")
    if user.get("role") != "HOD":
        alert("error", "Only the HOD can open Analytics.")
        return

    df = attendance_frame(get_all_attendance(user.get("department_id")))
    if df.empty:
        empty_state("No attendance records yet", "The numbers and charts appear here as soon as attendance is recorded.",
                    icon="check")
        return

    # every row is one student in one course; a "shortage case" is a row below the minimum
    df["credits"] = df["credit_hours"]
    df["short"] = df["percent"] < SHORTAGE_LIMIT
    df["fine"] = df["short"] * df["credits"] * FINE_PER_CREDIT_HOUR

    st.download_button(
        "Download the attendance report (Excel)",
        attendance_workbook(user.get("department_id"), user.get("department") or "Department", SHORTAGE_LIMIT, GOOD_LIMIT,
                            FINE_PER_CREDIT_HOUR),
        file_name=f"attendance-report-{pk_now():%Y-%m-%d}.xlsx", icon=":material/download:", key="an_export",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption("Three sheets: Summary of every course, All students, and the Shortage list with the fine.")

    average = float(df["percent"].mean())
    students = int(df["student_username"].nunique())
    low_students = int(df.loc[df["short"], "student_username"].nunique())
    cols = st.columns(4)
    kpi(cols[0], "Average attendance", f"{average:.1f}%", caption="all students in all courses",
        icon="check", tone=tone_for(average))
    kpi(cols[1], f"Students below {SHORTAGE_LIMIT}%", low_students, caption=f"out of {students} students",
        icon="users", tone="bad" if low_students else "ok")
    kpi(cols[2], "Shortage cases", int(df["short"].sum()), caption=f"a student below {SHORTAGE_LIMIT}% in one course",
        icon="alert", tone="bad" if df["short"].any() else "ok")
    kpi(cols[3], "Total fine", f"Rs {int(df['fine'].sum()):,}",
        caption=f"Rs {FINE_PER_CREDIT_HOUR:,} per credit hour, for each shortage case", icon="book")

    st.write("")
    with st.container(border=True):
        st.markdown("#### How is each course doing?")
        st.markdown(f"<p class='subtle-text' style='margin:-0.4rem 0 0.4rem 0; font-size:0.82rem;'>"
                    f"Each bar is the average attendance of all students in that course. Green is good, amber is close to "
                    f"the limit, red is below the {SHORTAGE_LIMIT}% minimum (the dashed line).</p>", unsafe_allow_html=True)
        _course_chart(df)

    st.write("")
    _shortage_table(df)


def _course_chart(df):
    """One bar per course: the average attendance of its students."""
    c = theme_colors()
    courses = df.groupby("course_name")["percent"].mean().sort_values()
    fig = go.Figure(go.Bar(
        y=list(courses.index), x=list(courses.values), orientation="h",
        marker_color=[c[tone_for(float(v))] for v in courses.values],
        text=[f"{v:.1f}%" for v in courses.values], textposition="outside", cliponaxis=False,
        textfont=dict(color=c["text"]),
        hovertemplate="%{y}<br>Average attendance: %{x:.1f}%<extra></extra>",
    ))
    fig.add_vline(x=SHORTAGE_LIMIT, line_dash="dash", line_width=1, line_color=c["subtext"])
    axis = _style_chart(fig, c, max(220, 46 * len(courses) + 60), 24, showlegend=False)
    fig.update_xaxes(range=[0, 115], tickvals=[0, 25, 50, 75, 100], ticksuffix="%", **axis)
    fig.update_yaxes(autorange="reversed", automargin=True, **axis)
    _show_chart(fig, "an_courses")


def _shortage_table(df):
    """The students below the minimum, lowest first, with the fine."""
    with st.container(border=True):
        st.markdown("#### Students who need attention")
        st.markdown(f"<p class='subtle-text' style='margin:-0.4rem 0 0.6rem 0; font-size:0.82rem;'>"
                    f"Students below {SHORTAGE_LIMIT}% in a course. The fine is the credit hours of that course times "
                    f"Rs {FINE_PER_CREDIT_HOUR:,}.</p>", unsafe_allow_html=True)
        course = st.selectbox("Course", ["All courses"] + sorted(df["course_name"].unique()), key="an_course")
        view = df[df["short"]]
        if course != "All courses":
            view = view[view["course_name"] == course]
        if view.empty:
            empty_state("Nobody is below the minimum", f"No student is below {SHORTAGE_LIMIT}% here.", icon="check")
            return
        view = view.sort_values(["percent", "reg_no"])
        rows = [[esc(r["reg_no"]), f"<span class='strong'>{esc(r['student_name'])}</span>", esc(r["section"]),
                 esc(r["course_name"]), pct_bar(r["percent"]), r["total_lectures"] - r["lectures_attended"],
                 f"<b style='white-space:nowrap;'>Rs {int(r['fine']):,}</b>"]
                for r in view.to_dict("records")]
        html_table(["Reg. No", "Student", "Section", "Course", "Attendance", "Lectures missed", "Fine"], rows,
                   ["l", "l", "l", "l", "l", "r", "r"])


def _style_chart(fig, c, height, top, **layout):
    """Transparent background and the theme's colours, the same for every chart here. Returns the axis style."""
    fig.update_layout(
        height=height, margin=dict(l=0, r=8, t=top, b=0), bargap=0.35,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(family=FONT, size=12, color=c["text"]),
        hoverlabel=dict(bgcolor=c["card_bg"], bordercolor=c["border"], font=dict(family=FONT, color=c["text"])),
        **layout,
    )
    return dict(gridcolor=c["border"], zerolinecolor=c["border"], linecolor=c["border"], tickfont=dict(color=c["subtext"]))


def _show_chart(fig, key):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=key)


