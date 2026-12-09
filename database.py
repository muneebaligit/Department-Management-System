"""
database.py
Handles the SQLite connection and creates all tables for the
Department Management System (HOD / Teacher / Student).
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

# next to this file, so the same database is used wherever `streamlit run` is started from
DB_NAME = str(Path(__file__).parent / "department_system.db")


@contextmanager
def get_connection():
    """
    Provides a safe database connection that commits on success,
    rolls back on failure, and always closes properly.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_NAME, timeout=10)   # wait for a busy database instead of failing at once
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except sqlite3.Error as e:
        if conn:
            conn.rollback()
        print(f"Database error: {e}")
        raise
    finally:
        if conn:
            conn.close()


# Tables whose rows belong to one department. A HOD and a teacher are linked directly; the others follow their owner.
DEPARTMENT_TABLES = ("hod", "teachers", "students", "courses", "timetable", "announcements", "problem_reports")
DEFAULT_DEPARTMENT_NAME = "Department"


def _department_id(conn, name: str) -> int:
    """The id of the department with this name (made if it does not exist yet)."""
    conn.execute("INSERT OR IGNORE INTO departments (name) VALUES (?)", (name,))
    return conn.execute("SELECT id FROM departments WHERE name = ?", (name,)).fetchone()[0]


def link_departments(conn):
    """
    Gives every HOD, teacher, student, course, timetable class, announcement and problem report a department, and
    lists every section that is in use (once per department) in `sections`.
    Safe to run any number of times: it only fills what is still empty, so a row that has a department is never moved.
      - a HOD joins the department written on the HOD
      - a course follows its teacher, a timetable class its course, an announcement the HOD who posted it, a problem
        report its student
      - whatever is still empty joins the department of the first HOD (the one department there was before departments
        existed); with no HOD at all it joins a department called "Department". Nothing is made up for an empty database.
    """
    existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {"departments", "sections"} <= existing:
        return
    for table in DEPARTMENT_TABLES:
        if table not in existing or "department_id" not in [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]:
            return

    for hod_id, name in conn.execute("SELECT id, department FROM hod WHERE department_id IS NULL").fetchall():
        conn.execute("UPDATE hod SET department_id = ? WHERE id = ?",
                     (_department_id(conn, (name or "").strip() or DEFAULT_DEPARTMENT_NAME), hod_id))

    first = conn.execute("SELECT department_id FROM hod WHERE department_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
    default = first[0] if first else None

    # (table, how a row finds the owner it follows; None = no owner to follow)
    steps = (
        ("teachers", None),
        ("students", None),
        ("courses", "SELECT department_id FROM teachers WHERE teachers.username = courses.teacher_username"),
        ("timetable", "SELECT department_id FROM courses WHERE courses.course_id = timetable.course_id"),
        ("announcements", "SELECT department_id FROM hod WHERE hod.full_name = announcements.posted_by"),
        ("problem_reports", "SELECT department_id FROM students WHERE students.username = problem_reports.student_username"),
    )
    for table, owner in steps:
        if owner:
            conn.execute(f"UPDATE {table} SET department_id = ({owner}) WHERE department_id IS NULL")
        if conn.execute(f"SELECT COUNT(*) FROM {table} WHERE department_id IS NULL").fetchone()[0]:
            if default is None:
                default = _department_id(conn, DEFAULT_DEPARTMENT_NAME)
            conn.execute(f"UPDATE {table} SET department_id = ? WHERE department_id IS NULL", (default,))

    for table in ("students", "timetable"):
        conn.execute(f"INSERT OR IGNORE INTO sections (department_id, name) "
                     f"SELECT DISTINCT department_id, TRIM(section) FROM {table} "
                     f"WHERE department_id IS NOT NULL AND TRIM(section) != ''")


def upgrade_schema():
    """
    Adds the login-security pieces to a database that may already exist.
    Safe to run any number of times (the only thing it removes is the attendance of lab courses):
      - login_attempts : wrong-password counter and temporary lock
      - password_resets: emailed "forgot password" codes
      - email column for the HOD and teachers (students already have approved_email)
      - section column for students (A / B) and for the timetable (each section has its own)
      - lectures_held for courses + faculty_attendance (a teacher's own attendance)
      - audit_log (who changed what, and when)
      - notification_reads (which announcements each teacher / student has opened: the unread badge)
      - attendance_log (daily attendance: one row per course, date and student, Present / Absent)
      - drops the columns nothing reads (students.is_cr, teachers.subject / course_id, attendance.attendance_percent)
      - departments + sections, and a department_id on everything that belongs to a department (see link_departments)
      - an `active` flag on HODs, teachers and students (1 = can sign in; 0 = turned off by the admin)
      - a `must_change_password` flag on the same tables (1 = the admin set the password; the person must replace it)
      - semester_start / semester_end on departments (the weeks of the Coursework pages; the admin sets them)
      - fees: the fee_programs catalog, fee settings on departments, and the fee_vouchers, fee_installments and fee_payments tables
    """
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                role TEXT NOT NULL,
                username TEXT NOT NULL,
                fail_count INTEGER NOT NULL DEFAULT 0,
                last_fail INTEGER NOT NULL DEFAULT 0,
                locked_until INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (role, username)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                username TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
        """)

        for table in ("hod", "teachers"):
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
            if columns and "email" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN email TEXT")

        # class section (A / B). Every student that exists already is in Section B.
        columns = [row[1] for row in conn.execute("PRAGMA table_info(students)")]
        if columns and "section" not in columns:
            conn.execute("ALTER TABLE students ADD COLUMN section TEXT NOT NULL DEFAULT 'B'")

        # every section has its own timetable. The timetable that exists already is Section B's.
        columns = [row[1] for row in conn.execute("PRAGMA table_info(timetable)")]
        if columns and "section" not in columns:
            conn.execute("ALTER TABLE timetable ADD COLUMN section TEXT NOT NULL DEFAULT 'B'")

        # faculty attendance: lectures the teacher has taken (marked automatically when the
        # teacher opens their dashboard). For now every course starts at 100% (held = total).
        columns = [row[1] for row in conn.execute("PRAGMA table_info(courses)")]
        if columns and "lectures_held" not in columns:
            conn.execute("ALTER TABLE courses ADD COLUMN lectures_held INTEGER")
        if columns and "credit_hours" not in columns:
            conn.execute("ALTER TABLE courses ADD COLUMN credit_hours INTEGER NOT NULL DEFAULT 3")
        if columns:
            conn.execute("UPDATE courses SET lectures_held = total_lectures WHERE lectures_held IS NULL")

        # activity log: who changed what, and when (attendance edits by teachers and the HOD)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                actor TEXT NOT NULL,
                role TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT,
                details TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS faculty_attendance (
                course_id TEXT NOT NULL,
                lecture_date TEXT NOT NULL,
                lectures INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (course_id, lecture_date)
            )
        """)

        # one row = this user has opened this announcement. An announcement with no row for a user
        # is unread for that user. (username is stored in lower case, like every login lookup)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_reads (
                role TEXT NOT NULL,
                username TEXT NOT NULL,
                announcement_id INTEGER NOT NULL,
                read_at TEXT NOT NULL,
                PRIMARY KEY (role, username, announcement_id)
            )
        """)

        # daily attendance marked by the teacher. The attendance table keeps the running totals (they are
        # updated from this log when a day is saved); this table keeps the day-by-day record behind them.
        # lectures = how many lectures that day counted for (a course can have two slots in one day).
        # the day-by-day record. source = the course the marking teacher takes (a theory course or a lab): the
        # attendance always counts in the theory course (course_id), but the theory teacher and the lab teacher each
        # mark their own session of a day.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS attendance_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id TEXT NOT NULL,
                lecture_date TEXT NOT NULL,
                source TEXT NOT NULL,
                student_username TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Present', 'Absent')),
                lectures INTEGER NOT NULL DEFAULT 1,
                marked_by TEXT NOT NULL,
                marked_at TEXT NOT NULL,
                UNIQUE (course_id, lecture_date, source, student_username)
            )
        """)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(attendance_log)")]
        if "source" not in columns:   # a log made before labs could mark: every old row was marked by the theory teacher
            conn.execute("ALTER TABLE attendance_log RENAME TO attendance_log_old")
            conn.execute("""
                CREATE TABLE attendance_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL,
                    lecture_date TEXT NOT NULL,
                    source TEXT NOT NULL,
                    student_username TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('Present', 'Absent')),
                    lectures INTEGER NOT NULL DEFAULT 1,
                    marked_by TEXT NOT NULL,
                    marked_at TEXT NOT NULL,
                    UNIQUE (course_id, lecture_date, source, student_username)
                )
            """)
            conn.execute("""
                INSERT INTO attendance_log (course_id, lecture_date, source, student_username, status, lectures,
                                            marked_by, marked_at)
                SELECT course_id, lecture_date, course_id, student_username, status, lectures, marked_by, marked_at
                FROM attendance_log_old
            """)
            conn.execute("DROP TABLE attendance_log_old")

        # columns that nothing reads any more. An older database still has them: they are dropped here
        # (SQLite 3.35 or newer; an older SQLite keeps them, which is harmless).
        for table, column in (("students", "is_cr"), ("teachers", "subject"), ("teachers", "course_id"),
                              ("attendance", "attendance_percent")):
            if column in [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]:
                try:
                    conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
                except sqlite3.OperationalError:
                    pass

        # departments: every department has its own HOD, sections, teachers, courses and students.
        # A database made before this existed becomes one department (that of the HOD): nothing is lost or moved.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS departments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                department_id INTEGER NOT NULL REFERENCES departments(id),
                name TEXT NOT NULL COLLATE NOCASE,
                UNIQUE (department_id, name)
            )
        """)
        for table in DEPARTMENT_TABLES:
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
            if columns and "department_id" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN department_id INTEGER REFERENCES departments(id)")
        link_departments(conn)

        # a turned-off account cannot sign in and drops out of the attendance lists; nothing about it is deleted
        for table in ("hod", "teachers", "students"):
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
            if columns and "active" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
            # 1 = the password was set by the admin: the person must choose their own before anything else
            if columns and "must_change_password" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0")

        # fees. fee_programs is the fee catalog (the structure of the university, one row per program; the admin edits it).
        # A department is linked to one program (fee_program_id) or has a fee of its own (semester_fee), and has a fee term.
        # A student gets one voucher per term with 3 installments; every payment the admin records is one row.
        # Balances, fines and statuses are worked out, never stored.
        columns = [row[1] for row in conn.execute("PRAGMA table_info(departments)")]
        for column, definition in (("semester_fee", "INTEGER NOT NULL DEFAULT 100000"), ("fee_term", "TEXT NOT NULL DEFAULT ''"),
                                   ("fee_program_id", "INTEGER"), ("advance_fee", "INTEGER NOT NULL DEFAULT 0"),
                                   ("semester_start", "TEXT"), ("semester_end", "TEXT")):
            if columns and column not in columns:
                conn.execute(f"ALTER TABLE departments ADD COLUMN {column} {definition}")
        catalog_is_new = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'fee_programs'").fetchone() is None
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fee_programs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                faculty TEXT NOT NULL,
                level TEXT NOT NULL,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                semesters INTEGER NOT NULL DEFAULT 8,
                tuition_fee INTEGER NOT NULL DEFAULT 0,
                other_charges INTEGER NOT NULL DEFAULT 0,
                admission_fee INTEGER NOT NULL DEFAULT 0,
                library_security INTEGER NOT NULL DEFAULT 0,
                misc_fee INTEGER NOT NULL DEFAULT 0,
                extra_semester_fee INTEGER NOT NULL DEFAULT 0,
                advance_fee INTEGER NOT NULL DEFAULT 0,
                upcoming INTEGER NOT NULL DEFAULT 0
            )
        """)
        program_columns = [row[1] for row in conn.execute("PRAGMA table_info(fee_programs)")]
        if "advance_fee" not in program_columns:      # a catalog made by the first version: fill the advance fee of its programs
            from fee_catalog import programs
            conn.execute("ALTER TABLE fee_programs ADD COLUMN advance_fee INTEGER NOT NULL DEFAULT 0")
            conn.executemany("UPDATE fee_programs SET advance_fee = ? WHERE name = ?", [(p["advance_fee"], p["name"]) for p in programs()])
        if catalog_is_new:          # the first time: the structure of the university (fee_catalog.py), the admin edits it later
            from fee_catalog import programs
            conn.executemany(
                "INSERT INTO fee_programs (faculty, level, name, semesters, tuition_fee, other_charges, admission_fee, "
                "library_security, misc_fee, extra_semester_fee, advance_fee, upcoming) VALUES (:faculty, :level, :name, "
                ":semesters, :tuition_fee, :other_charges, :admission_fee, :library_security, :misc_fee, :extra_semester_fee, "
                ":advance_fee, :upcoming)",
                programs())
        if columns:                 # a department whose name is a program of the catalog is linked to it
            conn.execute("UPDATE departments SET fee_program_id = (SELECT id FROM fee_programs WHERE fee_programs.name = departments.name) "
                         "WHERE fee_program_id IS NULL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fee_vouchers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_username TEXT NOT NULL,
                department_id INTEGER,
                term TEXT NOT NULL,
                total INTEGER NOT NULL,
                extra_total INTEGER NOT NULL DEFAULT 0,
                breakdown TEXT,
                advance INTEGER NOT NULL DEFAULT 0,
                discount_percent INTEGER NOT NULL DEFAULT 0,
                discount_type TEXT,
                discount_note TEXT,
                created_at TEXT NOT NULL,
                UNIQUE (student_username, term)
            )
        """)
        voucher_columns = [row[1] for row in conn.execute("PRAGMA table_info(fee_vouchers)")]
        for column, definition in (("extra_total", "INTEGER NOT NULL DEFAULT 0"), ("breakdown", "TEXT"),
                                   ("advance", "INTEGER NOT NULL DEFAULT 0"), ("discount_type", "TEXT")):
            if column not in voucher_columns:       # a database made by the first version of the fees
                conn.execute(f"ALTER TABLE fee_vouchers ADD COLUMN {column} {definition}")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fee_installments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                voucher_id INTEGER NOT NULL REFERENCES fee_vouchers(id),
                no INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                original_due_date TEXT NOT NULL,
                extension_note TEXT,
                UNIQUE (voucher_id, no)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fee_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                installment_id INTEGER NOT NULL REFERENCES fee_installments(id),
                amount INTEGER NOT NULL,
                fine INTEGER NOT NULL DEFAULT 0,
                paid_on TEXT NOT NULL,
                method TEXT NOT NULL,
                reference TEXT NOT NULL,
                received_by TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
        """)
        # assignments, quizzes and labs, posted for one week of a course (the file itself is kept in the database)
        task_columns = [row[1] for row in conn.execute("PRAGMA table_info(tasks)")]
        if task_columns and "week_no" not in task_columns:      # the first version had no weeks: dropped (test data only)
            conn.execute("DROP TABLE IF EXISTS submissions")
            conn.execute("DROP TABLE tasks")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id TEXT NOT NULL,
                week_no INTEGER NOT NULL,
                department_id INTEGER,
                kind TEXT NOT NULL CHECK (kind IN ('Assignment', 'Quiz', 'Lab')),
                title TEXT NOT NULL,
                description TEXT,
                total_marks REAL NOT NULL,
                due_at TEXT NOT NULL,
                file_name TEXT,
                file_data BLOB,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL REFERENCES tasks(id),
                student_username TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_data BLOB NOT NULL,
                submitted_at TEXT NOT NULL,
                is_late INTEGER NOT NULL DEFAULT 0,
                marks REAL,
                feedback TEXT,
                graded_by TEXT,
                graded_at TEXT,
                UNIQUE (task_id, student_username)
            )
        """)
        # labs have no attendance: a lab has the same syllabus and attendance as its subject, only the teacher
        # differs. Any attendance that was kept for a lab course is removed (the courses and the timetable stay).
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if {"courses", "attendance"} <= tables:
            labs = ("SELECT course_id FROM courses WHERE course_name GLOB '*Lab' OR course_name GLOB '*Lab)' "
                    "OR course_id GLOB '*-L'")
            conn.execute(f"DELETE FROM attendance WHERE course_id IN ({labs})")
            conn.execute(f"DELETE FROM attendance_log WHERE course_id IN ({labs})")
            try:  # one attendance row per student and course
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_attendance_student_course "
                             "ON attendance (course_id, student_username)")
            except sqlite3.IntegrityError:
                print("attendance has duplicate rows: the unique index was not added.")


def create_tables():
    """Creates all required tables if they don't already exist."""
    try:
        with get_connection() as conn:
            cursor = conn.cursor()

            # HOD login table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS hod (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    department TEXT NOT NULL
                )
            """)

            # Teacher login table (8 logins across 6 subjects)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL
                )
            """)

            # Student login table with the profile / academic fields. Only Muneeb's record has
            # his real personal fields; the other students are sample data (see seed_data.py).
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    roll_no TEXT UNIQUE NOT NULL,
                    registration_no TEXT,
                    father_name TEXT,
                    cnic TEXT,
                    programme TEXT,
                    term TEXT,
                    cgpa TEXT,
                    credit_earned INTEGER,
                    credit_attempted INTEGER,
                    credit_accepted INTEGER,
                    approved_email TEXT
                )
            """)

            # Degree records shown on the Student Information page
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS degrees (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_username TEXT NOT NULL,
                    degree_level TEXT NOT NULL,
                    degree_name TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    remarks TEXT,
                    FOREIGN KEY (student_username) REFERENCES students (username)
                )
            """)

            # Current-semester courses (Theory + Lab as separate rows)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS courses (
                    course_id TEXT PRIMARY KEY,
                    course_name TEXT NOT NULL,
                    teacher_username TEXT NOT NULL,
                    total_lectures INTEGER NOT NULL,
                    FOREIGN KEY (teacher_username) REFERENCES teachers (username)
                )
            """)

            # Attendance per course, per student (the percentage is worked out from the two numbers, never stored)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL,
                    student_username TEXT NOT NULL,
                    lectures_attended INTEGER NOT NULL,
                    FOREIGN KEY (course_id) REFERENCES courses (course_id),
                    FOREIGN KEY (student_username) REFERENCES students (username)
                )
            """)

            # Academic history / results (past completed courses) — full
            # marks breakdown, matching Muneeb's real Result Card
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_username TEXT NOT NULL,
                    term TEXT NOT NULL,
                    course_code TEXT NOT NULL,
                    course_title TEXT NOT NULL,
                    teacher_name TEXT,
                    course_credits INTEGER,
                    mid_term INTEGER,
                    sessional INTEGER,
                    final_marks INTEGER,
                    total_marks INTEGER,
                    grade TEXT NOT NULL,
                    points REAL,
                    FOREIGN KEY (student_username) REFERENCES students (username)
                )
            """)

            # Problems/issues a student reports — simple ticket log
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS problem_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_username TEXT NOT NULL,
                    message TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    FOREIGN KEY (student_username) REFERENCES students (username)
                )
            """)

            # Announcements posted by HOD, visible to Teachers and Students
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS announcements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message TEXT NOT NULL,
                    posted_by TEXT NOT NULL,
                    posted_at TEXT NOT NULL
                )
            """)

            # Course outline (topics) + detailed description per subject
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS course_content (
                    course_id TEXT PRIMARY KEY,
                    outline TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    FOREIGN KEY (course_id) REFERENCES courses (course_id)
                )
            """)

            # Weekly class schedule — shared by the whole section, not per-student.
            # course_id links a class to its course/teacher (NULL for non-course slots).
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS timetable (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    teacher_name TEXT NOT NULL,
                    room TEXT NOT NULL,
                    course_id TEXT
                )
            """)

        upgrade_schema()
        print("All tables created successfully.")

    except sqlite3.Error as e:
        print(f"Failed to create tables: {e}")
        raise


if __name__ == "__main__":
    create_tables()
