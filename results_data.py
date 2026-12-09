"""
results_data.py
Marks entry for teachers: mid, sessional and final marks of a course, one term at a time (no Streamlit in here).
The total, the grade and the points are worked out from the marks, and the student's CGPA from all their results.
A teacher enters marks only for the courses whose attendance they look after (the theory teacher and the lab teacher).
The HOD and the students only read results (the student's Profile page).
"""
import sqlite3

from database import get_connection
from queries import _OWN_ATTENDANCE_COURSES, _fetch, _log

# the largest each part can be, and the total at most 100 (change the numbers here if your university differs)
MAX_MID, MAX_SESSIONAL, MAX_FINAL = 30, 40, 40

# (lowest total, grade, points): the same scale seed_data.py uses
GRADE_SCALE = ((90, "A+", 4.0), (80, "A", 4.0), (78, "A-", 3.8), (70, "B", 3.0),
               (60, "C", 2.2), (50, "D", 1.5), (0, "F", 0.0))


def grade_for(total):
    """(grade, points) of a total."""
    for lowest, grade, points in GRADE_SCALE:
        if total >= lowest:
            return grade, points
    return "F", 0.0


def _may_enter(conn, user: dict, course_id: str) -> bool:
    if user.get("role") != "Teacher":
        return False
    username = user.get("username", "")
    row = conn.execute(f"SELECT 1 WHERE ? IN {_OWN_ATTENDANCE_COURSES}", (course_id, username, username)).fetchone()
    return row is not None


def default_term(course_id: str) -> str:
    """The term most students of the course are in (for example F26), or empty text."""
    row = _fetch("SELECT st.term FROM attendance a JOIN students st ON LOWER(st.username) = LOWER(a.student_username) "
                 "WHERE a.course_id = ? AND st.active = 1 AND COALESCE(st.term, '') != '' "
                 "GROUP BY st.term ORDER BY COUNT(*) DESC LIMIT 1", (course_id,), one=True, what="the term")
    return row["term"] if row else ""


def get_result_sheet(user: dict, course_id: str, term: str):
    """Every enrolled student of the course with the marks already saved for this term (None = not entered yet)."""
    try:
        with get_connection() as conn:
            if not _may_enter(conn, user, course_id):
                return []
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT st.username, st.full_name, st.section, COALESCE(st.registration_no, st.roll_no) AS reg_no,
                       r.mid_term, r.sessional, r.final_marks, r.total_marks, r.grade
                FROM attendance a
                JOIN students st ON LOWER(st.username) = LOWER(a.student_username) AND st.active = 1
                LEFT JOIN results r ON LOWER(r.student_username) = LOWER(st.username)
                                   AND r.term = ? AND r.course_code = ?
                WHERE a.course_id = ? ORDER BY st.section, st.roll_no
            """, (term, course_id, course_id)).fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error as e:
        print(f"Failed to fetch the result sheet: {e}")
        return []


def _update_cgpa(conn, username: str):
    """CGPA = sum(credits x points) / sum(credits) over every result of the student."""
    row = conn.execute("SELECT SUM(course_credits * points), SUM(course_credits) FROM results "
                       "WHERE LOWER(student_username) = LOWER(?) AND points IS NOT NULL AND course_credits IS NOT NULL",
                       (username,)).fetchone()
    if row and row[1]:
        conn.execute("UPDATE students SET cgpa = ? WHERE LOWER(username) = LOWER(?)", (f"{row[0] / row[1]:.2f}", username))


def save_results(user: dict, course_id: str, term: str, marks: dict):
    """
    marks = {student_username: (mid, sessional, final)}. Saves the marks of one course for one term (a student who
    already has a result for it is updated), then works out the total, grade, points and the student's CGPA.
    A student whose three marks are all 0 and who has no result yet is skipped. Returns (ok, message).
    """
    if user.get("role") != "Teacher":
        return False, "Only a teacher can enter marks."
    term = " ".join((term or "").split())
    if not term or len(term) > 30:
        return False, "Enter the term (for example F26)."
    if not marks:
        return False, "Nothing to save."
    clean = {}
    for username, values in marks.items():
        try:
            mid, sessional, final = (int(v) for v in values)
        except (TypeError, ValueError):
            return False, f"{username}: marks must be whole numbers."
        if not (0 <= mid <= MAX_MID and 0 <= sessional <= MAX_SESSIONAL and 0 <= final <= MAX_FINAL):
            return False, f"{username}: Mid is out of {MAX_MID}, Sessional out of {MAX_SESSIONAL} and Final out of {MAX_FINAL}."
        if mid + sessional + final > 100:
            return False, f"{username}: the total cannot be more than 100."
        clean[username.lower()] = (username, mid, sessional, final)

    try:
        with get_connection() as conn:
            if not _may_enter(conn, user, course_id):
                return False, "You can enter marks only for your own courses."
            course = conn.execute("SELECT c.course_name, c.credit_hours, t.full_name FROM courses c "
                                  "JOIN teachers t ON t.username = c.teacher_username WHERE c.course_id = ?",
                                  (course_id,)).fetchone()
            if course is None:
                return False, "Course not found."
            title, credits, teacher_name = course
            roster = {row[0].lower() for row in conn.execute(
                "SELECT a.student_username FROM attendance a JOIN students st ON LOWER(st.username) = LOWER(a.student_username) "
                "AND st.active = 1 WHERE a.course_id = ?", (course_id,))}
            unknown = [name for name in clean if name not in roster]
            if unknown:
                return False, f"{', '.join(unknown)} is not enrolled in this course."

            saved = 0
            for lower, (username, mid, sessional, final) in clean.items():
                total = mid + sessional + final
                grade, points = grade_for(total)
                existing = conn.execute("SELECT id FROM results WHERE LOWER(student_username) = ? AND term = ? "
                                        "AND course_code = ?", (lower, term, course_id)).fetchone()
                if existing:
                    conn.execute("UPDATE results SET mid_term = ?, sessional = ?, final_marks = ?, total_marks = ?, "
                                 "grade = ?, points = ?, course_title = ?, teacher_name = ?, course_credits = ? WHERE id = ?",
                                 (mid, sessional, final, total, grade, points, title, teacher_name, credits, existing[0]))
                elif total > 0:
                    conn.execute("INSERT INTO results (student_username, term, course_code, course_title, teacher_name, "
                                 "course_credits, mid_term, sessional, final_marks, total_marks, grade, points) "
                                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 (username, term, course_id, title, teacher_name, credits, mid, sessional, final,
                                  total, grade, points))
                else:
                    continue
                _update_cgpa(conn, username)
                saved += 1
            if saved:
                _log(conn, user, "Results", course_id, f"{term}: marks saved for {saved} student(s)")
        return True, f"Marks saved for {saved} student(s)." if saved else "No marks to save."
    except sqlite3.Error as e:
        print(f"Failed to save results: {e}")
        return False, "Could not save. Please try again."