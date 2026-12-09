"""
tasks_data.py
Assignments and quizzes: everything the pages need from the database (no Streamlit in here).
A teacher creates a task for a course, students upload their work, the teacher grades it, the HOD only looks.
Every function checks the caller's role and department here, like queries.py. Times are Pakistan time.
"""
import sqlite3

from constants import pk_now
from database import get_connection
from queries import _OWN_ATTENDANCE_COURSES, _fetch, get_teacher_courses
from datetime import date, datetime, timedelta

MAX_FILE_BYTES = 5_000_000
KINDS = ("Assignment", "Quiz", "Lab")
STAMP = "%Y-%m-%d %H:%M"

# what may be uploaded: the extension is checked here, not only in the page
TASK_FILE_TYPES = ("pdf", "doc", "docx")
SUBMISSION_FILE_TYPES = ("pdf", "doc", "docx", "txt", "py", "ipynb", "zip", "csv", "xls", "xlsx", "ppt", "pptx",
                         "png", "jpg", "jpeg")

FIRST_MONDAY = date(2026, 9, 14)           # Week 1 starts here until the admin sets the semester dates of the department
DEFAULT_LAST_DAY = date(2027, 1, 10)       # and the semester ends here

def clean_file_name(file_name) -> str:
    """Only the name of the file (no folder part, which some browsers send), at most 120 characters."""
    name = str(file_name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name[:120] or "file"

def file_problem(file_name, data: bytes, allowed):
    """None when this file may be stored, else the message to show."""
    name = clean_file_name(file_name)
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in allowed:
        return "This kind of file is not accepted. Use one of: " + ", ".join(allowed) + "."
    if len(data) > MAX_FILE_BYTES:
        return "The file is too big (at most 5 MB)."
    return None

def semester_dates(course_id: str):
    """
    (the Monday of Week 1, the last day) of the semester of a course: the dates the admin gave its department
    (admin app, Departments & HODs), or the two defaults above while there are none.
    """
    row = _fetch("SELECT d.semester_start AS first, d.semester_end AS last FROM courses c "
                 "JOIN departments d ON d.id = c.department_id WHERE c.course_id = ?", (course_id,), one=True,
                 what="the semester dates")
    first, last = FIRST_MONDAY, DEFAULT_LAST_DAY
    try:
        if row and row["first"]:
            first = date.fromisoformat(row["first"])
            first -= timedelta(days=first.weekday())               # Week 1 always starts on a Monday
        if row and row["last"]:
            last = date.fromisoformat(row["last"])
    except ValueError:
        pass
    return first, last


def course_weeks(course_id: str):
    """Week 1, 2, ... of a subject, Monday to Sunday: [{"no", "start", "end"}]."""
    start, last = semester_dates(course_id)
    weeks = []
    while start + timedelta(days=6) <= last:
        weeks.append({"no": len(weeks) + 1, "start": start, "end": start + timedelta(days=6)})
        start += timedelta(days=7)
    return weeks


def current_week_no(course_id=None, now=None) -> int:
    """The number of this week in the semester of the course (0 or less before the semester starts)."""
    first = semester_dates(course_id)[0] if course_id else FIRST_MONDAY
    return ((now or pk_now()).date() - first).days // 7 + 1

def week_text(week) -> str:
    return f"{week['start']:%d %b} – {week['end']:%d %b}"


def _task_for(conn, user: dict, task_id: int):
    """The task (a dict, without its file) when this user may see it, else None."""
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT id, course_id, department_id, kind, title, total_marks, due_at FROM tasks WHERE id = ?",
                       (task_id,)).fetchone()
    if row is None:
        return None
    role, username = user.get("role"), user.get("username", "")
    if role == "HOD":
        allowed = row["department_id"] == user.get("department_id")
    elif role == "Teacher":
        allowed = conn.execute(f"SELECT 1 WHERE ? IN {_OWN_ATTENDANCE_COURSES}",
                               (row["course_id"], username, username)).fetchone() is not None
    elif role == "Student":
        allowed = conn.execute(
            "SELECT 1 FROM attendance a JOIN students s ON LOWER(s.username) = LOWER(a.student_username) "
            "WHERE a.course_id = ? AND LOWER(a.student_username) = LOWER(?) AND s.active = 1",
            (row["course_id"], username)).fetchone() is not None
    else:
        allowed = False
    return dict(row) if allowed else None


# ------------------------------------------------------------------ lists

def list_tasks(user: dict):
    """
    Teacher: tasks of the courses they look after. HOD: tasks of the department. Student: tasks of their courses,
    each with their own submission (submission_id, submitted_at, is_late, marks, feedback) when there is one.
    Newest due date first. The files are not in the list.
    """
    role = user.get("role")
    counts = ("(SELECT COUNT(*) FROM submissions s WHERE s.task_id = t.id) AS submitted, "
              "(SELECT COUNT(*) FROM submissions s WHERE s.task_id = t.id AND s.is_late = 1) AS late, "
              "(SELECT COUNT(*) FROM submissions s WHERE s.task_id = t.id AND s.marks IS NOT NULL) AS graded, "
              "(SELECT COUNT(*) FROM attendance a JOIN students st ON LOWER(st.username) = LOWER(a.student_username) "
              " AND st.active = 1 WHERE a.course_id = t.course_id) AS enrolled")
    base = ("SELECT t.id, t.course_id, c.course_name, t.week_no, t.kind, t.title, t.description, t.total_marks, t.due_at, "
            "t.file_name, t.created_by, t.created_at")
    join = "FROM tasks t JOIN courses c ON c.course_id = t.course_id"
    if role == "Teacher":
        username = user.get("username", "")
        return _fetch(f"{base}, {counts} {join} WHERE t.course_id IN {_OWN_ATTENDANCE_COURSES} ORDER BY t.due_at DESC",
                      (username, username), what="tasks")
    if role == "HOD":
        return _fetch(f"{base}, {counts} {join} WHERE t.department_id = ? ORDER BY t.due_at DESC",
                      (user.get("department_id"),), what="tasks")
    if role == "Student":
        return _fetch(
            f"{base}, s.id AS submission_id, s.file_name AS my_file, s.submitted_at, s.is_late, s.marks, s.feedback "
            f"{join} LEFT JOIN submissions s ON s.task_id = t.id AND LOWER(s.student_username) = LOWER(?) "
            f"WHERE t.course_id IN (SELECT a.course_id FROM attendance a WHERE LOWER(a.student_username) = LOWER(?)) "
            f"ORDER BY t.due_at DESC", (user.get("username", ""),) * 2, what="tasks")
    return []


def get_submissions(user: dict, task_id: int):
    """Every enrolled student of the task's course with their submission (or none yet). Teacher and HOD only."""
    if user.get("role") not in ("Teacher", "HOD"):
        return []
    try:
        with get_connection() as conn:
            if _task_for(conn, user, task_id) is None:
                return []
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT st.username, st.full_name, st.section, COALESCE(st.registration_no, st.roll_no) AS reg_no,
                       s.id AS submission_id, s.file_name, s.submitted_at, s.is_late, s.marks, s.feedback
                FROM tasks t
                JOIN attendance a ON a.course_id = t.course_id
                JOIN students st ON LOWER(st.username) = LOWER(a.student_username) AND st.active = 1
                LEFT JOIN submissions s ON s.task_id = t.id AND LOWER(s.student_username) = LOWER(st.username)
                WHERE t.id = ? ORDER BY st.section, st.roll_no
            """, (task_id,)).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"Failed to fetch submissions: {e}")
        return []


# ---------------------------------------------------------------- teacher

def create_task(user: dict, course_id: str, week_no: int, kind: str, title: str, description: str, total_marks,
                due_at: datetime, file_name: str = "", file_bytes: bytes = b""):
    """A teacher posts an assignment, quiz or lab in one week of one of their subjects. Returns (ok, message)."""
    if user.get("role") != "Teacher":
        return False, "Only a teacher can post coursework."
    title = " ".join((title or "").split())
    try:
        total_marks = float(total_marks)
    except (TypeError, ValueError):
        return False, "Total marks must be a number."
    if kind not in KINDS:
        return False, "Choose Assignment, Quiz or Lab."
    if not title:
        return False, "Enter a title."
    if total_marks <= 0:
        return False, "Total marks must be more than 0."
    problem = file_problem(file_name, file_bytes, TASK_FILE_TYPES) if file_bytes else None
    if problem:
        return False, problem
    file_name = clean_file_name(file_name) if file_bytes else ""
    if course_id not in [c["course_id"] for c in get_teacher_courses(user.get("username", ""))]:
        return False, "Choose one of your own courses."
    if week_no not in [w["no"] for w in course_weeks(course_id)]:
        return False, "Choose a week of this subject."
    try:
        with get_connection() as conn:
            department = conn.execute("SELECT department_id FROM courses WHERE course_id = ?", (course_id,)).fetchone()[0]
            conn.execute(
                "INSERT INTO tasks (course_id, week_no, department_id, kind, title, description, total_marks, due_at, "
                "file_name, file_data, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (course_id, week_no, department, kind, title, (description or "").strip(), total_marks,
                 due_at.strftime(STAMP), file_name or None, file_bytes or None,
                 user.get("full_name") or user["username"], pk_now().strftime(STAMP)))
        return True, f"{kind} posted in Week {week_no}."
    except sqlite3.Error as e:
        print(f"Failed to create the task: {e}")
        return False, "Could not save. Please try again."


def delete_task(user: dict, task_id: int):
    """Removes a task and all its submissions. Teacher of the course only. Returns (ok, message)."""
    if user.get("role") != "Teacher":
        return False, "Only a teacher can delete a task."
    try:
        with get_connection() as conn:
            if _task_for(conn, user, task_id) is None:
                return False, "Task not found."
            conn.execute("DELETE FROM submissions WHERE task_id = ?", (task_id,))
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return True, "Deleted."
    except sqlite3.Error as e:
        print(f"Failed to delete the task: {e}")
        return False, "Could not delete. Please try again."


def grade_submission(user: dict, submission_id: int, marks, feedback: str = ""):
    """The teacher gives marks (0 to the task's total) and optional feedback. Returns (ok, message)."""
    if user.get("role") != "Teacher":
        return False, "Only a teacher can grade."
    try:
        marks = float(marks)
    except (TypeError, ValueError):
        return False, "Marks must be a number."
    try:
        with get_connection() as conn:
            row = conn.execute("SELECT task_id FROM submissions WHERE id = ?", (submission_id,)).fetchone()
            task = _task_for(conn, user, row[0]) if row else None
            if task is None:
                return False, "Submission not found."
            if not 0 <= marks <= task["total_marks"]:
                return False, f"Marks must be between 0 and {task['total_marks']:g}."
            conn.execute("UPDATE submissions SET marks = ?, feedback = ?, graded_by = ?, graded_at = ? WHERE id = ?",
                         (marks, (feedback or "").strip(), user.get("full_name") or user["username"],
                          pk_now().strftime(STAMP), submission_id))
        return True, "Grade saved."
    except sqlite3.Error as e:
        print(f"Failed to grade: {e}")
        return False, "Could not save. Please try again."


# ---------------------------------------------------------------- student

def submit_work(user: dict, task_id: int, file_name: str, file_bytes: bytes):
    """
    A student uploads their solution. After the due time it is still accepted but marked late. Uploading again
    replaces the earlier file until the teacher has graded it. Returns (ok, message, is_late).
    """
    if user.get("role") != "Student":
        return False, "Only a student can submit work.", False
    if not file_bytes:
        return False, "Choose a file first.", False
    problem = file_problem(file_name, file_bytes, SUBMISSION_FILE_TYPES)
    if problem:
        return False, problem, False
    file_name = clean_file_name(file_name)
    now = pk_now()
    try:
        with get_connection() as conn:
            task = _task_for(conn, user, task_id)
            if task is None:
                return False, "Task not found.", False
            graded = conn.execute("SELECT marks FROM submissions WHERE task_id = ? AND LOWER(student_username) = LOWER(?)",
                                  (task_id, user["username"])).fetchone()
            if graded and graded[0] is not None:
                return False, "This work is already graded, so it cannot be replaced.", False
            late = now > datetime.strptime(task["due_at"], STAMP)
            conn.execute(
                "INSERT INTO submissions (task_id, student_username, file_name, file_data, submitted_at, is_late) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (task_id, student_username) DO UPDATE SET "
                "file_name = excluded.file_name, file_data = excluded.file_data, "
                "submitted_at = excluded.submitted_at, is_late = excluded.is_late",
                (task_id, user["username"], file_name, file_bytes, now.strftime(STAMP), int(late)))
        return True, ("Uploaded, but it is LATE: the due time has passed." if late else "Uploaded on time."), late
    except sqlite3.Error as e:
        print(f"Failed to submit work: {e}")
        return False, "Could not save. Please try again.", False

def remove_submission(user: dict, task_id: int):
    """A student takes back their upload, as long as the teacher has not graded it. Returns (ok, message)."""
    if user.get("role") != "Student":
        return False, "Only a student can remove their work."
    try:
        with get_connection() as conn:
            if _task_for(conn, user, task_id) is None:
                return False, "Task not found."
            row = conn.execute("SELECT marks FROM submissions WHERE task_id = ? AND LOWER(student_username) = LOWER(?)",
                               (task_id, user["username"])).fetchone()
            if row is None:
                return False, "There is nothing to remove."
            if row[0] is not None:
                return False, "This work is already graded, so it cannot be removed."
            conn.execute("DELETE FROM submissions WHERE task_id = ? AND LOWER(student_username) = LOWER(?)",
                         (task_id, user["username"]))
        return True, "Your submission was removed."
    except sqlite3.Error as e:
        print(f"Failed to remove the submission: {e}")
        return False, "Could not remove. Please try again."

# ------------------------------------------------------------------ files

def get_file(user: dict, what: str, item_id: int):
    """
    (file_name, bytes) of a task file (what="task") or of a submission (what="submission"), or None when there is
    none or this user may not have it. A student can download any task of their courses and only their own work.
    """
    try:
        with get_connection() as conn:
            if what == "task":
                if _task_for(conn, user, item_id) is None:
                    return None
                row = conn.execute("SELECT file_name, file_data FROM tasks WHERE id = ?", (item_id,)).fetchone()
            else:
                row = conn.execute("SELECT task_id, student_username, file_name, file_data FROM submissions WHERE id = ?",
                                   (item_id,)).fetchone()
                if row is None or _task_for(conn, user, row[0]) is None:
                    return None
                if user.get("role") == "Student" and row[1].lower() != user.get("username", "").lower():
                    return None
                row = row[2:]
        return (row[0], bytes(row[1])) if row and row[1] else None
    except sqlite3.Error as e:
        print(f"Failed to read the file: {e}")
        return None
