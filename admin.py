"""
Admin app: makes departments (with their HOD and sections), teachers, courses and students (one by one or from Excel).

It is a separate app from the main one, so students, teachers and HODs can never reach it. Run it on the machine that
holds the database and open it only from that machine (from a server, through an SSH tunnel):

    streamlit run admin.py --server.address 127.0.0.1 --server.port 8502

The admin password is made once with `python make_admin_password.py` (see the README).
"""
import csv
import io
import re
from datetime import date, datetime, timedelta

import streamlit as st

import admin_data as ad
import admin_fees
import admin_import
import fees_data as fd
from auth_ui import _inject_auth_css, LOGIN_BG_CSS, show_logo
from constants import pk_now
from fee_catalog import LEVELS
from layout import render_sidebar
from tasks_data import DEFAULT_LAST_DAY, FIRST_MONDAY
from shared_ui import esc, html_table, kpi, page_header, empty_state, alert
from styles import inject_css
from topbar import top_bar

st.set_page_config(page_title="Admin · Department Management", page_icon="🛠️", layout="wide")

PAGES = ["Home", "Departments & HODs", "Teachers", "Courses", "Students", "Fees"]
_LOCAL_HOST = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$")


# ----------------------------------------------------------------------- gate

def _opened_on_this_machine() -> bool:
    """The admin app answers only to localhost (an SSH tunnel to the server counts as localhost)."""
    try:
        host = (st.context.headers.get("Host") or "").lower()
    except Exception:
        return True          # no browser to ask (for example in a test): nothing to block
    return not host or bool(_LOCAL_HOST.match(host))


def _stored_hash():
    try:
        return st.secrets["admin"]["password_hash"]
    except Exception:
        return None


def _table(records):
    """A list of dicts as a table in the same style as the main app (it follows dark mode too)."""
    if not records:
        return
    headers = list(records[0])
    html_table([esc(h) for h in headers], [[esc(r[h]) for h in headers] for r in records])


def _sign_in(stored_hash: str):
    _inject_auth_css(LOGIN_BG_CSS)
    _, middle, _ = st.columns([1.2, 1, 1.2])
    with middle:
        with st.container(key="authcard_login_Admin"):
            with st.container(key="authlogo"):
                show_logo(150)
            st.markdown("<div class='login-title'>🛠️ Admin sign-in</div>"
                        "<div class='login-sub'>Add departments, teachers, courses and students.</div>",
                        unsafe_allow_html=True)
            locked_for = ad.admin_lock_seconds()
            with st.form("admin_sign_in", border=False):
                typed = st.text_input("Admin password", type="password", key="admin_password")
                go = st.form_submit_button("Sign in", type="primary", width="stretch")
            if not go:
                return
            if locked_for:
                st.error(f"Too many wrong attempts. Try again in {max(1, round(locked_for / 60))} minute(s).")
            elif ad.admin_password_matches(stored_hash, typed):
                ad.admin_clear_failures()
                st.session_state["admin_ok"] = True
                st.rerun()
            else:
                ad.admin_record_failure()
                st.error("That is not the admin password.")


# ----------------------------------------------------------------------- home

def page_home():
    page_header("Home", "A quick look at the whole system. Use the menu on the left to add or change things.")
    _show_flash()
    departments = ad.list_departments()
    off = ad.turned_off_count()
    cols = st.columns(5)
    kpi(cols[0], "Departments", len(departments), caption="each with its own HOD", icon="briefcase")
    kpi(cols[1], "Teachers", sum(d["teachers"] for d in departments), icon="users")
    kpi(cols[2], "Students", sum(d["students"] for d in departments), icon="users")
    kpi(cols[3], "Courses", sum(d["courses"] for d in departments), icon="book")
    kpi(cols[4], "Turned-off accounts", off, caption="cannot sign in", icon="alert", tone="warn" if off else "ok")

    st.write("")
    with st.container(border=True):
        st.markdown("#### Departments")
        if departments:
            _table([{"Department": d["name"], "HOD": d["hod_name"] or "—", "Sections": ", ".join(d["sections"]) or "—",
                     "Teachers": d["teachers"], "Students": d["students"], "Courses": d["courses"]}
                    for d in departments])
        else:
            empty_state("No department yet", "Add the first one in Departments & HODs.", icon="briefcase")

    st.write("")
    with st.container(border=True):
        st.markdown("#### Backup")
        copies = ad.list_backups()
        newest = f" The newest is from {datetime.fromtimestamp(copies[0].stat().st_mtime):%d %b %Y %H:%M}." if copies else ""
        st.caption(f"The database file holds everything: accounts, attendance, results, fees. A copy is made automatically before "
                   f"every change ({len(copies)} kept in the backups folder).{newest} Download a copy now and then and keep it "
                   f"somewhere safe: if the app is moved to another computer or reinstalled, this copy is what brings the data back. "
                   f"It contains the password hashes, so do not share it.")
        left, right, _ = st.columns([1.3, 1, 2])
        left.download_button("Download a backup of the database", ad.database_copy(), icon=":material/download:",
                             file_name=f"department_system-{pk_now():%Y-%m-%d}.db", mime="application/octet-stream", key="home_backup")
        if right.button("Make a backup now", key="home_backup_now"):
            ok, message = ad.backup_now()
            _flash(ok, message)
            st.rerun()

    st.write("")
    with st.container(border=True):
        st.markdown("#### Recent activity")
        activity = ad.recent_activity(10)
        if activity:
            _table([{"When": a["at"], "Who": f"{a['actor']} ({a['role']})", "Action": a["action"],
                     "Target": a["target"], "Details": (a["details"] or "")[:90]} for a in activity])
        else:
            empty_state("Nothing recorded yet", "Changes made in the admin app and the main app appear here.", icon="inbox")


# -------------------------------------------------------------------- helpers

def _modes(key: str, labels: list) -> str:
    """
    Which part of a page is open (add, edit, ...). Unlike a row of tabs it is remembered when the page runs again after a
    save, so saving an edit leaves you on the edit part instead of jumping back to the first one.
    """
    return st.radio("What do you want to do?", labels, horizontal=True, key=key, label_visibility="collapsed")


def _flash(ok: bool, text: str, login: str = "", password: str = ""):
    """Shown at the top of the next run (after a save the page runs again, so the lists are up to date)."""
    st.session_state["admin_flash"] = {"ok": ok, "text": text, "login": login, "password": password}


def _show_flash():
    note = st.session_state.pop("admin_flash", None)
    if not note:
        return
    (st.success if note["ok"] else st.error)(note["text"])
    if note["password"]:
        st.warning("Write these down now: the password is shown only this once.")
        st.code(f"Login name: {note['login']}\nPassword:   {note['password']}", language=None)


def _saved(result, login: str = "", password: str = "", bump: str = ""):
    """Turns an (ok, message) answer into a message on the page; on success the page runs again."""
    ok, text = result
    if ok:
        if bump:
            st.session_state[bump] = st.session_state.get(bump, 0) + 1     # fresh empty form
        _flash(True, text, login, password)
        st.rerun()
    st.error(text)


def _status_form(role: str, account_id: int, active: bool):
    """Turns an account off (it cannot sign in and drops out of the attendance lists; nothing is deleted) or on again."""
    with st.form(f"status_{role}_{account_id}"):
        st.caption(("This account is ON." if active else "This account is OFF: it cannot sign in and is left out of the "
                    "attendance lists.") + " Turning it off or on again deletes nothing.")
        if st.form_submit_button("Turn off this account" if active else "Turn on this account"):
            _saved(ad.set_account_active(role, account_id, not active))


def _remove_form(key: str, warning: str, action, bump: str = "remove_version"):
    """The same confirmation for every Remove part: the box must be ticked before the button works."""
    with st.form(f"remove_{key}"):
        st.warning(warning)
        sure = st.checkbox("Yes, I understand. Remove it for good.", key=f"remove_sure_{key}")
        if st.form_submit_button("Remove", type="primary"):
            if sure:
                _saved(action(), bump=bump)
            else:
                st.error("Tick the box first.")


def _remove_department(departments: list):
    if not departments:
        st.info("There is no department to remove.")
        return
    version = st.session_state.get("remove_version", 0)
    names = {d["id"]: d["name"] for d in departments}
    chosen = st.selectbox("Department", list(names), format_func=names.get, key=f"remove_department_{version}")
    department = next(d for d in departments if d["id"] == chosen)
    left = [f"{department[key]} {word}" for key, word in (("teachers", "teacher(s)"), ("students", "student(s)"),
                                                          ("courses", "course(s)")) if department[key]]
    if left:
        st.info(f"{department['name']} still has {', '.join(left)}. Remove them first, then the department can be removed.")
        return
    _remove_form(f"department_{chosen}_{version}",
                 f"This removes {department['name']} with its HOD, its sections, its announcements and its problem reports. "
                 f"A backup of the database is made first.", lambda: ad.delete_department(chosen))


def _remove_teacher(department_id: int, teachers: list):
    if not teachers:
        st.info("This department has no teacher yet.")
        return
    version = st.session_state.get("remove_version", 0)
    labels = {t["id"]: f"{t['full_name']} ({t['username']})" for t in teachers}
    teacher_id = st.selectbox("Teacher", list(labels), format_func=labels.get, key=f"remove_teacher_{department_id}_{version}")
    teacher = next(t for t in teachers if t["id"] == teacher_id)
    if teacher["courses"]:
        st.info(f"{teacher['full_name']} still teaches {teacher['courses']} course(s). Give them to another teacher first "
                f"(Courses page), then remove this teacher.")
        return
    _remove_form(f"teacher_{teacher_id}_{version}",
                 f"This removes {teacher['full_name']} ({teacher['username']}) for good. The account cannot sign in any more.",
                 lambda: ad.delete_teacher(teacher_id))


def _remove_course(department_id: int, courses: list):
    if not courses:
        st.info("This department has no course yet.")
        return
    version = st.session_state.get("remove_version", 0)
    labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    course_id = st.selectbox("Course", list(labels), format_func=labels.get, key=f"remove_course_{department_id}_{version}")
    course = next(c for c in courses if c["course_id"] == course_id)
    if course["is_lab"]:
        text = f"This removes only the lab {course['course_name']} and its timetable classes. The course itself stays."
    else:
        text = (f"This removes {course['course_name']} for good, with its lab (if any), the attendance of its "
                f"{course['students']} student(s), its timetable classes, its outline and all its coursework (tasks and uploads).")
    _remove_form(f"course_{course_id}_{version}", text, lambda: ad.delete_course(course_id))


def _remove_student(department_id: int, students: list):
    if not students:
        st.info("There is no student to remove here yet.")
        return
    version = st.session_state.get("remove_version", 0)
    labels = {s["id"]: f"{s['full_name']} ({s['roll_no']})" for s in students}
    student_id = st.selectbox("Student", list(labels), format_func=labels.get, key=f"remove_student_{department_id}_{version}")
    student = next(s for s in students if s["id"] == student_id)
    _remove_form(f"student_{student_id}_{version}",
                 f"This removes {student['full_name']} ({student['roll_no']}) for good, with their attendance, results, degrees, "
                 f"problem reports and coursework uploads. If you only want to stop them signing in, use Turn off in the Edit part.",
                 lambda: ad.delete_student(student_id))


# ------------------------------------------------------- departments and HODs

def page_departments():
    page_header("Departments & HODs", "Add a department with its sections and HOD, rename it, edit its HOD, or remove it.")
    _show_flash()
    departments = ad.list_departments()
    mode = _modes("departments_mode", ["➕ Add a department", "✏️ Edit a department", "🗑️ Remove a department"])

    if mode == "➕ Add a department":
        version = st.session_state.get("add_department_version", 0)
        with st.form(f"add_department_{version}"):
            name = st.text_input("Department name *", key=f"dept_name_{version}", placeholder="e.g. BS Artificial Intelligence")
            sections = st.text_input("Sections (optional)", key=f"dept_sections_{version}",
                                     placeholder="e.g. A, B   or   1, 2, 3",
                                     help="Separate them with commas. Any number of sections; you can add or remove them later.")
            st.markdown("**Head of Department**")
            hod_name = st.text_input("Full name *", key=f"hod_name_{version}")
            hod_user = st.text_input("Login name *", key=f"hod_user_{version}",
                                     help="What the HOD types to sign in. It cannot contain @.")
            hod_pass = st.text_input("Password", type="password", key=f"hod_pass_{version}",
                                     help="Leave it empty and one is made for you. It is shown once, after saving.")
            hod_mail = st.text_input("Email (optional)", key=f"hod_mail_{version}")
            go = st.form_submit_button("Create department", type="primary")
        if go:
            password = hod_pass.strip() or ad.make_password()
            made = not hod_pass.strip()
            _saved(ad.create_department(name, sections, hod_name, hod_user, password, hod_mail),
                   login=hod_user.strip(), password=password if made else "", bump="add_department_version")

    elif mode == "✏️ Edit a department":
        if not departments:
            st.info("There is no department yet. Add one first.")
        else:
            names = {d["id"]: d["name"] for d in departments}
            chosen = st.selectbox("Department", list(names), format_func=names.get, key="edit_department")
            _edit_department(next(d for d in departments if d["id"] == chosen))

    else:
        _remove_department(departments)

    st.subheader("All departments")
    if departments:
        _table([{"Department": d["name"], "HOD": (d["hod_name"] or "—") + ("" if d["hod_active"] in (1, None) else " (off)"),
                 "HOD login": d["hod_username"] or "—",
                 "Sections": ", ".join(d["sections"]) or "—", "Teachers": d["teachers"],
                 "Students": d["students"], "Courses": d["courses"]} for d in departments])
    else:
        st.caption("Nothing here yet.")


def _edit_department(department: dict):
    department_id = department["id"]
    with st.form(f"rename_department_{department_id}"):
        new_name = st.text_input("Department name", value=department["name"], key=f"rename_{department_id}")
        if st.form_submit_button("Save name"):
            _saved(ad.update_department(department_id, new_name))

    st.markdown(f"**Sections:** {', '.join(department['sections']) or 'none yet'}")
    left, right = st.columns(2)
    with left, st.form(f"add_sections_{department_id}", clear_on_submit=True):
        new_sections = st.text_input("Add sections", placeholder="e.g. C   or   C, D", key=f"new_sections_{department_id}")
        if st.form_submit_button("Add"):
            _saved(ad.add_section(department_id, new_sections))
    with right, st.form(f"remove_section_{department_id}"):
        existing = department["sections"]
        which = st.selectbox("Remove a section", existing or ["(none)"], key=f"which_section_{department_id}",
                             help="Only a section with no students and no timetable classes can be removed.")
        if st.form_submit_button("Remove") and existing:
            _saved(ad.remove_section(department_id, which))

    st.markdown("**Semester dates**")
    first = date.fromisoformat(department["semester_start"]) if department.get("semester_start") else FIRST_MONDAY
    last = date.fromisoformat(department["semester_end"]) if department.get("semester_end") else DEFAULT_LAST_DAY
    with st.form(f"semester_dates_{department_id}"):
        st.caption("The Coursework pages count the weeks of the semester from these dates (Week 1 starts on the Monday of the "
                   "first day's week). Change them at the start of every semester.")
        left, right = st.columns(2)
        start = left.date_input("First day of the semester", value=first, key=f"semester_start_{department_id}")
        end = right.date_input("Last day of the semester", value=last, key=f"semester_end_{department_id}")
        if st.form_submit_button("Save the dates"):
            _saved(ad.set_semester_dates(department_id, start, end))

    hod = ad.get_hod(department_id)
    st.markdown("**Head of Department**")
    if hod is None:
        st.info("This department has no HOD.")
        return
    with st.form(f"edit_hod_{hod['id']}"):
        st.caption(f"Login name: {hod['username']}")
        hod_name = st.text_input("Full name", value=hod["full_name"], key=f"edit_hod_name_{hod['id']}")
        hod_mail = st.text_input("Email (optional)", value=hod["email"] or "", key=f"edit_hod_mail_{hod['id']}")
        new_password = st.text_input("New password (leave empty to keep the old one)", type="password",
                                     key=f"edit_hod_pass_{hod['id']}")
        if st.form_submit_button("Save HOD"):
            _saved(ad.update_hod(hod["id"], hod_name, hod_mail, new_password))
    _status_form("HOD", hod["id"], bool(hod["active"]))


# ------------------------------------------------------------------- teachers

def page_teachers():
    page_header("Teachers", "Add the teachers of a department, edit their details or password, or remove them.")
    _show_flash()
    departments = ad.list_departments()
    if not departments:
        st.info("Add a department first (Departments & HODs), then its teachers.")
        return
    names = {d["id"]: d["name"] for d in departments}
    department_id = st.selectbox("Department", list(names), format_func=names.get, key="teachers_department")
    teachers = ad.list_teachers(department_id)
    mode = _modes("teachers_mode", ["➕ Add a teacher", "✏️ Edit a teacher", "🗑️ Remove a teacher"])

    if mode == "➕ Add a teacher":
        version = st.session_state.get("add_teacher_version", 0)
        with st.form(f"add_teacher_{version}"):
            full_name = st.text_input("Full name *", key=f"teacher_name_{version}", placeholder="e.g. Mam Sara")
            username = st.text_input("Login name *", key=f"teacher_user_{version}",
                                     help="What the teacher types to sign in. It cannot contain @.")
            password = st.text_input("Password", type="password", key=f"teacher_pass_{version}",
                                     help="Leave it empty and one is made for you. It is shown once, after saving.")
            email = st.text_input("Email (optional)", key=f"teacher_mail_{version}")
            go = st.form_submit_button("Add teacher", type="primary")
        if go:
            chosen_password = password.strip() or ad.make_password()
            made = not password.strip()
            _saved(ad.create_teacher(department_id, full_name, username, chosen_password, email),
                   login=username.strip(), password=chosen_password if made else "", bump="add_teacher_version")

    elif mode == "✏️ Edit a teacher":
        if not teachers:
            st.info("This department has no teacher yet.")
        else:
            labels = {t["id"]: f"{t['full_name']} ({t['username']})" for t in teachers}
            teacher_id = st.selectbox("Teacher", list(labels), format_func=labels.get, key=f"edit_teacher_{department_id}")
            teacher = next(t for t in teachers if t["id"] == teacher_id)
            with st.form(f"edit_teacher_form_{teacher_id}"):
                st.caption(f"Login name: {teacher['username']}")
                new_name = st.text_input("Full name", value=teacher["full_name"], key=f"edit_teacher_name_{teacher_id}")
                new_mail = st.text_input("Email (optional)", value=teacher["email"] or "", key=f"edit_teacher_mail_{teacher_id}")
                new_password = st.text_input("New password (leave empty to keep the old one)", type="password",
                                             key=f"edit_teacher_pass_{teacher_id}")
                if st.form_submit_button("Save teacher"):
                    _saved(ad.update_teacher(teacher_id, new_name, new_mail, new_password))
            _status_form("Teacher", teacher_id, bool(teacher["active"]))

    else:
        _remove_teacher(department_id, teachers)

    st.subheader(f"Teachers of {names[department_id]}")
    if teachers:
        _table([{"Name": t["full_name"], "Login name": t["username"], "Email": t["email"] or "—",
                 "Courses": str(t["courses"]), "Status": "On" if t["active"] else "Off"} for t in teachers])
    else:
        st.caption("Nothing here yet.")


# -------------------------------------------------------------------- courses

def page_courses():
    page_header("Courses", "Add courses and labs, give them a teacher, edit their outline, or remove them.")
    _show_flash()
    departments = ad.list_departments()
    if not departments:
        st.info("Add a department first (Departments & HODs), then its teachers and courses.")
        return
    names = {d["id"]: d["name"] for d in departments}
    department_id = st.selectbox("Department", list(names), format_func=names.get, key="courses_department")
    teachers = [t for t in ad.list_teachers(department_id) if t["active"]]        # a turned-off teacher cannot be given a course
    courses = ad.list_courses(department_id)
    mode = _modes("courses_mode", ["➕ Add a course", "➕ Add a lab", "✏️ Edit a course", "🗑️ Remove a course"])
    if mode == "➕ Add a course":
        _add_course(department_id, teachers)
    elif mode == "➕ Add a lab":
        _add_lab(department_id, teachers, courses)
    elif mode == "✏️ Edit a course":
        _edit_course(department_id, teachers, courses)
    else:
        _remove_course(department_id, courses)

    st.subheader(f"Courses of {names[department_id]}")
    if courses:
        _table([{"Course ID": c["course_id"], "Name": c["course_name"], "Type": "Lab" if c["is_lab"] else "Course",
                 "Teacher": c["teacher_name"], "Students": "—" if c["is_lab"] else str(c["students"]),
                 "Lectures so far": "—" if c["is_lab"] else str(c["total_lectures"]),
                 "Credit hours": "—" if c["is_lab"] else str(c["credit_hours"])} for c in courses])
    else:
        st.caption("Nothing here yet.")


def _add_course(department_id: int, teachers: list):
    if not teachers:
        st.info("Add a teacher first (Teachers page): every course needs one.")
        return
    version = st.session_state.get("add_course_version", 0)
    teacher_labels = {t["username"]: f"{t['full_name']} ({t['username']})" for t in teachers}
    with st.form(f"add_course_{version}"):
        course_id = st.text_input("Course ID *", key=f"course_id_{version}", placeholder="e.g. CS2124",
                                  help="Letters, digits, - . and _ only. It cannot be changed later.")
        name = st.text_input("Course name *", key=f"course_name_{version}", placeholder="e.g. Data Structures and Algorithms")
        teacher = st.selectbox("Teacher *", list(teacher_labels), format_func=teacher_labels.get, key=f"course_teacher_{version}")
        credit = st.number_input("Credit hours", min_value=1, max_value=6, value=3, step=1, key=f"course_credit_{version}",
                                 help="Used to work out the attendance-shortage fine (Analytics page).")
        lectures = st.number_input("Lectures given so far (optional)", min_value=0, value=0, step=1,
                                   key=f"course_lectures_{version}")
        outline = st.text_area("Outline (optional)", key=f"course_outline_{version}", help="One topic per line.")
        detail = st.text_area("Detail (optional)", key=f"course_detail_{version}")
        go = st.form_submit_button("Add course", type="primary")
    if go:
        _saved(ad.create_course(department_id, course_id, name, teacher, lectures, outline, detail,
                                credit_hours=credit),
               bump="add_course_version")


def _add_lab(department_id: int, teachers: list, courses: list):
    theory = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses if not c["is_lab"]}
    if not teachers:
        st.info("Add a teacher first (Teachers page): every lab needs one.")
        return
    if not theory:
        st.info("Add the course first, then its lab.")
        return
    version = st.session_state.get("add_lab_version", 0)
    teacher_labels = {t["username"]: f"{t['full_name']} ({t['username']})" for t in teachers}
    with st.form(f"add_lab_{version}"):
        st.caption("A lab is saved as <course ID>-L and named \u201c<course name> Lab\u201d. Its attendance counts in the course.")
        base = st.selectbox("Lab of *", list(theory), format_func=theory.get, key=f"lab_of_{version}")
        teacher = st.selectbox("Lab teacher *", list(teacher_labels), format_func=teacher_labels.get, key=f"lab_teacher_{version}")
        go = st.form_submit_button("Add lab", type="primary")
    if go:
        _saved(ad.create_lab(department_id, base, teacher), bump="add_lab_version")


def _edit_course(department_id: int, teachers: list, courses: list):
    if not courses:
        st.info("This department has no course yet.")
        return
    labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    course_id = st.selectbox("Course", list(labels), format_func=labels.get, key=f"edit_course_{department_id}")
    course = ad.get_course(course_id)
    teacher_labels = {t["username"]: f"{t['full_name']} ({t['username']})" for t in teachers}
    usernames = list(teacher_labels)
    with st.form(f"edit_course_form_{course_id}"):
        st.caption(f"Course ID: {course_id}" + ("  ·  a lab keeps the name of its course" if course["is_lab"] else ""))
        name = course["course_name"] if course["is_lab"] else st.text_input(
            "Course name", value=course["course_name"], key=f"edit_course_name_{course_id}")
        current = usernames.index(course["teacher_username"]) if course["teacher_username"] in usernames else 0
        teacher = st.selectbox("Teacher", usernames, index=current, format_func=teacher_labels.get,
                               key=f"edit_course_teacher_{course_id}")
        outline = detail = ""
        credit = None                                    # a lab has no credit hours of its own: None leaves them alone
        if not course["is_lab"]:
            credit = st.number_input("Credit hours", min_value=1, max_value=6, value=int(course["credit_hours"]), step=1,
                                     key=f"edit_course_credit_{course_id}")
            outline = st.text_area("Outline (one topic per line)", value=course["outline_lines"], key=f"edit_course_outline_{course_id}")
            detail = st.text_area("Detail", value=course["detail"], key=f"edit_course_detail_{course_id}")
        if st.form_submit_button("Save course"):
            _saved(ad.update_course(course_id, name, teacher, outline, detail, credit_hours=credit))


# ------------------------------------------------------------------- students

ENROL_CHOICES = {"Same as the rest of the section": "section", "All courses of the department": "all", "None yet": "none"}


def page_students():
    page_header("Students", "Add students one by one or from Excel, edit their details, section and courses, or remove them.")
    _show_flash()
    departments = ad.list_departments()
    if not departments:
        st.info("Add a department first (Departments & HODs), then its sections, teachers, courses and students.")
        return
    names = {d["id"]: d for d in departments}
    department_id = st.selectbox("Department", list(names), format_func=lambda i: names[i]["name"], key="students_department")
    sections = names[department_id]["sections"]
    courses = [c for c in ad.list_courses(department_id) if not c["is_lab"]]
    shown = st.selectbox("Show section", ["All sections"] + sections, key=f"students_filter_{department_id}")
    status = st.radio("Show", ["Everyone", "On only", "Off only"], horizontal=True, key=f"students_status_{department_id}")
    students = [s for s in ad.list_students(department_id, None if shown == "All sections" else shown)
                if status == "Everyone" or bool(s["active"]) == (status == "On only")]
    mode = _modes("students_mode", ["➕ Add a student", "📥 Import from Excel", "✏️ Edit a student", "🗑️ Remove a student"])
    if mode == "➕ Add a student":
        _add_student(department_id, sections)
    elif mode == "📥 Import from Excel":
        _import_students(department_id, names[department_id]["name"])
    elif mode == "✏️ Edit a student":
        _edit_student(department_id, sections, courses, students)
    else:
        _remove_student(department_id, students)

    st.subheader(f"Students of {names[department_id]['name']}" + ("" if shown == "All sections" else f" · section {shown}"))
    if students:
        _table([{"Roll no": s["roll_no"], "Name": s["full_name"], "Section": s["section"], "Login name": s["username"],
                 "Courses": str(s["courses"]), "Email": s["email"] or "—", "Status": "On" if s["active"] else "Off"}
                for s in students])
    else:
        st.caption("Nothing here yet.")


def _import_students(department_id: int, department_name: str):
    """Adds many students from an Excel or CSV file: template, upload, preview, then one button to add the good rows."""
    result = st.session_state.get("import_result")
    if result:                                     # what was just added; the made-up passwords are shown only now
        added, errors = result["added"], result["errors"]
        st.success(f"{len(added)} student(s) added to {result['department']}"
                   + (f"; {len(errors)} row(s) skipped." if errors else "."))
        made = [a for a in added if a["password"]]
        if made:
            st.warning("Write these down or download them now: the passwords made for the students are shown only this once.")
        table = [{"Name": a["name"], "Roll no": a["roll_no"], "Login name": a["username"], "Section": a["section"],
                  "Courses": str(a["courses"]), "Password": a["password"] or "(the one in the file)"} for a in added]
        _table(table)
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
        st.download_button("Download the logins and passwords (CSV)", out.getvalue(), file_name="new-students-logins.csv", mime="text/csv")
        if errors:
            st.markdown("**Rows that were skipped**")
            _table([{"Row": e["row"], "Name": e["name"], "Problem": e["message"]} for e in errors])
        if st.button("Done", key="import_done"):
            st.session_state.pop("import_result")
            st.rerun()
        return

    version = st.session_state.get("import_version", 0)
    st.markdown("**1.** Download the template, fill it in (one student per row) and save it as .xlsx or .csv. "
                "Its Help sheet lists this department's sections and course IDs.")
    st.download_button("Download the template", admin_import.make_template(department_id),
                       file_name=f"students-template-{department_name}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.markdown("**2.** Upload the filled file. You see a preview first; nothing is saved until you press the button.")
    uploaded = st.file_uploader("Filled file", type=["xlsx", "csv"], key=f"import_file_{version}")
    if uploaded is None:
        return
    rows, problem, ignored = admin_import.read_rows(uploaded.getvalue(), uploaded.name)
    if problem:
        st.error(problem)
        return
    if ignored:
        st.info(f"These columns were not understood and are ignored: {', '.join(ignored)}.")
    report = admin_import.import_students(department_id, rows)
    if report["problem"]:
        st.error(report["problem"])
        return
    ready, errors = report["ready"], report["errors"]
    st.markdown(f"**{len(rows)} row(s) read: {len(ready)} ready to add, {len(errors)} with a problem.**")
    if errors:
        _table([{"Row": e["row"], "Name": e["name"], "Problem": e["message"]} for e in errors])
        st.caption("These rows are skipped. Fix them in the file and upload it again later: the students already added will then be reported as duplicates.")
    if ready:
        _table([{"Row": r["row"], "Name": r["name"], "Roll no": r["roll_no"], "Login name": r["username"],
                 "Section": r["section"]} for r in ready[:50]])
        if len(ready) > 50:
            st.caption(f"... and {len(ready) - 50} more.")
        if st.button(f"Add the {len(ready)} ready student(s)", type="primary", key=f"import_go_{version}"):
            with st.spinner("Adding the students..."):
                done = admin_import.import_students(department_id, rows, commit=True, filename=uploaded.name)
            if done["problem"]:
                st.error(done["problem"])
            else:
                st.session_state["import_result"] = {"added": done["added"], "errors": done["errors"], "department": department_name}
                st.session_state["import_version"] = version + 1
                st.rerun()


def _more_details(version, student: dict):
    """The optional fields of a student (shown in an expander in both forms)."""
    key = f"{version}"
    cols = st.columns(2)
    return {
        "registration_no": cols[0].text_input("Registration no", value=student.get("registration_no") or "", key=f"student_reg_{key}"),
        "father_name": cols[1].text_input("Father's name", value=student.get("father_name") or "", key=f"student_father_{key}"),
        "cnic": cols[0].text_input("CNIC", value=student.get("cnic") or "", key=f"student_cnic_{key}", placeholder="12345-1234567-1"),
        "email": cols[1].text_input("Email", value=student.get("approved_email") or "", key=f"student_mail_{key}",
                                    help="The student can also sign in with it."),
        "programme": cols[0].text_input("Programme", value=student.get("programme") or "", key=f"student_programme_{key}",
                                        help="Leave empty to use the department's name."),
        "term": cols[1].text_input("Term", value=student.get("term") or "", key=f"student_term_{key}", placeholder="e.g. F26"),
        "cgpa": cols[0].text_input("CGPA", value=student.get("cgpa") or "", key=f"student_cgpa_{key}", placeholder="0 to 4"),
        "credit_earned": cols[1].text_input("Credit hours earned", value=_text(student.get("credit_earned")), key=f"student_earned_{key}"),
        "credit_attempted": cols[0].text_input("Credit hours attempted", value=_text(student.get("credit_attempted")), key=f"student_attempted_{key}"),
        "credit_accepted": cols[1].text_input("Credit hours accepted", value=_text(student.get("credit_accepted")), key=f"student_accepted_{key}"),
    }


def _text(value) -> str:
    return "" if value is None else str(value)


def _add_student(department_id: int, sections: list):
    if not sections:
        st.info("Add a section first (Departments & HODs): every student belongs to one.")
        return
    version = st.session_state.get("add_student_version", 0)
    with st.form(f"add_student_{version}"):
        name = st.text_input("Full name *", key=f"student_name_{version}")
        roll = st.text_input("Roll no *", key=f"student_roll_{version}")
        username = st.text_input("Login name *", key=f"student_user_{version}",
                                 help="What the student types to sign in (often the roll number). It cannot contain @.")
        section = st.selectbox("Section *", sections, key=f"student_section_{version}")
        password = st.text_input("Password", type="password", key=f"student_pass_{version}",
                                 help="Leave it empty and one is made for you. It is shown once, after saving.")
        enrol = st.radio("Courses", list(ENROL_CHOICES), key=f"student_enrol_{version}",
                         help="Attendance starts at 0 in each course; it is edited in the main app.")
        admission = st.checkbox("Newly admitted: add the admission charges to the first fee voucher", value=True,
                                key=f"student_admission_{version}",
                                help="Admission fee, library security and miscellaneous fee of the department's fee program. "
                                     "Untick it for a student who joined earlier.")
        with st.expander("More details (optional)"):
            more = _more_details(f"add_{version}", {})
        go = st.form_submit_button("Add student", type="primary")
    if go:
        chosen_password = password.strip() or ad.make_password()
        made = not password.strip()
        _saved(ad.create_student(department_id, name, username, chosen_password, roll, section,
                                 courses=ENROL_CHOICES[enrol], admission=admission, **more),
               login=username.strip(), password=chosen_password if made else "", bump="add_student_version")


def _edit_student(department_id: int, sections: list, courses: list, students: list):
    if not students:
        st.info("There is no student to edit here yet.")
        return
    labels = {s["id"]: f"{s['full_name']} ({s['roll_no']})" for s in students}
    student_id = st.selectbox("Student", list(labels), format_func=labels.get, key=f"edit_student_{department_id}")
    student = ad.get_student(student_id)
    course_labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    with st.form(f"edit_student_form_{student_id}"):
        st.caption(f"Login name: {student['username']}")
        name = st.text_input("Full name", value=student["full_name"], key=f"edit_student_name_{student_id}")
        roll = st.text_input("Roll no", value=student["roll_no"], key=f"edit_student_roll_{student_id}")
        section = st.selectbox("Section", sections, index=sections.index(student["section"]) if student["section"] in sections else 0,
                               key=f"edit_student_section_{student_id}")
        taking = st.multiselect("Courses taken", list(course_labels), default=[c for c in student["courses"] if c in course_labels],
                                format_func=course_labels.get, key=f"edit_student_courses_{student_id}")
        delete_ok = st.checkbox("Also delete the attendance recorded in courses I remove", key=f"edit_student_delete_{student_id}")
        with st.expander("More details"):
            more = _more_details(f"edit_{student_id}", student)
        new_password = st.text_input("New password (leave empty to keep the old one)", type="password",
                                     key=f"edit_student_pass_{student_id}")
        if st.form_submit_button("Save student"):
            _saved(ad.update_student(student_id, name, section, roll, new_password=new_password, courses=taking,
                                     delete_attendance=delete_ok, **more))
    _status_form("Student", student_id, bool(student["active"]))



# ----------------------------------------------------------------------- fees

def _installments_table(voucher):
    _table([{"Installment": i["label"], "Due date": str(i["due"]), "Amount": fd.money(i["amount"]),
             "Paid": fd.money(i["paid"]), "Fine due": fd.money(i["fine_due"]), "To pay": fd.money(i["to_pay"]),
             "Status": i["status"]} for i in voucher["installments"]])
    for i in voucher["installments"]:
        if i["extension_note"]:
            st.caption(f"Installment {i['no']} extended: {i['extension_note']}")


def _fee_student_voucher(department_id: int):
    """Picks a student and one of their vouchers and shows it. Returns the voucher, or None when there is nothing to show."""
    students = ad.list_students(department_id)
    if not students:
        st.info("This department has no student yet.")
        return None
    labels = {s["username"]: f"{s['full_name']} ({s['roll_no']})" for s in students}
    username = st.selectbox("Student", list(labels), format_func=labels.get, key=f"fees_student_{department_id}")
    vouchers = fd.get_student_fees(username)
    if not vouchers:
        st.info("This student has no voucher yet. Make it in Fee settings (Generate vouchers).")
        return None
    by_id = {v["id"]: v for v in vouchers}
    voucher_id = vouchers[0]["id"] if len(vouchers) == 1 else st.selectbox(
        "Term", list(by_id), format_func=lambda i: by_id[i]["term"], key=f"fees_term_{username}")
    voucher = by_id[voucher_id]
    discount = (f" · {voucher['discount_type'] or 'discount'} {voucher['discount_percent']}% ({voucher['discount_note']})"
                if voucher["discount_percent"] else "")
    st.markdown(f"**{voucher['term']}** · fee {fd.money(voucher['total'])}{discount} · paid {fd.money(voucher['paid'])} · "
                f"still to pay {fd.money(voucher['to_pay'])}")
    _installments_table(voucher)
    return voucher


def _fee_payment(voucher):
    items = [i for i in voucher["installments"] if i["to_pay"] > 0]
    if not items:
        st.success("Everything is paid on this voucher.")
        return
    version = st.session_state.get("fees_version", 0)
    labels = {i["id"]: f"{i['label']} · due {i['due']} · {fd.money(i['to_pay'])} to pay" for i in items}
    chosen = st.selectbox("Installment", list(labels), format_func=labels.get, key=f"pay_installment_{voucher['id']}_{version}")
    item = next(i for i in items if i["id"] == chosen)
    today = pk_now().date()
    with st.form(f"pay_form_{chosen}_{version}"):
        amount = st.number_input("Amount for the installment (Rs)", min_value=0, max_value=int(item["balance"]), step=100,
                                 value=int(item["balance"]), key=f"pay_amount_{chosen}_{version}")
        fine = st.number_input("Fine paid (Rs)", min_value=0, max_value=int(item["fine_due"]), step=100,
                               value=int(item["fine_due"]), key=f"pay_fine_{chosen}_{version}",
                               help=f"Rs {fd.FINE_PER_WEEK:,} for every week after the due date.")
        paid_on = st.date_input("Paid at the bank on", value=today, max_value=today, key=f"pay_date_{chosen}_{version}")
        method = st.selectbox("Paid by", admin_fees.METHODS, key=f"pay_method_{chosen}_{version}")
        reference = st.text_input("Bank slip / receipt number *", key=f"pay_ref_{chosen}_{version}")
        go = st.form_submit_button("Record payment", type="primary")
    if go:
        _saved(admin_fees.record_payment(chosen, amount, fine, paid_on, method, reference), bump="fees_version")


def _fee_extension(voucher):
    items = [i for i in voucher["installments"] if i["balance"] > 0]
    if not items:
        st.info("Every installment of this voucher is paid, so there is nothing to extend.")
        return
    version = st.session_state.get("fees_version", 0)
    labels = {i["id"]: f"{i['label']} · due {i['due']} · {fd.money(i['balance'])} left" for i in items}
    chosen = st.selectbox("Installment", list(labels), format_func=labels.get, key=f"ext_installment_{voucher['id']}_{version}")
    item = next(i for i in items if i["id"] == chosen)
    with st.form(f"ext_form_{chosen}_{version}"):
        st.caption("Only after the student's application, signed by the director. The fine counts from the new date.")
        new_date = st.date_input("New due date", value=max(item["due"], pk_now().date()) + timedelta(days=7),
                                 min_value=item["due"] + timedelta(days=1), key=f"ext_date_{chosen}_{version}")
        application = st.text_input("Application reference *", key=f"ext_ref_{chosen}_{version}",
                                    help="For example the date of the application and the director's note.")
        go = st.form_submit_button("Extend the due date", type="primary")
    if go:
        _saved(admin_fees.extend_due_date(chosen, new_date, application), bump="fees_version")


def _fee_discount(voucher):
    version = st.session_state.get("fees_version", 0)
    if voucher["payments"]:
        st.info("A payment is already recorded on this voucher, so the discount can no longer be changed.")
        return
    if voucher["discount_percent"]:
        with st.form(f"discount_off_{voucher['id']}_{version}"):
            st.caption(f"{voucher['discount_type']} {voucher['discount_percent']}% is on this voucher: {voucher['discount_note']}")
            if st.form_submit_button("Remove the discount"):
                _saved(admin_fees.set_discount(voucher["id"], False), bump="fees_version")
        return
    with st.form(f"discount_on_{voucher['id']}_{version}"):
        st.caption(f"The director's discount is {fd.DISCOUNT_PERCENT}%, only with his signature. A scholarship (for example "
                   f"Alumni) has its own type and percent. It is taken off the semester fee only, so every installment becomes "
                   f"smaller. It cannot be changed after the first payment.")
        columns = st.columns(2)
        kind = columns[0].text_input("Type *", value="Director's discount", key=f"discount_type_{voucher['id']}_{version}")
        percent = columns[1].number_input("Percent *", min_value=1, max_value=100, value=fd.DISCOUNT_PERCENT, step=1,
                                          key=f"discount_percent_{voucher['id']}_{version}")
        application = st.text_input("Application reference *", key=f"discount_ref_{voucher['id']}_{version}",
                                    help="The application signed by the director.")
        if st.form_submit_button("Apply the discount", type="primary"):
            _saved(admin_fees.set_discount(voucher["id"], True, application, percent=percent, kind=kind), bump="fees_version")


def _fee_report(department_id: int):
    rows = fd.get_fee_report(department_id)
    if not rows:
        st.info("No voucher yet. Make them in Fee settings.")
        return
    cols = st.columns(3)
    kpi(cols[0], "Expected", fd.money(sum(r["payable"] for r in rows)), caption=f"{len(rows)} voucher(s)", icon="book")
    kpi(cols[1], "Collected", fd.money(sum(r["paid"] for r in rows)), icon="check", tone="ok")
    late = sum(1 for r in rows if r["status"] == "Overdue")
    kpi(cols[2], "Still to pay", fd.money(sum(r["to_pay"] for r in rows)), caption=f"{late} student(s) overdue",
        icon="alert", tone="bad" if late else "ok")
    show = st.radio("Show", ["Overdue", "Still to pay", "Everyone"], horizontal=True, key=f"fees_filter_{department_id}")
    shown = [r for r in rows if show == "Everyone" or (show == "Overdue" and r["status"] == "Overdue")
             or (show == "Still to pay" and r["to_pay"] > 0)]
    if not shown:
        st.caption("Nobody here.")
        return
    table = [{"Roll no": r["roll_no"], "Student": r["full_name"], "Section": r["section"], "Term": r["term"],
              "Payable": fd.money(r["payable"]), "Paid": fd.money(r["paid"]), "Fine due": fd.money(r["fine_due"]),
              "To pay": fd.money(r["to_pay"]), "Status": r["status"]} for r in shown]
    _table(table)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(table[0]))
    writer.writeheader()
    writer.writerows(table)
    st.download_button("Download this list (CSV)", out.getvalue(), file_name="fees-report.csv", mime="text/csv")


def _charges_table(settings):
    rows = [{"When": "Every semester", "Charge": label, "Amount": fd.money(amount)} for label, amount, _ in settings["semester_lines"]]
    rows += [{"When": "First voucher only", "Charge": label, "Amount": fd.money(amount)} for label, amount, _ in settings["admission_lines"]]
    if rows:
        _table(rows)
        st.caption(f"Advance fee {fd.money(settings['advance_fee'])} (the first installment of every semester after the first). "
                   f"Per semester {fd.money(settings['semester_total'])}; the admission charges "
                   f"{fd.money(settings['admission_total'])} are added to the first voucher of a newly admitted student. "
                   f"The 10% discount is on the tuition fee and other charges only.")


def _fee_settings(department_id: int):
    settings = fd.get_settings(department_id)
    programs = {p["id"]: p for p in fd.list_programs()}
    choices = [0] + list(programs)
    labels = {0: "A fee of its own (type the amount)"}
    labels.update({i: f"{p['name']} · {fd.money(p['semester_total'])} per semester" for i, p in programs.items()})
    current = settings["fee_program_id"] if settings["fee_program_id"] in programs else 0
    chosen = st.selectbox("Fee program", choices, index=choices.index(current), format_func=labels.get,
                          key=f"fee_program_{department_id}",
                          help="The fee structure of the university (Fee catalog). A department named like a program is linked to it.")
    if chosen:
        preview = fd.get_settings(department_id) if chosen == current else None
        every, once = fd.program_charges(programs[chosen])
        _charges_table(preview or {"semester_lines": every, "admission_lines": once, "advance_fee": programs[chosen]["advance_fee"],
                                   "semester_total": sum(line[1] for line in every),
                                   "admission_total": sum(line[1] for line in once)})
    with st.form(f"fee_settings_{department_id}_{chosen}"):
        fee, advance = None, None
        if not chosen:
            columns = st.columns(2)
            fee = columns[0].number_input("Semester fee (Rs)", min_value=1, max_value=admin_fees.MAX_FEE, step=1000,
                                          value=int(settings["semester_fee"]), key=f"fee_amount_{department_id}")
            advance = columns[1].number_input("Advance fee (Rs, 0 = none)", min_value=0, max_value=admin_fees.MAX_FEE, step=1000,
                                              value=int(settings["advance_fee"]), key=f"fee_advance_{department_id}")
        term = st.text_input("Fee term", value=settings["fee_term"], key=f"fee_term_{department_id}",
                             help="The semester the vouchers are for (for example F26). Every student added from now on "
                                  "gets a voucher for it. A voucher keeps the fee it was made with.")
        if st.form_submit_button("Save fee settings", type="primary"):
            _saved(admin_fees.set_settings(department_id, fee, term, program_id=chosen or None, advance_fee=advance))
    missing = fd.students_without_voucher(department_id)
    with st.form(f"fee_generate_{department_id}"):
        if not settings["fee_term"]:
            st.caption("Save a fee term first: then vouchers can be made.")
        else:
            st.caption(f"{len(missing)} student(s) have no voucher for {settings['fee_term']}. Use this for the students "
                       f"who were added before the fee term was set, and for each new semester. The first installment is the "
                       f"advance fee ({fd.money(settings['advance_fee'])}); there are no admission charges.")
        first_due = st.date_input("Due date of the first installment (the advance fee)", value=pk_now().date() + timedelta(days=fd.FIRST_DUE_DAYS),
                                  min_value=pk_now().date(), key=f"fee_first_due_{department_id}",
                                  help="The other two installments follow 30 days apart.")
        if st.form_submit_button("Generate the missing vouchers", disabled=not missing):
            _saved(admin_fees.generate_vouchers(department_id, first_due=first_due))


def _fee_catalog():
    """The fee structure of the university: every program with its fees. The admin edits it here."""
    programs = fd.list_programs()
    faculties = sorted({p["faculty"] for p in programs})
    left, right = st.columns(2)
    faculty = left.selectbox("Faculty", ["All faculties"] + faculties, key="catalog_faculty")
    level = right.selectbox("Level", ["All levels"] + list(LEVELS), key="catalog_level")
    shown = [p for p in programs if faculty in ("All faculties", p["faculty"]) and level in ("All levels", p["level"])]
    _table([{"Program": p["name"] + (" (upcoming)" if p["upcoming"] else ""), "Level": p["level"],
             "Semesters": str(p["semesters"]), "Tuition": fd.money(p["tuition_fee"]), "Other charges": fd.money(p["other_charges"]),
             "Per semester": fd.money(p["semester_total"]) if p["semester_total"] else "not announced",
             "Advance fee": fd.money(p["advance_fee"]),
             "Admission charges": fd.money(p["admission_total"])} for p in shown])
    st.caption(f"{len(shown)} program(s). Per semester = tuition + other charges (+ the registration / clinical fee where there is one). "
               f"The admission charges (admission fee + library security + miscellaneous fee) are paid once, in the first voucher.")

    version = st.session_state.get("catalog_version", 0)
    by_id = {p["id"]: p for p in programs}
    choices = [0] + [p["id"] for p in shown]
    pick = st.selectbox("Add or change a program", choices, format_func=lambda i: "+ Add a new program" if not i else by_id[i]["name"],
                        key=f"catalog_pick_{version}")
    program = by_id.get(pick, {"faculty": faculty if faculty != "All faculties" else (faculties[0] if faculties else ""), "level": LEVELS[0], "name": "",
                               "semesters": 8, "tuition_fee": 0, "other_charges": 0, "admission_fee": 0, "library_security": 0,
                               "misc_fee": 0, "extra_semester_fee": 0, "advance_fee": 0, "upcoming": 0})
    with st.form(f"catalog_form_{pick}_{version}"):
        name = st.text_input("Program name *", value=program["name"], key=f"catalog_name_{pick}_{version}")
        top = st.columns(3)
        faculty_name = top[0].text_input("Faculty *", value=program["faculty"], key=f"catalog_faculty_{pick}_{version}")
        level_name = top[1].selectbox("Level", list(LEVELS), index=list(LEVELS).index(program["level"]), key=f"catalog_lv_{pick}_{version}")
        semesters = top[2].number_input("Semesters", min_value=1, max_value=12, value=int(program["semesters"]),
                                        key=f"catalog_sem_{pick}_{version}")
        money = st.columns(3)
        amounts = {}
        for index, (key, label) in enumerate((("tuition_fee", "Tuition fee"), ("other_charges", "Other charges"),
                                              ("extra_semester_fee", "Registration / clinical practice (every semester)"),
                                              ("admission_fee", "Admission fee (once)"), ("library_security", "Library security (once)"),
                                              ("misc_fee", "Miscellaneous fee (once)"),
                                              ("advance_fee", "Advance fee (first installment of a semester)"))):
            amounts[key] = money[index % 3].number_input(label, min_value=0, max_value=admin_fees.MAX_FEE, step=500,
                                                         value=int(program[key]), key=f"catalog_{key}_{pick}_{version}")
        upcoming = st.checkbox("Upcoming program (not running yet)", value=bool(program["upcoming"]), key=f"catalog_up_{pick}_{version}")
        if st.form_submit_button("Save program", type="primary"):
            _saved(admin_fees.save_program(pick or None, faculty_name, level_name, name, semesters, amounts["tuition_fee"],
                                           amounts["other_charges"], amounts["admission_fee"], amounts["library_security"],
                                           amounts["misc_fee"], amounts["extra_semester_fee"], amounts["advance_fee"], upcoming),
                   bump="catalog_version")
    if pick:
        _remove_form(f"program_{pick}_{version}", f"This removes {program['name']} from the fee catalog. Vouchers already made "
                     f"are not changed.", lambda: admin_fees.delete_program(pick),
                     bump="catalog_version")


def page_fees():
    page_header("Fees", "The semester fee of each department, the vouchers of the students, their payments, due-date "
                        "extensions and the director's 10% discount.")
    _show_flash()
    departments = ad.list_departments()
    if not departments:
        st.info("Add a department first (Departments & HODs).")
        return
    names = {d["id"]: d["name"] for d in departments}
    department_id = st.selectbox("Department", list(names), format_func=names.get, key="fees_department")
    mode = _modes("fees_mode", ["💰 Record a payment", "📅 Extend a due date", "🏷️ Discount", "📊 Report", "⚙️ Fee settings",
                                "📚 Fee catalog"])
    if mode == "📊 Report":
        _fee_report(department_id)
    elif mode == "⚙️ Fee settings":
        _fee_settings(department_id)
    elif mode == "📚 Fee catalog":
        _fee_catalog()
    else:
        voucher = _fee_student_voucher(department_id)
        if voucher is not None:
            {"💰 Record a payment": _fee_payment, "📅 Extend a due date": _fee_extension,
             "🏷️ Discount": _fee_discount}[mode](voucher)



# ---------------------------------------------------------------------- main

if st.session_state.get("admin_ok") and st.session_state.get("active_section") not in PAGES:
    st.session_state.active_section = PAGES[0]
_page = st.session_state.get("active_section") if st.session_state.get("admin_ok") else None
inject_css(top_bar(_page, None, brand="Admin"))

if not _opened_on_this_machine():
    alert("error", "The admin app opens only on the machine that runs it (use an SSH tunnel to reach it on a server).")
    st.stop()

_hash = _stored_hash()
if not _hash:
    page_header("Admin", "The admin password is not set yet.")
    st.markdown("Run `python make_admin_password.py`, paste the two lines it prints into `.streamlit/secrets.toml`, "
                "and reload this page.")
    st.stop()

if not st.session_state.get("admin_ok"):
    _sign_in(_hash)
    st.stop()

page = render_sidebar(PAGES, {"full_name": "Admin", "role": "Admin"}, bottom_items=[])

{"Home": page_home, "Departments & HODs": page_departments, "Teachers": page_teachers, "Courses": page_courses,
 "Students": page_students, "Fees": page_fees}[page]()