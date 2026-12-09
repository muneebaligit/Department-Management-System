"""
Everything the admin app does to the database: departments, sections, HODs and teachers (courses and students come
next). There is no Streamlit in here, so it can be tested on its own.

  - every function checks what it is given and returns (ok, message), like the functions in queries.py
  - every change first takes a backup of the database (the newest 30 are kept) and is written to the activity log
  - passwords are hashed with auth.hash_password, so a HOD or teacher made here can sign in to the main app at once
"""
import os
import re
import secrets
import sqlite3
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import auth
import database
import fees_data
import queries
from constants import pk_now

BACKUP_FOLDER = "backups"      # next to the database file
# False: a password set here is simply the person's password. True: every account made here, and every password set here,
# has to be replaced by the person at their first sign-in (the "Choose your own password" screen of the main app).
ASK_FOR_NEW_PASSWORD = False
KEEP_BACKUPS = 30
ADMIN_ROLE, ADMIN_NAME = "Admin", "admin"    # how the admin's wrong passwords are counted in login_attempts
_PASSWORD_LETTERS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0 O 1 l I: easy to read out loud
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# --------------------------------------------------------------- small helpers

def make_password(length: int = 10) -> str:
    """A password that is easy to read out loud (no 0/O, 1/l/I)."""
    return "".join(secrets.choice(_PASSWORD_LETTERS) for _ in range(length))


def backup_database(keep: int = KEEP_BACKUPS):
    """Copies the database into the backups folder (next to it) and keeps the newest `keep` copies. Returns the file."""
    source = Path(database.DB_NAME)
    if not source.exists():
        return None
    folder = source.parent / BACKUP_FOLDER
    folder.mkdir(exist_ok=True)
    stamp = pk_now().strftime("%Y%m%d-%H%M%S")
    target, number = folder / f"{source.stem}-{stamp}.db", 1
    while target.exists():                       # two backups in the same second
        target, number = folder / f"{source.stem}-{stamp}-{number}.db", number + 1
    original, copy = sqlite3.connect(source), sqlite3.connect(target)
    try:
        original.backup(copy)
    finally:
        copy.close()
        original.close()
    if keep > 0:
        copies = sorted(folder.glob(f"{source.stem}-*.db"), key=lambda f: f.stat().st_mtime_ns)
        for old in copies[:-keep]:
            old.unlink()
    return target


def list_backups():
    """The backup copies in the backups folder, newest first (a copy is made before every change)."""
    folder = Path(database.DB_NAME).parent / BACKUP_FOLDER
    if not folder.is_dir():
        return []
    return sorted(folder.glob(f"{Path(database.DB_NAME).stem}-*.db"), key=lambda f: f.stat().st_mtime_ns, reverse=True)


def backup_now():
    """Makes a backup copy now. Returns (ok, message)."""
    try:
        target = backup_database()
    except (OSError, sqlite3.Error) as e:
        print(f"Backup failed: {e}")
        return False, "Could not make the backup."
    return (True, f"Backup saved: {target.name}") if target else (False, "There is no database to back up yet.")


def database_copy() -> bytes:
    """A consistent copy of the whole database as bytes (for the admin to download and keep)."""
    source = sqlite3.connect(database.DB_NAME)
    handle, path = tempfile.mkstemp(suffix=".db")
    os.close(handle)
    try:
        copy = sqlite3.connect(path)
        try:
            source.backup(copy)
        finally:
            copy.close()
        return Path(path).read_bytes()
    finally:
        source.close()
        os.unlink(path)


def set_semester_dates(department_id: int, start, end):
    """
    The first and the last day of the semester of a department: the Coursework pages count their weeks from here (Week 1
    starts on the Monday of the first day's week). Returns (ok, message).
    """
    def as_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            return None

    start, end = as_date(start), as_date(end)
    if start is None or end is None:
        return False, "Choose the first and the last day of the semester."
    monday = start - timedelta(days=start.weekday())
    weeks = (end - monday).days // 7
    if end <= start or weeks < 1:
        return False, "The semester must end after it starts, and last at least one full week."
    if weeks > 30:
        return False, "A semester of more than 30 weeks is not possible. Check the dates."
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT name FROM departments WHERE id = ?", (department_id,)).fetchone()
            if row is None:
                return False, "Department not found."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("UPDATE departments SET semester_start = ?, semester_end = ? WHERE id = ?",
                         (start.isoformat(), end.isoformat(), department_id))
            _audit(conn, "Set semester dates", row[0], f"{start} to {end}")
        return True, f"Saved: {weeks} week(s), Week 1 starts on Monday {monday:%d %b %Y}."
    except sqlite3.Error as e:
        print(f"Failed to save the semester dates: {e}")
        return False, "Could not save. Please try again."


def _backup_problem():
    """None when the backup worked; otherwise the message to show (and nothing is changed)."""
    try:
        backup_database()
        return None
    except (OSError, sqlite3.Error) as e:
        print(f"Backup failed: {e}")
        return "Could not make a backup of the database first, so nothing was changed."


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def _required(value: str, label: str, limit: int = 100):
    if not value:
        return f"Enter the {label}."
    if len(value) > limit:
        return f"The {label} is too long (at most {limit} characters)."
    return None


def _login_name_problem(username: str):
    problem = _required(username, "login name", 50)
    if problem is None and "@" in username:
        return "A login name cannot contain @ (that is for emails)."
    return problem


def _email_problem(email: str):
    if email and (len(email) > 120 or not _EMAIL.match(email)):
        return "That email does not look right."
    return None


def _first(*problems):
    return next((p for p in problems if p), None)


def _taken(conn, table: str, column: str, value: str, skip_id=None) -> bool:
    """True when another row of the table has this value (upper or lower case does not matter)."""
    row = conn.execute(f"SELECT 1 FROM {table} WHERE LOWER({column}) = LOWER(?) AND id != ?",
                       (value, skip_id or 0)).fetchone()
    return row is not None


def _audit(conn, action: str, target: str, details: str = ""):
    conn.execute("INSERT INTO audit_log (at, actor, role, action, target, details) VALUES (?, ?, ?, ?, ?, ?)",
                 (pk_now().strftime("%Y-%m-%d %H:%M"), "Admin", ADMIN_ROLE, action, target, details))


def _rows(sql: str, args=()):
    try:
        with database.get_connection() as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, args).fetchall()]
    except sqlite3.Error as e:
        print(f"Failed to read the admin lists: {e}")
        return []


def parse_sections(text):
    """'A, B' / '1, 2, 3' / one per line  ->  (['A', 'B'], None). The second value is a problem message or None."""
    names, seen = [], set()
    for part in re.split(r"[,;\n]+", str(text or "")):
        name = _clean(part)
        if not name:
            continue
        if len(name) > 20:
            return [], "A section name is at most 20 characters."
        if name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names, None


# ------------------------------------------------------------ admin password lock

def admin_password_matches(stored_hash: str, typed: str) -> bool:
    return auth._password_matches(stored_hash, (typed or "").strip())


def admin_lock_seconds() -> int:
    """Seconds until the admin may try a password again (0 = not locked). Same rule as every other login."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT locked_until FROM login_attempts WHERE role = ? AND username = ?",
                               (ADMIN_ROLE, ADMIN_NAME)).fetchone()
    except sqlite3.Error as e:
        print(f"Lock check failed: {e}")
        return 0
    return max(0, row[0] - int(time.time())) if row else 0


def admin_record_failure():
    with database.get_connection() as conn:
        auth._record_failure(conn, ADMIN_ROLE, ADMIN_NAME)


def admin_clear_failures():
    with database.get_connection() as conn:
        auth._clear_failures(conn, ADMIN_ROLE, ADMIN_NAME)


# ------------------------------------------------------------------ departments

def list_departments():
    """Every department with its HOD, sections and head counts, for the admin tables."""
    departments = _rows("""
        SELECT d.id, d.name,
               (SELECT full_name FROM hod WHERE department_id = d.id ORDER BY id LIMIT 1) AS hod_name,
               (SELECT username FROM hod WHERE department_id = d.id ORDER BY id LIMIT 1) AS hod_username,
               (SELECT active FROM hod WHERE department_id = d.id ORDER BY id LIMIT 1) AS hod_active,
               (SELECT COUNT(*) FROM teachers WHERE department_id = d.id) AS teachers,
               (SELECT COUNT(*) FROM students WHERE department_id = d.id) AS students,
               (SELECT COUNT(*) FROM courses WHERE department_id = d.id) AS courses,
               d.semester_start, d.semester_end
        FROM departments d ORDER BY d.name COLLATE NOCASE
    """)
    for department in departments:
        department["sections"] = queries.get_sections(department["id"])
    return departments


def get_hod(department_id: int):
    rows = _rows("SELECT id, username, full_name, email, active FROM hod WHERE department_id = ? ORDER BY id LIMIT 1",
                 (department_id,))
    return rows[0] if rows else None


def create_department(name, sections_text, hod_name, hod_username, hod_password, hod_email=""):
    """A new department with its sections (optional) and its HOD. Returns (ok, message)."""
    name, hod_name, hod_username, hod_email = _clean(name), _clean(hod_name), _clean(hod_username), _clean(hod_email)
    hod_password = (hod_password or "").strip()
    sections, section_problem = parse_sections(sections_text)
    problem = _first(_required(name, "department name"), _required(hod_name, "HOD's name"),
                     _login_name_problem(hod_username), auth.password_problem(hod_password),
                     _email_problem(hod_email), section_problem)
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            if _taken(conn, "departments", "name", name):
                return False, f"There is already a department called {name}."
            if _taken(conn, "hod", "username", hod_username):
                return False, f"The login name {hod_username} is already used by another HOD."
            if hod_email and _taken(conn, "hod", "email", hod_email):
                return False, "That email is already used by another HOD."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            department_id = conn.execute("INSERT INTO departments (name) VALUES (?)", (name,)).lastrowid
            conn.execute("UPDATE departments SET fee_program_id = (SELECT id FROM fee_programs WHERE name = ?) WHERE id = ?",
                         (name, department_id))          # a department named like a program of the fee catalog uses its fee
            conn.executemany("INSERT INTO sections (department_id, name) VALUES (?, ?)",
                             [(department_id, section) for section in sections])
            conn.execute("INSERT INTO hod (username, password_hash, full_name, department, email, department_id, "
                         "must_change_password) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (hod_username, auth.hash_password(hod_password), hod_name, name, hod_email or None, department_id,
                          int(ASK_FOR_NEW_PASSWORD)))
            _audit(conn, "Added department", name,
                   f"HOD {hod_name} ({hod_username}); sections: {', '.join(sections) or 'none yet'}")
        return True, f"Department {name} is ready, with {hod_name} as its HOD."
    except sqlite3.Error as e:
        print(f"Failed to create the department: {e}")
        return False, "Could not save. Please try again."


def update_department(department_id: int, new_name):
    """Renames a department (its HOD's page shows the new name too). Returns (ok, message)."""
    new_name = _clean(new_name)
    problem = _required(new_name, "department name")
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT name FROM departments WHERE id = ?", (department_id,)).fetchone()
            if row is None:
                return False, "Department not found."
            old_name = row[0]
            if new_name == old_name:
                return True, "Nothing to change."
            if _taken(conn, "departments", "name", new_name, skip_id=department_id):
                return False, f"There is already a department called {new_name}."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("UPDATE departments SET name = ? WHERE id = ?", (new_name, department_id))
            conn.execute("UPDATE hod SET department = ? WHERE department_id = ?", (new_name, department_id))
            _audit(conn, "Renamed department", new_name, f"was {old_name}")
        return True, f"The department is now called {new_name}."
    except sqlite3.Error as e:
        print(f"Failed to rename the department: {e}")
        return False, "Could not save. Please try again."


def add_section(department_id: int, names_text):
    """Adds one or more sections (comma separated) to a department. Returns (ok, message)."""
    names, problem = parse_sections(names_text)
    if problem or not names:
        return False, problem or "Enter a section name."
    try:
        with database.get_connection() as conn:
            if conn.execute("SELECT 1 FROM departments WHERE id = ?", (department_id,)).fetchone() is None:
                return False, "Department not found."
            existing = {row[0].lower() for row in conn.execute(
                "SELECT name FROM sections WHERE department_id = ?", (department_id,))}
            new = [name for name in names if name.lower() not in existing]
            if not new:
                return False, "That section already exists." if len(names) == 1 else "Those sections already exist."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.executemany("INSERT INTO sections (department_id, name) VALUES (?, ?)",
                             [(department_id, name) for name in new])
            _audit(conn, "Added section", ", ".join(new), f"department id {department_id}")
        return True, f"Added section {', '.join(new)}."
    except sqlite3.Error as e:
        print(f"Failed to add the section: {e}")
        return False, "Could not save. Please try again."


def remove_section(department_id: int, name: str):
    """Removes a section that nobody uses (no student and no timetable class). Returns (ok, message)."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT name FROM sections WHERE department_id = ? AND name = ?",
                               (department_id, _clean(name))).fetchone()
            if row is None:
                return False, "Section not found."
            name = row[0]
            students = conn.execute("SELECT COUNT(*) FROM students WHERE department_id = ? AND LOWER(section) = LOWER(?)",
                                    (department_id, name)).fetchone()[0]
            classes = conn.execute("SELECT COUNT(*) FROM timetable WHERE department_id = ? AND LOWER(section) = LOWER(?)",
                                   (department_id, name)).fetchone()[0]
            if students or classes:
                return False, (f"Section {name} still has {students} student(s) and {classes} timetable class(es). "
                               f"Move or remove them first.")
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("DELETE FROM sections WHERE department_id = ? AND name = ?", (department_id, name))
            _audit(conn, "Removed section", name, f"department id {department_id}")
        return True, f"Removed section {name}."
    except sqlite3.Error as e:
        print(f"Failed to remove the section: {e}")
        return False, "Could not save. Please try again."


def update_hod(hod_id: int, full_name, email="", new_password=""):
    """Changes a HOD's name and email, and sets a new password when one is given. Returns (ok, message)."""
    full_name, email, new_password = _clean(full_name), _clean(email), (new_password or "").strip()
    problem = _first(_required(full_name, "HOD's name"), _email_problem(email))
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT username, full_name, department_id FROM hod WHERE id = ?", (hod_id,)).fetchone()
            if row is None:
                return False, "HOD not found."
            username, old_name, department_id = row
            if email and _taken(conn, "hod", "email", email, skip_id=hod_id):
                return False, "That email is already used by another HOD."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("UPDATE hod SET full_name = ?, email = ? WHERE id = ?", (full_name, email or None, hod_id))
            if full_name != old_name:        # the name written under the HOD's announcements follows
                conn.execute("UPDATE announcements SET posted_by = ? WHERE posted_by = ? AND department_id = ?",
                             (full_name, old_name, department_id))
            if new_password:
                auth._set_password(conn, "HOD", username, new_password, must_change=ASK_FOR_NEW_PASSWORD)
                auth._clear_failures(conn, "HOD", username)     # a locked HOD can sign in again
            _audit(conn, "Changed HOD", username, "new password set" if new_password else "details changed")
        return True, f"Saved. {full_name} signs in as {username}" + (" with the new password." if new_password else ".")
    except sqlite3.Error as e:
        print(f"Failed to update the HOD: {e}")
        return False, "Could not save. Please try again."


# --------------------------------------------------------------------- teachers

def list_teachers(department_id: int):
    return _rows("""
        SELECT t.id, t.username, t.full_name, t.email, t.active,
               (SELECT COUNT(*) FROM courses c WHERE c.teacher_username = t.username) AS courses
        FROM teachers t WHERE t.department_id = ? ORDER BY t.full_name COLLATE NOCASE
    """, (department_id,))


def create_teacher(department_id: int, full_name, username, password, email=""):
    """A new teacher in a department. Returns (ok, message)."""
    full_name, username, email = _clean(full_name), _clean(username), _clean(email)
    password = (password or "").strip()
    problem = _first(_required(full_name, "teacher's name"), _login_name_problem(username),
                     auth.password_problem(password), _email_problem(email))
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            if conn.execute("SELECT 1 FROM departments WHERE id = ?", (department_id,)).fetchone() is None:
                return False, "Choose the department first."
            if _taken(conn, "teachers", "username", username):
                return False, f"The login name {username} is already used by another teacher."
            if email and _taken(conn, "teachers", "email", email):
                return False, "That email is already used by another teacher."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("INSERT INTO teachers (username, password_hash, full_name, email, department_id, must_change_password) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (username, auth.hash_password(password), full_name, email or None, department_id,
                          int(ASK_FOR_NEW_PASSWORD)))
            _audit(conn, "Added teacher", username, f"{full_name}; department id {department_id}")
        return True, f"{full_name} can now sign in as {username}."
    except sqlite3.Error as e:
        print(f"Failed to create the teacher: {e}")
        return False, "Could not save. Please try again."


def update_teacher(teacher_id: int, full_name, email="", new_password=""):
    """Changes a teacher's name and email, and sets a new password when one is given. Returns (ok, message)."""
    full_name, email, new_password = _clean(full_name), _clean(email), (new_password or "").strip()
    problem = _first(_required(full_name, "teacher's name"), _email_problem(email))
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT username, full_name, department_id FROM teachers WHERE id = ?",
                               (teacher_id,)).fetchone()
            if row is None:
                return False, "Teacher not found."
            username, old_name, department_id = row
            if email and _taken(conn, "teachers", "email", email, skip_id=teacher_id):
                return False, "That email is already used by another teacher."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("UPDATE teachers SET full_name = ?, email = ? WHERE id = ?", (full_name, email or None, teacher_id))
            if full_name != old_name:        # the timetable shows teachers by name, so it follows
                conn.execute("UPDATE timetable SET teacher_name = ? WHERE teacher_name = ? AND department_id = ?",
                             (full_name, old_name, department_id))
            if new_password:
                auth._set_password(conn, "Teacher", username, new_password, must_change=ASK_FOR_NEW_PASSWORD)
                auth._clear_failures(conn, "Teacher", username)
            _audit(conn, "Changed teacher", username, "new password set" if new_password else "details changed")
        return True, f"Saved. {full_name} signs in as {username}" + (" with the new password." if new_password else ".")
    except sqlite3.Error as e:
        print(f"Failed to update the teacher: {e}")
        return False, "Could not save. Please try again."


# ---------------------------------------------------------------------- courses

_COURSE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def outline_from_lines(text: str) -> str:
    """One topic per line  ->  'Topic 1 | Topic 2' (how the outline is stored and shown to students)."""
    topics = [_clean(line.replace("|", "/")) for line in str(text or "").splitlines()]
    return " | ".join(topic for topic in topics if topic)


def outline_to_lines(outline: str) -> str:
    return "\n".join(topic for topic in str(outline or "").split(" | ") if topic)


def _is_lab_course(course_id: str, course_name: str) -> bool:
    return queries.is_lab(course_name) or course_id.endswith("-L")      # the same rule the main app uses


def list_courses(department_id: int):
    """Every course and lab of a department, with its teacher and how many students take it."""
    courses = _rows("""
        SELECT c.course_id, c.course_name, c.teacher_username, t.full_name AS teacher_name, c.total_lectures, c.credit_hours,
               (SELECT COUNT(*) FROM attendance a WHERE a.course_id = c.course_id) AS students
        FROM courses c JOIN teachers t ON t.username = c.teacher_username
        WHERE c.department_id = ? ORDER BY c.course_name COLLATE NOCASE
    """, (department_id,))
    for course in courses:
        course["is_lab"] = _is_lab_course(course["course_id"], course["course_name"])
    return courses


def get_course(course_id: str):
    """One course for the edit form: its details plus the outline (one topic per line) and the detail text."""
    rows = _rows("""
        SELECT c.course_id, c.course_name, c.teacher_username, c.total_lectures, c.credit_hours, c.department_id,
               COALESCE(cc.outline, '') AS outline, COALESCE(cc.detail, '') AS detail
        FROM courses c LEFT JOIN course_content cc ON cc.course_id = c.course_id
        WHERE c.course_id = ?
    """, (course_id,))
    if not rows:
        return None
    course = rows[0]
    course["is_lab"] = _is_lab_course(course["course_id"], course["course_name"])
    course["outline_lines"] = outline_to_lines(course["outline"])
    return course


def _teacher_of_department(conn, department_id, username):
    """The teacher's full name when this login name is a teacher of the department, else None."""
    row = conn.execute("SELECT full_name FROM teachers WHERE username = ? AND department_id = ? AND active = 1",
                       (username, department_id)).fetchone()
    return row[0] if row else None


def _save_content(conn, course_id: str, outline_text: str, detail: str):
    conn.execute("DELETE FROM course_content WHERE course_id = ?", (course_id,))
    outline = outline_from_lines(outline_text)
    detail = str(detail or "").strip()
    if outline or detail:
        conn.execute("INSERT INTO course_content (course_id, outline, detail) VALUES (?, ?, ?)",
                     (course_id, outline, detail))


def create_course(department_id: int, course_id, course_name, teacher_username, total_lectures=0,
                  outline_text="", detail="", credit_hours=3):
    """A new course (not a lab) with its teacher. The outline and detail are optional. Returns (ok, message)."""
    course_id, course_name = _clean(course_id), _clean(course_name)
    try:
        total_lectures = int(total_lectures or 0)
    except (TypeError, ValueError):
        return False, "Lectures given so far must be a number."
    try:
        credit_hours = int(credit_hours)
    except (TypeError, ValueError):
        return False, "Credit hours must be a number."
    problem = _first(
        _required(course_id, "course ID", 20), _required(course_name, "course name"),
        None if _COURSE_ID.match(course_id) or not course_id else
        "The course ID can use letters, digits, - . and _ only (no spaces).",
        'An ID ending in -L is for a lab: use "Add a lab" instead.' if course_id.endswith("-L") else None,
        'A name ending in Lab is for a lab: use "Add a lab" instead.' if queries.is_lab(course_name) else None,
        "Lectures given so far cannot be negative." if total_lectures < 0 else None,
        "Credit hours must be between 1 and 6." if not 1 <= credit_hours <= 6 else None)
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            if conn.execute("SELECT 1 FROM departments WHERE id = ?", (department_id,)).fetchone() is None:
                return False, "Choose the department first."
            if _teacher_of_department(conn, department_id, teacher_username) is None:
                return False, "Choose one of this department's teachers."
            if conn.execute("SELECT 1 FROM courses WHERE LOWER(course_id) = LOWER(?)", (course_id,)).fetchone():
                return False, f"There is already a course with the ID {course_id}."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("INSERT INTO courses (course_id, course_name, teacher_username, total_lectures, lectures_held, "
                         "department_id, credit_hours) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (course_id, course_name, teacher_username, total_lectures, total_lectures, department_id, credit_hours))
            _save_content(conn, course_id, outline_text, detail)
            _audit(conn, "Added course", course_id, f"{course_name}; teacher {teacher_username}")
        return True, f"{course_name} ({course_id}) is added."
    except sqlite3.Error as e:
        print(f"Failed to create the course: {e}")
        return False, "Could not save. Please try again."


def create_lab(department_id: int, theory_course_id: str, teacher_username):
    """
    The lab of an existing course: it is saved as <ID>-L, named '<course name> Lab', and its attendance counts in the course
    (that is how the main app works). Returns (ok, message).
    """
    try:
        with database.get_connection() as conn:
            theory = conn.execute("SELECT course_id, course_name FROM courses WHERE course_id = ? AND department_id = ?",
                                  (theory_course_id, department_id)).fetchone()
            if theory is None or _is_lab_course(*theory):
                return False, "Choose the course this is a lab of."
            lab_id, lab_name = f"{theory[0]}-L", f"{theory[1]} Lab"
            if conn.execute("SELECT 1 FROM courses WHERE LOWER(course_id) = LOWER(?)", (lab_id,)).fetchone():
                return False, f"{theory[1]} already has a lab."
            if _teacher_of_department(conn, department_id, teacher_username) is None:
                return False, "Choose one of this department's teachers."
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("INSERT INTO courses (course_id, course_name, teacher_username, total_lectures, lectures_held, "
                         "department_id) VALUES (?, ?, ?, 0, 0, ?)", (lab_id, lab_name, teacher_username, department_id))
            _audit(conn, "Added lab", lab_id, f"{lab_name}; teacher {teacher_username}")
        return True, f"{lab_name} ({lab_id}) is added."
    except sqlite3.Error as e:
        print(f"Failed to create the lab: {e}")
        return False, "Could not save. Please try again."


def update_course(course_id: str, course_name, teacher_username, outline_text="", detail="", credit_hours=None):
    """
    Changes a course's name, teacher, outline and detail. A lab keeps the name of its course, so only its teacher changes.
    The timetable shows names, so it follows a new name or teacher. Returns (ok, message).
    """
    new_name = _clean(course_name)
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT course_name, department_id FROM courses WHERE course_id = ?", (course_id,)).fetchone()
            if row is None:
                return False, "Course not found."
            old_name, department_id = row
            lab = _is_lab_course(course_id, old_name)
            if not lab:
                name_problem = _first(
                    _required(new_name, "course name"),
                    'A name ending in Lab is for a lab: use "Add a lab" instead.' if queries.is_lab(new_name) else None)
                if name_problem:
                    return False, name_problem
            teacher_name = _teacher_of_department(conn, department_id, teacher_username)
            if teacher_name is None:
                return False, "Choose one of this department's teachers."
            problem = _backup_problem()
            if problem:
                return False, problem
            if not lab and credit_hours is not None:
                try:
                    credit_hours = int(credit_hours)
                except (TypeError, ValueError):
                    return False, "Credit hours must be a number."
                if not 1 <= credit_hours <= 6:
                    return False, "Credit hours must be between 1 and 6."
        with database.get_connection() as conn:
            if credit_hours is not None:
                conn.execute("UPDATE courses SET credit_hours = ? WHERE course_id = ?", (credit_hours, course_id))
            conn.execute("UPDATE courses SET teacher_username = ? WHERE course_id = ?", (teacher_username, course_id))
            conn.execute("UPDATE timetable SET teacher_name = ? WHERE course_id = ? AND department_id = ?",
                         (teacher_name, course_id, department_id))
            if not lab:
                if new_name != old_name:
                    conn.execute("UPDATE courses SET course_name = ? WHERE course_id = ?", (new_name, course_id))
                    conn.execute("UPDATE courses SET course_name = ? WHERE course_id = ?", (f"{new_name} Lab", f"{course_id}-L"))
                    conn.execute("UPDATE timetable SET subject = ? WHERE course_id = ? AND department_id = ?",
                                 (new_name, course_id, department_id))
                    conn.execute("UPDATE timetable SET subject = ? WHERE course_id = ? AND department_id = ?",
                                 (f"{new_name} (Lab)", f"{course_id}-L", department_id))
                if credit_hours is not None:
                    conn.execute("UPDATE courses SET credit_hours = ? WHERE course_id = ?", (credit_hours, course_id))
                _save_content(conn, course_id, outline_text, detail)
            _audit(conn, "Changed course", course_id, f"teacher {teacher_username}")
        return True, f"Saved {new_name if not lab else old_name}."
    except sqlite3.Error as e:
        print(f"Failed to update the course: {e}")
        return False, "Could not save. Please try again."


# ---------------------------------------------------------------------- students

def _parse_cnic(text):
    text = _clean(text)
    if not text:
        return None, None
    if not re.fullmatch(r"[\d\- ]+", text):
        return None, "The CNIC can only have digits and dashes."
    digits = re.sub(r"\D", "", text)
    if len(digits) != 13:
        return None, "The CNIC needs 13 digits (like 12345-1234567-1)."
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}", None


def _parse_cgpa(text):
    text = _clean(text)
    if not text:
        return None, None
    try:
        value = float(text)
    except ValueError:
        return None, "The CGPA must be a number between 0 and 4."
    if not 0 <= value <= 4:
        return None, "The CGPA must be a number between 0 and 4."
    return f"{value:.2f}", None


def _parse_credit(text, label):
    text = _clean(text)
    if not text:
        return None, None
    if not text.isdigit():
        return None, f"{label} must be a whole number."
    return int(text), None


def _student_fields(full_name, roll_no, registration_no, father_name, cnic, programme, term, email, cgpa,
                    credit_earned, credit_attempted, credit_accepted):
    """Cleans and checks what the student forms hold (everything but the name and roll number is optional)."""
    fields = {"full_name": _clean(full_name), "roll_no": _clean(roll_no), "registration_no": _clean(registration_no),
              "father_name": _clean(father_name), "programme": _clean(programme), "term": _clean(term),
              "email": _clean(email)}
    fields["cnic"], cnic_problem = _parse_cnic(cnic)
    fields["cgpa"], cgpa_problem = _parse_cgpa(cgpa)
    fields["credit_earned"], earned_problem = _parse_credit(credit_earned, "Credit hours earned")
    fields["credit_attempted"], attempted_problem = _parse_credit(credit_attempted, "Credit hours attempted")
    fields["credit_accepted"], accepted_problem = _parse_credit(credit_accepted, "Credit hours accepted")
    problem = _first(
        _required(fields["full_name"], "student's name"), _required(fields["roll_no"], "roll number", 30),
        *(_required(fields[key], label, limit) if fields[key] else None
          for key, label, limit in (("registration_no", "registration number", 30), ("father_name", "father's name", 100),
                                    ("programme", "programme", 100), ("term", "term", 30))),
        _email_problem(fields["email"]), cnic_problem, cgpa_problem, earned_problem, attempted_problem, accepted_problem)
    return fields, problem


def _section_name(conn, department_id, section):
    """The section's name as stored (so 'a' finds 'A'), or None when the department has no such section."""
    row = conn.execute("SELECT name FROM sections WHERE department_id = ? AND name = ?",
                       (department_id, _clean(section))).fetchone()
    return row[0] if row else None


def _student_value_taken(conn, values, skip_id=None):
    """
    The first of these values (login name, roll no, registration no, email) that another student already has in ANY of
    those four places, or None. A student signs in with any of them, so they must never be shared.
    """
    for value in values:
        if value and conn.execute(
                "SELECT 1 FROM students WHERE id != ? AND (LOWER(username) = LOWER(?) OR LOWER(roll_no) = LOWER(?) "
                "OR LOWER(COALESCE(registration_no, '')) = LOWER(?) OR LOWER(COALESCE(approved_email, '')) = LOWER(?))",
                (skip_id or 0, value, value, value, value)).fetchone():
            return value
    return None


def _theory_courses(conn, department_id):
    """Ids of the department's courses a student can take (labs are not taken: their attendance counts in the course)."""
    rows = conn.execute("SELECT course_id, course_name FROM courses WHERE department_id = ? ORDER BY course_name",
                        (department_id,)).fetchall()
    return [course_id for course_id, name in rows if not _is_lab_course(course_id, name)]


def _courses_of_section(conn, department_id, section):
    """The courses at least half of the section's turned-on students take; all the department's courses when it has none yet."""
    theory = _theory_courses(conn, department_id)
    total = conn.execute("SELECT COUNT(*) FROM students WHERE department_id = ? AND LOWER(section) = LOWER(?) AND active = 1",
                         (department_id, section)).fetchone()[0]
    if not total:
        return theory
    taken = dict(conn.execute(
        "SELECT a.course_id, COUNT(*) FROM attendance a JOIN students s ON LOWER(s.username) = LOWER(a.student_username) "
        "WHERE s.department_id = ? AND LOWER(s.section) = LOWER(?) AND s.active = 1 GROUP BY a.course_id", (department_id, section)).fetchall())
    return [course_id for course_id in theory if taken.get(course_id, 0) * 2 >= total]


def _resolve_courses(conn, department_id, section, courses):
    """('section' | 'all' | 'none' | a list of course ids) -> (course ids, problem)."""
    if courses == "section":
        return _courses_of_section(conn, department_id, section), None
    theory = _theory_courses(conn, department_id)
    if courses == "all":
        return theory, None
    if courses in (None, "none"):
        return [], None
    unknown = [course_id for course_id in courses if course_id not in theory]
    return ([c for c in theory if c in courses], f"{', '.join(unknown)} is not a course of this department." if unknown else None)


def list_students(department_id: int, section=None):
    """The department's students (one section if given) with the number of courses each takes."""
    where, args = "WHERE s.department_id = ?", [department_id]
    if section:
        where, args = where + " AND LOWER(s.section) = LOWER(?)", args + [section]
    return _rows(f"""
        SELECT s.id, s.username, s.full_name, s.roll_no, s.section, s.approved_email AS email, s.active,
               (SELECT COUNT(*) FROM attendance a WHERE LOWER(a.student_username) = LOWER(s.username)) AS courses
        FROM students s {where} ORDER BY s.section, s.roll_no
    """, tuple(args))


def get_student(student_id: int):
    """One student for the edit form, with the ids of the courses they take."""
    rows = _rows("SELECT * FROM students WHERE id = ?", (student_id,))
    if not rows:
        return None
    student = rows[0]
    student.pop("password_hash", None)
    student["courses"] = [row["course_id"] for row in _rows(
        "SELECT course_id FROM attendance WHERE LOWER(student_username) = LOWER(?) ORDER BY course_id",
        (student["username"],))]
    return student


def _prepare_student(conn, department_id, full_name, username, password, roll_no, section, *, registration_no="",
                     father_name="", cnic="", programme="", term="", email="", cgpa="", credit_earned="",
                     credit_attempted="", credit_accepted="", courses="section", admission=True, seen=None):
    """
    Checks one new student without writing anything: against the database and, for a file of students, against `seen`
    (the sign-in values of the good rows before this one). Returns (prepared, None) or (None, problem).
    """
    username, password = _clean(username), (password or "").strip()
    fields, problem = _student_fields(full_name, roll_no, registration_no, father_name, cnic, programme, term, email,
                                      cgpa, credit_earned, credit_attempted, credit_accepted)
    problem = _first(problem, _login_name_problem(username), auth.password_problem(password),
                     _required(_clean(section), "section", 20))
    if problem:
        return None, problem
    department = conn.execute("SELECT name FROM departments WHERE id = ?", (department_id,)).fetchone()
    if department is None:
        return None, "Choose the department first."
    section_name = _section_name(conn, department_id, section)
    if section_name is None:
        return None, f"Section {_clean(section)} does not exist in this department."
    values = (username, fields["roll_no"], fields["registration_no"], fields["email"])
    taken = _student_value_taken(conn, values)
    if taken is None and seen is not None:
        taken = next((v for v in values if v and v.lower() in seen), None)
    if taken:
        return None, f"{taken} is already used by another student (as a login name, roll no, registration no or email)."
    if isinstance(courses, (list, tuple)):                  # a list of course ids is checked now; the other kinds later
        _, problem = _resolve_courses(conn, department_id, section_name, courses)
        if problem:
            return None, problem
    if seen is not None:
        seen.update(v.lower() for v in values if v)
    return {"username": username, "password": password, "fields": fields, "programme_default": department[0],
            "section": section_name, "department_id": department_id, "courses": courses, "admission": admission}, None


def _insert_student(conn, prepared: dict, password_hash: str) -> list:
    """Writes a checked student and the courses they take (decided now, from who is in the section). Returns the course ids."""
    fields = prepared["fields"]
    # decided BEFORE the student is written, so the new student does not count among "the rest of the section"
    chosen, _ = _resolve_courses(conn, prepared["department_id"], prepared["section"], prepared["courses"])
    conn.execute(
        "INSERT INTO students (username, password_hash, full_name, roll_no, registration_no, father_name, cnic, "
        "programme, term, cgpa, credit_earned, credit_attempted, credit_accepted, approved_email, section, "
        "department_id, must_change_password) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (prepared["username"], password_hash, fields["full_name"], fields["roll_no"], fields["registration_no"] or None,
         fields["father_name"] or None, fields["cnic"], fields["programme"] or prepared["programme_default"],
         fields["term"] or None, fields["cgpa"], fields["credit_earned"], fields["credit_attempted"],
         fields["credit_accepted"], fields["email"] or None, prepared["section"], prepared["department_id"],
         int(ASK_FOR_NEW_PASSWORD)))
    conn.executemany("INSERT INTO attendance (course_id, student_username, lectures_attended) VALUES (?, ?, 0)",
                     [(course_id, prepared["username"]) for course_id in chosen])
    # the fee voucher of the department's term; a newly admitted student also pays the one-time admission charges
    fees_data.create_voucher(conn, prepared["username"], prepared["department_id"], admission=prepared["admission"])
    return chosen


def create_student(department_id: int, full_name, username, password, roll_no, section, *, registration_no="",
                   father_name="", cnic="", programme="", term="", email="", cgpa="", credit_earned="",
                   credit_attempted="", credit_accepted="", courses="section", admission=True):
    """
    A new student. Only the name, login name, password, roll number and section are required.
    courses: "section" (what the rest of the section takes), "all", "none", or a list of course ids. Attendance starts at 0.
    admission: True for a newly admitted student: the first fee voucher then also has the admission charges.
    """
    try:
        with database.get_connection() as conn:
            prepared, problem = _prepare_student(
                conn, department_id, full_name, username, password, roll_no, section, registration_no=registration_no,
                father_name=father_name, cnic=cnic, programme=programme, term=term, email=email, cgpa=cgpa,
                credit_earned=credit_earned, credit_attempted=credit_attempted, credit_accepted=credit_accepted,
                courses=courses, admission=admission)
        if problem:
            return False, problem
        problem = _backup_problem()
        if problem:
            return False, problem
        password_hash = auth.hash_password(prepared["password"])
        with database.get_connection() as conn:
            chosen = _insert_student(conn, prepared, password_hash)
            fields = prepared["fields"]
            _audit(conn, "Added student", prepared["username"],
                   f"{fields['full_name']}; roll no {fields['roll_no']}; section {prepared['section']}; {len(chosen)} course(s)")
        return True, (f"{fields['full_name']} can now sign in as {prepared['username']}"
                      + (f" and takes {len(chosen)} course(s)." if chosen else "; no course yet."))
    except sqlite3.Error as e:
        print(f"Failed to create the student: {e}")
        return False, "Could not save. Please try again."


def update_student(student_id: int, full_name, section, roll_no, *, registration_no="", father_name="", cnic="",
                   programme="", term="", email="", cgpa="", credit_earned="", credit_attempted="", credit_accepted="",
                   new_password="", courses=None, delete_attendance=False):
    """
    Changes a student's details, section, password (when one is given) and the courses they take (a list of course ids;
    None leaves them alone). Taking a course away deletes the attendance recorded in it, which needs delete_attendance=True
    when there is any. The login name never changes. Returns (ok, message).
    """
    new_password = (new_password or "").strip()
    fields, problem = _student_fields(full_name, roll_no, registration_no, father_name, cnic, programme, term, email,
                                      cgpa, credit_earned, credit_attempted, credit_accepted)
    problem = _first(problem, _required(_clean(section), "section", 20))
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT username, department_id FROM students WHERE id = ?", (student_id,)).fetchone()
            if row is None:
                return False, "Student not found."
            username, department_id = row
            section_name = _section_name(conn, department_id, section)
            if section_name is None:
                return False, f"Section {_clean(section)} does not exist in this department."
            taken = _student_value_taken(conn, (fields["roll_no"], fields["registration_no"], fields["email"]), skip_id=student_id)
            if taken:
                return False, f"{taken} is already used by another student (as a login name, roll no, registration no or email)."
            to_add, to_remove, with_attendance = [], [], []
            if courses is not None:
                wanted, problem = _resolve_courses(conn, department_id, section_name, list(courses))
                if problem:
                    return False, problem
                enrolled = {r[0]: r[1] for r in conn.execute(
                    "SELECT course_id, lectures_attended FROM attendance WHERE LOWER(student_username) = LOWER(?)", (username,))}
                to_add = [c for c in wanted if c not in enrolled]
                to_remove = [c for c in enrolled if c not in wanted]
                with_attendance = [c for c in to_remove if enrolled[c] > 0]
                if with_attendance and not delete_attendance:
                    return False, (f"{', '.join(with_attendance)} has attendance recorded for this student. Tick "
                                   f"\"Also delete the attendance recorded in courses I remove\" to take it away.")
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute(
                "UPDATE students SET full_name = ?, roll_no = ?, registration_no = ?, father_name = ?, cnic = ?, "
                "programme = ?, term = ?, cgpa = ?, credit_earned = ?, credit_attempted = ?, credit_accepted = ?, "
                "approved_email = ?, section = ? WHERE id = ?",
                (fields["full_name"], fields["roll_no"], fields["registration_no"] or None, fields["father_name"] or None,
                 fields["cnic"], fields["programme"] or None, fields["term"] or None, fields["cgpa"], fields["credit_earned"],
                 fields["credit_attempted"], fields["credit_accepted"], fields["email"] or None, section_name, student_id))
            conn.executemany("INSERT INTO attendance (course_id, student_username, lectures_attended) VALUES (?, ?, 0)",
                             [(course_id, username) for course_id in to_add])
            for course_id in to_remove:
                conn.execute("DELETE FROM attendance WHERE course_id = ? AND LOWER(student_username) = LOWER(?)", (course_id, username))
                conn.execute("DELETE FROM attendance_log WHERE course_id = ? AND LOWER(student_username) = LOWER(?)", (course_id, username))
            if new_password:
                auth._set_password(conn, "Student", username, new_password, must_change=ASK_FOR_NEW_PASSWORD)
                auth._clear_failures(conn, "Student", username)
            details = ["details changed"]
            if new_password:
                details.append("new password set")
            if to_add or to_remove:
                details.append(f"courses +{len(to_add)} -{len(to_remove)}")
            _audit(conn, "Changed student", username, "; ".join(details))
        return True, (f"Saved. {fields['full_name']} signs in as {username}"
                      + (" with the new password." if new_password else "."))
    except sqlite3.Error as e:
        print(f"Failed to update the student: {e}")
        return False, "Could not save. Please try again."


# ------------------------------------------------------- turning accounts off and on

_ACCOUNT_TABLES = {"HOD": "hod", "Teacher": "teachers", "Student": "students"}


def set_account_active(role: str, account_id: int, active: bool):
    """
    Turns a HOD, teacher or student off (they cannot sign in and drop out of the attendance lists and counts) or on again.
    Nothing is deleted, so turning an account on again gives everything back. A teacher who still teaches a course cannot
    be turned off: the course must be given to someone else first. Returns (ok, message).
    """
    table = _ACCOUNT_TABLES.get(role)
    if table is None:
        return False, "Unknown kind of account."
    active = bool(active)
    try:
        with database.get_connection() as conn:
            row = conn.execute(f"SELECT username, full_name, active FROM {table} WHERE id = ?", (account_id,)).fetchone()
            if row is None:
                return False, "Account not found."
            username, name, current = row
            if bool(current) == active:
                return True, f"{name} is already turned {'on' if active else 'off'}."
            if role == "Teacher" and not active:
                courses = conn.execute("SELECT COUNT(*) FROM courses WHERE teacher_username = ?", (username,)).fetchone()[0]
                if courses:
                    return False, (f"{name} still teaches {courses} course(s). Give them to another teacher first "
                                   f"(Courses page), then turn this account off.")
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute(f"UPDATE {table} SET active = ? WHERE id = ?", (1 if active else 0, account_id))
            _audit(conn, "Turned on" if active else "Turned off", username, role)
        return True, (f"{name} is turned on and can sign in again." if active
                      else f"{name} is turned off: no more sign-in, and left out of the attendance lists.")
    except sqlite3.Error as e:
        print(f"Failed to change the account: {e}")
        return False, "Could not save. Please try again."

def recent_activity(limit: int = 10):
    """The newest lines of the activity log (everybody's changes), for the admin Home page."""
    return _rows("SELECT at, actor, role, action, target, details FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


def turned_off_count() -> int:
    """How many HOD, teacher and student accounts are turned off."""
    total = 0
    for table in ("hod", "teachers", "students"):
        rows = _rows(f"SELECT COUNT(*) AS n FROM {table} WHERE active = 0")
        total += rows[0]["n"] if rows else 0
    return total

# ------------------------------------------------------------ removing for good

def _remove_login_traces(conn, role: str, username: str):
    """Forgets the sign-in counters, reset codes and read-marks of a removed account."""
    key = username.strip().lower()[:64]
    conn.execute("DELETE FROM login_attempts WHERE role = ? AND username = ?", (role, key))
    conn.execute("DELETE FROM password_resets WHERE role = ? AND username = ?", (role, key))
    conn.execute("DELETE FROM notification_reads WHERE role = ? AND username = ?", (role, key))


def delete_student(student_id: int):
    """Removes a student for good, with their attendance, results, degrees, reports and coursework uploads."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT username, full_name FROM students WHERE id = ?", (student_id,)).fetchone()
            if row is None:
                return False, "Student not found."
            username, name = row
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            for table in ("attendance", "attendance_log", "results", "degrees", "problem_reports", "submissions"):
                conn.execute(f"DELETE FROM {table} WHERE LOWER(student_username) = LOWER(?)", (username,))
            fees_data.delete_student_fees(conn, username)
            _remove_login_traces(conn, "Student", username)
            conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
            _audit(conn, "Removed student", username, name)
        return True, f"{name} was removed."
    except sqlite3.Error as e:
        print(f"Failed to remove the student: {e}")
        return False, "Could not remove. Please try again."


def delete_teacher(teacher_id: int):
    """Removes a teacher who teaches no course. Returns (ok, message)."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT username, full_name FROM teachers WHERE id = ?", (teacher_id,)).fetchone()
            if row is None:
                return False, "Teacher not found."
            username, name = row
            courses = conn.execute("SELECT COUNT(*) FROM courses WHERE LOWER(teacher_username) = LOWER(?)",
                                   (username,)).fetchone()[0]
            if courses:
                return False, (f"{name} still teaches {courses} course(s). Give them to another teacher first "
                               f"(Courses page), then remove this teacher.")
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            _remove_login_traces(conn, "Teacher", username)
            conn.execute("DELETE FROM teachers WHERE id = ?", (teacher_id,))
            _audit(conn, "Removed teacher", username, name)
        return True, f"{name} was removed."
    except sqlite3.Error as e:
        print(f"Failed to remove the teacher: {e}")
        return False, "Could not remove. Please try again."


def delete_course(course_id: str):
    """
    Removes a course for good: its lab, its attendance (and day-by-day records), timetable classes, outline and coursework.
    A lab on its own: only the lab and its timetable classes go (a lab's attendance counts in its course).
    """
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT course_name FROM courses WHERE course_id = ?", (course_id,)).fetchone()
            if row is None:
                return False, "Course not found."
            name = row[0]
            lab = _is_lab_course(course_id, name)
        problem = _backup_problem()
        if problem:
            return False, problem
        ids = (course_id,) if lab else (course_id, f"{course_id}-L")
        marks = ", ".join("?" for _ in ids)
        with database.get_connection() as conn:
            conn.execute(f"DELETE FROM submissions WHERE task_id IN (SELECT id FROM tasks WHERE course_id IN ({marks}))", ids)
            conn.execute(f"DELETE FROM tasks WHERE course_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM timetable WHERE course_id IN ({marks})", ids)
            if not lab:
                conn.execute("DELETE FROM attendance_log WHERE course_id = ?", (course_id,))
                conn.execute("DELETE FROM attendance WHERE course_id = ?", (course_id,))
                conn.execute("DELETE FROM faculty_attendance WHERE course_id = ?", (course_id,))
            conn.execute(f"DELETE FROM course_content WHERE course_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM courses WHERE course_id IN ({marks})", ids)
            _audit(conn, "Removed lab" if lab else "Removed course", course_id, name)
        return True, f"{name} ({course_id}) was removed."
    except sqlite3.Error as e:
        print(f"Failed to remove the course: {e}")
        return False, "Could not remove. Please try again."


def delete_department(department_id: int):
    """Removes a department that has no teacher, student or course, with its HOD, sections and announcements."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT name FROM departments WHERE id = ?", (department_id,)).fetchone()
            if row is None:
                return False, "Department not found."
            name = row[0]
            left = []
            for table, word in (("teachers", "teacher(s)"), ("students", "student(s)"), ("courses", "course(s)")):
                count = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE department_id = ?", (department_id,)).fetchone()[0]
                if count:
                    left.append(f"{count} {word}")
            if left:
                return False, f"{name} still has {', '.join(left)}. Remove them first."
            hods = [r[0] for r in conn.execute("SELECT username FROM hod WHERE department_id = ?", (department_id,))]
        problem = _backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("DELETE FROM notification_reads WHERE announcement_id IN "
                         "(SELECT id FROM announcements WHERE department_id = ?)", (department_id,))
            for table in ("announcements", "problem_reports", "timetable", "sections", "hod"):
                conn.execute(f"DELETE FROM {table} WHERE department_id = ?", (department_id,))
            for username in hods:
                _remove_login_traces(conn, "HOD", username)
            conn.execute("DELETE FROM departments WHERE id = ?", (department_id,))
            _audit(conn, "Removed department", name, f"HOD: {', '.join(hods) or 'none'}")
        return True, f"Department {name} was removed."
    except sqlite3.Error as e:
        print(f"Failed to remove the department: {e}")
        return False, "Could not remove. Please try again."
