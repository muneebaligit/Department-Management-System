"""
seed_data.py
Populates the database with the real project data:
1 HOD, 8 teacher logins, 3 students, 8 course rows (6 subjects,
2 with separate labs), current-semester attendance, and
academic history / results.

Run once: python seed_data.py
If the database already exists it is deleted and rebuilt, after you type RESET to confirm.
"""

import os
import sqlite3
from account_emails import apply_emails
from sections_data import add_section_a
from auth import hash_password  # salted bcrypt, same hashing the login uses
from database import get_connection, create_tables, link_departments, DB_NAME


def _has_data():
    """True when the database already has students (an empty file made by an import does not count)."""
    conn = sqlite3.connect(DB_NAME)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return "students" in tables and conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] > 0
    finally:
        conn.close()


def reset_database():
    """
    Deletes any existing database file so this script always produces
    a fresh database matching whatever is currently written below —
    no stale data left over from a previous run.
    """
    if os.path.exists(DB_NAME):
        if _has_data():
            print(f"{DB_NAME} already holds data. Continuing deletes ALL of it "
                  "(attendance, history, changed passwords) and builds it again from this file.")
            if input("Type RESET to continue: ").strip() != "RESET":
                raise SystemExit("Cancelled. Nothing was changed.")
        os.remove(DB_NAME)
        print("Removed the old database — reseeding fresh.")


def seed_hod(cursor):
    cursor.execute("""
        INSERT OR IGNORE INTO hod (username, password_hash, full_name, department)
        VALUES (?, ?, ?, ?)
    """, ("Dr.Amina", hash_password("123"),
          "Dr. Amina", "BS Artificial Intelligence"))


def seed_teachers(cursor):
    # username, password, full_name  (who teaches which course is in seed_courses)
    teachers = [
        ("Mam Tayabba", "123", "Mam Tayabba"),
        ("Mam Sehrish", "123", "Mam Sehrish"),
        ("Dr.Amina", "123", "Dr. Amina"),
        ("Mam Mariam", "123", "Mam Mariam"),
        ("Sir Usama", "123", "Sir Usama"),
        ("Mam Sara", "123", "Mam Sara"),
        ("Sir Aqib", "123", "Sir Aqib"),
        ("Mam Amina", "123", "Mam Amina"),
    ]
    for username, password, full_name in teachers:
        cursor.execute("""
            INSERT OR IGNORE INTO teachers (username, password_hash, full_name)
            VALUES (?, ?, ?)
        """, (username, hash_password(password), full_name))


def seed_students(cursor, cgpa_by_student):
    """
    Only Muneeb's personal fields (registration no, father's name, CNIC,
    phone, approved email) are real — from his Riphah portal screenshot.
    Rehan/Awais share the institutional fields (programme, term, credit
    hours — same courses, all passed) but get NULL for personal fields
    that were never provided, rather than invented values.
    """
    cursor.execute("""
        INSERT OR IGNORE INTO students
            (username, password_hash, full_name, roll_no,
             registration_no, father_name, cnic, programme, term,
             cgpa, credit_earned, credit_attempted, credit_accepted, approved_email)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, ("Muneeb", hash_password("123"), "Muneeb", "F1F25BSAI0134",
          "F1F25BSAI0134", "Muhammad Arif", "12345-1234567-1", "BS Artificial Intelligence", "F26",
          cgpa_by_student["Muneeb"], 35, 35, 35, "F1F25BSAI0134@riphahfsd.edu.pk"))

    for username, password, full_name, roll_no in [
        ("Rehan", "123", "Rehan", "0061"),
        ("Awais", "123", "Awais", "0103"),
    ]:
        cursor.execute("""
            INSERT OR IGNORE INTO students
                (username, password_hash, full_name, roll_no,
                 programme, term, cgpa, credit_earned, credit_attempted, credit_accepted)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (username, hash_password(password), full_name, roll_no,
              "BS Artificial Intelligence", "F26", cgpa_by_student[username], 35, 35, 35))


def seed_degrees(cursor):
    """Only Muneeb has real degree-verification data — his Riphah portal screenshot."""
    degrees = [
        ("Muneeb", "Higher Secondary School Certificate",
         "F.SC./A-Levels PRE-ENGINEERING (WITH 60% & ABOVE MARKS)", "Verified", ""),
        ("Muneeb", "Secondary School Certification",
         "Matriculation", "Verified", "Inter Degree Reqd."),
    ]
    for student, level, name, status, remarks in degrees:
        cursor.execute("""
            INSERT INTO degrees (student_username, degree_level, degree_name, verification_status, remarks)
            VALUES (?, ?, ?, ?, ?)
        """, (student, level, name, status, remarks))


def seed_courses(cursor):
    # course_id, course_name, teacher_username, total_lectures
    courses = [
        ("AIXXX", "Programming for Artificial Intelligence", "Sir Aqib", 8),
        ("AIXXX-L", "Programming for Artificial Intelligence Lab", "Mam Amina", 8),
        ("CS2124", "Data Structures and Algorithms", "Dr.Amina", 11),
        ("CS2124-L", "Data Structures and Algorithms Lab", "Mam Mariam", 11),
        ("CS2201", "Computer Organization and Assembly Language", "Mam Tayabba", 9),
        ("MT2323", "Multivariable Calculus", "Mam Sehrish", 6),
        ("SS4403", "Technical and Business Writing", "Mam Sara", 9),
        ("UR-110", "Islamic Studies", "Sir Usama", 5),
    ]
    for course_id, course_name, teacher_username, total_lectures in courses:
        cursor.execute("""
            INSERT OR IGNORE INTO courses
                (course_id, course_name, teacher_username, total_lectures, credit_hours)
            VALUES (?, ?, ?, ?, ?)
        """, (course_id, course_name, teacher_username, total_lectures, 3))

    cursor.execute("UPDATE courses SET credit_hours = 2 WHERE course_id = 'UR-110'")


def insert_attendance(cursor, course_id, student_username, present):
    cursor.execute("""
        INSERT INTO attendance (course_id, student_username, lectures_attended)
        VALUES (?, ?, ?)
    """, (course_id, student_username, present))


def seed_attendance(cursor):
    # course_id, total_lectures, Muneeb's real presents (from his screenshot)
    base_attendance = [
        ("AIXXX", 8, 6),
        ("AIXXX-L", 8, 6),      # Lab mirrors Theory attendance
        ("CS2124", 11, 9),
        ("CS2124-L", 11, 9),    # Lab mirrors Theory attendance
        ("CS2201", 9, 7),
        ("MT2323", 6, 5),
        ("SS4403", 9, 9),
        ("UR-110", 5, 4),
    ]

    for course_id, total, muneeb_present in base_attendance:
        insert_attendance(cursor, course_id, "Muneeb", muneeb_present)
        insert_attendance(cursor, course_id, "Rehan", total)                       # full attendance
        insert_attendance(cursor, course_id, "Awais", max(0, muneeb_present - 1))  # close, not identical


# Reverse-engineered from Muneeb's own Total→Grade pairs in his real
# result card (e.g. 90→A+, 81/83/86/80→A, 78→A-, 70-73→B, 62→C).
GRADE_POINTS = {
    "A+": 4.0, "A": 4.0, "A-": 3.8, "B+": 3.5, "B": 3.0,
    "B-": 2.7, "C+": 2.5, "C": 2.2, "D": 1.5, "F": 0.0,
}


def _grade_from_total(total: int) -> str:
    if total >= 90:
        return "A+"
    if total >= 80:
        return "A"
    if total >= 78:
        return "A-"
    if total >= 70:
        return "B"
    if total >= 60:
        return "C"
    if total >= 50:
        return "D"
    return "F"


# Muneeb's real Result Card (Terms F25 + S26) — course, teacher, credits,
# Mid Term, Sessional, Final, Total, Grade, Points all exactly as shown
# on his Riphah portal screenshot.
MUNEEB_RESULTS = [
    ("F25", "CS1123", "Discrete Structures", "Ms.Iram Jahangir", 3, 23, 25, 33, 81, "A", 4),
    ("F25", "CS1134", "Programming Fundamentals", "Ms.Fehmida Sadaf", 4, 17, 39, 34, 90, "A+", 4),
    ("F25", "MT1323", "Applied Physics", "Dr.Mubashra Ishaq", 3, 8, 34, 20, 62, "C", 2.2),
    ("F25", "SS1423", "Application of Information and Communication Technologies", "Ms.Tayyaba Asim", 3, 14, 39, 37, 90, "A+", 4),
    ("F25", "SS1433", "Functional English", "Ms.Sara Anam", 3, 25, 24, 30, 80, "A", 4),
    ("F25", "UR110", "Understanding of Holy Quran-I", "Mr.Abdullah Muddassir", 1, 26, 23, 34, 83, "A", 4),
    ("S26", "CS1144", "Digital Logic and Design", "Ms.Tayyaba Asim", 3, 12, 38, 36, 86, "A", 4),
    ("S26", "CS2104", "Object Oriented Programming", "Ms.Fehmida Sadaf", 4, 17, 36, 33, 86, "A", 4),
    ("S26", "MT1313", "Calculus and Analytical Geometry", "Ms.Iram Jahangir", 3, 20, 26, 27, 73, "B", 3.3),
    ("S26", "QUR002", "Understanding of Holy Quran-II", "Mr.Abdullah Muddassir", 1, 24, 25, 21, 70, "B", 3),
    ("S26", "SS1413", "Expository Writing", "Mr.Muhammad Dawood Hassan", 3, 22, 28, 30, 80, "A", 4),
    ("S26", "UR220", "Ideology & Constitution of Pakistan", "Mr.Muhammad Abdullah Taimoor", 2, 17, 27, 34, 78, "A-", 3.8),
    ("S26", "UR330", "Life & Living-III (Introduction to Basic Teachings of Quran)", "Mr.Usama Ashraf", 2, 18, 27, 25, 70, "B", 3),
]


def insert_result(cursor, student, term, code, title, teacher, credits,
                   mid, sessional, final, total, grade, points):
    cursor.execute("""
        INSERT INTO results
            (student_username, term, course_code, course_title, teacher_name,
             course_credits, mid_term, sessional, final_marks, total_marks, grade, points)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (student, term, code, title, teacher, credits, mid, sessional, final, total, grade, points))


def _compute_results_data():
    """
    Builds the full results dataset (and each student's CGPA) in memory
    first, so seed_students() can use the correct CGPA before the rows
    are inserted. Rehan/Awais get derived Total/Grade/Points only — no
    invented Mid Term/Sessional/Final, since we have no real basis for
    those sub-scores.
    """
    data = {"Muneeb": [], "Rehan": [], "Awais": []}

    for term, code, title, teacher, credits, mid, sess, final, total, grade, points in MUNEEB_RESULTS:
        data["Muneeb"].append(
            (term, code, title, teacher, credits, mid, sess, final, total, grade, points))

        rehan_total = min(100, total + 8)
        rehan_grade = _grade_from_total(rehan_total)
        data["Rehan"].append(
            (term, code, title, teacher, credits, None, None, None, rehan_total, rehan_grade, GRADE_POINTS[rehan_grade]))

        awais_total = max(40, total - 6)
        awais_grade = _grade_from_total(awais_total)
        data["Awais"].append(
            (term, code, title, teacher, credits, None, None, None, awais_total, awais_grade, GRADE_POINTS[awais_grade]))

    cgpa_by_student = {}
    for student, rows in data.items():
        total_points = sum(r[4] * r[10] for r in rows)  # credits * points
        total_credits = sum(r[4] for r in rows)
        cgpa_by_student[student] = round(total_points / total_credits, 2) if total_credits else 0.0
    cgpa_by_student["Muneeb"] = 3.69  # his real, exact CGPA from the portal

    return data, cgpa_by_student


def seed_results(cursor, results_data):
    for student, rows in results_data.items():
        for term, code, title, teacher, credits, mid, sess, final, total, grade, points in rows:
            insert_result(cursor, student, term, code, title, teacher, credits,
                           mid, sess, final, total, grade, points)


def seed_course_content(cursor):
    """
    Course outline (topic-wise) and a detailed description for each of
    the 6 subjects. Researched from standard university curricula —
    DSA, Islamic Studies and Technical & Business Writing specifically
    from Riphah's own published course outlines; the other three from
    widely-used standard syllabi for these courses, written in our own
    words (not copied from any single source).
    """
    content = [
        ("AIXXX",
         "Introduction to AI & Python Refresher | Data Handling with NumPy & Pandas | "
         "Problem Solving via Search Algorithms | Introduction to Machine Learning Concepts | "
         "Supervised Learning Basics | Unsupervised Learning Basics | "
         "Working with ML Libraries (scikit-learn) | Applied Mini Project",
         "Introduces the practical programming skills needed to build AI systems, bridging core "
         "Python programming with foundational AI and machine-learning concepts. Covers classical "
         "search, decision-making under uncertainty, and an introduction to supervised and "
         "unsupervised learning, with hands-on coding throughout."),

        ("CS2124",
         "Introduction & Complexity Analysis | Arrays & Sorting Algorithms (Insertion, Selection, "
         "Bubble, Shell, Heap, Quick, Merge, Radix, Bucket Sort) | Linked Lists (Singly, Doubly, "
         "Circular) | Stacks, Queues & Priority Queues | Recursion & Backtracking | Trees (Binary "
         "Trees, BST, Traversal, Balancing, B-Trees, Splay Trees) | Graphs (Representation, "
         "Traversal, Shortest Path, Cycle Detection) | Hashing & Memory Management",
         "Covers how data is organized and manipulated efficiently in software. Students learn to "
         "choose and implement the right data structure for a problem, analyze algorithm "
         "efficiency, and apply core techniques — sorting, searching, and graph traversal — that "
         "underlie almost all computer programs."),

        ("CS2201",
         "Introduction to Computer Systems & Components | Data Representation (number systems, "
         "binary/hex) | Processor Organization & Instruction Set Architecture | Assembly Language "
         "Fundamentals (registers, addressing modes) | Arithmetic & Logic Operations | Procedures, "
         "Stack & Subroutines | Memory Organization & I/O Programming",
         "Looks beneath high-level programming languages to see how a computer actually executes "
         "instructions — at the level of the processor, memory, and registers. Students write real "
         "assembly-language programs and learn how software ultimately becomes the signals a CPU "
         "understands."),

        ("MT2323",
         "Vectors & the Geometry of Space | Vector-Valued Functions | Partial & Directional "
         "Derivatives | Maxima/Minima & Lagrange Multipliers | Double & Triple Integrals | "
         "Integrals in Polar/Cylindrical/Spherical Coordinates | Vector Calculus (Line Integrals, "
         "Green's & Stokes' Theorem)",
         "Extends single-variable calculus to functions of two or more variables. Covers how to "
         "differentiate and integrate across multiple dimensions — groundwork for the optimization "
         "and gradient-based methods used throughout machine learning."),

        ("SS4403",
         "Essentials of Technical & Business Writing | Business Letters & Professional Emails | "
         "Cover Letters & CV Writing | Executive Summaries | Report Writing | Memoranda & Meeting "
         "Minutes | Proposal Writing & Research Papers | Oral Presentations",
         "Builds the professional communication skills needed in the workplace — writing clear "
         "reports, emails, proposals, and presentations for a technical or business audience."),

        ("UR-110",
         "Introduction to Quranic Studies | Islamic Law & Jurisprudence (concepts, sources, "
         "history) | Islamic Culture & Civilization | Islamic Economic System | Islamic Political "
         "System | Islamic History",
         "Builds foundational understanding of Islamic teachings and their practical "
         "implementation — covering the Quran, Islamic law, culture and civilization, and the "
         "economic and political principles derived from Islamic sources."),
    ]

    for course_id, outline, detail in content:
        cursor.execute("""
            INSERT OR IGNORE INTO course_content (course_id, outline, detail)
            VALUES (?, ?, ?)
        """, (course_id, outline, detail))


# timetable subject -> course_id (so teachers see their own classes by course,
# not by guessing from the spelling of a teacher's name)
TIMETABLE_COURSE = {
    "Multivariable Calculus": "MT2323",
    "Data Structures and Algorithms": "CS2124",
    "Data Structures and Algorithms (Lab)": "CS2124-L",
    "Computer Organization and Assembly Language": "CS2201",
    "Computer Organization and Assembly Language (Lab)": "CS2201",
    "Technical & Business Writing": "SS4403",
    "Programming for Artificial Intelligence": "AIXXX",
    "Programming for Artificial Intelligence (Lab)": "AIXXX-L",
    "Islamic Studies": "UR-110",
}


def seed_timetable(cursor):
    # day, start_time, end_time, subject, teacher_name, room
    # From Muneeb's real BSAI 3/B timetable (aSc, generated 04-10-2026).
    # Columns in that image: 08:30, 09:30, 10:30, 11:30, 12:30 | prayer break
    # 01:30-02:00 | 02:00, 03:00, 04:00-05:00. Blank cells are free periods,
    # merged cells (labs) span 2 periods.
    schedule = [
        ("Monday", "08:30 AM", "09:30 AM", "Multivariable Calculus", "Mam Sehrish", "Room 304 (Science Block)"),
        ("Monday", "10:30 AM", "11:30 AM", "Data Structures and Algorithms", "Dr. Amina", "Room 71 (Zulfiqar Block)"),
        ("Monday", "11:30 AM", "12:30 PM", "Computer Organization and Assembly Language", "Mam Tayabba", "Room 151 (IT Block)"),
        ("Monday", "12:30 PM", "01:30 PM", "Multivariable Calculus", "Mam Sehrish", "Room 304 (Science Block)"),
        ("Monday", "02:00 PM", "03:00 PM", "Technical & Business Writing", "Mam Sara", "Room 328 (Science Block)"),
        ("Monday", "03:00 PM", "04:00 PM", "Technical & Business Writing", "Mam Sara", "Room 328 (Science Block)"),

        ("Tuesday", "09:30 AM", "10:30 AM", "Multivariable Calculus", "Mam Sehrish", "Room 300 (Science Block)"),
        ("Tuesday", "10:30 AM", "11:30 AM", "Data Structures and Algorithms", "Dr. Amina", "Room 103 (IT Block)"),
        ("Tuesday", "11:30 AM", "01:30 PM", "Computer Organization and Assembly Language (Lab)", "Mam Tayabba", "CS Lab 10, Room 311 (Science Block)"),
        ("Tuesday", "02:00 PM", "04:00 PM", "Data Structures and Algorithms (Lab)", "Mam Mariam", "CS Lab 5, Room 111 (Khadija Block)"),

        ("Wednesday", "08:30 AM", "09:30 AM", "Technical & Business Writing", "Mam Sara", "Room 325 (Science Block)"),
        ("Wednesday", "10:30 AM", "11:30 AM", "Programming for Artificial Intelligence", "Sir Aqib", "Room 45 (Zulfiqar Block)"),
        ("Wednesday", "11:30 AM", "12:30 PM", "Islamic Studies", "Sir Usama", "Room 171 (IT Block)"),
        ("Wednesday", "12:30 PM", "01:30 PM", "Data Structures and Algorithms", "Dr. Amina", "Room 100 (IT Block)"),

        ("Thursday", "08:30 AM", "09:30 AM", "Computer Organization and Assembly Language", "Mam Tayabba", "Room 171 (IT Block)"),
        ("Thursday", "10:30 AM", "11:30 AM", "Life Skill Session / Skill Development", "BSAI Semester 3rd Section B", "Room 269 (Science Block)"),
        ("Thursday", "11:30 AM", "12:30 PM", "Islamic Studies", "Sir Usama", "Room 300 (Science Block)"),
        ("Thursday", "12:30 PM", "01:30 PM", "Programming for Artificial Intelligence", "Sir Aqib", "Room 102 (IT Block)"),

        ("Friday", "08:30 AM", "10:30 AM", "Programming for Artificial Intelligence (Lab)", "Mam Amina", "CS Lab 7, Room 313 (Science Block)"),
    ]

    for day, start, end, subject, teacher_name, room in schedule:
        cursor.execute("""
            INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (day, start, end, subject, teacher_name, room, TIMETABLE_COURSE.get(subject)))


def run_seed():
    try:
        reset_database()
        create_tables()
        with get_connection() as conn:
            cursor = conn.cursor()

            results_data, cgpa_by_student = _compute_results_data()

            seed_hod(cursor)
            seed_teachers(cursor)
            seed_students(cursor, cgpa_by_student)
            seed_degrees(cursor)
            seed_courses(cursor)
            seed_attendance(cursor)
            seed_results(cursor, results_data)
            seed_course_content(cursor)
            seed_timetable(cursor)

        apply_emails()  # registered emails for "Forgot password" (see account_emails.py)
        add_section_a()  # Section A students + gaps of Section B filled (see sections_data.py)
        with get_connection() as conn:
            link_departments(conn)  # everything belongs to the department of the HOD (see database.py)
        print("Database seeded successfully.")

    except Exception as e:
        print(f"Seeding failed: {e}")
        raise


if __name__ == "__main__":
    run_seed()
