"""
test_department.py
Checks the whole app on a database of its own (built by seed_data.py in a temporary folder),
so your real department_system.db is never touched.

Run from the project folder:   python -m unittest test_department -v
"""

import logging
import os
import shutil
import sqlite3
import tempfile
import unittest
import warnings
from datetime import datetime, timezone
import database

# the temporary database must be chosen before anything else imports the database module
TMP_DB = os.path.join(tempfile.mkdtemp(), "test.db")
database.DB_NAME = TMP_DB

import tasks_data as td  # noqa: E402
import results_data as rd  # noqa: E402
import admin_fees as af  # noqa: E402
import fees_data as fd  # noqa: E402

import seed_data  # noqa: E402  (imported after the database path is set)
import auth  # noqa: E402
import queries as q  # noqa: E402
from constants import pk_now  # noqa: E402

warnings.filterwarnings("ignore")
logging.disable(logging.CRITICAL)

def load_login_txt():
    """login.txt is the list of accounts the tests sign in with: {(role, login ID): password}."""
    headings = {"HOD": "HOD", "TEACHERS": "Teacher", "STUDENTS": "Student"}
    accounts, role = {}, None
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "login.txt"), encoding="utf-8") as f:
        for line in f:
            text = line.strip()
            if text in headings:
                role = headings[text]
            elif not text:
                role = None
            elif role:
                login_id, password = text.rsplit(None, 1)
                accounts[(role, login_id)] = password
    return accounts


PASSWORDS = load_login_txt()

PAGES = {
    "HOD": ["Home", "Attendance", "Analytics", "Fees", "Timetable", "Coursework", "Announcements", "Problem Reports", "Change Password"],
    "Teacher": ["Home", "Attendance", "Courses", "Timetable", "Coursework", "Results", "Notifications", "Change Password"],
    "Student": ["Home", "Profile", "Student Services", "Courses", "Coursework", "Fees", "Academic Planning", "Notifications", "Change Password"],
}


def setUpModule():
    seed_data.run_seed()


def login(role, username):
    """The signed-in user, as the app keeps it in the session."""
    user = auth.verify_login(role, username, PASSWORDS[(role, username)])
    user["role"] = role
    return user


class LoginTests(unittest.TestCase):
    def test_every_login_in_login_txt_works(self):
        for (role, username), password in PASSWORDS.items():
            with self.subTest(role=role, username=username):
                self.assertIsNotNone(auth.verify_login(role, username, password))

    def test_wrong_password_and_wrong_role_are_refused(self):
        self.assertIsNone(auth.verify_login("Student", "Muneeb", "nope"))
        self.assertIsNone(auth.verify_login("Teacher", "Muneeb", PASSWORDS[("Student", "Muneeb")]))

    def test_student_can_use_roll_no_or_email(self):
        self.assertIsNotNone(auth.verify_login("Student", "F1F25BSAI0134", PASSWORDS[("Student", "Muneeb")]))
        self.assertIsNotNone(auth.verify_login("Student", "f1f25bsai0061@riphahfsd.edu.pk", PASSWORDS[("Student", "Rehan")]))

    def test_no_password_rules(self):
        self.assertIsNone(auth.password_problem("a"))
        self.assertIsNotNone(auth.password_problem(""))

    def test_five_wrong_passwords_lock_the_account(self):
        self.addCleanup(self.unlock, "Abdullah")
        for _ in range(auth.MAX_FAILED_LOGINS):
            auth.verify_login("Student", "Abdullah", "wrong")
        self.assertGreater(auth.get_lock_seconds("Student", "Abdullah"), 0)
        self.assertIsNone(auth.verify_login("Student", "Abdullah", PASSWORDS[("Student", "Abdullah")]))   # even the right one waits

    @staticmethod
    def unlock(username):
        with database.get_connection() as conn:
            conn.execute("DELETE FROM login_attempts WHERE username = ?", (username.lower(),))

    def test_old_attempts_and_expired_codes_are_purged(self):
        with database.get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO login_attempts VALUES ('Student', 'junk', 1, 1, 0)")
            conn.execute("INSERT INTO password_resets (role, username, code_hash, expires_at, created_at) "
                         "VALUES ('Student', 'junk', 'x', 1, 1)")
        auth.verify_login("Student", "Ali", PASSWORDS[("Student", "Ali")])
        with database.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM login_attempts WHERE username = 'junk'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM password_resets WHERE username = 'junk'").fetchone()[0], 0)

    def test_no_department_leak_function(self):
        self.assertFalse(hasattr(auth, "get_hod_department"))


class DataTests(unittest.TestCase):
    def test_names_are_first_names_and_teachers_have_mam_or_sir(self):
        with database.get_connection() as conn:
            students = [r[0] for r in conn.execute("SELECT full_name FROM students")]
            teachers = [r[0] for r in conn.execute("SELECT full_name FROM teachers")]
        self.assertTrue(all(" " not in name for name in students), students)
        self.assertTrue(all(name.split()[0] in ("Mam", "Sir", "Dr.") and len(name.split()) == 2 for name in teachers), teachers)

    def test_timetable_uses_the_same_teacher_names(self):
        with database.get_connection() as conn:
            known = {r[0] for r in conn.execute("SELECT full_name FROM teachers")}
            used = {r[0] for r in conn.execute("SELECT DISTINCT teacher_name FROM timetable WHERE course_id IS NOT NULL")}
        self.assertTrue(used <= known, used - known)

    def test_unused_columns_are_gone(self):
        with database.get_connection() as conn:
            for table, column in (("students", "is_cr"), ("teachers", "subject"), ("teachers", "course_id"),
                                  ("attendance", "attendance_percent")):
                columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
                self.assertNotIn(column, columns)

    def test_attendance_rows_are_unique(self):
        with database.get_connection() as conn:
            with self.assertRaises(sqlite3.IntegrityError):   # the same student and course a second time
                conn.execute("INSERT INTO attendance (course_id, student_username, lectures_attended) "
                             "SELECT course_id, student_username, 1 FROM attendance LIMIT 1")

    def test_percent_is_worked_out_not_stored(self):
        self.assertAlmostEqual(q.percent(9, 12), 75.0)
        self.assertEqual(q.percent(0, 0), 0.0)
        for row in q.get_student_attendance("Muneeb"):
            self.assertAlmostEqual(row["attendance_percent"], q.percent(row["lectures_attended"], row["total_lectures"]))

    def test_profile_never_carries_the_password_hash(self):
        self.assertNotIn("password_hash", q.get_student_profile("Muneeb"))

    def test_clock_is_pakistan_time_whatever_the_server_zone(self):
        utc_hour = datetime.now(timezone.utc).hour
        self.assertEqual(pk_now().hour, (utc_hour + 5) % 24)


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.hod, self.aqib = login("HOD", "Dr.Amina"), login("Teacher", "Sir Aqib")
        self.sehrish, self.student = login("Teacher", "Mam Sehrish"), login("Student", "Muneeb")
        self.monday = datetime(2026, 11, 2, 15, 0)

    def test_a_student_cannot_change_anything(self):
        self.assertFalse(q.save_daily_attendance(self.student, {"MT2323": {}}, self.monday)[0])
        self.assertFalse(q.update_course_attendance(self.student, "MT2323", 5, {"Muneeb": 5})[0])
        self.assertFalse(q.post_announcement(self.student, "hi")[0])

    def test_a_teacher_cannot_touch_someone_elses_course_or_the_timetable(self):
        self.assertFalse(q.update_course_attendance(self.aqib, "MT2323", 5, {"Muneeb": 5})[0])
        self.assertFalse(q.replace_timetable(self.aqib, [], "B")[0])

    def test_profiles_are_limited(self):
        self.assertIsNone(q.get_student_overview(self.student, "Rehan"))
        self.assertIsNotNone(q.get_student_overview(self.student, "Muneeb"))
        teacher_view = q.get_student_overview(self.aqib, "Muneeb")
        self.assertIsNone(teacher_view["profile"]["cnic"])
        self.assertEqual(teacher_view["degrees"], [])
        own_view = q.get_student_overview(self.student, "Muneeb")
        self.assertTrue(own_view["degrees"])

    def test_teacher_gets_only_their_own_attendance(self):
        department = self.aqib["department_id"]
        rows = q.get_all_attendance(department, ["AIXXX"])
        self.assertTrue(rows and {r["course_id"] for r in rows} == {"AIXXX"})
        self.assertEqual(q.get_all_attendance(department, []), [])
        self.assertGreater(len(q.get_all_attendance(department)), len(rows))

    def test_search_index_is_limited(self):
        self.assertEqual(q.get_search_index(self.student), [])
        teacher_courses = {e["course_id"] for e in q.get_search_index(self.aqib) if e["kind"] == "course"}
        self.assertEqual(teacher_courses, {"AIXXX"})


class AttendanceTests(unittest.TestCase):
    def setUp(self):
        self.sehrish = login("Teacher", "Mam Sehrish")
        self.amina = login("Teacher", "Dr.Amina")
        self.mariam = login("Teacher", "Mam Mariam")

    def attended(self, course_id, student):
        with database.get_connection() as conn:
            return conn.execute("SELECT lectures_attended FROM attendance WHERE course_id = ? AND student_username = ?",
                                (course_id, student)).fetchone()[0]

    def total(self, course_id):
        with database.get_connection() as conn:
            return conn.execute("SELECT total_lectures FROM courses WHERE course_id = ?", (course_id,)).fetchone()[0]

    def test_marking_waits_until_the_last_lecture_of_the_day_has_begun(self):
        # MT2323 has lectures on Monday that begin at 08:30, 12:30 and (Section A) 02:00 PM
        early = datetime(2026, 11, 2, 9, 0)
        before = self.total("MT2323")
        ok, _ = q.save_daily_attendance(self.sehrish, {"MT2323": {"Hamza": "Present"}}, early)
        self.assertFalse(ok)
        self.assertEqual(self.total("MT2323"), before)
        self.assertFalse([c for c in q.get_todays_courses(self.sehrish, early) if c["started"]])

    def test_save_edit_and_totals(self):
        late = datetime(2026, 11, 2, 16, 0)
        sheet = q.get_marking_sheet(self.sehrish, "MT2323", late)
        lectures, before_total = sheet["lectures"], self.total("MT2323")
        before = {s["username"]: self.attended("MT2323", s["username"]) for s in sheet["students"]}
        marks = {s["username"]: "Present" for s in sheet["students"]}
        marks["Hamza"] = "Absent"
        self.assertTrue(q.save_daily_attendance(self.sehrish, {"MT2323": marks}, late)[0])
        self.assertEqual(self.total("MT2323"), before_total + lectures)
        self.assertEqual(self.attended("MT2323", "Hamza"), min(before["Hamza"], before_total + lectures))
        self.assertEqual(self.attended("MT2323", "Ali"), before["Ali"] + lectures)
        marks["Hamza"] = "Present"                       # the teacher fixes a mistake
        self.assertTrue(q.save_daily_attendance(self.sehrish, {"MT2323": marks}, late)[0])
        self.assertEqual(self.attended("MT2323", "Hamza"), before["Hamza"] + lectures)
        self.assertEqual(self.total("MT2323"), before_total + lectures)   # the total did not grow again


class LabTeacherTests(unittest.TestCase):
    """Mam Amina takes the PAI lab and Mam Mariam the DSA lab: the pages of a theory teacher, on the lab days."""

    PAIRS = (("Mam Amina", "Sir Aqib", "AIXXX"), ("Mam Mariam", "Dr.Amina", "CS2124"))
    WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    def day_of(self, source_id):
        """A date (a week no other test marks) on which this course has a class, in the evening."""
        with database.get_connection() as conn:
            day = conn.execute("SELECT day FROM timetable WHERE course_id = ? LIMIT 1", (source_id,)).fetchone()[0]
        return datetime(2026, 11, 16 + self.WEEK.index(day), 18, 0)

    def total_and_attended(self, course_id, student):
        row = {r["course_id"]: r for r in q.get_student_attendance(student)}[course_id]
        return row["total_lectures"], row["lectures_attended"]

    def test_a_lab_teacher_looks_after_the_attendance_of_the_theory_course(self):
        for lab, theory, course_id in self.PAIRS:
            with self.subTest(lab=lab):
                self.assertEqual([c["course_id"] for c in q.get_teacher_courses(lab)], [course_id])
                self.assertEqual([c["course_id"] for c in q.get_teacher_courses(theory)], [course_id])
                self.assertEqual([c["course_id"] for c in q.get_teacher_courses(lab, with_labs=True)], [course_id + "-L"])
                user = login("Teacher", lab)
                self.assertTrue(q.can_view_student(user, "Ali"))
                self.assertEqual({e["course_id"] for e in q.get_search_index(user) if e["kind"] == "course"}, {course_id})

    def test_each_teacher_marks_only_the_days_of_their_own_session(self):
        for lab, theory, course_id in self.PAIRS:
            with self.subTest(lab=lab):
                lab_user, theory_user = login("Teacher", lab), login("Teacher", theory)
                items = q.get_todays_courses(lab_user, self.day_of(course_id + "-L"))
                self.assertEqual([(i["source_id"], i["course_id"]) for i in items], [(course_id + "-L", course_id)])
                self.assertIn("Lab", items[0]["course_name"])
                theory_items = q.get_todays_courses(theory_user, self.day_of(course_id))
                self.assertEqual([i["source_id"] for i in theory_items], [course_id])
                # neither can mark the other's session
                day = self.day_of(course_id)
                self.assertFalse(q.save_daily_attendance(lab_user, {course_id: {"Ali": "Present"}}, day)[0])
                self.assertFalse(q.save_daily_attendance(theory_user, {course_id + "-L": {"Ali": "Present"}}, day)[0])
                self.assertIsNone(q.get_marking_sheet(lab_user, course_id, day))
                self.assertIsNone(q.get_marking_sheet(theory_user, course_id + "-L", day))

    def test_theory_and_lab_days_add_up_in_one_attendance(self):
        for lab, theory, course_id in self.PAIRS:
            with self.subTest(lab=lab):
                lab_user, theory_user = login("Teacher", lab), login("Teacher", theory)
                lab_day, theory_day = self.day_of(course_id + "-L"), self.day_of(course_id)
                before = {s: self.total_and_attended(course_id, s) for s in ("Ali", "Hamza")}

                lab_sheet = q.get_marking_sheet(lab_user, course_id + "-L", lab_day)
                theory_sheet = q.get_marking_sheet(theory_user, course_id, theory_day)
                lab_marks = {s["username"]: "Present" for s in lab_sheet["students"]}
                lab_marks["Hamza"] = "Absent"                                  # absent in the lab only
                theory_marks = {s["username"]: "Present" for s in theory_sheet["students"]}
                self.assertTrue(q.save_daily_attendance(lab_user, {course_id + "-L": lab_marks}, lab_day)[0])
                self.assertTrue(q.save_daily_attendance(theory_user, {course_id: theory_marks}, theory_day)[0])

                lab_n, theory_n = lab_sheet["lectures"], theory_sheet["lectures"]
                after = {s: self.total_and_attended(course_id, s) for s in ("Ali", "Hamza")}
                self.assertEqual(after["Ali"][0], before["Ali"][0] + lab_n + theory_n)       # one total for both
                self.assertEqual(after["Ali"][1], before["Ali"][1] + lab_n + theory_n)
                self.assertEqual(after["Hamza"][1], min(before["Hamza"][1] + theory_n, after["Hamza"][0]))   # missed the lab
                with database.get_connection() as conn:
                    sources = {r[0] for r in conn.execute("SELECT DISTINCT source FROM attendance_log WHERE course_id = ?", (course_id,))}
                self.assertTrue({course_id, course_id + "-L"} <= sources)

    def test_a_lab_teacher_can_edit_the_course_like_the_theory_teacher(self):
        for lab, theory, course_id in self.PAIRS:
            with self.subTest(lab=lab):
                user = login("Teacher", lab)
                rows = q.get_course_attendance(course_id)
                total = rows[0]["total_lectures"]
                self.assertTrue(q.update_course_attendance(user, course_id, total, {r["student_username"]: total for r in rows})[0])
                self.assertTrue(all(r["attendance_percent"] == 100 for r in q.get_course_attendance(course_id)))
        self.assertFalse(q.update_course_attendance(login("Teacher", "Mam Sara"), "AIXXX", 5, {"Ali": 1})[0])

    def test_the_lab_teachers_pages_are_the_theory_teachers_pages(self):
        from streamlit.testing.v1 import AppTest
        for lab, theory, course_id in self.PAIRS:
            for page in ("Home", "Attendance", "Courses", "Timetable"):
                with self.subTest(lab=lab, page=page):
                    at = AppTest.from_file("app.py", default_timeout=90)
                    at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Teacher", login("Teacher", lab), page
                    at.run()
                    self.assertEqual([e.value for e in at.exception], [])
                    text = " ".join(str(m.value) for m in at.markdown)
                    if page == "Attendance":
                        self.assertIn("Mark Attendance", text)
                        self.assertIn("All Students", text)
                        self.assertIn("ov_edit_btn", [b.key for b in at.button])
                    if page == "Courses":      # the same course detail and outline as the theory teacher sees
                        theory_at = AppTest.from_file("app.py", default_timeout=90)
                        theory_at.session_state["role"], theory_at.session_state["user"] = "Teacher", login("Teacher", theory)
                        theory_at.session_state["active_section"] = "Courses"
                        theory_at.run()
                        theory_text = " ".join(str(m.value) for m in theory_at.markdown)
                        self.assertIn("Course Detail", text)
                        def course_part(page_text):      # the course itself, without the sidebar that follows it
                            start = page_text.index("#### Course Detail")
                            return page_text[start:page_text.index("<style>", start)]
                        self.assertEqual(course_part(text), course_part(theory_text))


class LoginTxtTests(unittest.TestCase):
    def test_login_txt_lists_every_account_once(self):
        with database.get_connection() as conn:
            in_db = {("HOD", r[0]) for r in conn.execute("SELECT username FROM hod")}
            in_db |= {("Teacher", r[0]) for r in conn.execute("SELECT username FROM teachers")}
            in_db |= {("Student", r[0]) for r in conn.execute("SELECT username FROM students")}
        self.assertEqual(set(PASSWORDS), in_db)

    def test_every_student_password_is_123(self):
        self.assertEqual({p for (role, _), p in PASSWORDS.items() if role == "Student"}, {"123"})


class PasswordTests(unittest.TestCase):
    """
    Forgot password: username or email (one is enough) -> code to the linked email -> code and Next -> new password
    for that username. And Change Password in the dashboards: a new password, nothing else.
    """

    SHARED = auth.DEFAULT_RESET_EMAIL

    def setUp(self):
        self.sent = []
        real = auth.send_reset_code
        auth.send_reset_code = lambda *args: (self.sent.append(args) or (True, ""))
        self.addCleanup(setattr, auth, "send_reset_code", real)
        auth.SEND_IN_BACKGROUND = False             # tests read the "sent" list right away
        self.addCleanup(setattr, auth, "SEND_IN_BACKGROUND", True)
        with database.get_connection() as conn:                       # no cooldown left over from another test
            conn.execute("DELETE FROM password_resets")
        # in tests ka mauzoo shared mailbox hai: har account ka reset email shared wala ho jata hai
        columns = {"hod": "email", "teachers": "email", "students": "approved_email"}
        with database.get_connection() as conn:
            saved = {(t, c): conn.execute(f"SELECT id, {c} FROM {t}").fetchall() for t, c in columns.items()}
            for t, c in columns.items():
                conn.execute(f"UPDATE {t} SET {c} = ?", (self.SHARED,))
        self.addCleanup(self.restore_emails, saved)

    @staticmethod
    def restore_emails(saved):
        """Test ke baad asli emails wapas rakh deta hai."""
        with database.get_connection() as conn:
            for (t, c), rows in saved.items():
                conn.executemany(f"UPDATE {t} SET {c} = ? WHERE id = ?", [(email, i) for i, email in rows])


    def restore(self, role, username):
        """Puts the original password back so no other test is affected."""
        self.addCleanup(auth.change_password, role, username, PASSWORDS[(role, username)])

    def link(self, role, username, email):
        """Gives one account an email of its own (for the length of the test)."""
        import account_emails
        account_emails.RESET_EMAILS[role][username] = email
        self.addCleanup(account_emails.RESET_EMAILS[role].pop, username, None)

    def test_the_university_email_is_the_shared_one(self):
        self.assertEqual(self.SHARED, "contact@riphahfsd.edu.pk")

    def test_a_username_is_enough_for_every_account(self):
        for (role, username) in PASSWORDS:
            with self.subTest(role=role, username=username):
                self.sent.clear()
                self.assertIsNone(auth.request_reset_code(role, username=username))
                self.assertEqual(len(self.sent), 1)
                to_email, sent_role, login_id, name, code, minutes = self.sent[0]
                self.assertEqual((to_email, sent_role, login_id), (self.SHARED, role, username))
                self.assertTrue(code.isdigit() and len(code) == 6)

    def test_the_username_does_not_need_capital_letters(self):
        auth.request_reset_code("Student", username="aLi")
        self.assertEqual(self.sent[0][2], "Ali")

    def test_an_email_alone_works_only_when_it_belongs_to_one_account(self):
        # today every account shares the admin's email: the email alone cannot tell the students apart ...
        self.assertEqual(auth.request_reset_code("Student", email=self.SHARED), auth.SHARED_EMAIL)
        self.assertEqual(auth.request_reset_code("Teacher", email=self.SHARED), auth.SHARED_EMAIL)
        self.assertEqual(self.sent, [])
        # ... but there is a single HOD, so the email is enough there
        self.assertIsNone(auth.request_reset_code("HOD", email=self.SHARED))
        self.assertEqual(self.sent[0][2], "Dr.Amina")

    def test_an_account_with_an_email_of_its_own_is_found_by_it_and_gets_the_code_there(self):
        self.link("Student", "Ali", "ali@example.com")
        self.assertIsNone(auth.request_reset_code("Student", email="ALI@example.com"))
        to_email, role, login_id, *_ = self.sent[0]
        self.assertEqual((to_email, login_id), ("ali@example.com", "Ali"))
        self.sent.clear()
        auth.request_reset_code("Student", username="Ahmad")                    # the others still use the shared one
        self.assertEqual(self.sent[0][0], self.SHARED)
        self.sent.clear()
        auth.request_reset_code("Student", email=self.SHARED)                   # Ali left the shared group
        self.assertEqual(self.sent, [])                                         # (still several students: shared)

    def test_username_and_email_have_to_agree(self):
        self.link("Student", "Ali", "ali@example.com")
        auth.request_reset_code("Student", username="Ali", email="ahmad@example.com")
        auth.request_reset_code("Student", username="Ahmad", email="ali@example.com")
        self.assertEqual(self.sent, [])
        auth.request_reset_code("Student", username="Ali", email="ali@example.com")
        self.assertEqual(len(self.sent), 1)

    def test_nothing_is_sent_for_nobody_or_the_wrong_role(self):
        for typed in ({"username": "nobody"}, {"email": "nobody@gmail.com"}, {"username": ""}, {"username": "  ", "email": " "},
                      {"username": "F1F25BSAI0013"}):                          # a roll no is not a username
            auth.request_reset_code("Student", **typed)
        auth.request_reset_code("Teacher", username="Ali")                      # a student name on the teacher card
        self.assertEqual(self.sent, [])

    def test_three_steps_change_the_password_of_that_username_only(self):
        self.restore("Student", "Ali")
        auth.request_reset_code("Student", username="Ali")
        code = self.sent[0][4]
        wrong = "000000" if code != "000000" else "111111"
        self.assertFalse(auth.check_reset_code("Student", "Ali", "", wrong)[0])               # step 2, wrong code
        self.assertTrue(auth.check_reset_code("Student", "Ali", "", code)[0])                 # step 2, right code
        self.assertTrue(auth.check_reset_code("Student", "Ali", "", code)[0])                 # Next does not use it up
        self.assertTrue(auth.reset_password_with_code("Student", "Ali", "", code, "brandnew")[0])   # step 3
        self.assertIsNotNone(auth.verify_login("Student", "Ali", "brandnew"))
        self.assertIsNone(auth.verify_login("Student", "Ali", PASSWORDS[("Student", "Ali")]))
        self.assertIsNotNone(auth.verify_login("Student", "Ahmad", PASSWORDS[("Student", "Ahmad")]))   # nobody else
        self.assertFalse(auth.reset_password_with_code("Student", "Ali", "", code, "again")[0])      # the code works once
        self.assertFalse(auth.check_reset_code("Student", "Ali", "", code)[0])

    def test_the_code_of_one_account_does_not_open_another(self):
        self.restore("Student", "Awais")
        auth.request_reset_code("Student", username="Awais")
        code = self.sent[0][4]
        self.assertFalse(auth.check_reset_code("Student", "Rehan", "", code)[0])
        self.assertFalse(auth.reset_password_with_code("Student", "Rehan", "", code, "x1")[0])
        self.assertIsNotNone(auth.verify_login("Student", "Rehan", PASSWORDS[("Student", "Rehan")]))

    def test_the_new_password_step_cannot_be_skipped(self):
        auth.request_reset_code("Student", username="Ali")
        self.assertFalse(auth.reset_password_with_code("Student", "Ali", "", "123456", "x1")[0])
        self.assertIsNotNone(auth.verify_login("Student", "Ali", PASSWORDS[("Student", "Ali")]))

    def test_five_wrong_codes_cancel_the_code(self):
        self.restore("Student", "Ahmad")
        auth.request_reset_code("Student", username="Ahmad")
        code = self.sent[0][4]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(auth.CODE_MAX_TRIES):
            auth.check_reset_code("Student", "Ahmad", "", wrong)
        self.assertFalse(auth.check_reset_code("Student", "Ahmad", "", code)[0])
        self.assertFalse(auth.reset_password_with_code("Student", "Ahmad", "", code, "x1")[0])

    def test_change_password_needs_no_current_password(self):
        for role, username in (("Student", "Abdullah"), ("Teacher", "Sir Usama"), ("HOD", "Dr.Amina")):
            with self.subTest(role=role):
                self.restore(role, username)
                self.assertEqual(auth.change_password(role, username, "fresh1"), (True, "Your password has been changed."))
                self.assertIsNotNone(auth.verify_login(role, username, "fresh1"))
        self.assertFalse(auth.change_password("Student", "Abdullah", "   ")[0])
        self.assertFalse(auth.change_password("Student", "nobody", "x")[0])

    # ------------------------------------------------------------------ the screens
    def screen(self, role):
        from streamlit.testing.v1 import AppTest
        import auth_ui
        real = auth_ui.email_is_configured
        auth_ui.email_is_configured = lambda: True
        self.addCleanup(setattr, auth_ui, "email_is_configured", real)
        at = AppTest.from_file("app.py", default_timeout=60)
        at.session_state["role"] = role
        at.run()
        [b for b in at.button if b.key == f"forgot_{role}"][0].click().run()
        return at

    @staticmethod
    def page_text(at):
        return " ".join(str(m.value) for m in at.markdown)

    @staticmethod
    def press(at, label):
        [b for b in at.button if b.label == label][0].click().run()

    def test_screen_flow_with_a_username(self):
        self.restore("Student", "Hamza")
        at = self.screen("Student")
        self.assertEqual([t.label for t in at.text_input], ["Username", "Email"])
        self.assertTrue(all(not t.placeholder for t in at.text_input))              # no "e.g." hint inside
        at.text_input(key="Student_reset_username").input("Hamza")
        self.press(at, "Send code")
        self.assertEqual((self.sent[-1][0], self.sent[-1][2]), (self.SHARED, "Hamza"))
        self.assertEqual([t.label for t in at.text_input], ["6-digit code"])
        at.text_input(key="Student_reset_code").input("000000" if self.sent[-1][4] != "000000" else "111111")
        self.press(at, "Next")                                                         # a wrong code does not pass
        self.assertEqual([t.label for t in at.text_input], ["6-digit code"])
        at.text_input(key="Student_reset_code").input(self.sent[-1][4])
        self.press(at, "Next")
        self.assertEqual([t.label for t in at.text_input], ["New password", "Confirm new password"])
        at.text_input(key="Student_reset_new").input("pasted1")
        at.text_input(key="Student_reset_confirm").input("pasted1")
        self.press(at, "Change password")
        self.assertEqual([e.value for e in at.exception], [])
        self.assertIsNotNone(auth.verify_login("Student", "Hamza", "pasted1"))
        self.assertIsNotNone(auth.verify_login("Student", "Ahmad", PASSWORDS[("Student", "Ahmad")]))

    def test_screen_flow_with_an_email(self):
        self.link("Student", "Hamza", "hamza@example.com")
        self.restore("Student", "Hamza")
        at = self.screen("Student")
        at.text_input(key="Student_reset_email").input("hamza@example.com")
        self.press(at, "Send code")
        self.assertEqual((self.sent[-1][0], self.sent[-1][2]), ("hamza@example.com", "Hamza"))
        at.text_input(key="Student_reset_code").input(self.sent[-1][4])
        self.press(at, "Next")
        at.text_input(key="Student_reset_new").input("viaemail")
        at.text_input(key="Student_reset_confirm").input("viaemail")
        self.press(at, "Change password")
        self.assertIsNotNone(auth.verify_login("Student", "Hamza", "viaemail"))

    def test_screen_asks_for_the_username_when_the_email_is_shared(self):
        at = self.screen("Student")
        at.text_input(key="Student_reset_email").input(self.SHARED)
        self.press(at, "Send code")
        self.assertEqual(self.sent, [])
        self.assertEqual([t.label for t in at.text_input], ["Username", "Email"])      # still on the first screen
        self.assertIn("type your username too", self.page_text(at).lower())

    def test_screen_needs_at_least_one_box(self):
        at = self.screen("Teacher")
        self.press(at, "Send code")
        self.assertEqual(self.sent, [])
        self.assertIn("Enter your username or your email", self.page_text(at))

    def test_a_wrong_username_looks_the_same(self):
        at = self.screen("Teacher")
        at.text_input(key="Teacher_reset_username").input("nobody")
        self.press(at, "Send code")
        self.assertEqual(self.sent, [])
        self.assertEqual([t.label for t in at.text_input], ["6-digit code"])           # the same next screen as for a real one


class MailTests(unittest.TestCase):
    """The reset email is built correctly (no real email is sent: the mail server is replaced by a recorder)."""

    def test_the_message_goes_to_the_admin_and_carries_the_code(self):
        import smtplib
        import mailer

        class FakeSMTP:
            sent = []

            def __init__(self, host, port, timeout=0):
                pass

            def starttls(self): pass

            def login(self, user, password): self.user = user

            def send_message(self, msg): FakeSMTP.sent.append(msg)

            def __enter__(self): return self

            def __exit__(self, *args): return False

        real_smtp, real_settings = smtplib.SMTP, mailer._settings
        smtplib.SMTP = FakeSMTP
        mailer._settings = lambda: {"host": "smtp.test", "port": 587, "username": "sender@test", "password": "x"}
        try:
            ok, reason = mailer.send_reset_code("f1f25bsai0134@riphahfsd.edu.pk", "Student", "Ali", "Ali", "493817", 10)
        finally:
            smtplib.SMTP, mailer._settings = real_smtp, real_settings
        self.assertEqual((ok, reason), (True, ""))
        msg = FakeSMTP.sent[0]
        self.assertEqual(msg["To"], "f1f25bsai0134@riphahfsd.edu.pk")
        self.assertIn("493817", msg.get_content())
        self.assertIn("Student - Ali", msg.get_content())

    def test_without_smtp_settings_the_send_fails_politely(self):
        import mailer
        real = mailer._settings
        mailer._settings = lambda: None
        try:
            ok, reason = mailer.send_reset_code("a@b.c", "Student", "Ali", "Ali", "123456", 10)
        finally:
            mailer._settings = real
        self.assertFalse(ok)
        self.assertIn("secrets.toml", reason)


class PageTests(unittest.TestCase):
    """Every page of every role opens without an error."""

    def open(self, role, username, page):
        from streamlit.testing.v1 import AppTest
        user = login(role, username)
        at = AppTest.from_file("app.py", default_timeout=90)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = role, user, page
        at.run()
        return at

    def test_every_page(self):
        for role, username in (("HOD", "Dr.Amina"), ("Teacher", "Sir Aqib"), ("Teacher", "Mam Mariam"),
                               ("Student", "Muneeb"), ("Student", "Hamza")):
            for page in PAGES[role]:
                with self.subTest(role=role, user=username, page=page):
                    at = self.open(role, username, page)
                    self.assertEqual([e.value for e in at.exception], [])

    def test_only_the_teacher_gets_the_marking_card(self):
        def headings(at):
            return " ".join(str(m.value) for m in at.markdown)
        teacher = headings(self.open("Teacher", "Mam Sehrish", "Attendance"))
        hod = headings(self.open("HOD", "Dr.Amina", "Attendance"))
        self.assertIn("Mark Attendance", teacher)
        self.assertIn("All Students", teacher)          # the teacher can also edit, under the marking card
        self.assertNotIn("Mark Attendance", hod)
        self.assertIn("All Students", hod)

    def test_hod_attendance_has_only_students_and_faculty(self):
        at = self.open("HOD", "Dr.Amina", "Attendance")
        self.assertEqual([t.label for t in at.tabs], ["Student attendance", "Faculty attendance"])

    def test_analytics_is_three_plain_blocks(self):
        at = self.open("HOD", "Dr.Amina", "Analytics")
        text = " ".join(str(m.value) for m in at.markdown)
        for heading in ("Average attendance", "How is each course doing?", "Students who need attention", "Total fine"):
            self.assertIn(heading, text)
        self.assertEqual([e.value for e in at.exception], [])

    def test_the_student_profile_has_no_overall_attendance_and_no_history(self):
        at = self.open("Student", "Muneeb", "Profile")
        self.assertEqual([t.label for t in at.tabs], ["Attendance", "Information", "Results"])
        text = " ".join(str(m.value).lower() for m in at.markdown)
        self.assertNotIn("overall attendance", text)

    def test_the_hod_has_an_edit_button_and_the_teacher_too(self):
        for role, username in (("HOD", "Dr.Amina"), ("Teacher", "Mam Sehrish")):
            at = self.open(role, username, "Attendance")
            self.assertIn("ov_edit_btn", [b.key for b in at.button], role)

    def test_change_password_page_asks_only_for_the_new_password(self):
        for role, username in (("HOD", "Dr.Amina"), ("Teacher", "Sir Aqib"), ("Student", "Muneeb")):
            labels = [t.label for t in self.open(role, username, "Change Password").text_input]
            self.assertEqual(labels, ["New password", "Confirm new password"], role)

    def test_no_example_hint_inside_the_id_boxes(self):
        from streamlit.testing.v1 import AppTest
        for role in ("HOD", "Teacher", "Student"):
            at = AppTest.from_file("app.py", default_timeout=60)
            at.session_state["role"] = role
            at.run()
            for box in at.text_input:
                self.assertNotIn("e.g.", box.placeholder or "", role)
                self.assertNotIn("123456", box.placeholder or "", role)

    def test_login_screens(self):
        from streamlit.testing.v1 import AppTest
        for role in ("HOD", "Teacher", "Student"):
            at = AppTest.from_file("app.py", default_timeout=60)
            at.session_state["role"] = role
            at.run()
            self.assertEqual([e.value for e in at.exception], [])

    def test_logout_clears_the_session(self):
        at = self.open("Teacher", "Sir Aqib", "Attendance")
        at.session_state["ov_edit"], at.session_state["ov_search"] = "AIXXX", "abc"
        at.run()
        [b for b in at.button if b.key == "nav_logout"][0].click().run()
        self.assertIsNone(at.session_state["user"])
        self.assertNotIn("ov_edit", at.session_state)
        self.assertNotIn("ov_search", at.session_state)

    def test_student_profile_shows_degrees_and_results(self):
        at = self.open("Student", "Muneeb", "Profile")
        text = " ".join(str(m.value) for m in at.markdown)
        self.assertIn("Degrees", text)
        self.assertIn("Term", text)


class PrivateDatabase(unittest.TestCase):
    """Base of the tests that change the database: each test works on a private copy of the seeded one."""

    def setUp(self):
        # a private copy of the seeded database, so nothing here can disturb the other tests
        self.copy = os.path.join(tempfile.mkdtemp(), "copy.db")
        shutil.copy(TMP_DB, self.copy)
        database.DB_NAME = self.copy
        self.addCleanup(setattr, database, "DB_NAME", TMP_DB)

    def rows(self, sql, *args):
        with database.get_connection() as conn:
            return conn.execute(sql, args).fetchall()

    def new_department(self, name):
        with database.get_connection() as conn:
            conn.execute("INSERT INTO departments (name) VALUES (?)", (name,))
            return conn.execute("SELECT id FROM departments WHERE name = ?", (name,)).fetchone()[0]


class DepartmentTests(PrivateDatabase):
    """Departments and sections: every person and row belongs to a department."""

    def test_a_seeded_database_is_one_department_and_everything_belongs_to_it(self):
        departments = self.rows("SELECT id, name FROM departments")
        self.assertEqual(len(departments), 1)
        self.assertEqual(departments[0][1], self.rows("SELECT department FROM hod")[0][0])
        for table in database.DEPARTMENT_TABLES:
            with self.subTest(table=table):
                self.assertEqual(self.rows(f"SELECT COUNT(*) FROM {table} WHERE department_id IS NULL")[0][0], 0)
        self.assertEqual({r[0] for r in self.rows("SELECT name FROM sections")}, {"A", "B"})

    def test_every_login_carries_its_department(self):
        department = self.rows("SELECT id FROM departments")[0][0]
        for role, username in (("HOD", "Dr.Amina"), ("Teacher", "Sir Aqib"), ("Student", "Muneeb")):
            with self.subTest(role=role):
                self.assertEqual(login(role, username)["department_id"], department)

    def test_linking_is_repeatable_and_never_moves_a_row(self):
        other = self.new_department("Software Engineering")
        with database.get_connection() as conn:
            conn.execute("UPDATE teachers SET department_id = ? WHERE username = 'Sir Aqib'", (other,))
        before = self.rows("SELECT username, department_id FROM teachers ORDER BY username")
        with database.get_connection() as conn:
            database.link_departments(conn)
            database.link_departments(conn)
        self.assertEqual(self.rows("SELECT username, department_id FROM teachers ORDER BY username"), before)
        self.assertEqual(len(self.rows("SELECT id FROM departments")), 2)

    def test_an_old_database_becomes_one_department_and_loses_nothing(self):
        counts = {t: self.rows(f"SELECT COUNT(*) FROM {t}")[0][0] for t in database.DEPARTMENT_TABLES}
        name = self.rows("SELECT name FROM departments")[0][0]
        with database.get_connection() as conn:       # what a database made before departments existed looks like
            for table in database.DEPARTMENT_TABLES:
                conn.execute(f"UPDATE {table} SET department_id = NULL")
            conn.execute("DELETE FROM sections")
            conn.execute("DELETE FROM departments")
        database.upgrade_schema()
        self.assertEqual([r[0] for r in self.rows("SELECT name FROM departments")], [name])
        for table in database.DEPARTMENT_TABLES:
            with self.subTest(table=table):
                self.assertEqual(self.rows(f"SELECT COUNT(*) FROM {table} WHERE department_id IS NULL")[0][0], 0)
                self.assertEqual(self.rows(f"SELECT COUNT(*) FROM {table}")[0][0], counts[table])
        self.assertEqual({r[0] for r in self.rows("SELECT name FROM sections")}, {"A", "B"})

    def test_rows_follow_their_owner_when_there_is_more_than_one_department(self):
        two = self.new_department("Software Engineering")
        with database.get_connection() as conn:
            conn.execute("INSERT INTO hod (username, password_hash, full_name, department, department_id) "
                         "VALUES ('Dr.Two', 'x', 'Dr. Two', 'Software Engineering', ?)", (two,))
            conn.execute("INSERT INTO teachers (username, password_hash, full_name, department_id) "
                         "VALUES ('Mam Two', 'x', 'Mam Two', ?)", (two,))
            conn.execute("INSERT INTO courses (course_id, course_name, teacher_username, total_lectures, lectures_held) "
                         "VALUES ('SE1', 'Intro', 'Mam Two', 0, 0)")
            conn.execute("INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, section) "
                         "VALUES ('Monday', '08:30 AM', '09:30 AM', 'Intro', 'Mam Two', 'R1', 'SE1', 'C')")
            conn.execute("INSERT INTO announcements (message, posted_by, posted_at) VALUES ('Hello', 'Dr. Two', '2026-11-01 09:00')")
            database.link_departments(conn)
        self.assertEqual(self.rows("SELECT department_id FROM courses WHERE course_id = 'SE1'")[0][0], two)
        self.assertEqual(self.rows("SELECT department_id FROM timetable WHERE course_id = 'SE1'")[0][0], two)
        self.assertEqual(self.rows("SELECT department_id FROM announcements WHERE posted_by = 'Dr. Two'")[0][0], two)
        self.assertEqual(self.rows("SELECT name FROM sections WHERE department_id = ?", two), [("C",)])

    def test_an_empty_database_gets_no_department_made_up(self):
        database.DB_NAME = os.path.join(tempfile.mkdtemp(), "empty.db")
        database.create_tables()
        self.assertEqual(self.rows("SELECT COUNT(*) FROM departments")[0][0], 0)


class IsolationTests(PrivateDatabase):
    """Two departments side by side: nobody sees or changes what belongs to the other one."""

    def setUp(self):
        super().setUp()
        self.one = self.rows("SELECT id FROM departments")[0][0]
        self.two = self.new_department("Software Engineering")
        with database.get_connection() as conn:       # these people never sign in, so the hash does not matter
            conn.execute("INSERT INTO hod (username, password_hash, full_name, department, department_id) "
                         "VALUES ('Dr.Two', 'x', 'Dr. Two', 'Software Engineering', ?)", (self.two,))
            conn.execute("INSERT INTO teachers (username, password_hash, full_name, department_id) "
                         "VALUES ('Mam Two', 'x', 'Mam Two', ?)", (self.two,))
            conn.execute("INSERT INTO students (username, password_hash, full_name, roll_no, section, department_id) "
                         "VALUES ('Stu Two', 'x', 'Stu Two', 'SE-1', 'A', ?)", (self.two,))
            conn.execute("INSERT INTO courses (course_id, course_name, teacher_username, total_lectures, lectures_held, "
                         "department_id) VALUES ('SE1', 'Intro to SE', 'Mam Two', 0, 0, ?)", (self.two,))
            conn.execute("INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, "
                         "section, department_id) VALUES ('Monday', '08:30 AM', '09:30 AM', 'Intro to SE', 'Mam Two', "
                         "'R1', 'SE1', 'A', ?)", (self.two,))
            database.link_departments(conn)           # lists section A of department two
        self.hod1 = login("HOD", "Dr.Amina")
        self.student1 = login("Student", "Muneeb")
        self.hod2 = {"role": "HOD", "username": "Dr.Two", "full_name": "Dr. Two", "department_id": self.two}
        self.student2 = {"role": "Student", "username": "Stu Two", "full_name": "Stu Two", "section": "A",
                         "department_id": self.two}

    def test_announcements_stay_inside_their_department(self):
        q.post_announcement(self.hod1, "Notice for department one")
        q.post_announcement(self.hod2, "Notice for department two")
        messages = lambda department: [n["message"] for n in q.get_announcements(department, 50)]
        self.assertEqual(messages(self.two), ["Notice for department two"])
        self.assertIn("Notice for department one", messages(self.one))
        self.assertNotIn("Notice for department two", messages(self.one))
        # the unread badge and "mark as read" only see the reader's own department
        self.assertEqual(q.get_unread_count(self.student2), 1)
        self.assertEqual(q.mark_announcements_read(self.student2), 1)
        self.assertEqual(q.get_unread_count(self.student2), 0)
        ids_one = {n["id"] for n in q.get_announcements(self.one, 50)}
        self.assertTrue(q.get_unread_announcement_ids(self.student1) <= ids_one)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM notification_reads WHERE username = 'stu two'")[0][0], 1)

    def test_a_hod_cannot_delete_another_departments_announcement(self):
        q.post_announcement(self.hod1, "Keep me")
        note = q.get_announcements(self.one, 50)[0]
        self.assertFalse(q.delete_announcement(self.hod2, note["id"]))
        self.assertEqual(len(self.rows("SELECT id FROM announcements WHERE id = ?", note["id"])), 1)
        self.assertTrue(q.delete_announcement(self.hod1, note["id"]))

    def test_timetables_and_sections_are_separate(self):
        self.assertEqual(q.get_sections(self.one), ["A", "B"])
        self.assertEqual(q.get_sections(self.two), ["A"])
        courses = lambda rows: {r["course_id"] for r in rows}
        self.assertEqual(courses(q.get_timetable(self.two)), {"SE1"})
        self.assertNotIn("SE1", courses(q.get_timetable(self.one)))
        # both departments have a section A, and each one has its own timetable
        self.assertEqual(courses(q.get_timetable(self.two, "A")), {"SE1"})
        self.assertNotIn("SE1", courses(q.get_timetable(self.one, "A")))

    def test_saving_a_timetable_never_touches_another_department(self):
        before = q.get_timetable(self.two)
        self.assertTrue(q.replace_timetable(self.hod1, q.get_timetable(self.one, "A"), "A")[0])   # its OWN section A
        self.assertEqual(q.get_timetable(self.two), before)                      # department two's section A is untouched
        mine = q.get_timetable(self.two, "A")
        self.assertFalse(q.replace_timetable(self.hod2, mine, "B")[0])           # B is not a section of department two
        self.assertFalse(q.replace_timetable(self.hod2, [dict(mine[0], course_id="AIXXX")], "A")[0])   # not its course

    def test_the_same_teacher_name_can_be_in_two_departments_at_the_same_time(self):
        # Dr. Amina teaches Section B of department one on Tuesday at 10:30: a person with that name in another
        # department is somebody else
        guest = {"day": "Tuesday", "start_time": "10:30 AM", "end_time": "11:30 AM", "subject": "Guest lecture",
                 "teacher_name": "Dr. Amina", "room": "R9", "course_id": None}
        self.assertTrue(q.replace_timetable(self.hod2, q.get_timetable(self.two, "A") + [guest], "A")[0])

    def test_the_courses_page_lists_subjects_with_or_without_content_but_never_labs(self):
        with database.get_connection() as conn:
            for course_id, name in (("SE2", "No content yet"), ("SE2-L", "No content yet Lab")):
                conn.execute("INSERT INTO courses (course_id, course_name, teacher_username, total_lectures, lectures_held, "
                             "department_id) VALUES (?, ?, 'Mam Two', 0, 0, ?)", (course_id, name, self.two))
            conn.row_factory = sqlite3.Row
            student = dict(conn.execute("SELECT * FROM students WHERE username = 'Stu Two'").fetchone())
        listed = {c["course_id"]: c for c in q.get_courses_with_content(self.two)}
        self.assertEqual(set(listed), {"SE1", "SE2"})
        self.assertEqual((listed["SE2"]["outline"], listed["SE2"]["detail"]), ("", ""))
        student.pop("password_hash")
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=60)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Student", dict(student, role="Student"), "Courses"
        at.run()
        self.assertFalse(at.exception)
        self.assertTrue(any("has not been added yet" in str(m.value) for m in at.markdown))

    def test_a_hod_sees_only_their_own_departments_numbers_and_lists(self):
        with database.get_connection() as conn:
            conn.execute("INSERT INTO attendance (course_id, student_username, lectures_attended) VALUES ('SE1', 'Stu Two', 0)")
            conn.execute("INSERT INTO course_content (course_id, outline, detail) VALUES ('SE1', 'Outline', 'Detail')")
        ids = lambda rows: {r["course_id"] for r in rows}
        self.assertEqual(ids(q.get_all_courses(self.two, with_labs=True)), {"SE1"})
        self.assertNotIn("SE1", ids(q.get_all_courses(self.one, with_labs=True)))
        stats = q.get_department_stats(self.two)
        self.assertEqual((stats["students"], stats["teachers"], stats["courses"], stats["sections"]), (1, 1, 1, {"A": 1}))
        self.assertEqual(q.get_department_stats(self.one)["sections"], {"A": 4, "B": 3})
        self.assertEqual({r["student_username"] for r in q.get_all_attendance(self.two)}, {"Stu Two"})
        self.assertNotIn("Stu Two", {r["student_username"] for r in q.get_all_attendance(self.one)})
        self.assertEqual(q.get_all_attendance(self.two, ["AIXXX"]), [])          # a course of the other department
        self.assertEqual(ids(q.get_courses_with_content(self.two)), {"SE1"})
        self.assertNotIn("SE1", ids(q.get_courses_with_content(self.one)))
        # the top-bar search and who may open a student's profile
        labels_two = " ".join(e["label"] for e in q.get_search_index(self.hod2))
        self.assertIn("Stu Two", labels_two)
        self.assertNotIn("Muneeb", labels_two)
        self.assertNotIn("Stu Two", " ".join(e["label"] for e in q.get_search_index(self.hod1)))
        self.assertTrue(q.can_view_student(self.hod2, "Stu Two"))
        self.assertFalse(q.can_view_student(self.hod2, "Muneeb"))
        self.assertFalse(q.can_view_student(self.hod1, "Stu Two"))
        self.assertIsNone(q.get_student_overview(self.hod2, "Muneeb"))
        self.assertIsNotNone(q.get_student_overview(self.hod1, "Muneeb"))

    def test_a_hod_changes_only_their_own_departments_data(self):
        total = lambda course: self.rows("SELECT total_lectures, lectures_held FROM courses WHERE course_id = ?", course)[0]
        before = total("AIXXX")
        self.assertFalse(q.update_course_attendance(self.hod2, "AIXXX", 5, {})[0])
        self.assertFalse(q.set_faculty_lectures(self.hod2, "AIXXX", 1)[0])
        self.assertEqual(total("AIXXX"), before)
        self.assertTrue(q.update_course_attendance(self.hod2, "SE1", 3, {})[0])
        self.assertTrue(q.set_faculty_lectures(self.hod2, "SE1", 2)[0])
        self.assertEqual(total("SE1"), (3, 2))
        self.assertTrue(q.get_audit_log(self.two))
        self.assertNotIn("SE1", {e["target"] for e in q.get_audit_log(self.one, limit=200)})
        # problem reports
        self.assertTrue(q.submit_problem_report("Stu Two", "Broken projector"))
        report = q.get_all_problem_reports(self.two)[0]
        self.assertEqual(report["message"], "Broken projector")
        self.assertNotIn("Broken projector", [r["message"] for r in q.get_all_problem_reports(self.one)])
        self.assertFalse(q.set_problem_report_status(self.hod1, report["id"], "Resolved"))
        self.assertTrue(q.set_problem_report_status(self.hod2, report["id"], "Resolved"))


class TurnedOffTests(PrivateDatabase):
    """An account the admin has turned off: it cannot sign in, it is left out of the lists and counts, nothing is deleted."""

    def turn(self, table, username, on):
        with database.get_connection() as conn:
            conn.execute(f"UPDATE {table} SET active = ? WHERE username = ?", (1 if on else 0, username))

    def test_a_turned_off_account_cannot_sign_in_and_trying_does_not_lock_it(self):
        password = PASSWORDS[("Student", "Muneeb")]
        self.turn("students", "Muneeb", False)
        for _ in range(6):
            self.assertIsNone(auth.verify_login("Student", "Muneeb", password))
        self.assertEqual(auth.get_lock_seconds("Student", "Muneeb"), 0)
        self.turn("students", "Muneeb", True)
        self.assertIsNotNone(auth.verify_login("Student", "Muneeb", password))        # back at once, never locked

    def test_every_kind_of_account_can_be_turned_off(self):
        for role, table, username in (("HOD", "hod", "Dr.Amina"), ("Teacher", "teachers", "Sir Aqib"),
                                      ("Student", "students", "Rehan")):
            with self.subTest(role=role):
                self.turn(table, username, False)
                self.assertIsNone(auth.verify_login(role, username, PASSWORDS[(role, username)]))

    def test_a_turned_off_account_gets_no_reset_code(self):
        sent = []
        real = auth.send_reset_code
        auth.send_reset_code = lambda *args: (sent.append(args) or (True, ""))
        auth.SEND_IN_BACKGROUND = False
        self.addCleanup(setattr, auth, "send_reset_code", real)
        self.addCleanup(setattr, auth, "SEND_IN_BACKGROUND", True)
        self.turn("students", "Muneeb", False)
        auth.request_reset_code("Student", username="Muneeb")
        self.assertEqual(sent, [])
        self.turn("students", "Muneeb", True)
        auth.request_reset_code("Student", username="Muneeb")
        self.assertEqual(len(sent), 1)

    def test_a_turned_off_student_leaves_the_lists_but_nothing_is_deleted(self):
        hod = login("HOD", "Dr.Amina")
        department = hod["department_id"]
        kept = lambda: self.rows("SELECT COUNT(*) FROM attendance WHERE student_username = 'Muneeb'")[0][0]
        before = kept()
        names = lambda: {r["student_username"] for r in q.get_all_attendance(department)}
        self.turn("students", "Muneeb", False)
        self.assertNotIn("Muneeb", names())
        self.assertNotIn("Muneeb", str(q.get_course_attendance("MT2323")))
        stats = q.get_department_stats(department)
        self.assertEqual((stats["students"], stats["sections"]), (6, {"A": 4, "B": 2}))
        self.assertNotIn("Muneeb", " ".join(e["label"] for e in q.get_search_index(hod)))
        self.assertEqual(kept(), before)                                              # nothing was deleted
        self.turn("students", "Muneeb", True)
        self.assertIn("Muneeb", names())
        self.assertEqual(q.get_department_stats(department)["students"], 7)

    def test_a_turned_off_student_is_not_marked_by_the_teacher(self):
        sehrish, late = login("Teacher", "Mam Sehrish"), datetime(2026, 11, 2, 16, 0)
        self.turn("students", "Muneeb", False)
        sheet = q.get_marking_sheet(sehrish, "MT2323", late)
        self.assertNotIn("Muneeb", [s["username"] for s in sheet["students"]])
        attended = lambda: self.rows("SELECT lectures_attended FROM attendance WHERE student_username = 'Muneeb' "
                                     "AND course_id = 'MT2323'")[0][0]
        logged = lambda: self.rows("SELECT COUNT(*) FROM attendance_log WHERE student_username = 'Muneeb'")[0][0]
        before, logs_before = attended(), logged()
        self.assertTrue(q.save_daily_attendance(sehrish, {"MT2323": {s["username"]: "Present" for s in sheet["students"]}}, late)[0])
        self.assertEqual((attended(), logged()), (before, logs_before))                 # nothing was marked for Muneeb

    def test_a_turned_off_teacher_is_not_counted(self):
        department = login("HOD", "Dr.Amina")["department_id"]
        before = q.get_department_stats(department)["teachers"]
        self.turn("teachers", "Sir Usama", False)
        self.assertEqual(q.get_department_stats(department)["teachers"], before - 1)

    def test_a_signed_in_person_is_signed_out_when_their_account_is_turned_off(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=60)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Student", login("Student", "Rehan"), "Home"
        at.run()
        self.assertEqual(at.session_state["user"]["username"], "Rehan")
        self.turn("students", "Rehan", False)
        at.run()
        self.assertIsNone(at.session_state["user"])
        self.assertTrue(any("turned off" in str(w.value) for w in at.warning))


class FirstPasswordTests(PrivateDatabase):
    """A person whose password was set by the admin must choose their own before anything else."""

    def force(self, table, username, on=True):
        with database.get_connection() as conn:
            conn.execute(f"UPDATE {table} SET must_change_password = ? WHERE username = ?", (1 if on else 0, username))

    def open_app(self, role="Student", username="Rehan"):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=60)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = role, login(role, username), "Home"
        return at.run()

    def type_and_save(self, at, new, confirm):
        at.text_input(key="first_password_new").input(new)
        at.text_input(key="first_password_confirm").input(confirm)
        [b for b in at.button if b.label == "Save and continue"][0].click()
        return at.run()

    def shown(self, at):
        return " ".join(str(m.value) for m in at.markdown)

    def test_existing_accounts_are_not_forced(self):
        self.assertEqual(login("Student", "Rehan")["must_change_password"], 0)
        self.assertIn("Welcome back", self.shown(self.open_app()))

    def test_a_forced_person_sees_only_the_new_password_screen(self):
        self.force("students", "Rehan", True)
        at = self.open_app()
        self.assertIn("Choose your own password", self.shown(at))
        self.assertNotIn("Welcome back", self.shown(at))
        self.assertEqual((len(at.sidebar.button), len(at.sidebar.radio)), (0, 0))           # no menu, nowhere else to go
        self.assertFalse(at.exception)

    def test_the_new_password_must_be_filled_matching_and_different(self):
        self.force("students", "Rehan", True)
        given = PASSWORDS[("Student", "Rehan")]
        at = self.open_app()
        for new, confirm, expected in (("", "", "both boxes"), ("abc", "xyz", "do not match"),
                                       (given, given, "different from the one you were given")):
            with self.subTest(new=new):
                at = self.type_and_save(at, new, confirm)
                self.assertTrue(any(expected in str(m.value) for m in at.markdown), expected)
                self.assertIn("Choose your own password", self.shown(at))
        self.assertEqual(self.rows("SELECT must_change_password FROM students WHERE username = 'Rehan'")[0][0], 1)

    def test_choosing_a_password_opens_the_dashboard_and_the_given_one_stops_working(self):
        self.force("students", "Rehan", True)
        given = PASSWORDS[("Student", "Rehan")]
        at = self.type_and_save(self.open_app(), "my-own-pw-1", "my-own-pw-1")
        self.assertIn("Welcome back", self.shown(at))
        self.assertEqual(self.rows("SELECT must_change_password FROM students WHERE username = 'Rehan'")[0][0], 0)
        self.assertIsNone(auth.verify_login("Student", "Rehan", given))
        self.assertEqual(auth.verify_login("Student", "Rehan", "my-own-pw-1")["must_change_password"], 0)

    def test_every_kind_of_account_gets_the_screen(self):
        for role, table, username in (("HOD", "hod", "Dr.Amina"), ("Teacher", "teachers", "Sir Aqib")):
            with self.subTest(role=role):
                self.force(table, username, True)
                self.assertIn("Choose your own password", self.shown(self.open_app(role, username)))

    def test_a_person_already_signed_in_is_forced_when_the_admin_resets_their_password(self):
        at = self.open_app()
        self.assertIn("Welcome back", self.shown(at))
        self.force("students", "Rehan", True)
        at.run()
        self.assertIn("Choose your own password", self.shown(at))

    def test_the_person_can_sign_out_from_that_screen(self):
        self.force("students", "Rehan", True)
        at = self.open_app()
        [b for b in at.button if b.label == "Sign out"][0].click()
        at.run()
        self.assertIsNone(at.session_state["user"])

    def test_the_rules_of_choose_new_password(self):
        self.force("students", "Rehan", True)
        given = PASSWORDS[("Student", "Rehan")]
        for password, expected in (("", "password"), (given, "different")):
            with self.subTest(password=password):
                ok, message = auth.choose_new_password("Student", "Rehan", password)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertTrue(auth.choose_new_password("Student", "Rehan", "fresh-one")[0])
        self.assertTrue(auth.change_password("Student", "Rehan", "fresh-one")[0])         # the ordinary page may repeat it

class CourseworkTests(PrivateDatabase):
    FUTURE, PAST = datetime(2035, 1, 1, 12, 0), datetime(2020, 1, 1, 12, 0)

    def setUp(self):
        super().setUp()
        self.teacher, self.other = login("Teacher", "Sir Aqib"), login("Teacher", "Mam Sehrish")
        self.hod = login("HOD", "Dr.Amina")
        self.muneeb, self.rehan = login("Student", "Muneeb"), login("Student", "Rehan")

    def post(self, due=None, title="Homework 1"):
        ok, message = td.create_task(self.teacher, "AIXXX", 1, "Assignment", title, "", 10, due or self.FUTURE)
        self.assertTrue(ok, message)
        return self.rows("SELECT MAX(id) FROM tasks")[0][0]

    def sub_id(self, task):
        return self.rows("SELECT id FROM submissions WHERE task_id = ?", task)[0][0]

    def test_only_the_teacher_of_the_course_can_post(self):
        args = ("AIXXX", 1, "Assignment", "HW", "", 10, self.FUTURE)
        self.assertTrue(td.create_task(self.teacher, *args)[0])
        for user in (self.other, self.muneeb, self.hod):
            self.assertFalse(td.create_task(user, *args)[0])

    def test_a_post_is_checked(self):
        base = dict(course_id="AIXXX", week_no=1, kind="Quiz", title="Q", description="", total_marks=5, due_at=self.FUTURE)
        for change in ({"title": " "}, {"kind": "Exam"}, {"total_marks": 0}, {"total_marks": "x"},
                       {"week_no": 999}, {"course_id": "MT2323"},
                       {"file_name": "a.pdf", "file_bytes": b"x" * (td.MAX_FILE_BYTES + 1)}):
            with self.subTest(change=change):
                self.assertFalse(td.create_task(self.teacher, **dict(base, **change))[0])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM tasks")[0][0], 0)

    def test_on_time_late_and_bad_uploads(self):
        ok, _, late = td.submit_work(self.muneeb, self.post(self.FUTURE), "a.txt", b"hi")
        self.assertEqual((ok, late), (True, False))
        ok, _, late = td.submit_work(self.muneeb, self.post(self.PAST, "Old"), "b.txt", b"hi")
        self.assertEqual((ok, late), (True, True))
        task = self.post(title="Third")
        self.assertFalse(td.submit_work(self.muneeb, task, "e.txt", b"")[0])
        self.assertFalse(td.submit_work(self.muneeb, task, "big.bin", b"x" * (td.MAX_FILE_BYTES + 1))[0])
        self.assertFalse(td.submit_work(self.hod, task, "h.txt", b"hi")[0])

    def test_resubmit_replaces_until_graded(self):
        task = self.post()
        td.submit_work(self.muneeb, task, "a.txt", b"one")
        td.submit_work(self.muneeb, task, "b.txt", b"two")
        self.assertEqual(self.rows("SELECT COUNT(*), MAX(file_name) FROM submissions WHERE task_id = ?", task)[0], (1, "b.txt"))
        sid = self.sub_id(task)
        self.assertFalse(td.grade_submission(self.teacher, sid, 11, "")[0])      # more than the total
        self.assertFalse(td.grade_submission(self.other, sid, 5)[0])             # not their course
        self.assertFalse(td.grade_submission(self.muneeb, sid, 10)[0])           # a student cannot grade
        self.assertTrue(td.grade_submission(self.teacher, sid, 8, "good")[0])
        self.assertFalse(td.submit_work(self.muneeb, task, "c.txt", b"three")[0])
        self.assertFalse(td.remove_submission(self.muneeb, task)[0])

    def test_files_are_private(self):
        task = self.post()
        td.submit_work(self.muneeb, task, "mine.txt", b"secret")
        sid = self.sub_id(task)
        for user in (self.muneeb, self.teacher, self.hod):
            self.assertEqual(td.get_file(user, "submission", sid), ("mine.txt", b"secret"))
        self.assertIsNone(td.get_file(self.rehan, "submission", sid))
        self.assertIsNone(td.get_file(self.other, "submission", sid))

    def test_lists_show_each_person_only_what_they_may_see(self):
        task = self.post()
        td.submit_work(self.muneeb, task, "a.txt", b"x")
        for user in (self.teacher, self.hod):
            rows = td.get_submissions(user, task)
            self.assertEqual(len(rows), len(q.get_course_attendance("AIXXX")))
            self.assertEqual([r["username"] for r in rows if r["submission_id"]], ["Muneeb"])
        self.assertEqual(td.get_submissions(self.muneeb, task), [])
        mine = {t["id"]: t for t in td.list_tasks(self.muneeb)}
        theirs = {t["id"]: t for t in td.list_tasks(self.rehan)}
        self.assertIsNotNone(mine[task]["submission_id"])
        self.assertIsNone(theirs[task]["submission_id"])

    def test_deleting_a_task_removes_its_submissions(self):
        task = self.post()
        td.submit_work(self.muneeb, task, "a.txt", b"x")
        self.assertFalse(td.delete_task(self.other, task)[0])
        self.assertTrue(td.delete_task(self.teacher, task)[0])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM submissions")[0][0], 0)


class ResultsTests(PrivateDatabase):
    def setUp(self):
        super().setUp()
        self.teacher, self.other = login("Teacher", "Sir Aqib"), login("Teacher", "Mam Sehrish")
        self.student = login("Student", "Muneeb")

    def cgpa(self, username):
        return self.rows("SELECT cgpa FROM students WHERE username = ?", username)[0][0]

    def test_grade_scale(self):
        for total, grade in ((95, "A+"), (80, "A"), (78, "A-"), (73, "B"), (62, "C"), (50, "D"), (49, "F")):
            self.assertEqual(rd.grade_for(total)[0], grade)

    def test_marks_are_saved_graded_and_the_cgpa_follows(self):
        before = self.cgpa("Muneeb")
        self.assertEqual(before, "3.69")
        self.assertTrue(rd.save_results(self.teacher, "AIXXX", "F26", {"Muneeb": (20, 30, 35), "Rehan": (10, 20, 20)})[0])
        row = self.rows("SELECT total_marks, grade, points, course_credits, teacher_name FROM results "
                        "WHERE student_username = 'Muneeb' AND course_code = 'AIXXX'")[0]
        self.assertEqual(row, (85, "A", 4.0, 3, "Sir Aqib"))
        self.assertEqual(self.cgpa("Muneeb"), f"{(129.1 + 12) / 38:.2f}")
        sheet = {r["username"]: r for r in rd.get_result_sheet(self.teacher, "AIXXX", "F26")}
        self.assertEqual((sheet["Muneeb"]["total_marks"], sheet["Ali"]["total_marks"]), (85, None))
        self.assertTrue(rd.save_results(self.teacher, "AIXXX", "F26", {"Muneeb": (30, 40, 30)})[0])    # edit, no duplicate
        self.assertEqual(self.rows("SELECT COUNT(*) FROM results WHERE student_username = 'Muneeb' AND course_code = 'AIXXX'")[0][0], 1)
        self.assertEqual(self.rows("SELECT grade FROM results WHERE student_username = 'Muneeb' AND course_code = 'AIXXX'")[0][0], "A+")
        self.assertTrue(q.get_student_overview(self.student, "Muneeb")["results"])
        self.assertIn(("Results",), self.rows("SELECT action FROM audit_log"))

    def test_rules(self):
        marks = {"Muneeb": (10, 10, 10)}
        self.assertFalse(rd.save_results(self.other, "AIXXX", "F26", marks)[0])          # not their course
        self.assertFalse(rd.save_results(self.student, "AIXXX", "F26", marks)[0])        # a student
        self.assertEqual(rd.get_result_sheet(self.other, "AIXXX", "F26"), [])
        for bad in ({"Muneeb": (31, 0, 0)}, {"Muneeb": (0, 41, 0)}, {"Muneeb": (-1, 0, 0)}, {"Muneeb": ("x", 0, 0)},
                    {"Nobody": (1, 1, 1)}):
            with self.subTest(bad=bad):
                self.assertFalse(rd.save_results(self.teacher, "AIXXX", "F26", bad)[0])
        self.assertFalse(rd.save_results(self.teacher, "AIXXX", " ", marks)[0])
        self.assertTrue(rd.save_results(self.teacher, "AIXXX", "F26", {"Ali": (0, 0, 0)})[0])     # all zeros: skipped
        self.assertEqual(self.rows("SELECT COUNT(*) FROM results WHERE term = 'F26'")[0][0], 0)

    def test_the_lab_teacher_enters_marks_of_the_theory_course(self):
        lab = login("Teacher", "Mam Amina")
        self.assertTrue(rd.save_results(lab, "AIXXX", "F26", {"Ali": (10, 10, 10)})[0])
        self.assertEqual(self.rows("SELECT teacher_name FROM results WHERE student_username = 'Ali' AND course_code = 'AIXXX'")[0][0], "Sir Aqib")

    def test_the_results_page_saves_marks(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=90)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Teacher", self.teacher, "Results"
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="rs_term_AIXXX").value, "F26")
        at.number_input(key="rs_AIXXX_F26_Ali_0_mid").set_value(20)
        at.number_input(key="rs_AIXXX_F26_Ali_0_sess").set_value(30)
        at.number_input(key="rs_AIXXX_F26_Ali_0_final").set_value(30)
        [b for b in at.button if b.label == "Save marks"][0].click()
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(self.rows("SELECT total_marks, grade FROM results WHERE student_username = 'Ali' AND course_code = 'AIXXX'")[0], (80, "A"))


class ExportTests(PrivateDatabase):
    """The HOD's Excel report."""

    def setUp(self):
        super().setUp()
        self.hod = login("HOD", "Dr.Amina")

    def workbook(self):
        import io
        from openpyxl import load_workbook
        import export_data
        data = export_data.attendance_workbook(self.hod["department_id"], self.hod["department"], 75, 80, 1000)
        return load_workbook(io.BytesIO(data))

    def test_the_report_has_the_three_sheets_with_the_numbers_of_the_pages(self):
        book = self.workbook()
        self.assertEqual(book.sheetnames, ["Summary", "All students", "Shortage"])
        records = q.get_all_attendance(self.hod["department_id"])
        self.assertEqual(book["All students"].max_row - 1, len(records))
        below = [r for r in records if q.percent(r["lectures_attended"], r["total_lectures"]) < 75]
        shortage = book["Shortage"]
        self.assertEqual(shortage.max_row - 1 - (1 if below else 0), len(below))              # the last row is the total
        if below:
            self.assertEqual(shortage.cell(row=shortage.max_row, column=10).value, f"=SUM(J2:J{len(below) + 1})")
            self.assertEqual(sum(shortage.cell(row=r, column=10).value for r in range(2, len(below) + 2)),
                             sum(r["credit_hours"] * 1000 for r in below))
        courses = q.get_all_courses(self.hod["department_id"])
        self.assertEqual([book["Summary"].cell(row=r, column=1).value for r in range(2, len(courses) + 2)],
                         [c["course_id"] for c in courses])
        statuses = {book["All students"].cell(row=r, column=8).value for r in range(2, book["All students"].max_row + 1)}
        self.assertTrue(statuses <= {"Good", "Warning", "Shortage"})

    def test_a_turned_off_student_and_another_department_are_not_in_it(self):
        with database.get_connection() as conn:
            conn.execute("UPDATE students SET active = 0 WHERE username = 'Muneeb'")
            conn.execute("INSERT INTO departments (name) VALUES ('Other')")
        names = {row[2].value for row in self.workbook()["All students"].iter_rows(min_row=2)}
        self.assertNotIn("Muneeb", names)
        import export_data
        other = self.rows("SELECT id FROM departments WHERE name = 'Other'")[0][0]
        import io
        from openpyxl import load_workbook
        empty = load_workbook(io.BytesIO(export_data.attendance_workbook(other, "Other", 75, 80, 1000)))
        self.assertEqual((empty["All students"].max_row, empty["Shortage"].max_row), (1, 1))

    def test_the_analytics_page_offers_the_download(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=90)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "HOD", self.hod, "Analytics"
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(at.get("download_button")), 1)


class HodFeesTests(PrivateDatabase):
    """The HOD's read-only fees page."""

    def setUp(self):
        super().setUp()
        self.hod = login("HOD", "Dr.Amina")
        self.department = self.hod["department_id"]

    def page(self, user=None):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app.py", default_timeout=90)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "HOD", user or self.hod, "Fees"
        return at.run()

    def issue_vouchers(self):
        self.assertTrue(af.set_settings(self.department, None, "F26", program_id=fd.get_settings(self.department)["fee_program_id"])[0])
        self.assertTrue(af.generate_vouchers(self.department)[0])

    def test_no_vouchers_yet(self):
        at = self.page()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertTrue(any("No fee vouchers yet" in str(m.value) for m in at.markdown))

    def test_the_hod_sees_the_numbers_of_the_department_and_cannot_change_anything(self):
        self.issue_vouchers()
        rows = fd.get_fee_report(self.department)
        self.assertEqual(len(rows), 7)
        first = rows[0]["installments"][0]
        self.assertTrue(af.record_payment(first["id"], first["amount"], 0, pk_now().date(), "Bank deposit", "SLIP-1")[0])
        at = self.page()
        self.assertEqual([e.value for e in at.exception], [])
        text = " ".join(str(m.value) for m in at.markdown)
        self.assertIn("Rs 95,000 per semester", text)
        self.assertIn(f"Rs {7 * 95000:,}", text)                                              # expected
        self.assertIn(f"Rs {first['amount']:,}", text)                                         # collected
        self.assertEqual([b.label for b in at.button if b.key and b.key.startswith(("pay", "fee_"))], [])   # nothing to press
        self.assertEqual(len(at.get("download_button")), 1)

    def test_overdue_students_are_counted(self):
        self.issue_vouchers()
        with database.get_connection() as conn:
            conn.execute("UPDATE fee_installments SET due_date = '2020-01-01' WHERE no = 1")
        at = self.page()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertTrue(any("past a due date" in str(m.value) for m in at.markdown))
        self.assertTrue(any(">7<" in str(m.value) for m in at.markdown))                       # 7 students overdue

    def test_a_turned_off_student_and_another_department_are_left_out(self):
        self.issue_vouchers()
        with database.get_connection() as conn:
            conn.execute("UPDATE students SET active = 0 WHERE username = 'Muneeb'")
        at = self.page()
        self.assertIn("6 voucher(s)", " ".join(str(m.value) for m in at.markdown))
        other = self.new_department("Other")
        stranger = {"role": "HOD", "username": "x", "full_name": "X", "department": "Other", "department_id": other}
        at = self.page(stranger)
        self.assertTrue(any("No fee vouchers yet" in str(m.value) for m in at.markdown))


if __name__ == "__main__":
    unittest.main()
