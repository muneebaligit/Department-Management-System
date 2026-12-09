"""
shared_ui.py
Building blocks used by the Student, Teacher and HOD dashboards, so a design change is made once:
  page_header, kpi (card with icon), html_table, pct_bar, status pills, alert, empty_state,
  attendance rings, the weekly timetable grid, announcements, course details,
  the change-password page,
  and the overview pieces of the HOD / Teacher home (course table, shortage table, today's classes).
The CSS of all of these lives in styles.py.
"""

import html
import textwrap

import pandas as pd
import streamlit as st

from auth import change_password
from constants import DAY_ORDER, TT_SLOTS, parse_time, pk_now
from styles import THEMES
from queries import (
    get_announcements, get_unread_announcement_ids, mark_announcements_read,
    percent as percent_of,
)

SHORTAGE_LIMIT = 75  # minimum attendance (%): below it is a shortage
GOOD_LIMIT = 80      # from here on attendance is good (green)

# Small line icons (24x24, drawn with the text colour). Used in KPI cards and empty states.
ICONS = {
    "users": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "briefcase": '<rect x="2" y="7" width="20" height="14" rx="2"/>'
                 '<path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
    "alert": '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
             '<line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "inbox": '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/>'
             '<path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/>'
                '<line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    "check": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    "x-circle": '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>',
    "info": '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
}

# alert(kind, text): kind -> icon
ALERT_ICONS = {"success": "check", "error": "x-circle", "warning": "alert", "info": "info"}


def theme_colors():
    theme = st.session_state.get("theme", "dark")
    return THEMES[theme]


def esc(value) -> str:
    """HTML-safe text for table cells; empty values show a dash."""
    return "—" if value in (None, "") else html.escape(str(value))


def icon_svg(name: str) -> str:
    return f"<svg viewBox='0 0 24 24' aria-hidden='true'>{ICONS.get(name, '')}</svg>"


# ------------------------------------------------------------ components

def page_header(title: str, subtitle: str = ""):
    """Title of a page (no emoji) with a quiet line under it."""
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f"<div class='page-head'><h1>{html.escape(title)}</h1>{sub}</div>", unsafe_allow_html=True)


def alert(kind: str, text: str):
    """Styled message box instead of st.success / st.error / st.warning / st.info.
    kind: "success", "error", "warning" or "info". text is shown as plain text."""
    kind = kind if kind in ALERT_ICONS else "info"
    body = html.escape(str(text)).replace("\n", "<br>")
    st.markdown(
        f"<div class='alert {kind}' role='alert'>{icon_svg(ALERT_ICONS[kind])}<div>{body}</div></div>",
        unsafe_allow_html=True,
    )


def empty_state(title: str, text: str = "", icon: str = "inbox"):
    """A calm 'nothing here' box instead of the default blue info bar."""
    body = f"<div class='empty-text'>{html.escape(text)}</div>" if text else ""
    st.markdown(
        f"<div class='empty'>{icon_svg(icon)}<div class='empty-title'>{html.escape(title)}</div>{body}</div>",
        unsafe_allow_html=True,
    )


def kpi(col, label, value, caption=None, icon=None, tone=None):
    """Statistic card: icon, small label, big value and an optional caption line."""
    icon_html = f"<div class='kpi-icon {tone or ''}'>{icon_svg(icon)}</div>" if icon else ""
    cap = f"<div class='kpi-cap'>{html.escape(caption)}</div>" if caption else ""
    with col:
        st.markdown(
            f"<div class='kpi'>{icon_html}<div><div class='kpi-label'>{html.escape(label)}</div>"
            f"<div class='kpi-value'>{value}</div>{cap}</div></div>",
            unsafe_allow_html=True,
        )


def html_table(headers, rows, align=None):
    """
    Whole table as ONE element (much faster than a st.columns row per line).
    align: optional list with "l" / "r" / "c" for each column (numbers look best on the right).
    """
    align = align or ["l"] * len(headers)
    cls = {"l": "", "r": " class='r'", "c": " class='c'"}
    head = "".join(f"<th{cls[a]}>{h}</th>" for h, a in zip(headers, align))
    body = "".join(
        "<tr>" + "".join(f"<td{cls[a]}>{cell}</td>" for cell, a in zip(row, align)) + "</tr>" for row in rows
    )
    st.markdown(
        f"<div class='table-wrap'><table class='data-table'><thead><tr>{head}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>",
        unsafe_allow_html=True,
    )


def tone_for(percent: float) -> str:
    """ok = GOOD_LIMIT and above, warn = from SHORTAGE_LIMIT up to that, bad = below SHORTAGE_LIMIT."""
    if percent >= GOOD_LIMIT:
        return "ok"
    if percent >= SHORTAGE_LIMIT:
        return "warn"
    return "bad"


def status_color(percent: float) -> str:
    """Colour for an attendance percentage (a CSS variable, so it suits both themes)."""
    return f"var(--{tone_for(percent)})"


def pill(text: str, tone: str = "muted") -> str:
    return f"<span class='pill {tone}'>{text}</span>"


def pct_html(value):
    """A percentage as coloured text."""
    return f"<b style='color:{status_color(value)};'>{value:.1f}%</b>"


def pct_bar(value):
    """A percentage with a thin bar under the same colours as the rings."""
    width = max(0.0, min(100.0, float(value)))
    color = status_color(value)
    return (
        f"<div class='pct'><b style='color:{color};'>{value:.1f}%</b>"
        f"<div class='pct-track'><div class='pct-fill' style='width:{width:.1f}%; background:{color};'></div></div></div>"
    )


def status_pill(percent):
    tone = tone_for(percent)
    return pill({"ok": "Good", "warn": "Warning", "bad": "Shortage"}[tone], tone)


def ring_html(percent: float, color: str, track_color: str) -> str:
    """Donut ring drawn with CSS conic-gradient — no Plotly, no JavaScript."""
    deg = max(0.0, min(100.0, percent)) * 3.6
    return (
        f"<div class='ring' style='background:conic-gradient({color} 0deg {deg:.1f}deg, "
        f"{track_color} {deg:.1f}deg 360deg);'>"
        f"<div class='ring-inner'>{percent:.0f}%</div></div>"
    )


def short_name(name: str) -> str:
    """'Data Structures and Algorithms Lab' -> 'DSA Lab'.
    Names of 3 or more words become an acronym; short names (Islamic Studies) stay as they are."""
    clean = name.replace("(Lab)", "Lab").strip()
    is_lab = clean.endswith("Lab")
    base = clean[:-3].strip() if is_lab else clean
    skip = {"and", "for", "of", "to", "the", "&"}
    words = [w for w in base.split() if w.lower() not in skip]
    short = "".join(w[0].upper() for w in words) if len(words) >= 3 else base
    return f"{short} Lab" if is_lab else short


def ring_grid(items):
    """items: list of (percent, short_label, full_label, sub_text). One HTML block, no charts."""
    c = theme_colors()
    cells = "".join(
        f"<div class='ring-item'>{ring_html(p, status_color(p), c['border'])}"
        f"<div class='ring-name' title='{html.escape(full)}'>{html.escape(short)}</div>"
        f"<div class='ring-sub'>{html.escape(sub)}</div></div>"
        for p, short, full, sub in items
    )
    st.markdown(f"<div class='ring-grid'>{cells}</div>", unsafe_allow_html=True)
    st.markdown(
        "<p class='subtle-text' style='text-align:center; font-size:0.78rem; margin-top:14px;'>"
        f"Green: {GOOD_LIMIT}% or above. Amber: {SHORTAGE_LIMIT}-{GOOD_LIMIT - 1}%. Red: below {SHORTAGE_LIMIT}%.</p>",
        unsafe_allow_html=True,
    )


def tt_time(t: str):
    return parse_time(t)


def tt_label(t: str) -> str:
    return tt_time(t).strftime("%I:%M %p").lstrip("0")


# ------------------------------------------------------------ timetable

def render_timetable_grid(c, timetable, title="My Weekly Timetable", show_section=False):
    """Timetable in the same layout as the printed one: days down the side,
    time slots across the top, prayer break as a tall column, and lab
    classes as merged (colspan) cells. Used on Home and Academic Planning."""
    with st.container(border=True):
        st.markdown(f"#### {title}")
        st.write("")

        if not timetable:
            empty_state("No timetable yet", "It will appear here as soon as the HOD adds it.", icon="calendar")
            return

        # day -> {slot_index: entry with colspan}; plus slots hidden by a merge
        grid = {day: {} for day in DAY_ORDER}
        consumed = {day: set() for day in DAY_ORDER}
        for e in timetable:
            if e["day"] not in grid:
                continue
            start, end = tt_time(e["start_time"]), tt_time(e["end_time"])
            start_idx = next((i for i, s in enumerate(TT_SLOTS) if s != "prayer" and tt_time(s[0]) == start), None)
            end_idx = next((i for i, s in enumerate(TT_SLOTS) if s != "prayer" and tt_time(s[1]) == end), None)
            if start_idx is None or end_idx is None or end_idx < start_idx:
                continue
            span = sum(1 for s in TT_SLOTS[start_idx:end_idx + 1] if s != "prayer")
            grid[e["day"]][start_idx] = {**e, "colspan": span}
            for k in range(start_idx + 1, end_idx + 1):
                consumed[e["day"]].add(k)

        palette = [c["accent"], c["accent2"], "#3D9DF2", "#2BB789", "#F2733D", "#E85D9E"]
        subjects = sorted(set(e["subject"].replace(" (Lab)", "") for e in timetable))
        subject_color = {s: palette[i % len(palette)] for i, s in enumerate(subjects)}

        today_name = pk_now().strftime("%A")

        # ---- header row ----
        head = "<tr><th class='tt-corner'></th>"
        for slot in TT_SLOTS:
            if slot == "prayer":
                head += "<th class='tt-prayer-head'>Prayer Break<div class='tt-head-time'>1:30 PM - 2:00 PM</div></th>"
            else:
                head += f"<th>{tt_label(slot[0])} - {tt_label(slot[1])}</th>"
        head += "</tr>"

        # ---- one row per day ----
        rows = ""
        for row_no, day in enumerate(DAY_ORDER):
            is_today = day == today_name
            today_cls = " tt-today" if is_today else ""
            row = f"<tr><th class='tt-day{today_cls}'>{day}</th>"
            for idx, slot in enumerate(TT_SLOTS):
                if slot == "prayer":
                    if row_no == 0:
                        row += f"<td class='tt-prayer' rowspan='{len(DAY_ORDER)}'><span>Prayer Break</span></td>"
                    continue
                if idx in consumed[day]:
                    continue
                entry = grid[day].get(idx)
                if entry:
                    color = subject_color.get(entry["subject"].replace(" (Lab)", ""), c["accent"])
                    colspan = f" colspan='{entry['colspan']}'" if entry["colspan"] > 1 else ""
                    row += (
                        f"<td{colspan} class='tt-cell{today_cls}' style='border-left:4px solid {color};'>"
                        f"<div class='tt-subject'>{esc(entry['subject'])}</div>"
                        f"<div class='tt-meta'>{esc(entry['teacher_name'])}</div>"
                        f"<div class='tt-meta'>{esc(entry['room'])}"
                        f"{' · Section ' + esc(entry['section']) if show_section and entry.get('section') else ''}</div>"
                        f"</td>"
                    )
                else:
                    row += f"<td class='tt-cell{today_cls}'></td>"
            rows += row + "</tr>"

        st.markdown(
            f"<div class='table-wrap'><table class='timetable-grid'>{head}{rows}</table></div>",
            unsafe_allow_html=True,
        )


# ------------------------------------------------------- courses, notices

def render_course_details(courses, show_teacher=True):
    """One tab per course with its detail and topic-wise outline."""
    if not courses:
        empty_state("No course details yet", icon="book")
        return

    tabs = st.tabs([c["course_name"] for c in courses])
    for tab, course in zip(tabs, courses):
        with tab:
            if show_teacher:
                st.markdown(f"**Taught by:** {course['teacher_name']}")
                st.write("")

            with st.container(border=True):
                st.markdown("#### Course Detail")
                st.markdown(course["detail"] or "_The course detail has not been added yet._")

            st.write("")
            with st.container(border=True):
                st.markdown("#### Course Outline")
                topics = [topic for topic in (course["outline"] or "").split(" | ") if topic.strip()]
                for topic in topics:
                    st.markdown(f"- {topic}")
                if not topics:
                    st.markdown("_The course outline has not been added yet._")


def render_notices(user):
    """
    Notifications page (teacher / student). Opening it marks every announcement as read. The ones that
    were unread keep a 'New' mark until the user leaves the page (kept in st.session_state.notif_new).
    """
    page_header("Notifications", "Announcements from the HOD.")

    unread = get_unread_announcement_ids(user)
    if unread:
        st.session_state.notif_new = set(st.session_state.get("notif_new", set())) | unread
        mark_announcements_read(user)
        st.rerun()  # the badge in the top bar and the sidebar was drawn before this page: draw it again at 0
    fresh = st.session_state.get("notif_new", set())

    announcements = get_announcements(user.get("department_id"))
    if not announcements:
        empty_state("No announcements yet", "Notices from the HOD will appear here.")
        return
    for note in announcements:
        with st.container(border=True):
            new = f" {pill('New', 'ok')}" if note["id"] in fresh else ""
            st.markdown(
                f"**{esc(note['posted_by'])}** · <span class='subtle-text'>{esc(note['posted_at'])}</span>{new}",
                unsafe_allow_html=True,
            )
            st.markdown(note["message"])


# ------------------------------------------------------- change password

def render_change_password(user):
    """Change Password page, shared by the Student, Teacher and HOD dashboards."""
    page_header("Change Password", "Type a new password for your account. Nothing else is needed.")

    with st.container(border=True):
        with st.form("change_password_form", clear_on_submit=True, border=False):
            new = st.text_input("New password", type="password")
            confirm = st.text_input("Confirm new password", type="password")
            submitted = st.form_submit_button("Change password", type="primary")

        if submitted:
            if not new or not confirm:
                alert("error", "Please fill in both boxes.")
            elif new.strip() != confirm.strip():
                alert("error", "The two new passwords do not match.")
            else:
                ok, message = change_password(user["role"], user["username"], new)
                if ok:
                    st.toast(message, icon=":material/check_circle:")
                else:
                    alert("error", message)


# ------------------------------------- attendance overview (HOD + Teacher homes)

def attendance_frame(records):
    """Attendance records (see get_all_attendance) as a table with a percent column. Empty table if none."""
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records)
    df["percent"] = [percent_of(attended, total) for attended, total in zip(df["lectures_attended"], df["total_lectures"])]
    return df


def render_course_table(courses, df, show_teacher=True):
    """
    Course-wise table: Course | Teacher | Total lectures | Lectures held | Students below 75%.
    Total lectures = lectures of the course so far; Lectures held = how many of them the faculty
    took (the teacher is marked automatically when they open their dashboard).
    Courses with the most students below 75% come first.
    """
    entries = []
    for course in courses:
        group = df[df["course_id"] == course["course_id"]] if not df.empty else df
        students = len(group)
        below = int((group["percent"] < SHORTAGE_LIMIT).sum()) if students else 0
        entries.append((below, course, students))
    entries.sort(key=lambda e: (-e[0], e[1]["course_name"]))

    headers = ["Course"] + (["Teacher"] if show_teacher else []) + \
              ["Total lectures", "Lectures held", f"Students below {SHORTAGE_LIMIT}%"]
    align = ["l"] + (["l"] if show_teacher else []) + ["r", "r", "r"]
    rows = []
    for below, course, students in entries:
        total = course["total_lectures"]
        held = course.get("lectures_held")
        held = total if held is None else held
        faculty_percent = held / total * 100 if total else 0
        row = [f"<span class='strong'>{esc(course['course_name'])}</span>"]
        if show_teacher:
            row.append(esc(course.get("teacher_name")))
        row += [total,
                f"{held} {pill(f'{faculty_percent:.0f}%', tone_for(faculty_percent))}",
                pill(f"{below} of {students}", "bad" if below else "ok")]
        rows.append(row)
    html_table(headers, rows, align)


def render_shortage_table(df, short_names=True):
    """Students below 75% in at least one course, worst first. A calm note when there are none."""
    low = df[df["percent"] < SHORTAGE_LIMIT] if not df.empty else df
    found = []
    if not low.empty:
        for _, group in low.groupby("student_username"):
            group = group.sort_values("percent")
            worst = group.iloc[0]
            label = short_name if short_names else (lambda name: name)
            subjects = ", ".join(label(name) for name in group["course_name"])
            found.append((
                float(worst["percent"]),
                [esc(worst.get("reg_no", worst["roll_no"])), f"<span class='strong'>{esc(worst['student_name'])}</span>",
                 esc(worst.get("section")), esc(subjects),
                 f"{esc(label(worst['course_name']))} {pct_html(worst['percent'])}"],
            ))
    if found:
        found.sort(key=lambda item: item[0])
        html_table(["Reg. No", "Student", "Section", f"Below {SHORTAGE_LIMIT}% in", "Lowest"], [row for _, row in found])
    else:
        empty_state("All clear", f"No student is below {SHORTAGE_LIMIT}% in any course.", icon="check")


def render_today_classes(timetable, now, show_teacher=True, show_section=False, faculty_marked=None):
    """
    Card with today's classes (time, subject, teacher, room) from the given timetable rows.
    show_section adds the section; faculty_marked (a set of course ids) adds a column that says
    whether the teacher has been marked present today (HOD view).
    """
    today = now.strftime("%A")
    classes = [e for e in timetable if e["day"] == today]
    with st.container(border=True):
        st.markdown(f"#### Today's Classes · {today}")
        if not classes:
            empty_state("No classes today", "Enjoy the break — the next classes are in the weekly timetable.", icon="calendar")
            return
        headers = ["Time", "Subject"] + (["Section"] if show_section else []) + \
                  (["Teacher"] if show_teacher else []) + ["Room"] + (["Faculty"] if faculty_marked is not None else [])
        rows = []
        for e in classes:
            row = [f"<span style='white-space:nowrap;'>{esc(e['start_time'])} – {esc(e['end_time'])}</span>",
                   f"<span class='strong'>{esc(e['subject'])}</span>"]
            if show_section:
                row.append(esc(e.get("section")))
            if show_teacher:
                row.append(esc(e["teacher_name"]))
            row.append(esc(e["room"]))
            if faculty_marked is not None:
                course_id = e.get("course_id") or ""
                if not course_id or course_id.endswith("-L"):
                    row.append("—")   # not a course, or a lab (its attendance is the theory course's)
                elif course_id in faculty_marked:
                    row.append(pill("Present", "ok"))
                else:
                    row.append(pill("Not marked yet", "muted"))
            rows.append(row)
        html_table(headers, rows)


def render_latest_announcements(department_id, limit=3):
    notes = get_announcements(department_id, limit)
    with st.container(border=True):
        st.markdown("#### Latest Announcements")
        if not notes:
            empty_state("No announcements yet", icon="inbox")
            return
        for note in notes:
            text = textwrap.shorten(note["message"], width=140, placeholder="…")
            st.markdown(
                "<div style='padding:8px 0; border-bottom:1px solid var(--border);'>"
                f"<span class='subtle-text' style='font-size:0.75rem;'>{esc(note['posted_at'])}</span><br>"
                f"{esc(text)}</div>",
                unsafe_allow_html=True,
            )
