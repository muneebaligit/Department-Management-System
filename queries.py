"""
queries.py
Shared database queries used across the HOD, Teacher and Student
dashboards — kept in one place so each dashboard file doesn't repeat
its own SQL. Functions that change data check the caller's role here,
not only in the UI.
"""

import re
import sqlite3
from datetime import datetime, timedelta
from constants import DAY_ORDER, START_TIMES, END_TIMES, PRAYER_START, pk_now, parse_time
from database import get_connection

# Labs have no attendance of their own: a lab has the same syllabus and attendance as its subject, only the
# teacher differs. Use this on a query that has the courses table as `c`.
NOT_LAB = ("c.course_name NOT GLOB '*Lab' AND c.course_name NOT GLOB '*Lab)' "
           "AND c.course_id NOT GLOB '*-L'")

def theory_id(course_id: str) -> str:
    """The course whose attendance a course id counts in: a lab (CS2124-L) counts in its theory course (CS2124)."""
    return course_id[:-2] if course_id.endswith("-L") else course_id


# The courses whose attendance a teacher looks after (needs the username twice): the course they take, and the
# theory course of every lab they take. A lab has the same attendance as its subject, only the teacher differs.
_OWN_ATTENDANCE_COURSES = """(
    SELECT course_id FROM courses WHERE LOWER(teacher_username) = LOWER(?) AND course_id NOT GLOB '*-L'
    UNION
    SELECT SUBSTR(course_id, 1, LENGTH(course_id) - 2) FROM courses
    WHERE LOWER(teacher_username) = LOWER(?) AND course_id LIKE '%-L'
)"""


def _fetch(sql: str, params=(), one: bool = False, what: str = "data"):
    """
    Runs one SELECT. Returns a list of dicts (one=True: a single dict, or None when nothing matched).
    A database error is printed and counts as "nothing found", so a page never crashes on it.
    """
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
    except sqlite3.Error as e:
        print(f"Failed to fetch {what}: {e}")
        rows = []
    if one:
        return rows[0] if rows else None
    return rows


def percent(attended, total) -> float:
    """A student's attendance in one course, in percent (0 while no lecture has been held). The only place it is worked out."""
    return attended / total * 100 if total and total > 0 else 0.0


def is_lab(course_name: str) -> bool:
    name = (course_name or "").strip()
    return name.endswith("Lab") or name.endswith("Lab)")


def get_student_attendance(username: str):
    """Returns this student's attendance per course: course_name, teacher_name, lectures_attended, total_lectures, attendance_percent."""
    rows = _fetch("""
        SELECT a.course_id, c.course_name, t.full_name AS teacher_name, a.lectures_attended, c.total_lectures
        FROM attendance a
        JOIN courses c ON a.course_id = c.course_id
        JOIN teachers t ON c.teacher_username = t.username
        WHERE LOWER(a.student_username) = LOWER(?)
        ORDER BY c.course_name
    """, (username,), what="attendance")
    for row in rows:
        row["attendance_percent"] = percent(row["lectures_attended"], row["total_lectures"])
    return rows


def get_student_profile(username: str):
    """Returns the student's profile row (personal + academic info) as a dict, or None."""
    return _fetch(f"SELECT {_PROFILE_COLUMNS} FROM students WHERE LOWER(username) = LOWER(?)",
                  (username,), one=True, what="the student profile")


def submit_problem_report(username: str, message: str) -> bool:
    """Logs a student's reported problem. Status defaults to 'Open'."""
    message = message.strip()
    if not message:
        return False

    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO problem_reports (student_username, message, submitted_at, status, department_id)
                VALUES (?, ?, ?, 'Open', (SELECT department_id FROM students WHERE LOWER(username) = LOWER(?)))
            """, (username, message, pk_now().strftime("%Y-%m-%d %H:%M"), username))
        return True
    except sqlite3.Error as e:
        print(f"Failed to submit problem report: {e}")
        return False


def get_problem_reports(username: str):
    """Returns this student's own submitted problem reports, newest first."""
    return _fetch("""
        SELECT message, submitted_at, status
        FROM problem_reports
        WHERE LOWER(student_username) = LOWER(?)
        ORDER BY submitted_at DESC
    """, (username,), what="problem reports")


def get_announcements(department_id, limit: int = 10):
    """Returns the most recent announcements of one department, newest first."""
    return _fetch("""
        SELECT id, message, posted_by, posted_at
        FROM announcements
        WHERE department_id = ?
        ORDER BY posted_at DESC
        LIMIT ?
    """, (department_id, limit), what="announcements")


def get_courses_with_content(department_id):
    """
    Returns the department's subjects (not Lab rows) with teacher, outline and detail, for the Courses section.
    A subject whose outline and detail have not been added yet is listed too (they are empty text).
    """
    return _fetch(f"""
        SELECT c.course_id, c.course_name, t.full_name AS teacher_name,
               COALESCE(cc.outline, '') AS outline, COALESCE(cc.detail, '') AS detail
        FROM courses c
        JOIN teachers t ON c.teacher_username = t.username
        LEFT JOIN course_content cc ON cc.course_id = c.course_id
        WHERE c.department_id = ? AND {NOT_LAB}
        ORDER BY c.course_name
    """, (department_id,), what="course content")


def get_timetable(department_id, section=None):
    """
    Returns the weekly schedule of one department, ordered Monday→Friday then by actual start time.
    section="A" (any section of the department): that section's timetable only. None: every section (HOD and teachers).
    """
    day_order = {day: number for number, day in enumerate(DAY_ORDER, start=1)}

    def time_key(time_str: str):
        try:
            return parse_time(time_str)
        except ValueError:
            return datetime.min  # unparseable times sort first rather than crash

    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            sql = ("SELECT day, start_time, end_time, subject, teacher_name, room, course_id, section "
                   "FROM timetable WHERE department_id = ?")
            if section:
                cursor.execute(sql + " AND section = ?", (department_id, section))
            else:
                cursor.execute(sql, (department_id,))
            rows = [dict(row) for row in cursor.fetchall()]
            rows.sort(key=lambda r: (day_order.get(r["day"], 99), time_key(r["start_time"]), r["section"]))
            return rows
    except sqlite3.Error as e:
        print(f"Failed to fetch timetable: {e}")
        return []


def _natural(name: str):
    """Sort key that puts section 2 before section 10 and A before B."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


_ACCOUNT_TABLES = {"HOD": "hod", "Teacher": "teachers", "Student": "students"}


def account_flags(user: dict):
    """
    (active, must_change_password) of the signed-in account, read fresh at every click: the admin may have turned it off, or
    set a new password for it, since the person signed in.
    """
    table = _ACCOUNT_TABLES.get(user.get("role"))
    if table is None or user.get("id") is None:
        return True, False
    try:
        with get_connection() as conn:
            row = conn.execute(f"SELECT active, must_change_password FROM {table} WHERE id = ?", (user["id"],)).fetchone()
        return (bool(row[0]), bool(row[1])) if row else (False, False)      # a removed account is signed out too
    except sqlite3.Error as e:
        print(f"Failed to check the account: {e}")
        return True, False


def is_account_active(user: dict) -> bool:
    """False when the signed-in account has been turned off (or removed) since the person signed in."""
    return account_flags(user)[0]


def get_sections(department_id):
    """The names of the department's sections (A, B, ... or 1, 2, ...), in natural order."""
    rows = _fetch("SELECT name FROM sections WHERE department_id = ?", (department_id,), what="sections")
    return sorted((row["name"] for row in rows), key=_natural)


def post_announcement(user: dict, message: str):
    """Adds a new announcement to the HOD's own department. HOD only. Returns (ok, message)."""
    if user.get("role") != "HOD":
        return False, "Only the HOD can post announcements."
    if user.get("department_id") is None:
        return False, "Your account is not linked to a department."
    message = message.strip()
    if not message:
        return False, "Please write the announcement first."

    try:
        with get_connection() as conn:
            conn.execute("""
                INSERT INTO announcements (message, posted_by, posted_at, department_id)
                VALUES (?, ?, ?, ?)
            """, (message, user.get("full_name") or user["username"], pk_now().strftime("%Y-%m-%d %H:%M"),
                  user["department_id"]))
        return True, "Announcement posted."
    except sqlite3.Error as e:
        print(f"Failed to post announcement: {e}")
        return False, "Could not post — please try again."


def delete_announcement(user: dict, announcement_id: int):
    """Removes an announcement of the HOD's own department. HOD only. True when it was removed."""
    if user.get("role") != "HOD":
        return False
    try:
        with get_connection() as conn:
            deleted = conn.execute("DELETE FROM announcements WHERE id = ? AND department_id = ?",
                                   (announcement_id, user.get("department_id"))).rowcount
            if deleted:
                conn.execute("DELETE FROM notification_reads WHERE announcement_id = ?", (announcement_id,))
        return deleted > 0
    except sqlite3.Error as e:
        print(f"Failed to delete announcement: {e}")
        return False


def get_teacher_courses(username: str, with_labs: bool = False):
    """
    Each: course_id, course_name, total_lectures, lectures_held.
    with_labs=False (the default): the courses whose attendance this teacher looks after: the course they take,
    and the theory course of every lab they take (a lab's attendance counts in its theory course).
    with_labs=True: the course rows they teach themselves, labs included (the timetable needs them).
    """
    if with_labs:
        return _fetch("""
            SELECT c.course_id, c.course_name, c.total_lectures, c.lectures_held
            FROM courses c WHERE LOWER(c.teacher_username) = LOWER(?) ORDER BY c.course_name
        """, (username,), what="teacher courses")
    return _fetch(f"""
        SELECT c.course_id, c.course_name, c.total_lectures, c.lectures_held
        FROM courses c WHERE c.course_id IN {_OWN_ATTENDANCE_COURSES} ORDER BY c.course_name
    """, (username, username), what="teacher courses")


def get_course_attendance(course_id: str):
    """Every enrolled student's attendance in one course, ordered by section and roll no."""
    rows = _fetch("""
        SELECT a.student_username, s.full_name, s.roll_no, s.section,
               COALESCE(s.registration_no, s.roll_no) AS reg_no,
               a.lectures_attended, c.total_lectures
        FROM attendance a
        JOIN courses c ON c.course_id = a.course_id
        JOIN students s ON LOWER(s.username) = LOWER(a.student_username) AND s.active = 1
        WHERE a.course_id = ?
        ORDER BY s.section, s.roll_no
    """, (course_id,), what="course attendance")
    for row in rows:
        row["attendance_percent"] = percent(row["lectures_attended"], row["total_lectures"])
    return rows


def update_course_attendance(user: dict, course_id: str, total_lectures: int, attended: dict):
    """
    Saves the course's total lectures so far and lectures attended (per student, {username: count}),
    (a percentage is always worked out from these numbers). Allowed for the HOD of the course's department,
    or for a teacher who takes the course or its lab. Returns (ok, message).
    """
    if total_lectures < 0:
        return False, "Total lectures cannot be negative."
    for username, count in attended.items():
        if count < 0 or count > total_lectures:
            return False, f"Lectures attended must be between 0 and {total_lectures} (check {username})."

    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT department_id FROM courses WHERE course_id = ?", (course_id,))
            course = cursor.fetchone()
            if course is None:
                return False, "Course not found."
            if user.get("role") == "HOD":
                if course[0] is None or course[0] != user.get("department_id"):    # only the HOD's own department
                    return False, "You are not allowed to edit this course."
            elif not _teaches(cursor, user, course_id):
                return False, "You are not allowed to edit this course."

            cursor.execute("SELECT total_lectures FROM courses WHERE course_id = ?", (course_id,))
            old_total = cursor.fetchone()[0]
            cursor.execute("SELECT LOWER(student_username), lectures_attended FROM attendance WHERE course_id = ?",
                           (course_id,))
            before = dict(cursor.fetchall())

            cursor.execute("UPDATE courses SET total_lectures = ?, lectures_held = MIN(lectures_held, ?) "
                           "WHERE course_id = ?", (total_lectures, total_lectures, course_id))
            changes = []
            for username, count in attended.items():
                cursor.execute("UPDATE attendance SET lectures_attended = ? "
                               "WHERE course_id = ? AND LOWER(student_username) = LOWER(?)", (count, course_id, username))
                if before.get(username.lower()) != count:
                    changes.append(f"{username}: {before.get(username.lower())} to {count}")

            if old_total != total_lectures:
                _log(cursor, user, "Total lectures", course_id, f"{old_total} to {total_lectures}")
            if changes:
                _log(cursor, user, "Student attendance", course_id, "; ".join(changes))
        return True, "Attendance saved."
    except sqlite3.Error as e:
        print(f"Failed to update attendance: {e}")
        return False, "Could not save — please try again."


def get_all_courses(department_id, with_labs: bool = False):
    """Every course of one department with its teacher. Labs are left out unless with_labs=True (the timetable editor needs them)."""
    return _fetch(f"""
        SELECT c.course_id, c.course_name, c.total_lectures, c.lectures_held, t.full_name AS teacher_name
        FROM courses c
        JOIN teachers t ON c.teacher_username = t.username
        WHERE c.department_id = ? {"" if with_labs else "AND " + NOT_LAB}
        ORDER BY c.course_name
    """, (department_id,), what="courses")


def get_department_stats(department_id):
    """Head counts of one department for the HOD home page."""
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            counts = {}
            for key, table in (("students", "students"), ("teachers", "teachers"), ("courses", "courses")):
                only_on = "" if table == "courses" else " AND active = 1"          # a turned-off person is not counted
                cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE department_id = ?{only_on}", (department_id,))
                counts[key] = cursor.fetchone()[0]
            cursor.execute("""
                SELECT sec.name, COUNT(s.id)
                FROM sections sec
                LEFT JOIN students s ON s.department_id = sec.department_id AND s.section = sec.name AND s.active = 1
                WHERE sec.department_id = ?
                GROUP BY sec.name
            """, (department_id,))
            counts["sections"] = dict(sorted(cursor.fetchall(), key=lambda row: _natural(row[0])))   # e.g. {"A": 4, "B": 3}
            return counts
    except sqlite3.Error as e:
        print(f"Failed to fetch department stats: {e}")
        return {"students": 0, "teachers": 0, "courses": 0, "sections": {}}


def replace_timetable(user: dict, rows: list, section: str):
    """
    Saves the whole weekly timetable of one section of the HOD's department (HOD only). Each row: day, start_time,
    end_time, subject, teacher_name, room, course_id. Blank subject/teacher are filled from the
    chosen course. Rejects overlapping classes, classes running through the prayer break, and a
    teacher who would be in two sections at the same time. Returns (ok, message).
    Nothing is changed unless every row is valid.
    """
    if user.get("role") != "HOD":
        return False, "Only the HOD can change the timetable."
    department_id = user.get("department_id")
    if department_id is None:
        return False, "Your account is not linked to a department."
    if not rows:
        return False, "The timetable cannot be empty."

    prayer = parse_time(PRAYER_START)

    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM sections WHERE department_id = ? AND name = ?", (department_id, section))
            if cursor.fetchone() is None:
                return False, f"Section {section} is not a section of your department."
            cursor.execute("""
                SELECT c.course_id, c.course_name, t.full_name
                FROM courses c JOIN teachers t ON c.teacher_username = t.username
                WHERE c.department_id = ?
            """, (department_id,))
            courses = {cid: (name, teacher) for cid, name, teacher in cursor.fetchall()}

            clean = []
            for n, r in enumerate(rows, start=1):
                where = f"Row {n}"
                if r["day"] not in DAY_ORDER:
                    return False, f"{where}: choose a day."
                if r["start_time"] not in START_TIMES or r["end_time"] not in END_TIMES:
                    return False, f"{where}: choose the start and end time from the lists."
                start, end = parse_time(r["start_time"]), parse_time(r["end_time"])
                if end <= start:
                    return False, f"{where}: the class must end after it starts."
                if start < prayer < end:
                    return False, f"{where}: a class cannot run through the prayer break."

                course_id = r.get("course_id") or None
                if course_id and course_id not in courses:
                    return False, f"{where}: unknown course."
                subject = r.get("subject") or (courses[course_id][0] if course_id else "")
                teacher = r.get("teacher_name") or (courses[course_id][1] if course_id else "")
                if not subject or not teacher:
                    return False, f"{where}: fill in the subject and teacher, or pick a course."

                clean.append((r["day"], r["start_time"], r["end_time"], subject, teacher,
                              r.get("room") or "", course_id, start, end))

            for day in DAY_ORDER:
                day_rows = sorted((c for c in clean if c[0] == day), key=lambda c: c[7])
                for first, second in zip(day_rows, day_rows[1:]):
                    if second[7] < first[8]:
                        return False, f"{day}: '{first[3]}' and '{second[3]}' overlap."

            # the same teacher cannot teach two sections of the department at the same time
            cursor.execute(
                "SELECT day, start_time, end_time, teacher_name, section FROM timetable "
                "WHERE section != ? AND department_id = ?",
                (section, department_id))
            others = cursor.fetchall()
            for c in clean:
                for day, o_start, o_end, o_teacher, o_section in others:
                    if (day == c[0] and o_teacher.strip().lower() == c[4].strip().lower()
                            and c[7] < parse_time(o_end) and parse_time(o_start) < c[8]):
                        return False, (f"{c[0]}: {c[4]} is already teaching Section {o_section} "
                                       f"at {o_start} – {o_end}.")

            cursor.execute("DELETE FROM timetable WHERE section = ? AND department_id = ?", (section, department_id))
            cursor.executemany("""
                INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, section,
                                       department_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [c[:7] + (section, department_id) for c in clean])
        return True, f"Timetable of Section {section} saved ({len(clean)} classes)."
    except sqlite3.Error as e:
        print(f"Failed to save timetable: {e}")
        return False, "Could not save — please try again."


# ------------------------------------------------------------ activity log

def _log(cursor, user: dict, action: str, target: str, details: str):
    """Adds one line to the activity log (inside the caller's transaction)."""
    cursor.execute(
        "INSERT INTO audit_log (at, actor, role, action, target, details) VALUES (?, ?, ?, ?, ?, ?)",
        (pk_now().strftime("%Y-%m-%d %H:%M"), user.get("full_name") or user.get("username") or "?",
         user.get("role") or "?", action, target, details),
    )


def get_audit_log(department_id, target=None, limit=50):
    """Newest first, only the changes to this department's courses. target = a course id to see only that course's changes."""
    where, args = "WHERE target IN (SELECT course_id FROM courses WHERE department_id = ?)", (department_id,)
    if target:
        where, args = where + " AND target = ?", args + (target,)
    return _fetch(f"SELECT at, actor, role, action, target, details FROM audit_log {where} ORDER BY id DESC LIMIT ?",
                  args + (limit,), what="the activity log")


# ---------------------------------------------------------------- HOD views

def get_all_attendance(department_id, course_ids=None):
    """
    Attendance records of one department: one row per student per course (HOD monitoring).
    course_ids limits the rows to those courses (a teacher asks for their own), None means every course of the department.
    """
    if course_ids is not None and not course_ids:
        return []
    marks = ",".join("?" for _ in course_ids or ())
    extra = f"AND c.course_id IN ({marks})" if course_ids else ""
    return _fetch(f"""
        SELECT c.course_id, c.course_name, t.full_name AS teacher_name, c.total_lectures, c.credit_hours,
               s.username AS student_username, s.full_name AS student_name, s.roll_no, s.section,
               COALESCE(s.registration_no, s.roll_no) AS reg_no,
               a.lectures_attended
        FROM attendance a
        JOIN courses c ON c.course_id = a.course_id
        JOIN teachers t ON c.teacher_username = t.username
        JOIN students s ON LOWER(s.username) = LOWER(a.student_username) AND s.active = 1
        WHERE c.department_id = ? {extra}
        ORDER BY c.course_name, s.roll_no
    """, (department_id,) + tuple(course_ids or ()), what="department attendance")


def get_all_problem_reports(department_id):
    """Every problem a student of this department reported, newest first, with the student's name and roll no (HOD only page)."""
    return _fetch("""
        SELECT r.id, r.message, r.submitted_at, r.status,
               COALESCE(s.full_name, r.student_username) AS student_name, s.roll_no
        FROM problem_reports r
        LEFT JOIN students s ON LOWER(s.username) = LOWER(r.student_username)
        WHERE r.department_id = ?
        ORDER BY r.submitted_at DESC, r.id DESC
    """, (department_id,), what="problem reports")


def set_problem_report_status(user: dict, report_id: int, status: str):
    """Marks a problem report of the HOD's own department 'Open' or 'Resolved'. HOD only. Returns True if it was saved."""
    if user.get("role") != "HOD" or status not in ("Open", "Resolved"):
        return False
    try:
        with get_connection() as conn:
            changed = conn.execute("UPDATE problem_reports SET status = ? WHERE id = ? AND department_id = ?",
                                   (status, report_id, user.get("department_id"))).rowcount
        return changed > 0
    except sqlite3.Error as e:
        print(f"Failed to update problem report: {e}")
        return False


# --------------------------------------------------------- faculty attendance

def mark_faculty_attendance(user: dict, now=None):
    """
    A teacher's own attendance, marked automatically whenever they open their dashboard.

    On a day when one of the teacher's courses is on the timetable, the teacher is marked present
    for it (a row in faculty_attendance, once per day) and that day's lectures are counted as held
    (courses.lectures_held). If both sections have the course, the larger of the two counts is used.
    Held can never go above the course's total lectures, so a lecture that is not in the total yet
    is credited the next time the dashboard is opened (for example right after the teacher has
    updated the total). Returns how many lectures were newly counted as held.
    """
    if user.get("role") != "Teacher":
        return 0

    now = now or pk_now()
    weekday, today = now.strftime("%A"), now.strftime("%Y-%m-%d")
    counted = 0
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT c.course_id, c.total_lectures, c.lectures_held FROM courses c "
                f"WHERE LOWER(c.teacher_username) = LOWER(?) AND {NOT_LAB}",
                (user.get("username", ""),))
            for course_id, total, held in cursor.fetchall():
                scheduled = _lectures_scheduled(cursor, course_id, weekday)
                if scheduled == 0:
                    continue  # no class today: nothing to mark

                cursor.execute("SELECT lectures FROM faculty_attendance WHERE course_id = ? AND lecture_date = ?",
                               (course_id, today))
                row = cursor.fetchone()
                credited = row[0] if row else 0
                add = max(0, min(scheduled - credited, total - held))

                if row is None:
                    cursor.execute("INSERT INTO faculty_attendance (course_id, lecture_date, lectures) VALUES (?, ?, ?)",
                                   (course_id, today, add))
                elif add > 0:
                    cursor.execute("UPDATE faculty_attendance SET lectures = lectures + ? "
                                   "WHERE course_id = ? AND lecture_date = ?", (add, course_id, today))
                if add > 0:
                    cursor.execute("UPDATE courses SET lectures_held = lectures_held + ? WHERE course_id = ?",
                                   (add, course_id))
                    counted += add
    except sqlite3.Error as e:
        print(f"Failed to mark faculty attendance: {e}")
    return counted


def get_faculty_marked_today(department_id, now=None):
    """Course ids of the department whose teacher has been marked present today (shown to the HOD in Today's Classes)."""
    today = (now or pk_now()).strftime("%Y-%m-%d")
    try:
        with get_connection() as conn:
            cursor = conn.execute("""
                SELECT f.course_id FROM faculty_attendance f JOIN courses c ON c.course_id = f.course_id
                WHERE f.lecture_date = ? AND c.department_id = ?
            """, (today, department_id))
            return {row[0] for row in cursor.fetchall()}
    except sqlite3.Error as e:
        print(f"Failed to read faculty attendance: {e}")
        return set()


def set_faculty_lectures(user: dict, course_id: str, lectures_held: int):
    """
    Sets how many lectures the teacher of a course has held (the teacher's own attendance).
    HOD only: a teacher can see this number but never change it. Returns (ok, message).
    """
    if user.get("role") != "HOD":
        return False, "Only the HOD can change a teacher's attendance."
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_lectures, lectures_held, department_id FROM courses WHERE course_id = ?",
                           (course_id,))
            row = cursor.fetchone()
            if row is None or row[2] is None or row[2] != user.get("department_id"):   # only the HOD's own department
                return False, "Course not found."
            total, old = row[0], row[1]
            if lectures_held < 0 or lectures_held > total:
                return False, f"Lectures held must be between 0 and {total}."
            if lectures_held != old:
                cursor.execute("UPDATE courses SET lectures_held = ? WHERE course_id = ?", (lectures_held, course_id))
                _log(cursor, user, "Faculty attendance", course_id, f"lectures held {old} to {lectures_held}")
        return True, "Faculty attendance saved."
    except sqlite3.Error as e:
        print(f"Failed to update faculty attendance: {e}")
        return False, "Could not save — please try again."


# ------------------------------------------------------ daily attendance
# The teacher marks Present / Absent for every class they have today. Saving a day writes it to
# attendance_log and updates the running numbers in `attendance` (lectures attended, percent) and in
# `courses` (total lectures, lectures held), so the student dashboard, the HOD pages and the shortage
# tables show it at once. Every change goes to the activity log (who, when, before, after).
# Only the teacher who owns the course (or the HOD) may mark it, and only on a day the course has a class;
# a day that is already marked can be edited again.

PRESENT, ABSENT = "Present", "Absent"


def _owns(cursor, user: dict, source_id: str) -> bool:
    """A teacher marks the sessions of the course they take themselves: a theory course, or a lab."""
    if user.get("role") != "Teacher":
        return False
    cursor.execute("SELECT teacher_username FROM courses WHERE course_id = ?", (source_id,))
    row = cursor.fetchone()
    return row is not None and (row[0] or "").lower() == user.get("username", "").lower()


def _teaches(cursor, user: dict, course_id: str) -> bool:
    """True if this teacher looks after the attendance of the course: they take it, or its lab."""
    if user.get("role") != "Teacher":
        return False
    username = user.get("username", "")
    cursor.execute(f"SELECT 1 WHERE ? IN {_OWN_ATTENDANCE_COURSES}", (course_id, username, username))
    return cursor.fetchone() is not None


def _lectures_scheduled(cursor, source_id: str, weekday: str) -> int:
    """How many lectures this course (theory or lab) has on that weekday (for the busier of the two sections)."""
    cursor.execute(
        "SELECT COALESCE(MAX(n), 0) FROM "
        "(SELECT COUNT(*) AS n FROM timetable WHERE course_id = ? AND day = ? GROUP BY section)",
        (source_id, weekday))
    return cursor.fetchone()[0]


def get_todays_courses(user: dict, now=None):
    """
    The teacher's own courses that have a class today, earliest first. A teacher takes a theory course or a lab and
    marks the days of that one; the attendance counts in the theory course either way.
    Each: source_id (the course they take), course_id (the theory course it counts in), course_name,
    lectures (how many lectures today), slots (section, start_time, end_time, room) and started
    (every lecture of the day has begun, so the attendance can be marked now).
    Only a teacher marks attendance, so anyone else gets nothing.
    """
    if user.get("role") != "Teacher":
        return []
    now = now or pk_now()

    def start(row):
        try:
            return parse_time(row["start_time"])
        except ValueError:
            return datetime.min

    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT c.course_id, c.course_name, t.section, t.start_time, t.end_time, t.room
                FROM courses c JOIN timetable t ON t.course_id = c.course_id
                WHERE LOWER(c.teacher_username) = LOWER(?) AND t.day = ?
            """, (user.get("username", ""), now.strftime("%A"))).fetchall()
    except sqlite3.Error as e:
        print(f"Failed to fetch today's courses: {e}")
        return []

    courses = {}
    for r in sorted(rows, key=lambda r: (start(r), r["section"])):
        item = courses.setdefault(r["course_id"], {"source_id": r["course_id"], "course_id": theory_id(r["course_id"]),
                                                   "course_name": r["course_name"], "slots": []})
        item["slots"].append({"section": r["section"], "start_time": r["start_time"],
                              "end_time": r["end_time"], "room": r["room"]})
    for item in courses.values():
        per_section = {}
        for slot in item["slots"]:
            per_section[slot["section"]] = per_section.get(slot["section"], 0) + 1
        item["lectures"] = max(per_section.values())
        last = max(start(slot) for slot in item["slots"])
        item["started"] = now.time() >= last.time()   # every lecture of the day has begun
    return list(courses.values())


def get_next_lectures(user: dict, now=None):
    """
    The coming lecture: the next class (after now) of the courses this teacher takes (labs included).
    Returns every class that begins at that moment, each: date (YYYY-MM-DD), course_name, section,
    start_time, end_time, room. Empty when the timetable has no class (and for anyone but a teacher).
    """
    if user.get("role") != "Teacher":
        return []
    now = now or pk_now()
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT c.course_name, t.day, t.section, t.start_time, t.end_time, t.room
                FROM courses c JOIN timetable t ON t.course_id = c.course_id
                WHERE LOWER(c.teacher_username) = LOWER(?)
            """, (user.get("username", ""),)).fetchall()
    except sqlite3.Error as e:
        print(f"Failed to fetch the coming lecture: {e}")
        return []

    candidates = []
    for offset in range(8):
        day = now + timedelta(days=offset)
        for r in rows:
            if r["day"] != day.strftime("%A"):
                continue
            try:
                begins = datetime.combine(day.date(), parse_time(r["start_time"]).time())
            except ValueError:
                continue
            if begins > now:
                candidates.append((begins, dict(r, date=day.strftime("%Y-%m-%d"))))
    if not candidates:
        return []
    soonest = min(c[0] for c in candidates)
    return sorted((c[1] for c in candidates if c[0] == soonest), key=lambda r: (r["course_name"], r["section"]))


def get_marking_sheet(user: dict, source_id: str, now=None):
    """
    Today's attendance sheet of one session: the course this teacher takes (source_id, a theory course or a
    lab), or None when the user does not take it. The students are those of its theory course.
      students  every enrolled student (username, full_name, reg_no, section) with today's status
                (\"Present\" / \"Absent\", or None while the session is not marked yet)
      marked    True once today has been saved; marked_by / marked_at = the latest save or edit
      lectures  how many lectures today's session counts for
    """
    now = now or pk_now()
    course_id = theory_id(source_id)
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT course_name FROM courses WHERE course_id = ?", (source_id,))
            course = cursor.fetchone()
            if course is None or not _owns(cursor, user, source_id):
                return None
            cursor.execute("""
                SELECT a.student_username AS username, s.full_name, s.section,
                       COALESCE(s.registration_no, s.roll_no) AS reg_no
                FROM attendance a JOIN students s ON LOWER(s.username) = LOWER(a.student_username) AND s.active = 1
                WHERE a.course_id = ? ORDER BY s.section, s.roll_no
            """, (course_id,))
            students = [dict(r) for r in cursor.fetchall()]
            cursor.execute("""
                SELECT LOWER(student_username) AS who, status, lectures, marked_by, marked_at
                FROM attendance_log WHERE course_id = ? AND lecture_date = ? AND source = ?
            """, (course_id, now.strftime("%Y-%m-%d"), source_id))
            log = {r["who"]: dict(r) for r in cursor.fetchall()}
            for s in students:
                s["status"] = log.get(s["username"].lower(), {}).get("status")
            if log:
                lectures = next(iter(log.values()))["lectures"]
                last = max(log.values(), key=lambda r: r["marked_at"])
            else:
                lectures = max(1, _lectures_scheduled(cursor, source_id, now.strftime("%A")))
                last = None
            return {"source_id": source_id, "course_id": course_id, "course_name": course["course_name"],
                    "date": now.strftime("%Y-%m-%d"), "lectures": lectures, "marked": bool(log), "students": students,
                    "marked_by": last["marked_by"] if last else None, "marked_at": last["marked_at"] if last else None}
    except sqlite3.Error as e:
        print(f"Failed to fetch the attendance sheet: {e}")
        return None


def get_today_status(course_id: str, now=None):
    """
    What was marked today for a course, whoever marked it: {lower-case username: "Present" / "Absent"}.
    A student who was absent in any of today's sessions (theory or lab) shows Absent.
    """
    now = now or pk_now()
    status = {}
    for row in _fetch("SELECT LOWER(student_username) AS who, status FROM attendance_log "
                      "WHERE course_id = ? AND lecture_date = ?", (course_id, now.strftime("%Y-%m-%d")),
                      what="today's attendance"):
        status[row["who"]] = ABSENT if ABSENT in (row["status"], status.get(row["who"])) else PRESENT
    return status


def save_daily_attendance(user: dict, marks: dict, now=None):
    """
    Saves today's attendance. A teacher marks the lectures of the course they take themselves:
    marks = {source_id: {student_username: "Present" / "Absent"}}, where source_id is a theory course or a lab.
    Several are saved together (all or none). Returns (ok, message). The attendance always counts in the
    theory course (a lab's counts there), so the theory days and the lab days add up to one attendance.
      - the first save of a session for the day adds its lectures to the course's total lectures
        (and, for the course's own teacher, counts the lecture as held)
      - every Present adds the session's lectures to that student's attended lectures; editing the day later
        only moves the difference, so nothing is counted twice
      - every change is written to the activity log
    """
    if user.get("role") != "Teacher":
        return False, "Only the teacher of a course marks its attendance."
    if not marks:
        return False, "Nothing to save."
    now = now or pk_now()
    date, weekday, stamp = now.strftime("%Y-%m-%d"), now.strftime("%A"), now.strftime("%Y-%m-%d %H:%M")
    who = user.get("full_name") or user.get("username") or "?"

    try:
        with get_connection() as conn:
            cursor = conn.cursor()

            # 1) check everything first: nothing is written unless every session is fine
            jobs = []
            for source_id, statuses in marks.items():
                cursor.execute("SELECT course_name FROM courses WHERE course_id = ?", (source_id,))
                source = cursor.fetchone()
                if source is None:
                    return False, "Course not found."
                name = source[0]
                if not _owns(cursor, user, source_id):
                    return False, f"You are not allowed to mark attendance for {name}."
                course_id = theory_id(source_id)
                cursor.execute("SELECT total_lectures, COALESCE(lectures_held, total_lectures) FROM courses "
                               "WHERE course_id = ?", (course_id,))
                course = cursor.fetchone()
                if course is None:
                    return False, f"{name} has no course to count its attendance in."
                total, held = course
                if not statuses or any(s not in (PRESENT, ABSENT) for s in statuses.values()):
                    return False, f"{name}: every student must be marked Present or Absent."

                cursor.execute("SELECT a.student_username, a.lectures_attended FROM attendance a "
                               "JOIN students s ON LOWER(s.username) = LOWER(a.student_username) "
                               "WHERE a.course_id = ? AND s.active = 1", (course_id,))        # turned-off students are not marked
                roster = {u.lower(): (u, attended) for u, attended in cursor.fetchall()}
                chosen = {u.lower(): s for u, s in statuses.items()}
                unknown = [u for u in chosen if u not in roster]
                if unknown:
                    return False, f"{name}: {', '.join(unknown)} is not enrolled in this course."

                cursor.execute("SELECT LOWER(student_username), status, lectures FROM attendance_log "
                               "WHERE course_id = ? AND lecture_date = ? AND source = ?", (course_id, date, source_id))
                logged = cursor.fetchall()
                before = {u: status for u, status, _ in logged}
                if logged:
                    lectures, first = logged[0][2], False
                else:
                    lectures, first = _lectures_scheduled(cursor, source_id, weekday), True
                    if lectures == 0:
                        return False, f"{name} has no class today."
                    cursor.execute("SELECT start_time FROM timetable WHERE course_id = ? AND day = ?", (source_id, weekday))
                    starts = []
                    for (text,) in cursor.fetchall():
                        try:
                            starts.append(parse_time(text).time())
                        except ValueError:
                            pass
                    if starts and now.time() < max(starts):
                        return False, f"The lecture of {name} has not started yet."
                jobs.append((source_id, course_id, name, total, held, roster, chosen, before, lectures, first))

            # 2) write
            saved, anything = [], False
            for source_id, course_id, name, total, held, roster, chosen, before, lectures, first in jobs:
                new_total = total + (lectures if first else 0)
                changes = []
                for lower, (username, attended) in roster.items():
                    old = before.get(lower)
                    new = chosen.get(lower) or old or ABSENT
                    if lower not in before:
                        cursor.execute("""
                            INSERT INTO attendance_log (course_id, lecture_date, source, student_username, status,
                                                        lectures, marked_by, marked_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (course_id, date, source_id, username, new, lectures, who, stamp))
                        changes.append((username, None, new))
                    elif old != new:
                        cursor.execute("""
                            UPDATE attendance_log SET status = ?, marked_by = ?, marked_at = ?
                            WHERE course_id = ? AND lecture_date = ? AND source = ? AND LOWER(student_username) = ?
                        """, (new, who, stamp, course_id, date, source_id, lower))
                        changes.append((username, old, new))
                    delta = lectures * ((new == PRESENT) - (old == PRESENT))
                    attended = min(max(attended + delta, 0), new_total)
                    cursor.execute("UPDATE attendance SET lectures_attended = ? "
                                   "WHERE course_id = ? AND LOWER(student_username) = ?", (attended, course_id, lower))

                if first:
                    cursor.execute("UPDATE courses SET total_lectures = ? WHERE course_id = ?", (new_total, course_id))
                    _log(cursor, user, "Total lectures", course_id, f"{total} to {new_total}")
                    if source_id == course_id:
                        # the teacher who takes the lecture is present for it (see mark_faculty_attendance)
                        cursor.execute("SELECT lectures FROM faculty_attendance WHERE course_id = ? AND lecture_date = ?",
                                       (course_id, date))
                        row = cursor.fetchone()
                        credited = row[0] if row else 0
                        add = max(0, min(lectures - credited, new_total - held))
                        if row is None:
                            cursor.execute("INSERT INTO faculty_attendance (course_id, lecture_date, lectures) "
                                           "VALUES (?, ?, ?)", (course_id, date, add))
                        elif add > 0:
                            cursor.execute("UPDATE faculty_attendance SET lectures = lectures + ? "
                                           "WHERE course_id = ? AND lecture_date = ?", (add, course_id, date))
                        if add > 0:
                            cursor.execute("UPDATE courses SET lectures_held = COALESCE(lectures_held, total_lectures) + ? "
                                           "WHERE course_id = ?", (add, course_id))
                    else:
                        # a lab taken by another teacher: the lecture was held, so held grows with the total
                        cursor.execute("UPDATE courses SET lectures_held = ? WHERE course_id = ?",
                                       (min(held + lectures, new_total), course_id))
                if changes:
                    details = "; ".join(f"{u}: {old or 'not marked'} to {new}" for u, old, new in changes)
                    session = "; lab session" if source_id != course_id else ""
                    _log(cursor, user, "Daily attendance", course_id, f"{details}; lecture date {date}{session}")
                if changes or first:
                    anything = True
                    saved.append(name)
        if not anything:
            return True, "No changes to save."
        return True, f"Attendance saved for {', '.join(saved)}."
    except sqlite3.Error as e:
        print(f"Failed to save daily attendance: {e}")
        return False, "Could not save — please try again."


# ------------------------------------------------------- student profiles
# A student's own profile. The HOD sees every student, a teacher sees only the students enrolled
# in one of their own courses (and only their attendance in those courses), a student sees only
# themselves. The checks live here, so a page cannot show a profile the caller is not allowed to see.

# columns of the students table that a profile may show (never password_hash)
_PROFILE_COLUMNS = (
    "username, full_name, roll_no, section, registration_no, father_name, cnic, programme, term, cgpa, "
    "credit_earned, credit_attempted, credit_accepted, approved_email"
)


def _scope_course_ids(cursor, user: dict):
    """Course ids whose attendance this user may see: the department's (HOD), their own (teacher), None = not allowed."""
    role = user.get("role")
    if role == "HOD":
        cursor.execute("SELECT course_id FROM courses WHERE department_id = ?", (user.get("department_id"),))
        return [row[0] for row in cursor.fetchall()]
    if role == "Teacher":
        username = user.get("username", "")
        cursor.execute(f"SELECT course_id FROM {_OWN_ATTENDANCE_COURSES}", (username, username))
        return [row[0] for row in cursor.fetchall()]
    return None


def can_view_student(user: dict, student_username: str) -> bool:
    """True if this user may open the profile of that student."""
    role = user.get("role")
    if not student_username:
        return False
    if role == "Student":
        return user.get("username", "").lower() == student_username.lower()
    if role not in ("HOD", "Teacher"):
        return False
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT department_id FROM students WHERE LOWER(username) = LOWER(?)", (student_username,))
            student = cursor.fetchone()
            if student is None:
                return False
            if role == "HOD":
                return student[0] is not None and student[0] == user.get("department_id")   # their own department only
            teacher = user.get("username", "")
            cursor.execute(f"""
                SELECT 1 FROM attendance a
                WHERE LOWER(a.student_username) = LOWER(?) AND a.course_id IN {_OWN_ATTENDANCE_COURSES} LIMIT 1
            """, (student_username, teacher, teacher))
            return cursor.fetchone() is not None
    except sqlite3.Error as e:
        print(f"Failed to check profile access: {e}")
        return False


def get_student_overview(user: dict, student_username: str):
    """
    Everything a student profile page shows, or None when this user may not see that student.
      profile     personal + academic information (a teacher gets only the basics)
      attendance  one row per course inside the user's scope: course_name, teacher_name,
                  lectures_attended, total_lectures, percent
      results     the result card rows (HOD and the student themselves only)
      degrees     the degree-verification records (HOD and the student themselves only)
    """
    if not can_view_student(user, student_username):
        return None
    role = user.get("role")
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(f"SELECT {_PROFILE_COLUMNS} FROM students WHERE LOWER(username) = LOWER(?)",
                           (student_username,))
            row = cursor.fetchone()
            if row is None:
                return None
            profile = dict(row)
            profile["reg_no"] = profile["registration_no"] or profile["roll_no"]
            if role == "Teacher":  # a teacher does not need the family / ID details
                for hidden in ("father_name", "cnic", "approved_email", "credit_earned", "credit_attempted",
                               "credit_accepted", "cgpa"):
                    profile[hidden] = None

            scope = _scope_course_ids(cursor, user)  # None for a student: all of their own courses
            cursor.execute("""
                SELECT a.course_id, c.course_name, t.full_name AS teacher_name,
                       a.lectures_attended, c.total_lectures
                FROM attendance a
                JOIN courses c ON c.course_id = a.course_id
                JOIN teachers t ON c.teacher_username = t.username
                WHERE LOWER(a.student_username) = LOWER(?)
                ORDER BY c.course_name
            """, (student_username,))
            attendance = []
            for r in cursor.fetchall():
                if scope is not None and r["course_id"] not in scope:
                    continue
                item = dict(r)
                item["percent"] = percent(item["lectures_attended"], item["total_lectures"])
                attendance.append(item)

            results, degrees = [], []
            if role in ("HOD", "Student"):
                cursor.execute("""
                    SELECT term, course_code, course_title, teacher_name, course_credits,
                           mid_term, sessional, final_marks, total_marks, grade, points
                    FROM results WHERE LOWER(student_username) = LOWER(?) ORDER BY term, course_code
                """, (student_username,))
                results = [dict(r) for r in cursor.fetchall()]
                cursor.execute("""
                    SELECT degree_level, degree_name, verification_status, remarks
                    FROM degrees WHERE LOWER(student_username) = LOWER(?)
                """, (student_username,))
                degrees = [dict(r) for r in cursor.fetchall()]

            return {"profile": profile, "attendance": attendance, "results": results, "degrees": degrees}
    except sqlite3.Error as e:
        print(f"Failed to fetch student overview: {e}")
        return None


# ------------------------------------------------------ unread notifications
# Announcements go to every teacher and student (the HOD posts them and has no Notifications page).
# An announcement is unread for a user until they open the Notifications page: that writes one row
# per announcement into notification_reads.

def _reader(user: dict):
    """(role, lower-case username) of someone who receives announcements, else None."""
    if user.get("role") in ("Student", "Teacher") and user.get("username"):
        return user["role"], user["username"].lower()
    return None


def get_unread_announcement_ids(user: dict):
    """Ids of the announcements of the user's own department that the user has not opened yet (empty for the HOD)."""
    reader = _reader(user)
    if reader is None:
        return set()
    try:
        with get_connection() as conn:
            cursor = conn.execute("""
                SELECT a.id FROM announcements a
                WHERE a.department_id = ? AND NOT EXISTS (
                    SELECT 1 FROM notification_reads r
                    WHERE r.announcement_id = a.id AND r.role = ? AND r.username = ?
                )
            """, (user.get("department_id"),) + reader)
            return {row[0] for row in cursor.fetchall()}
    except sqlite3.Error as e:
        print(f"Failed to read unread notifications: {e}")
        return set()


def get_unread_count(user: dict) -> int:
    """How many announcements this user has not opened yet (the number on the badge)."""
    return len(get_unread_announcement_ids(user))


def mark_announcements_read(user: dict) -> int:
    """Marks every announcement as read for this user. Returns how many were unread before."""
    reader = _reader(user)
    if reader is None:
        return 0
    try:
        with get_connection() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO notification_reads (role, username, announcement_id, read_at) "
                "SELECT ?, ?, id, ? FROM announcements WHERE department_id = ?",
                reader + (pk_now().strftime("%Y-%m-%d %H:%M"), user.get("department_id")))
            return cursor.rowcount
    except sqlite3.Error as e:
        print(f"Failed to mark notifications as read: {e}")
        return 0


# ------------------------------------------------------------ global search

def get_search_index(user: dict):
    """
    What the top-bar search may find for this user (the permission is decided here, not in the page):
      HOD      every student, course and teacher of the HOD's own department (a teacher opens their course)
      Teacher  the students enrolled in their own courses, and their own courses
      Student  nothing: a student cannot look up other students or teachers
    Each entry: kind ("student" / "course" / "teacher"), key (unique, 'kind:target'), label (what the
    box shows and searches), and student (username) or course_id + course_name to open.
    """
    role = user.get("role")
    if role not in ("HOD", "Teacher"):
        return []
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if role == "HOD":
                cursor.execute("""
                    SELECT username, full_name, section, COALESCE(registration_no, roll_no) AS reg_no
                    FROM students WHERE department_id = ? AND active = 1 ORDER BY section, roll_no
                """, (user.get("department_id"),))
                students = [dict(r) for r in cursor.fetchall()]
                cursor.execute("""
                    SELECT c.course_id, c.course_name, t.full_name AS teacher_name
                    FROM courses c JOIN teachers t ON c.teacher_username = t.username
                    WHERE c.department_id = ? AND %s ORDER BY c.course_name
                """ % NOT_LAB, (user.get("department_id"),))
            else:
                mine = user.get("username", "")
                cursor.execute(f"""
                    SELECT DISTINCT s.username, s.full_name, s.section, COALESCE(s.registration_no, s.roll_no) AS reg_no
                    FROM students s
                    JOIN attendance a ON LOWER(a.student_username) = LOWER(s.username)
                    WHERE a.course_id IN {_OWN_ATTENDANCE_COURSES} AND s.active = 1 ORDER BY s.section, s.roll_no
                """, (mine, mine))
                students = [dict(r) for r in cursor.fetchall()]
                cursor.execute(f"""
                    SELECT c.course_id, c.course_name, t.full_name AS teacher_name
                    FROM courses c JOIN teachers t ON c.teacher_username = t.username
                    WHERE c.course_id IN {_OWN_ATTENDANCE_COURSES} ORDER BY c.course_name
                """, (mine, mine))
            courses = [dict(r) for r in cursor.fetchall()]
    except sqlite3.Error as e:
        print(f"Failed to build the search index: {e}")
        return []

    entries = []
    for s in students:
        section = f" · {s['section']}" if s["section"] else ""
        entries.append({"kind": "student", "key": f"student:{s['username']}", "student": s["username"],
                        "reg_no": s["reg_no"],
                        "label": f"Student · {s['reg_no']} · {s['full_name']}{section}"})
    for c in courses:
        entries.append({"kind": "course", "key": f"course:{c['course_id']}", "course_id": c["course_id"],
                        "course_name": c["course_name"], "label": f"Course · {c['course_id']} · {c['course_name']}"})
    if role == "HOD":
        for c in courses:
            entries.append({"kind": "teacher", "key": f"teacher:{c['course_id']}", "course_id": c["course_id"],
                            "course_name": c["course_name"],
                            "label": f"Teacher · {c['teacher_name']} · {c['course_id']}"})
    return entries
