"""
Tests of the admin app:   python -m unittest test_admin -v
Every test works on its own empty database, so nothing here touches the real one.
"""
import contextlib
import io
import logging
from datetime import date, timedelta
import os
import re
import shutil
import tempfile
import unittest

import database

logging.disable(logging.CRITICAL)
_BEFORE_IMPORT = database.DB_NAME
database.DB_NAME = os.path.join(tempfile.mkdtemp(), "import.db")      # importing auth upgrades the database it finds
import auth                       # noqa: E402
import admin_data as ad           # noqa: E402
import admin_import as ai         # noqa: E402
import admin_fees as af           # noqa: E402
import fees_data as fd            # noqa: E402
import fees_pdf                   # noqa: E402
import tasks_data as td           # noqa: E402
import queries as q               # noqa: E402
database.DB_NAME = _BEFORE_IMPORT

from openpyxl import Workbook, load_workbook      # noqa: E402
from streamlit.testing.v1 import AppTest      # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ADMIN_PASSWORD = "letmein-admin"
ADMIN_HASH = auth.hash_password(ADMIN_PASSWORD)


class AdminCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.addCleanup(setattr, database, "DB_NAME", database.DB_NAME)
        database.DB_NAME = os.path.join(self.folder, "admin_test.db")
        with contextlib.redirect_stdout(io.StringIO()):
            database.create_tables()

    def rows(self, sql, *args):
        with database.get_connection() as conn:
            return conn.execute(sql, args).fetchall()

    def make_department(self, name="Software Engineering", sections="A, B", hod="Dr. Two", user="Dr.Two",
                        password="pw1", email=""):
        ok, message = ad.create_department(name, sections, hod, user, password, email)
        self.assertTrue(ok, message)
        return self.rows("SELECT id FROM departments WHERE name = ?", name)[0][0]


class DepartmentTests(AdminCase):
    def test_a_department_comes_with_its_hod_and_sections(self):
        department = self.make_department()
        self.assertEqual(q.get_sections(department), ["A", "B"])
        hod = auth.verify_login("HOD", "Dr.Two", "pw1")
        self.assertIsNotNone(hod)
        self.assertEqual((hod["department_id"], hod["department"]), (department, "Software Engineering"))
        self.assertEqual(self.rows("SELECT role, action, target FROM audit_log")[0], ("Admin", "Added department", "Software Engineering"))
        self.assertEqual(len(os.listdir(os.path.join(self.folder, "backups"))), 1)      # taken before the change

    def test_the_new_hod_starts_with_an_empty_department(self):
        department = self.make_department()
        stats = q.get_department_stats(department)
        self.assertEqual((stats["students"], stats["teachers"], stats["courses"]), (0, 0, 0))
        self.assertEqual(stats["sections"], {"A": 0, "B": 0})
        self.assertEqual(q.get_all_courses(department), [])

    def test_every_field_is_checked_and_nothing_is_made(self):
        base = dict(name="Dept", sections_text="A", hod_name="Boss", hod_username="boss", hod_password="pw", hod_email="")
        for change, expected in (({"name": ""}, "department name"), ({"hod_name": ""}, "HOD's name"),
                                 ({"hod_username": ""}, "login name"), ({"hod_username": "a@b"}, "@"),
                                 ({"hod_password": "  "}, "password"), ({"hod_email": "nope"}, "email"),
                                 ({"sections_text": "x" * 21}, "20 characters"), ({"name": "n" * 101}, "too long")):
            with self.subTest(change=change):
                ok, message = ad.create_department(**dict(base, **change))
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM departments")[0][0], 0)

    def test_duplicates_are_refused_whatever_the_letter_case(self):
        self.make_department(user="Dr.Two", email="two@x.pk")
        base = dict(sections_text="", hod_name="Boss", hod_password="pw", hod_email="")
        for change, expected in (({"name": "software engineering", "hod_username": "other"}, "already a department"),
                                 ({"name": "Other", "hod_username": "dr.two"}, "already used by another HOD"),
                                 ({"name": "Other", "hod_username": "other", "hod_email": "TWO@x.pk"}, "email is already used")):
            with self.subTest(change=change):
                ok, message = ad.create_department(**dict(base, **change))
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM departments")[0][0], 1)

    def test_sections_can_be_any_names_and_any_number(self):
        self.assertEqual(ad.parse_sections(" A, b ;A\n3,, "), (["A", "b", "3"], None))
        department = self.make_department(sections="")                      # none at the start is fine
        self.assertEqual(q.get_sections(department), [])
        self.assertTrue(ad.add_section(department, "1, 2, 10")[0])
        self.assertEqual(q.get_sections(department), ["1", "2", "10"])      # 2 comes before 10
        self.assertFalse(ad.add_section(department, "2")[0])
        self.assertTrue(ad.add_section(department, "2, 3")[0])              # only the new one is added
        self.assertEqual(q.get_sections(department), ["1", "2", "3", "10"])

    def test_a_section_in_use_cannot_be_removed(self):
        department = self.make_department(sections="1, 2")
        with database.get_connection() as conn:
            conn.execute("INSERT INTO students (username, password_hash, full_name, roll_no, section, department_id) "
                         "VALUES ('s1', 'x', 'S One', 'R1', '1', ?)", (department,))
        ok, message = ad.remove_section(department, "1")
        self.assertFalse(ok)
        self.assertIn("1 student", message)
        self.assertTrue(ad.remove_section(department, "2")[0])
        self.assertEqual(q.get_sections(department), ["1"])

    def test_renaming_a_department_also_renames_it_for_its_hod(self):
        department = self.make_department(name="Old")
        self.assertTrue(ad.update_department(department, "New")[0])
        self.assertEqual(self.rows("SELECT name FROM departments")[0][0], "New")
        self.assertEqual(self.rows("SELECT department FROM hod")[0][0], "New")
        other = self.make_department(name="Other", user="o")
        self.assertFalse(ad.update_department(other, "new")[0])

    def test_changing_a_hod_changes_only_that_departments_announcements(self):
        one = self.make_department(hod="Dr. Two", user="Dr.Two")
        two = self.make_department(name="Other", hod="Dr. Two", user="Dr.Other")      # another person, same name
        with database.get_connection() as conn:
            for department in (one, two):
                conn.execute("INSERT INTO announcements (message, posted_by, posted_at, department_id) "
                             "VALUES ('hi', 'Dr. Two', '2026-11-01 09:00', ?)", (department,))
        hod = ad.get_hod(one)
        self.assertTrue(ad.update_hod(hod["id"], "Dr. Renamed", "renamed@x.pk")[0])
        self.assertEqual(self.rows("SELECT posted_by FROM announcements WHERE department_id = ?", one)[0][0], "Dr. Renamed")
        self.assertEqual(self.rows("SELECT posted_by FROM announcements WHERE department_id = ?", two)[0][0], "Dr. Two")
        self.assertEqual(ad.get_hod(one)["email"], "renamed@x.pk")

    def test_a_new_password_unlocks_a_locked_hod(self):
        department = self.make_department(password="old")
        with database.get_connection() as conn:
            for _ in range(5):
                auth._record_failure(conn, "HOD", "Dr.Two")
        self.assertGreater(auth.get_lock_seconds("HOD", "Dr.Two"), 0)
        hod = ad.get_hod(department)
        self.assertTrue(ad.update_hod(hod["id"], hod["full_name"], "", "brand-new")[0])
        self.assertEqual(auth.get_lock_seconds("HOD", "Dr.Two"), 0)
        self.assertIsNotNone(auth.verify_login("HOD", "Dr.Two", "brand-new"))
        self.assertIsNone(auth.verify_login("HOD", "Dr.Two", "old"))


class TeacherTests(AdminCase):
    def test_a_teacher_joins_a_department_and_can_sign_in(self):
        department, other = self.make_department(), self.make_department(name="Other", user="o")
        self.assertTrue(ad.create_teacher(department, "Mam Sara", "mam.sara", "pw", "sara@x.pk")[0])
        self.assertEqual([t["username"] for t in ad.list_teachers(department)], ["mam.sara"])
        self.assertEqual(ad.list_teachers(other), [])
        self.assertEqual(auth.verify_login("Teacher", "mam.sara", "pw")["department_id"], department)
        self.assertIsNotNone(auth.verify_login("Teacher", "sara@x.pk", "pw"))          # also by email

    def test_teacher_entries_are_checked(self):
        department = self.make_department()
        self.assertTrue(ad.create_teacher(department, "Mam Sara", "mam.sara", "pw", "sara@x.pk")[0])
        self.assertTrue(ad.create_teacher(department, "Dr. Two", "Dr.Two", "pw")[0])      # a HOD's login name is free for a teacher
        for args, expected in (((department, "", "u1", "pw"), "teacher's name"), ((department, "X", "", "pw"), "login name"),
                               ((department, "X", "a@b", "pw"), "@"), ((department, "X", "u2", ""), "password"),
                               ((department, "X", "MAM.SARA", "pw"), "already used"),
                               ((department, "X", "u3", "pw", "SARA@x.pk"), "email is already used"),
                               ((department, "X", "u4", "pw", "bad"), "email"), ((999, "X", "u5", "pw"), "department")):
            with self.subTest(args=args):
                ok, message = ad.create_teacher(*args)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual(len(ad.list_teachers(department)), 2)

    def test_renaming_a_teacher_changes_only_their_own_departments_timetable(self):
        one, two = self.make_department(), self.make_department(name="Other", user="o")
        ad.create_teacher(one, "Mam Same", "t1", "pw")
        ad.create_teacher(two, "Mam Same", "t2", "pw")                        # another person with the same name
        with database.get_connection() as conn:
            for department in (one, two):
                conn.execute("INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, "
                             "section, department_id) VALUES ('Monday', '08:30 AM', '09:30 AM', 'X', 'Mam Same', 'R', "
                             "NULL, 'A', ?)", (department,))
        teacher = ad.list_teachers(one)[0]
        self.assertTrue(ad.update_teacher(teacher["id"], "Mam New", "new@x.pk", "fresh")[0])
        names = lambda department: self.rows("SELECT teacher_name FROM timetable WHERE department_id = ?", department)[0][0]
        self.assertEqual((names(one), names(two)), ("Mam New", "Mam Same"))
        self.assertIsNotNone(auth.verify_login("Teacher", "t1", "fresh"))
        self.assertFalse(ad.update_teacher(teacher["id"], "Mam New", "BAD")[0])
        self.assertFalse(ad.update_teacher(99999, "X")[0])


class CourseTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department()
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        ad.create_teacher(self.dept, "Sir Ali", "ali", "pw")

    def test_a_course_is_added_with_its_teacher_and_content(self):
        ok, message = ad.create_course(self.dept, "CS101", "Intro to CS", "sara", 4, "Variables\nLoops \n\nFunctions", "About it")
        self.assertTrue(ok, message)
        row = self.rows("SELECT course_name, teacher_username, total_lectures, lectures_held, department_id "
                        "FROM courses WHERE course_id = 'CS101'")[0]
        self.assertEqual(row, ("Intro to CS", "sara", 4, 4, self.dept))
        content = q.get_courses_with_content(self.dept)[0]
        self.assertEqual((content["outline"], content["detail"]), ("Variables | Loops | Functions", "About it"))
        self.assertEqual([c["course_id"] for c in q.get_all_courses(self.dept)], ["CS101"])
        self.assertIn(("Added course",), self.rows("SELECT action FROM audit_log"))

    def test_a_course_without_an_outline_still_shows_to_students(self):
        self.assertTrue(ad.create_course(self.dept, "CS102", "No outline yet", "sara")[0])
        course = q.get_courses_with_content(self.dept)[0]
        self.assertEqual((course["course_id"], course["outline"], course["detail"]), ("CS102", "", ""))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM course_content")[0][0], 0)

    def test_course_entries_are_checked(self):
        other = self.make_department(name="Other", user="o")
        ad.create_teacher(other, "Outsider", "outsider", "pw")
        ad.create_course(self.dept, "TAKEN", "Taken", "sara")
        base = dict(course_id="CS1", course_name="Name", teacher_username="sara")
        for change, expected in (({"course_id": ""}, "course ID"), ({"course_id": "has space"}, "no spaces"),
                                 ({"course_id": "X" * 21}, "too long"), ({"course_id": "CS1-L"}, "-L"),
                                 ({"course_name": ""}, "course name"), ({"course_name": "Physics Lab"}, "Lab"),
                                 ({"course_id": "taken"}, "already a course"),
                                 ({"teacher_username": "outsider"}, "this department's teachers"),
                                 ({"teacher_username": "nobody"}, "this department's teachers"),
                                 ({"total_lectures": -1}, "negative"), ({"total_lectures": "x"}, "number")):
            with self.subTest(change=change):
                ok, message = ad.create_course(self.dept, **dict(base, **change))
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual([c["course_id"] for c in ad.list_courses(self.dept)], ["TAKEN"])
        self.assertEqual(ad.list_courses(other), [])

    def test_a_lab_belongs_to_its_course(self):
        ad.create_course(self.dept, "CS101", "Intro to CS", "sara", 2)
        self.assertTrue(ad.create_lab(self.dept, "CS101", "ali")[0])
        lab = self.rows("SELECT course_name, teacher_username, total_lectures FROM courses WHERE course_id = 'CS101-L'")[0]
        self.assertEqual(lab, ("Intro to CS Lab", "ali", 0))
        self.assertEqual([c["course_id"] for c in q.get_all_courses(self.dept)], ["CS101"])              # labs stay out
        self.assertEqual([c["course_id"] for c in q.get_all_courses(self.dept, with_labs=True)], ["CS101", "CS101-L"])
        self.assertEqual(q.theory_id("CS101-L"), "CS101")                  # its attendance counts in the course
        self.assertEqual([c["is_lab"] for c in ad.list_courses(self.dept)], [False, True])
        for args in ((self.dept, "CS101", "ali"), (self.dept, "CS101-L", "ali"), (self.dept, "NOPE", "ali"),
                     (self.dept, "CS101", "nobody")):
            with self.subTest(args=args):
                self.assertFalse(ad.create_lab(*args)[0])

    def test_renaming_and_reassigning_a_course_updates_the_timetable_too(self):
        ad.create_course(self.dept, "CS101", "Intro to CS", "sara")
        ad.create_lab(self.dept, "CS101", "ali")
        with database.get_connection() as conn:
            for course, subject, teacher in (("CS101", "Intro to CS", "Mam Sara"), ("CS101-L", "Intro to CS (Lab)", "Sir Ali")):
                conn.execute("INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, "
                             "section, department_id) VALUES ('Monday', '08:30 AM', '09:30 AM', ?, ?, 'R', ?, 'A', ?)",
                             (subject, teacher, course, self.dept))
        self.assertTrue(ad.update_course("CS101", "Intro Renamed", "ali", "Topic A", "Details")[0])
        names = dict(self.rows("SELECT course_id, course_name FROM courses"))
        self.assertEqual((names["CS101"], names["CS101-L"]), ("Intro Renamed", "Intro Renamed Lab"))
        timetable = {r[0]: r[1:] for r in self.rows("SELECT course_id, subject, teacher_name FROM timetable")}
        self.assertEqual(timetable["CS101"], ("Intro Renamed", "Sir Ali"))
        self.assertEqual(timetable["CS101-L"], ("Intro Renamed (Lab)", "Sir Ali"))
        self.assertEqual(q.get_courses_with_content(self.dept)[0]["outline"], "Topic A")
        # a lab only changes its teacher, never its name
        self.assertTrue(ad.update_course("CS101-L", "ignored", "sara")[0])
        self.assertEqual(self.rows("SELECT course_name, teacher_username FROM courses WHERE course_id = 'CS101-L'")[0],
                         ("Intro Renamed Lab", "sara"))
        self.assertEqual(self.rows("SELECT teacher_name FROM timetable WHERE course_id = 'CS101-L'")[0][0], "Mam Sara")
        # emptying the outline and detail removes the content row
        self.assertTrue(ad.update_course("CS101", "Intro Renamed", "ali", "", "")[0])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM course_content")[0][0], 0)

    def test_a_course_edit_is_checked(self):
        other = self.make_department(name="Other", user="o")
        ad.create_teacher(other, "Outsider", "outsider", "pw")
        ad.create_course(self.dept, "CS101", "Intro to CS", "sara")
        for args, expected in ((("CS101", "X", "outsider"), "this department's teachers"), (("NOPE", "X", "sara"), "not found"),
                               (("CS101", "Physics Lab", "sara"), "Lab"), (("CS101", "", "sara"), "course name")):
            with self.subTest(args=args):
                ok, message = ad.update_course(*args)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual(self.rows("SELECT course_name, teacher_username FROM courses")[0], ("Intro to CS", "sara"))

    def test_credit_hours_are_saved_with_the_course(self):
        self.assertTrue(ad.create_course(self.dept, "CS103", "Credits", "sara", credit_hours=2)[0])
        self.assertEqual(ad.get_course("CS103")["credit_hours"], 2)
        self.assertFalse(ad.create_course(self.dept, "CS104", "Too many", "sara", credit_hours=9)[0])
        self.assertTrue(ad.update_course("CS103", "Credits", "sara", credit_hours=3)[0])
        self.assertEqual(ad.get_course("CS103")["credit_hours"], 3)


class StudentTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department(sections="A, B")
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        for course_id, name in (("C1", "First"), ("C2", "Second"), ("C3", "Third")):
            ad.create_course(self.dept, course_id, name, "sara")
        ad.create_lab(self.dept, "C1", "sara")

    def student(self, username="s1", roll="R1", section="A", **more):
        ok, message = ad.create_student(self.dept, more.pop("full_name", "Student One"), username, "pw", roll, section, **more)
        self.assertTrue(ok, message)
        return self.rows("SELECT id FROM students WHERE username = ?", username)[0][0]

    def taken(self, username):
        return [r[0] for r in self.rows("SELECT course_id FROM attendance WHERE student_username = ? ORDER BY course_id", username)]

    def test_a_student_is_added_with_every_detail_and_the_departments_courses(self):
        self.student("ali", "R-1", "a", full_name="Ali Raza", registration_no="REG-1", father_name="Raza",
                     cnic="1234512345671", term="F26", email="ali@x.pk", cgpa="3.5", credit_earned="30",
                     credit_attempted="33", credit_accepted="30")
        row = self.rows("SELECT full_name, roll_no, registration_no, father_name, cnic, programme, term, cgpa, credit_earned, "
                        "credit_attempted, credit_accepted, approved_email, section, department_id FROM students")[0]
        self.assertEqual(row, ("Ali Raza", "R-1", "REG-1", "Raza", "12345-1234567-1", "Software Engineering", "F26", "3.50",
                               30, 33, 30, "ali@x.pk", "A", self.dept))
        self.assertEqual(self.taken("ali"), ["C1", "C2", "C3"])                       # the lab C1-L is not taken
        self.assertEqual(self.rows("SELECT SUM(lectures_attended) FROM attendance")[0][0], 0)
        for who in ("ali", "R-1", "reg-1", "ALI@x.pk"):                               # any of the four signs in
            with self.subTest(who=who):
                self.assertEqual(auth.verify_login("Student", who, "pw")["department_id"], self.dept)
        self.assertEqual(len(q.get_student_attendance("ali")), 3)
        self.assertIn(("Added student",), self.rows("SELECT action FROM audit_log"))

    def test_only_the_required_fields_are_needed(self):
        self.student(courses="none")
        row = self.rows("SELECT registration_no, father_name, cnic, term, cgpa, credit_earned, approved_email, programme "
                        "FROM students")[0]
        self.assertEqual(row, (None, None, None, None, None, None, None, "Software Engineering"))
        self.assertEqual(self.taken("s1"), [])

    def test_same_as_the_section_follows_what_the_section_already_takes(self):
        ids = [self.student(f"s{i}", f"R{i}", "A", courses="all") for i in (1, 2, 3)]
        for student_id in ids[:2]:                                           # two of the three drop C3
            self.assertTrue(ad.update_student(student_id, "S", "A", f"R{student_id}", courses=["C1", "C2"])[0])
        self.student("s4", "R4", "A")                                        # default = same as the section
        self.assertEqual(self.taken("s4"), ["C1", "C2"])                     # C3 is taken by 1 of 3 only
        self.student("b1", "RB1", "B")                                       # an empty section: every course
        self.assertEqual(self.taken("b1"), ["C1", "C2", "C3"])
        self.student("b2", "RB2", "B", courses="none")
        ad.update_student(self.rows("SELECT id FROM students WHERE username = 'b2'")[0][0], "S", "B", "RB2", courses=["C3"])
        self.student("b3", "RB3", "B")                                       # b1 takes all three, b2 only C3: half is enough
        self.assertEqual(self.taken("b3"), ["C1", "C2", "C3"])

    def test_student_entries_are_checked_and_nothing_is_made(self):
        base = dict(full_name="S", username="s1", password="pw", roll_no="R1", section="A")
        for change, expected in (({"full_name": ""}, "student's name"), ({"username": ""}, "login name"),
                                 ({"username": "a@b"}, "@"), ({"password": ""}, "password"), ({"roll_no": ""}, "roll number"),
                                 ({"section": ""}, "section"), ({"section": "Z"}, "does not exist"),
                                 ({"email": "bad"}, "email"), ({"cnic": "123"}, "13 digits"), ({"cnic": "abc"}, "digits and dashes"),
                                 ({"cgpa": "5"}, "CGPA"), ({"cgpa": "x"}, "CGPA"), ({"credit_earned": "-1"}, "whole number"),
                                 ({"credit_earned": "x"}, "whole number"), ({"registration_no": "R" * 31}, "too long"),
                                 ({"courses": ["NOPE"]}, "not a course"), ({"courses": ["C1-L"]}, "not a course")):
            with self.subTest(change=change):
                ok, message = ad.create_student(self.dept, **dict(base, **change))
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertFalse(ad.create_student(999, **base)[0])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM students")[0][0], 0)

    def test_a_students_sign_in_values_are_never_shared(self):
        self.student("ali", "R1", "A", registration_no="REG1", email="ali@x.pk")
        base = dict(full_name="Other", username="o1", password="pw", roll_no="R9", section="A")
        for change in ({"username": "r1"}, {"roll_no": "ALI"}, {"registration_no": "ali@x.pk"}, {"email": "ali@x.pk"},
                       {"registration_no": "REG1"}, {"roll_no": "reg1"}, {"username": "ALI"}):
            with self.subTest(change=change):
                ok, message = ad.create_student(self.dept, **dict(base, **change))
                self.assertFalse(ok)
                self.assertIn("already used", message)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM students")[0][0], 1)
        self.student("same", "same", "A")                                    # one student may use one value for several

    def test_a_section_belongs_to_one_department(self):
        other = self.make_department(name="Other", sections="Z", user="o")
        self.assertFalse(ad.create_student(self.dept, "S", "s1", "pw", "R1", "Z")[0])
        self.assertTrue(ad.create_student(other, "S", "s1", "pw", "R1", "Z")[0])
        self.assertEqual([s["username"] for s in ad.list_students(other)], ["s1"])
        self.assertEqual(ad.list_students(self.dept), [])

    def test_a_student_is_edited(self):
        student_id = self.student("ali", "R1", "A", full_name="Ali")
        other_id = self.student("bob", "R2", "A", full_name="Bob")
        with database.get_connection() as conn:
            for _ in range(5):
                auth._record_failure(conn, "Student", "ali")
        ok, message = ad.update_student(student_id, "Ali Khan", "b", "R10", registration_no="REG10", cnic="1234512345671",
                                        cgpa="3.8", new_password="fresh", courses=None)
        self.assertTrue(ok, message)
        student = ad.get_student(student_id)
        self.assertEqual((student["full_name"], student["section"], student["roll_no"], student["cgpa"]), ("Ali Khan", "B", "R10", "3.80"))
        self.assertEqual(self.taken("ali"), ["C1", "C2", "C3"])                  # courses=None leaves them alone
        self.assertIsNotNone(auth.verify_login("Student", "ali", "fresh"))          # new password, and no longer locked
        self.assertIsNone(auth.verify_login("Student", "ali", "pw"))
        self.assertNotIn("password_hash", student)
        for args, expected in (((student_id, "X", "Z", "R10"), "does not exist"), ((student_id, "X", "A", "R2"), "already used"),
                               ((99999, "X", "A", "R5"), "not found"), ((student_id, "", "A", "R10"), "student's name")):
            with self.subTest(args=args):
                ok, message = ad.update_student(*args)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertEqual(ad.get_student(other_id)["roll_no"], "R2")

    def test_courses_are_added_and_taken_away_and_attendance_is_not_lost_by_accident(self):
        student_id = self.student("ali", "R1", "A")
        update = lambda courses, **kw: ad.update_student(student_id, "Student One", "A", "R1", courses=courses, **kw)
        self.assertTrue(update(["C1"])[0])                                          # C2 and C3 had no attendance
        self.assertEqual(self.taken("ali"), ["C1"])
        self.assertTrue(update(["C1", "C2"])[0])                                    # C2 comes back at 0
        self.assertEqual(self.rows("SELECT lectures_attended FROM attendance WHERE course_id = 'C2'")[0][0], 0)
        with database.get_connection() as conn:
            conn.execute("UPDATE attendance SET lectures_attended = 5 WHERE course_id = 'C1'")
            conn.execute("INSERT INTO attendance_log (course_id, lecture_date, source, student_username, status, lectures, "
                         "marked_by, marked_at) VALUES ('C1', '2026-11-02', 'C1', 'ali', 'Present', 1, 'x', '2026-11-02 09:00')")
        ok, message = update(["C2"])
        self.assertFalse(ok)
        self.assertIn("Tick", message)
        self.assertEqual(self.taken("ali"), ["C1", "C2"])                           # nothing was removed
        self.assertTrue(update(["C2"], delete_attendance=True)[0])
        self.assertEqual(self.taken("ali"), ["C2"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM attendance_log")[0][0], 0)
        self.assertFalse(update(["C1-L"])[0])                                       # a lab is not taken

    def test_the_hod_and_the_main_app_see_the_new_student(self):
        self.student("ali", "R1", "A", full_name="Ali Raza")
        hod = dict(auth.verify_login("HOD", "Dr.Two", "pw1"), role="HOD")
        self.assertEqual(q.get_department_stats(self.dept)["students"], 1)
        self.assertEqual({r["student_username"] for r in q.get_all_attendance(self.dept)}, {"ali"})
        self.assertIn("Ali Raza", " ".join(e["label"] for e in q.get_search_index(hod)))
        self.assertIsNotNone(q.get_student_overview(hod, "ali"))
        other = self.make_department(name="Other", user="o", sections="")
        self.assertEqual(q.get_all_attendance(other), [])


class FirstPasswordTests(AdminCase):
    """A password set in the admin app is the person's password: nothing more is asked (unless the switch is turned on)."""

    def flag(self, role, username, password="pw"):
        return auth.verify_login(role, username, password)["must_change_password"]

    def switch_on(self):
        self.addCleanup(setattr, ad, "ASK_FOR_NEW_PASSWORD", ad.ASK_FOR_NEW_PASSWORD)
        ad.ASK_FOR_NEW_PASSWORD = True

    def make_everyone(self):
        department = self.make_department(sections="A", password="pw")
        ad.create_teacher(department, "Mam Sara", "sara", "pw")
        ad.create_course(department, "C1", "First", "sara")
        ad.create_student(department, "Ali", "ali", "pw", "R1", "A")
        ai.import_students(department, [{"row": 2, "full_name": "Bob", "roll_no": "R2", "section": "A", "password": "pw"}], commit=True)
        return department

    def test_a_new_account_goes_straight_to_the_dashboard_with_the_password_set_in_the_admin_app(self):
        self.make_everyone()
        for role, username in (("HOD", "Dr.Two"), ("Teacher", "sara"), ("Student", "ali"), ("Student", "R2")):
            with self.subTest(role=role, username=username):
                self.assertEqual(self.flag(role, username), 0)
        user = dict(auth.verify_login("Teacher", "sara", "pw"), role="Teacher")
        at = AppTest.from_file(os.path.join(HERE, "app.py"), default_timeout=60)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Teacher", user, "Home"
        at.run()
        text = " ".join(str(m.value) for m in at.markdown)
        self.assertIn("Welcome back", text)
        self.assertNotIn("Choose your own password", text)

    def test_a_password_the_admin_resets_is_not_asked_for_again_either(self):
        department = self.make_everyone()
        ids = {"Teacher": ad.list_teachers(department)[0]["id"], "HOD": ad.get_hod(department)["id"]}
        student_id = ad.list_students(department)[0]["id"]
        self.assertTrue(ad.update_teacher(ids["Teacher"], "Mam Sara", "", "reset-1")[0])
        self.assertTrue(ad.update_hod(ids["HOD"], "Dr. Two", "", "reset-2")[0])
        self.assertTrue(ad.update_student(student_id, "Ali", "A", "R1", new_password="reset-3", courses=None)[0])
        for role, username, password in (("Teacher", "sara", "reset-1"), ("HOD", "Dr.Two", "reset-2"), ("Student", "ali", "reset-3")):
            with self.subTest(role=role):
                self.assertEqual(self.flag(role, username, password), 0)

    def test_with_the_switch_on_everything_made_or_reset_must_be_replaced_by_the_person(self):
        self.switch_on()
        department = self.make_everyone()
        for role, username in (("HOD", "Dr.Two"), ("Teacher", "sara"), ("Student", "ali"), ("Student", "R2")):
            with self.subTest(role=role, username=username):
                self.assertEqual(self.flag(role, username), 1)
        ids = {"Teacher": ad.list_teachers(department)[0]["id"], "Student": ad.list_students(department)[0]["id"],
               "HOD": ad.get_hod(department)["id"]}
        users = {"Teacher": "sara", "Student": "ali", "HOD": "Dr.Two"}
        edit = {"Teacher": lambda p="": ad.update_teacher(ids["Teacher"], "Mam Sara K", "", p),
                "Student": lambda p="": ad.update_student(ids["Student"], "Ali K", "A", "R1", new_password=p, courses=None),
                "HOD": lambda p="": ad.update_hod(ids["HOD"], "Dr. Two K", "", p)}
        for role, username in users.items():
            with self.subTest(role=role):
                password = "pw" if role != "HOD" else "pw"
                self.assertTrue(auth.choose_new_password(role, username, "mine-1")[0])
                self.assertEqual(auth.verify_login(role, username, "mine-1")["must_change_password"], 0)
                self.assertTrue(edit[role]()[0])                                           # details only: stays 0
                self.assertEqual(auth.verify_login(role, username, "mine-1")["must_change_password"], 0)
                self.assertTrue(edit[role]("reset-by-admin")[0])                           # a password the admin sets: forced again
                self.assertEqual(auth.verify_login(role, username, "reset-by-admin")["must_change_password"], 1)
                self.assertIsNone(auth.verify_login(role, username, password))


class StatusTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department(sections="A")
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        ad.create_teacher(self.dept, "Sir Ali", "ali", "pw")
        for course_id, name in (("C1", "First"), ("C2", "Second"), ("C3", "Third")):
            ad.create_course(self.dept, course_id, name, "sara")

    def id_of(self, table, username):
        return self.rows(f"SELECT id FROM {table} WHERE username = ?", username)[0][0]

    def test_a_student_is_turned_off_and_on(self):
        ad.create_student(self.dept, "S", "s1", "pw", "R1", "A")
        student_id = self.id_of("students", "s1")
        ok, message = ad.set_account_active("Student", student_id, False)
        self.assertTrue(ok, message)
        self.assertIsNone(auth.verify_login("Student", "s1", "pw"))
        self.assertFalse(ad.list_students(self.dept)[0]["active"])
        self.assertEqual(q.get_department_stats(self.dept)["students"], 0)
        self.assertEqual(len(self.rows("SELECT * FROM attendance WHERE student_username = 's1'")), 3)   # nothing deleted
        self.assertTrue(ad.set_account_active("Student", student_id, False)[0])          # already off: nothing to do
        self.assertTrue(ad.set_account_active("Student", student_id, True)[0])
        self.assertIsNotNone(auth.verify_login("Student", "s1", "pw"))
        self.assertEqual([r[0] for r in self.rows("SELECT action FROM audit_log WHERE action LIKE 'Turned%' ORDER BY id")],
                         ["Turned off", "Turned on"])

    def test_a_teacher_with_courses_cannot_be_turned_off(self):
        sara, ali = self.id_of("teachers", "sara"), self.id_of("teachers", "ali")
        ok, message = ad.set_account_active("Teacher", sara, False)
        self.assertFalse(ok)
        self.assertIn("3 course(s)", message)
        self.assertTrue(ad.set_account_active("Teacher", ali, False)[0])                 # Sir Ali teaches nothing
        self.assertIsNone(auth.verify_login("Teacher", "ali", "pw"))
        self.assertFalse(ad.create_course(self.dept, "C9", "Nine", "ali")[0])            # and cannot be given a course
        self.assertFalse(ad.update_course("C1", "First", "ali")[0])
        self.assertEqual(q.get_department_stats(self.dept)["teachers"], 1)
        self.assertTrue(ad.set_account_active("Teacher", ali, True)[0])
        self.assertTrue(ad.create_course(self.dept, "C9", "Nine", "ali")[0])

    def test_a_hod_can_be_turned_off_and_on(self):
        hod = ad.get_hod(self.dept)
        self.assertTrue(ad.set_account_active("HOD", hod["id"], False)[0])
        self.assertIsNone(auth.verify_login("HOD", "Dr.Two", "pw1"))
        self.assertEqual((ad.get_hod(self.dept)["active"], ad.list_departments()[0]["hod_active"]), (0, 0))
        self.assertTrue(ad.set_account_active("HOD", hod["id"], True)[0])
        self.assertIsNotNone(auth.verify_login("HOD", "Dr.Two", "pw1"))
        self.assertFalse(ad.set_account_active("Janitor", 1, False)[0])
        self.assertFalse(ad.set_account_active("HOD", 999, False)[0])

    def test_turned_off_students_do_not_decide_the_default_courses(self):
        ad.create_student(self.dept, "S1", "s1", "pw", "R1", "A", courses=["C1", "C2"])
        ad.create_student(self.dept, "S2", "s2", "pw", "R2", "A", courses=["C3"])
        ad.set_account_active("Student", self.id_of("students", "s2"), False)
        ad.create_student(self.dept, "S3", "s3", "pw", "R3", "A")                     # the default: like the section
        self.assertEqual(self.rows("SELECT course_id FROM attendance WHERE student_username = 's3' ORDER BY 1"),
                         [("C1",), ("C2",)])


class ImportTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department(sections="A, B")
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        for course_id, name in (("C1", "First"), ("C2", "Second"), ("C3", "Third")):
            ad.create_course(self.dept, course_id, name, "sara")

    def row(self, number, name="Ali", roll="R1", section="A", **more):
        return {"row": number, "full_name": name, "roll_no": roll, "section": section, **more}

    def test_a_csv_is_read_whatever_the_spelling_of_its_headings(self):
        data = "\ufeffName;ROLL NO;section;Father Name;Mystery\nAli;R1;A;Raza;x\n;;;;\nBob;R2;B;;\n".encode("utf-8")
        rows, problem, ignored = ai.read_rows(data, "students.CSV")
        self.assertIsNone(problem)
        self.assertEqual(ignored, ["Mystery"])
        self.assertEqual([(r["row"], r["full_name"], r["roll_no"], r["section"], r["father_name"]) for r in rows],
                         [(2, "Ali", "R1", "A", "Raza"), (4, "Bob", "R2", "B", "")])           # the blank line is skipped

    def test_an_excel_file_is_read_and_numbers_become_text(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Full name", "Roll no", "Section", "CNIC", "Credit hours earned", "Courses"])
        sheet.append(["Ali", 61, "A", 1234512345671, 30.0, "C1, C2"])
        sheet.append([None, None, None, None, None, None])
        out = io.BytesIO()
        workbook.save(out)
        rows, problem, _ = ai.read_rows(out.getvalue(), "list.xlsx")
        self.assertIsNone(problem)
        self.assertEqual(rows, [{"row": 2, "full_name": "Ali", "roll_no": "61", "section": "A", "cnic": "1234512345671",
                                 "credit_earned": "30", "courses": "C1, C2"}])

    def test_a_file_that_cannot_be_used_is_refused_with_a_reason(self):
        for data, name, expected in ((b"Full name,Roll no\nAli,R1\n", "x.csv", "Section"), (b"", "x.csv", "empty"),
                                     (b"a,b", "x.txt", ".xlsx or .csv"), (b"not a zip", "x.xlsx", "could not be read"),
                                     (b"x" * 5_000_001, "x.csv", "too big")):
            with self.subTest(name=name, expected=expected), contextlib.redirect_stdout(io.StringIO()):
                rows, problem, _ = ai.read_rows(data, name)
                self.assertEqual(rows, [])
                self.assertIn(expected, problem)

    def test_the_template_has_the_columns_and_lists_what_the_department_has(self):
        workbook = load_workbook(io.BytesIO(ai.make_template(self.dept)))
        self.assertEqual([c.value for c in workbook["Students"][1]], [heading for heading, *_ in ai.COLUMNS])
        self.assertEqual(workbook["Students"]["B2"].number_format, "@")                 # roll numbers keep their zeros
        help_text = " ".join(str(cell.value) for row in workbook["Help"].iter_rows() for cell in row if cell.value)
        for expected in ("A, B", "C1", "Second"):
            self.assertIn(expected, help_text)
        rows, problem, _ = ai.read_rows(ai.make_template(self.dept), "t.xlsx")            # an empty template has no students
        self.assertEqual((rows, problem), ([], None))

    def test_the_preview_finds_every_kind_of_mistake_and_writes_nothing(self):
        ad.create_student(self.dept, "Old", "old", "pw", "OLD1", "A", courses="none")
        rows = [self.row(2), self.row(3, name=""), self.row(4, roll="R3", section="Z"), self.row(5, roll="r1"),
                self.row(6, roll="old"), self.row(7, roll="R7", cnic="123"), self.row(8, roll="R8", courses="C1, NOPE"),
                self.row(9, name="Bob", roll="R9", section="B")]
        report = ai.import_students(self.dept, rows)
        self.assertEqual([r["row"] for r in report["ready"]], [2, 9])
        self.assertEqual({e["row"]: e["message"] for e in report["errors"]}.keys(), {3, 4, 5, 6, 7, 8})
        messages = {e["row"]: e["message"] for e in report["errors"]}
        for number, expected in ((3, "student's name"), (4, "does not exist"), (5, "already used"), (6, "already used"),
                                 (7, "13 digits"), (8, "NOPE is not a course")):
            self.assertIn(expected, messages[number])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM students")[0][0], 1)               # only "Old": nothing was written

    def test_the_import_adds_the_good_rows_and_skips_the_bad_ones(self):
        rows = [self.row(2, name="Ali Raza", roll="R1", password="typed-pw", cnic="1234512345671"),
                self.row(3, name="", roll="R2"), self.row(4, name="Bob", roll="R3", section="B", username="bob")]
        report = ai.import_students(self.dept, rows, commit=True, filename="class.xlsx")
        self.assertIsNone(report["problem"])
        self.assertEqual([(a["name"], a["username"], a["section"], a["courses"]) for a in report["added"]],
                         [("Ali Raza", "R1", "A", 3), ("Bob", "bob", "B", 3)])               # the login defaults to the roll no
        self.assertEqual([e["row"] for e in report["errors"]], [3])
        self.assertEqual(report["added"][0]["password"], "")                                  # a typed password is not echoed
        generated = report["added"][1]["password"]
        self.assertEqual(len(generated), 10)
        self.assertIsNotNone(auth.verify_login("Student", "R1", "typed-pw"))
        self.assertIsNotNone(auth.verify_login("Student", "bob", generated))
        self.assertEqual(self.rows("SELECT cnic, department_id FROM students WHERE username = 'R1'")[0], ("12345-1234567-1", self.dept))

    def test_one_backup_and_one_log_entry_for_the_whole_import(self):
        folder = os.path.join(self.folder, "backups")
        before = len(os.listdir(folder))
        ai.import_students(self.dept, [self.row(i, name=f"S{i}", roll=f"R{i}") for i in range(2, 7)], commit=True, filename="f.csv")
        self.assertEqual(len(os.listdir(folder)), before + 1)
        self.assertEqual(self.rows("SELECT target, details FROM audit_log WHERE action = 'Imported students'"),
                         [("f.csv", f"5 added, 0 skipped; department id {self.dept}")])

    def test_the_courses_column(self):
        rows = [self.row(2, roll="R1", courses="c1,C3"), self.row(3, roll="R2", courses="all"),
                self.row(4, roll="R3", courses="none"), self.row(5, roll="R4", courses="C2 ; C3")]
        report = ai.import_students(self.dept, rows, commit=True)
        taken = lambda user: [r[0] for r in self.rows("SELECT course_id FROM attendance WHERE student_username = ? ORDER BY 1", user)]
        self.assertEqual([taken(u) for u in ("R1", "R2", "R3", "R4")], [["C1", "C3"], ["C1", "C2", "C3"], [], ["C2", "C3"]])
        self.assertEqual(len(report["added"]), 4)

    def test_same_as_the_section_works_inside_one_file(self):
        rows = [self.row(2, roll="R1", courses="C1, C2"), self.row(3, roll="R2", courses="C1, C2"), self.row(4, roll="R3"),
                self.row(5, name="Bob", roll="R4", section="B")]
        ai.import_students(self.dept, rows, commit=True)
        taken = lambda user: [r[0] for r in self.rows("SELECT course_id FROM attendance WHERE student_username = ? ORDER BY 1", user)]
        self.assertEqual(taken("R3"), ["C1", "C2"])                       # like the two students above it in section A
        self.assertEqual(taken("R4"), ["C1", "C2", "C3"])                 # section B had nobody: every course

    def test_too_many_students_in_one_file_are_refused(self):
        report = ai.import_students(self.dept, [self.row(i, roll=f"R{i}") for i in range(2, ai.MAX_ROWS + 3)], commit=True)
        self.assertIn("at most", report["problem"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM students")[0][0], 0)

    def test_nothing_is_written_when_the_backup_cannot_be_made(self):
        shutil.rmtree(os.path.join(self.folder, "backups"), ignore_errors=True)
        open(os.path.join(self.folder, "backups"), "w").close()                   # a file where the folder should be
        with contextlib.redirect_stdout(io.StringIO()):
            report = ai.import_students(self.dept, [self.row(2)], commit=True)
        self.assertIn("backup", report["problem"])
        self.assertEqual((report["added"], self.rows("SELECT COUNT(*) FROM students")[0][0]), ([], 0))



class FeeTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department(sections="A")
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        ad.create_course(self.dept, "C1", "First", "sara")
        self.today = fd.pk_now().date()

    def settings(self, fee=100000, term="F26"):
        self.assertTrue(af.set_settings(self.dept, fee, term)[0])

    def student(self, username="s1", roll="R1"):
        ok, message = ad.create_student(self.dept, "Student", username, "pw", roll, "A")
        self.assertTrue(ok, message)

    def voucher(self, username="s1", today=None):
        return fd.get_student_fees(username, today)[0]

    def test_a_new_student_gets_the_voucher_with_three_installments(self):
        self.settings()
        self.student()
        voucher = self.voucher()
        self.assertEqual((voucher["term"], voucher["total"], voucher["payable"]), ("F26", 100000, 100000))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [33334, 33333, 33333])
        self.assertEqual([i["due"] for i in voucher["installments"]],
                         [self.today + timedelta(days=15), self.today + timedelta(days=45), self.today + timedelta(days=75)])
        self.assertEqual((voucher["status"], voucher["to_pay"]), ("Unpaid", 100000))

    def test_no_fee_term_means_no_voucher_until_the_admin_generates_them(self):
        self.student("old", "R0")
        self.assertEqual(fd.get_student_fees("old"), [])
        self.assertFalse(af.generate_vouchers(self.dept)[0])                           # no term yet
        self.settings(fee=120000)
        self.assertEqual([s["username"] for s in fd.students_without_voucher(self.dept)], ["old"])
        self.assertEqual(af.generate_vouchers(self.dept), (True, "1 voucher(s) made for F26."))
        self.assertEqual(self.voucher("old")["total"], 120000)
        self.assertEqual(af.generate_vouchers(self.dept)[1], "Every student already has a voucher for F26.")
        self.settings(fee=200000)                                                      # a voucher keeps its own fee
        self.assertEqual(self.voucher("old")["total"], 120000)

    def test_settings_are_checked(self):
        for fee, term in ((0, "F26"), ("x", "F26"), (100000, ""), (10 ** 9, "F26"), (-5, "F26")):
            with self.subTest(fee=fee, term=term):
                self.assertFalse(af.set_settings(self.dept, fee, term)[0])
        self.assertFalse(af.set_settings(999, 100000, "F26")[0])

    def test_the_import_makes_vouchers_too(self):
        self.settings()
        rows = [{"row": 2, "full_name": "A", "roll_no": "R1", "section": "A"}, {"row": 3, "full_name": "B", "roll_no": "R2", "section": "A"}]
        ai.import_students(self.dept, rows, commit=True)
        self.assertEqual([len(fd.get_student_fees(u)) for u in ("R1", "R2")], [1, 1])

    def test_the_discount_needs_the_directors_reference_and_only_works_before_a_payment(self):
        self.settings()
        self.student()
        voucher = self.voucher()
        self.assertFalse(af.set_discount(voucher["id"], True, "  ")[0])
        self.assertTrue(af.set_discount(voucher["id"], True, "Application 12 Nov, signed by the director")[0])
        voucher = self.voucher()
        self.assertEqual((voucher["discount_percent"], voucher["payable"]), (10, 90000))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [30000, 30000, 30000])
        self.assertFalse(af.set_discount(voucher["id"], True, "again")[0])
        self.assertTrue(af.set_discount(voucher["id"], False)[0])
        self.assertEqual(self.voucher()["payable"], 100000)
        self.assertTrue(af.set_discount(voucher["id"], True, "ref")[0])
        first = self.voucher()["installments"][0]["id"]
        self.assertTrue(af.record_payment(first, 30000, 0, self.today, "Bank deposit", "SLIP-1")[0])
        self.assertFalse(af.set_discount(voucher["id"], False)[0])                     # a payment is recorded now

    def test_payments_are_checked_and_add_up(self):
        self.settings()
        self.student()
        first = self.voucher()["installments"][0]["id"]
        for args, expected in (((first, 40000, 0), "only"), ((first, 100, 1000), "fine due"), ((first, 0, 0), "Enter the amount"),
                               ((first, -1, 0), "negative"), ((first, "x", 0), "whole number")):
            with self.subTest(args=args):
                ok, message = af.record_payment(*args, self.today, "Bank deposit", "SLIP")
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertFalse(af.record_payment(first, 100, 0, self.today, "Cheque", "S")[0])
        self.assertFalse(af.record_payment(first, 100, 0, self.today, "Cash", " ")[0])
        self.assertFalse(af.record_payment(first, 100, 0, self.today + timedelta(days=1), "Cash", "S")[0])
        self.assertFalse(af.record_payment(99999, 100, 0, self.today, "Cash", "S")[0])
        self.assertTrue(af.record_payment(first, 20000, 0, self.today, "Bank deposit", "SLIP-1")[0])
        item = self.voucher()["installments"][0]
        self.assertEqual((item["paid"], item["balance"], item["status"]), (20000, 13334, "Partial"))
        self.assertTrue(af.record_payment(first, 13334, 0, self.today, "Bank deposit", "SLIP-2")[0])
        self.assertEqual(self.voucher()["installments"][0]["status"], "Paid")
        self.assertFalse(af.record_payment(first, 1, 0, self.today, "Cash", "S")[0])   # nothing left
        self.assertEqual(self.voucher()["paid"], 33334)
        self.assertIn("Recorded payment", [r[0] for r in self.rows("SELECT action FROM audit_log")])

    def test_the_fine_is_one_thousand_for_every_started_week(self):
        self.settings()
        self.student()
        due = self.voucher()["installments"][0]["due"]
        for days, fine in ((0, 0), (1, 1000), (7, 1000), (8, 2000), (14, 2000), (15, 3000)):
            with self.subTest(days=days):
                item = self.voucher(today=due + timedelta(days=days))["installments"][0]
                self.assertEqual(item["fine_due"], fine)
        item = self.voucher(today=due + timedelta(days=8))["installments"][0]
        self.assertEqual(item["status"], "Overdue")
        self.assertEqual(self.voucher(today=due + timedelta(days=8))["status"], "Overdue")
        # the second and third installments are not late yet
        self.assertEqual([i["fine_due"] for i in self.voucher(today=due + timedelta(days=8))["installments"]], [2000, 0, 0])

    def test_a_late_payment_stops_the_fine_on_the_day_it_is_paid(self):
        self.settings()
        self.student()
        first = self.voucher()["installments"][0]["id"]
        with database.get_connection() as conn:                                        # the installment fell due 10 days ago
            conn.execute("UPDATE fee_installments SET due_date = ?, original_due_date = ? WHERE id = ?",
                         ((self.today - timedelta(days=10)).isoformat(),) * 2 + (first,))
        item = self.voucher()["installments"][0]
        self.assertEqual((item["fine_due"], item["to_pay"]), (2000, 33334 + 2000))
        self.assertTrue(af.record_payment(first, 33334, 0, self.today, "Bank deposit", "SLIP-1")[0])
        self.assertEqual(self.voucher()["installments"][0]["status"], "Fine due")
        self.assertFalse(af.record_payment(first, 0, 3000, self.today, "Cash", "S")[0])     # more than the fine
        self.assertTrue(af.record_payment(first, 0, 2000, self.today, "Cash", "RECEIPT-1")[0])
        later = self.voucher(today=self.today + timedelta(days=60))["installments"][0]
        self.assertEqual((later["fine"], later["fine_due"], later["status"]), (2000, 0, "Paid"))   # frozen, not growing

    def test_extending_a_due_date_needs_the_application_and_moves_the_fine(self):
        self.settings()
        self.student()
        first = self.voucher()["installments"][0]
        original = first["due"]
        with database.get_connection() as conn:
            conn.execute("UPDATE fee_installments SET due_date = ? WHERE id = ?",
                         ((self.today - timedelta(days=10)).isoformat(), first["id"]))
        self.assertEqual(self.voucher()["installments"][0]["fine_due"], 2000)
        for args, expected in (((first["id"], self.today + timedelta(days=5), " "), "application reference"),
                               ((first["id"], self.today - timedelta(days=20), "ref"), "after the current due date"),
                               ((first["id"], None, "ref"), "new due date"), ((99999, self.today, "ref"), "not found")):
            with self.subTest(args=args):
                ok, message = af.extend_due_date(*args)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertTrue(af.extend_due_date(first["id"], self.today + timedelta(days=5), "Application 3 Dec, director signed")[0])
        item = self.voucher()["installments"][0]
        self.assertEqual((item["due"], item["fine_due"], item["status"]), (self.today + timedelta(days=5), 0, "Unpaid"))
        self.assertIn("Application 3 Dec", item["extension_note"])
        self.assertEqual(item["original_due_date"], original.isoformat())
        self.assertTrue(af.record_payment(first["id"], 33334, 0, self.today, "Cash", "R")[0])
        self.assertFalse(af.extend_due_date(first["id"], self.today + timedelta(days=30), "ref")[0])   # paid already

    def test_the_report_and_removing_a_student(self):
        self.settings()
        self.student("s1", "R1")
        self.student("s2", "R2")
        first = self.voucher("s1")["installments"][0]["id"]
        af.record_payment(first, 33334, 0, self.today, "Cash", "R")
        rows = fd.get_fee_report(self.dept)
        self.assertEqual([(r["roll_no"], r["paid"], r["to_pay"]) for r in rows], [("R1", 33334, 66666), ("R2", 0, 100000)])
        student_id = self.rows("SELECT id FROM students WHERE username = 's1'")[0][0]
        self.assertTrue(ad.delete_student(student_id)[0])
        self.assertEqual([self.rows(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("fee_vouchers", "fee_installments", "fee_payments")],
                         [1, 3, 0])

    def test_the_fees_page(self):
        self.settings()
        self.student()
        at = AppTest.from_file(os.path.join(HERE, "admin.py"), default_timeout=60)
        at.secrets["admin"] = {"password_hash": ADMIN_HASH}
        at.session_state["admin_ok"], at.session_state["active_section"] = True, "Fees"
        for mode in ("💰 Record a payment", "📅 Extend a due date", "🏷️ Discount", "📊 Report", "⚙️ Fee settings"):
            with self.subTest(mode=mode):
                at.session_state["fees_mode"] = mode
                at.run()
                self.assertEqual([e.value for e in at.exception], [])
        at.session_state["fees_mode"] = "💰 Record a payment"
        at.run()
        installment = self.voucher()["installments"][0]["id"]
        at.number_input(key=f"pay_amount_{installment}_0").set_value(10000)
        at.text_input(key=f"pay_ref_{installment}_0").input("SLIP-77")
        [b for b in at.button if b.label == "Record payment"][0].click()
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(self.voucher()["paid"], 10000)
        at.session_state["fees_mode"] = "⚙️ Fee settings"
        at.run()
        at.number_input(key=f"fee_amount_{self.dept}").set_value(150000)
        [b for b in at.button if b.label == "Save fee settings"][0].click()
        at.run()
        self.assertEqual(fd.get_settings(self.dept)["semester_fee"], 150000)



class CatalogTests(AdminCase):
    """The fee catalog (the structure of the university) and the vouchers made from it."""

    def setUp(self):
        super().setUp()
        self.ai = self.make_department(name="BS Artificial Intelligence", sections="A", user="hod.ai")
        ad.create_teacher(self.ai, "Mam Sara", "sara", "pw")
        ad.create_course(self.ai, "C1", "First", "sara")
        self.today = fd.pk_now().date()

    def program(self, name):
        return next(p for p in fd.list_programs() if p["name"] == name)

    def student(self, username="s1", roll="R1", admission=True):
        ok, message = ad.create_student(self.ai, "Student", username, "pw", roll, "A", admission=admission)
        self.assertTrue(ok, message)

    def test_the_catalog_has_the_whole_fee_structure(self):
        programs = fd.list_programs()
        self.assertGreater(len(programs), 120)
        ai = self.program("BS Artificial Intelligence")
        self.assertEqual((ai["tuition_fee"], ai["other_charges"], ai["semester_total"], ai["level"], ai["semesters"]),
                         (60000, 35000, 95000, "Undergraduate", 8))
        self.assertEqual((ai["admission_fee"], ai["library_security"], ai["misc_fee"], ai["admission_total"]), (20000, 3000, 5000, 28000))
        nursing = self.program("BS Nursing")
        self.assertEqual((nursing["semester_total"], nursing["admission_fee"], nursing["library_security"],
                          nursing["misc_fee"], nursing["extra_semester_fee"]), (160000, 80000, 5000, 10000, 10000))
        self.assertEqual(self.program("Doctor of Pharmacy")["semester_total"], 190000)
        self.assertEqual(self.program("PhD Physics")["level"], "Postgraduate")
        self.assertEqual(self.program("MS Computer Science (MSCS)")["level"], "Graduate")
        self.assertEqual({p["level"] for p in programs}, {"Undergraduate", "Graduate", "Postgraduate"})
        self.assertTrue(self.program("BS Fine Arts")["upcoming"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM fee_programs")[0][0], len(programs))

    def test_a_department_named_like_a_program_is_linked_to_it(self):
        self.assertEqual(fd.get_settings(self.ai)["program"]["name"], "BS Artificial Intelligence")
        other = self.make_department(name="Own Department", user="o")
        self.assertIsNone(fd.get_settings(other)["program"])
        self.assertEqual(fd.get_settings(other)["semester_total"], 100000)      # its own fee, the default

    def test_the_voucher_of_a_new_student_has_the_semester_fee_and_the_admission_charges(self):
        self.assertTrue(af.set_settings(self.ai, None, "F26", program_id=self.program("BS Artificial Intelligence")["id"])[0])
        self.student()
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual([(l["label"], l["amount"]) for l in voucher["lines"]],
                         [("Tuition fee", 60000), ("Other charges", 35000), ("Admission fee", 20000),
                          ("Library security (refundable)", 3000), ("Miscellaneous fee", 5000)])
        self.assertEqual((voucher["total"], voucher["extra_total"], voucher["payable"], voucher["advance"]), (95000, 28000, 123000, 0))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [41000, 41000, 41000])     # a new student pays no advance
        self.assertEqual(voucher["installments"][0]["label"], "Main 1st Installment")

    def test_a_student_who_joined_earlier_pays_the_semester_fee_only(self):
        af.set_settings(self.ai, None, "F26", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student(admission=False)
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual((voucher["total"], voucher["extra_total"], voucher["payable"]), (95000, 0, 95000))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [25000, 35000, 35000])
        self.assertEqual([i["label"] for i in voucher["installments"]], ["Advance Fee", "Main 1st Installment", "Main 2nd Installment"])
        # the vouchers made by "Generate" for students already there never carry the admission charges
        ad.create_student(self.ai, "Old", "old", "pw", "R9", "A", admission=True)
        with database.get_connection() as conn:
            conn.execute("DELETE FROM fee_installments WHERE voucher_id IN (SELECT id FROM fee_vouchers WHERE student_username = 'old')")
            conn.execute("DELETE FROM fee_vouchers WHERE student_username = 'old'")
        self.assertEqual(af.generate_vouchers(self.ai), (True, "1 voucher(s) made for F26."))
        self.assertEqual(fd.get_student_fees("old")[0]["extra_total"], 0)

    def test_the_discount_is_on_the_semester_fee_only(self):
        af.set_settings(self.ai, None, "F26", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student()
        voucher = fd.get_student_fees("s1")[0]
        self.assertTrue(af.set_discount(voucher["id"], True, "Application 5 Dec, director signed")[0])
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual((voucher["discount_amount"], voucher["payable"], voucher["discount_type"]), (9500, 113500, "Director's discount"))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [37834, 37833, 37833])

    def test_nursing_has_a_registration_fee_every_semester(self):
        nursing = self.make_department(name="BS Nursing", sections="A", user="hod.n")
        ad.create_student(nursing, "N", "n1", "pw", "N1", "A", admission=False)
        self.assertTrue(af.set_settings(nursing, None, "F26", program_id=self.program("BS Nursing")["id"])[0])
        ad.create_student(nursing, "N2", "n2", "pw", "N2", "A", admission=False)
        voucher = fd.get_student_fees("n2")[0]
        self.assertEqual((voucher["total"], voucher["extra_total"], voucher["payable"]), (160000, 10000, 170000))

    def test_the_settings_use_a_program_or_an_own_fee(self):
        ai = self.program("BS Artificial Intelligence")["id"]
        self.assertTrue(af.set_settings(self.ai, None, "F26", program_id=ai)[0])
        self.assertEqual(fd.get_settings(self.ai)["fee_program_id"], ai)
        self.assertTrue(af.set_settings(self.ai, 50000, "F26")[0])                               # an own fee unlinks the program
        self.assertEqual((fd.get_settings(self.ai)["fee_program_id"], fd.get_settings(self.ai)["semester_total"]), (None, 50000))
        self.assertFalse(af.set_settings(self.ai, None, "F26", program_id=99999)[0])
        self.assertFalse(af.set_settings(self.ai, None, "", program_id=ai)[0])
        upcoming = self.program("BS Public Policy")["id"]                                        # its fee is not announced: Rs 0
        ok, message = af.set_settings(self.ai, None, "F26", program_id=upcoming)
        self.assertFalse(ok)
        self.assertIn("not announced", message)

    def test_the_catalog_is_edited_by_the_admin(self):
        args = ("Faculty of Computing", "Undergraduate", "BS Game Development", 8, 40000, 30000, 20000, 3000, 5000, 0, 15000)
        ok, message = af.save_program(None, *args)
        self.assertTrue(ok, message)
        new = self.program("BS Game Development")
        self.assertEqual((new["semester_total"], new["admission_total"]), (70000, 28000))
        self.assertTrue(af.save_program(new["id"], "Faculty of Computing", "Undergraduate", "BS Game Development", 8,
                                        45000, 30000, 20000, 3000, 5000, 0, 15000)[0])
        self.assertEqual(self.program("BS Game Development")["tuition_fee"], 45000)
        for change, expected in (({"name": "bs game development"}, "already a program"), ({"name": ""}, "program name"),
                                 ({"level": "Primary"}, "level"), ({"semesters": 0}, "semesters"),
                                 ({"tuition_fee": -1}, "negative"), ({"tuition_fee": "x"}, "whole number"),
                                 ({"faculty": ""}, "faculty")):
            with self.subTest(change=change):
                values = dict(zip(("faculty", "level", "name", "semesters", "tuition_fee", "other_charges", "admission_fee",
                                   "library_security", "misc_fee", "extra_semester_fee", "advance_fee"), args), **change)
                ok, message = af.save_program(None, **values)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertTrue(af.delete_program(new["id"])[0])
        ok, message = af.delete_program(self.program("BS Artificial Intelligence")["id"])               # a department uses it
        self.assertFalse(ok)
        self.assertIn("BS Artificial Intelligence", message)

    def test_a_changed_catalog_fee_does_not_change_vouchers_already_made(self):
        ai = self.program("BS Artificial Intelligence")
        af.set_settings(self.ai, None, "F26", program_id=ai["id"])
        self.student()
        af.save_program(ai["id"], ai["faculty"], ai["level"], ai["name"], ai["semesters"], 70000, 35000, 20000, 3000, 5000, 0, 25000)
        self.assertEqual(fd.get_student_fees("s1")[0]["total"], 95000)
        self.student("s2", "R2")
        self.assertEqual(fd.get_student_fees("s2")[0]["total"], 105000)

    def test_the_import_can_say_who_is_not_newly_admitted(self):
        af.set_settings(self.ai, None, "F26", program_id=self.program("BS Artificial Intelligence")["id"])
        rows = [{"row": 2, "full_name": "A", "roll_no": "R1", "section": "A"},
                {"row": 3, "full_name": "B", "roll_no": "R2", "section": "A", "admission": "No"},
                {"row": 4, "full_name": "C", "roll_no": "R3", "section": "A", "admission": "maybe"}]
        report = ai.import_students(self.ai, rows, commit=True)
        self.assertEqual([e["row"] for e in report["errors"]], [4])
        self.assertEqual([fd.get_student_fees(u)[0]["extra_total"] for u in ("R1", "R2")], [28000, 0])
        data, problem, ignored = ai.read_rows("Full name,Roll no,Section,New admission\nA,R1,A,No\n".encode(), "x.csv")
        self.assertEqual((problem, ignored, data[0]["admission"]), (None, [], "No"))

    def test_an_old_voucher_without_a_breakdown_still_shows(self):
        af.set_settings(self.ai, 100000, "F26")
        self.student("s1", "R1", admission=False)
        with database.get_connection() as conn:
            conn.execute("UPDATE fee_vouchers SET breakdown = NULL")
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual([(l["label"], l["amount"]) for l in voucher["lines"]], [("Semester fee", 100000)])

    def test_the_challan_pdf(self):
        af.set_settings(self.ai, None, "S27", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student(admission=False)
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual(af.set_discount(voucher["id"], True, "Application 5 Dec", percent=5, kind="Alumni")[0], True)
        voucher = fd.get_student_fees("s1")[0]
        courses = [{"course_id": "C1", "course_name": "First"}]
        profile = dict(q.get_student_profile("s1"), registration_no="F1F25BSAI0134", cgpa="3.69")
        for item in voucher["installments"]:
            pdf = fees_pdf.build_challan_pdf(profile, voucher, item, courses, department="Department of Artificial Intelligence")
            self.assertTrue(pdf.startswith(b"%PDF") and len(pdf) > 3000)
        self.assertTrue(fees_pdf.build_challan_pdf({}, voucher, voucher["installments"][0], []).startswith(b"%PDF"))   # even with no profile
        self.assertEqual(fd.challan_number(voucher, voucher["installments"][1]), f"{self.today:%y%m%d}{voucher['id']:04d}02")
        self.assertEqual(len(fd.challan_number(voucher, voucher["installments"][0])), 12)

    def test_names_of_terms_sections_and_departments(self):
        self.assertEqual([fd.term_name(x) for x in ("F26", "s27", "SU27", "Other")], ["Fall 2026", "Spring 2027", "Summer 2027", "Other"])
        self.assertEqual([fees_pdf.section_label("F1F25BSAI0134", term, "B") for term in ("F25", "S26", "F26", "S27")],
                         ["BSAI/1/B", "BSAI/2/B", "BSAI/3/B", "BSAI/4/B"])
        self.assertEqual(fees_pdf.section_label("0061", "F26", "B"), "B")
        self.assertEqual(fees_pdf.department_title("BS Artificial Intelligence"), "Department of Artificial Intelligence")
        self.assertEqual(fees_pdf.department_title("Doctor of Pharmacy"), "Department of Pharmacy")

    def test_the_advance_fee_is_the_first_installment_and_the_catalog_knows_it(self):
        ai = self.program("BS Artificial Intelligence")
        self.assertEqual(ai["advance_fee"], 25000)                                              # printed on a real challan
        self.assertEqual((self.program("BS Nursing")["advance_fee"], self.program("Doctor of Pharmacy")["advance_fee"]), (40000, 50000))
        self.assertEqual(self.program("BS Public Policy")["advance_fee"], 0)
        self.assertEqual(fd.installment_amounts(95000, 5, 0, 25000), [25000, 32625, 32625])      # 90,250 with the 5% scholarship
        self.assertEqual(fd.installment_amounts(95000, 0, 0, 25000), [25000, 35000, 35000])
        self.assertEqual(fd.installment_amounts(100000, 0, 0, 120000), [33334, 33333, 33333])    # an advance that is too big is ignored
        af.set_settings(self.ai, None, "S27", program_id=ai["id"])
        self.student(admission=False)
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual((voucher["advance"], voucher["payable"], voucher["installments"][0]["amount"]), (25000, 95000, 25000))
        first = voucher["installments"][0]["id"]
        self.assertTrue(af.record_payment(first, 25000, 0, self.today, "Bank deposit", "SLIP-ADV")[0])
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual((voucher["paid"], voucher["to_pay"], voucher["installments"][0]["status"]), (25000, 70000, "Paid"))

    def test_the_own_fee_of_a_department_can_have_an_advance(self):
        other = self.make_department(name="Own Department", sections="A", user="o")
        self.assertFalse(af.set_settings(other, 100000, "F26", advance_fee=100000)[0])
        self.assertFalse(af.set_settings(other, 100000, "F26", advance_fee=-1)[0])
        self.assertTrue(af.set_settings(other, 100000, "F26", advance_fee=30000)[0])
        ad.create_student(other, "S", "x1", "pw", "X1", "A", admission=False)
        self.assertEqual([i["amount"] for i in fd.get_student_fees("x1")[0]["installments"]], [30000, 35000, 35000])

    def test_a_scholarship_has_its_own_type_and_percent(self):
        af.set_settings(self.ai, None, "S27", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student(admission=False)
        voucher = fd.get_student_fees("s1")[0]
        for kwargs, expected in (({"percent": 0}, "between 1 and 100"), ({"percent": 101}, "between 1 and 100"),
                                 ({"percent": "x"}, "whole number")):
            with self.subTest(kwargs=kwargs):
                ok, message = af.set_discount(voucher["id"], True, "Application", **kwargs)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertTrue(af.set_discount(voucher["id"], True, "Application 9 Dec", percent=5, kind="Alumni")[0])
        voucher = fd.get_student_fees("s1")[0]
        self.assertEqual((voucher["discount_type"], voucher["discount_percent"], voucher["payable"]), ("Alumni", 5, 90250))
        self.assertEqual([i["amount"] for i in voucher["installments"]], [25000, 32625, 32625])    # the real challan: payable 90,250

    def test_vouchers_for_the_next_term_start_on_the_chosen_date(self):
        af.set_settings(self.ai, None, "S27", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student("old", "R0", admission=False)
        with database.get_connection() as conn:
            conn.execute("DELETE FROM fee_installments")
            conn.execute("DELETE FROM fee_vouchers")
        self.assertFalse(af.generate_vouchers(self.ai, first_due=self.today - timedelta(days=1))[0])
        later = self.today + timedelta(days=30)
        self.assertTrue(af.generate_vouchers(self.ai, first_due=later)[0])
        self.assertEqual([i["due"] for i in fd.get_student_fees("old")[0]["installments"]],
                         [later, later + timedelta(days=30), later + timedelta(days=60)])

    def test_the_term_gpa_comes_from_the_results(self):
        self.student()
        self.assertEqual(fd.get_term_gpa("s1", "F26"), 0.0)
        with database.get_connection() as conn:
            conn.execute("INSERT INTO results (student_username, term, course_code, course_title, course_credits, grade, points) "
                         "VALUES ('s1', 'F26', 'C1', 'First', 3, 'A', 4), ('s1', 'F26', 'C2', 'Second', 1, 'B', 3)")
        self.assertAlmostEqual(fd.get_term_gpa("s1", "F26"), 3.75)

    def test_the_student_sees_only_his_own_fees_page(self):
        af.set_settings(self.ai, None, "F26", program_id=self.program("BS Artificial Intelligence")["id"])
        self.student("s1", "R1")
        self.student("s2", "R2")
        user = dict(auth.verify_login("Student", "s1", "pw"), role="Student")
        at = AppTest.from_file(os.path.join(HERE, "app.py"), default_timeout=90)
        at.session_state["role"], at.session_state["user"], at.session_state["active_section"] = "Student", user, "Fees"
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        text = " ".join(str(m.value) for m in at.markdown)
        self.assertIn("Rs 123,000", text)
        self.assertIn("Admission fee", text)
        self.assertIn("Main 1st Installment", text)
        self.assertEqual(len(at.get("download_button")), 3)                       # one challan per unpaid installment
        none = dict(user, username="nobody")
        at.session_state["user"] = none
        at.run()
        self.assertTrue(any("No fee voucher yet" in str(m.value) for m in at.markdown))

    def test_the_admin_pages_of_the_catalog(self):
        at = AppTest.from_file(os.path.join(HERE, "admin.py"), default_timeout=90)
        at.secrets["admin"] = {"password_hash": ADMIN_HASH}
        at.session_state["admin_ok"], at.session_state["active_section"] = True, "Fees"
        for mode in ("⚙️ Fee settings", "📚 Fee catalog"):
            at.session_state["fees_mode"] = mode
            at.run()
            self.assertEqual([e.value for e in at.exception], [], mode)
        at.session_state["fees_mode"] = "📚 Fee catalog"
        at.run()
        at.text_input(key="catalog_name_0_0").input("BS Robotics Lab")
        at.text_input(key="catalog_faculty_0_0").input("Faculty of Computing")
        at.number_input(key="catalog_tuition_fee_0_0").set_value(30000)
        at.number_input(key="catalog_other_charges_0_0").set_value(20000)
        at.number_input(key="catalog_advance_fee_0_0").set_value(15000)
        [b for b in at.button if b.label == "Save program"][0].click()
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual((self.program("BS Robotics Lab")["semester_total"], self.program("BS Robotics Lab")["advance_fee"]), (50000, 15000))



class SemesterAndBackupTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.dept = self.make_department(sections="A")
        ad.create_teacher(self.dept, "Mam Sara", "sara", "pw")
        ad.create_course(self.dept, "C1", "First", "sara")

    def test_the_weeks_follow_the_dates_of_the_department(self):
        default = td.course_weeks("C1")
        self.assertEqual((default[0]["start"], default[-1]["end"]), (td.FIRST_MONDAY, date(2027, 1, 10)))
        ok, message = ad.set_semester_dates(self.dept, date(2027, 2, 3), date(2027, 6, 6))      # a Wednesday: Week 1 starts on Monday
        self.assertTrue(ok, message)
        weeks = td.course_weeks("C1")
        self.assertEqual((weeks[0]["start"], weeks[-1]["end"], len(weeks)), (date(2027, 2, 1), date(2027, 6, 6), 18))
        self.assertEqual(td.current_week_no("C1", now=td.datetime(2027, 2, 9, 10, 0)), 2)
        self.assertEqual(td.current_week_no("C1", now=td.datetime(2027, 1, 20, 10, 0)), -1)      # before the semester starts
        self.assertIn(("Set semester dates",), self.rows("SELECT action FROM audit_log"))

    def test_another_department_keeps_its_own_dates(self):
        other = self.make_department(name="Other", sections="A", user="o")
        ad.create_teacher(other, "Sir Ali", "ali", "pw")
        ad.create_course(other, "C2", "Second", "ali")
        ad.set_semester_dates(self.dept, date(2027, 2, 1), date(2027, 6, 6))
        self.assertEqual(td.course_weeks("C2")[0]["start"], td.FIRST_MONDAY)
        self.assertEqual(td.semester_dates("NOPE"), (td.FIRST_MONDAY, td.DEFAULT_LAST_DAY))        # no such course: the defaults

    def test_the_dates_are_checked(self):
        for start, end, expected in ((date(2027, 2, 1), date(2027, 1, 1), "after it starts"), (date(2027, 2, 1), date(2027, 2, 3), "one full week"),
                                     (date(2027, 2, 1), date(2028, 6, 1), "30 weeks"), (None, date(2027, 6, 1), "Choose"),
                                     ("not a date", date(2027, 6, 1), "Choose")):
            with self.subTest(start=start, end=end):
                ok, message = ad.set_semester_dates(self.dept, start, end)
                self.assertFalse(ok)
                self.assertIn(expected, message)
        self.assertFalse(ad.set_semester_dates(999, date(2027, 2, 1), date(2027, 6, 6))[0])
        self.assertEqual(ad.list_departments()[0]["semester_start"], None)

    def test_the_coursework_tasks_use_the_new_weeks(self):
        ad.set_semester_dates(self.dept, date(2027, 2, 1), date(2027, 3, 7))                       # 5 weeks
        self.assertEqual([w["no"] for w in td.course_weeks("C1")], [1, 2, 3, 4, 5])

    def test_a_backup_can_be_downloaded_and_made_now(self):
        data = ad.database_copy()
        self.assertTrue(data.startswith(b"SQLite format 3"))
        path = os.path.join(self.folder, "copy.db")
        with open(path, "wb") as handle:
            handle.write(data)
        import sqlite3
        self.assertEqual(sqlite3.connect(path).execute("SELECT COUNT(*) FROM departments").fetchone()[0], 1)
        before = len(ad.list_backups())
        ok, message = ad.backup_now()
        self.assertTrue(ok, message)
        self.assertEqual(len(ad.list_backups()), before + 1)
        self.assertTrue(message.startswith("Backup saved: "))

    def test_the_admin_home_and_department_pages(self):
        at = AppTest.from_file(os.path.join(HERE, "admin.py"), default_timeout=90)
        at.secrets["admin"] = {"password_hash": ADMIN_HASH}
        at.session_state["admin_ok"], at.session_state["active_section"] = True, "Home"
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(at.get("download_button")), 1)
        before = len(ad.list_backups())
        [b for b in at.button if b.label == "Make a backup now"][0].click()
        at.run()
        self.assertEqual(len(ad.list_backups()), before + 1)
        self.assertTrue(any("Backup saved" in str(s.value) for s in at.success))
        at.session_state["active_section"], at.session_state["departments_mode"] = "Departments & HODs", "✏️ Edit a department"
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        [b for b in at.button if b.label == "Save the dates"][0].click()
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(ad.list_departments()[0]["semester_start"], td.FIRST_MONDAY.isoformat())

class SafetyTests(AdminCase):
    def test_backups_keep_only_the_newest_ones(self):
        for _ in range(5):
            ad.backup_database(keep=3)
        self.assertEqual(len(os.listdir(os.path.join(self.folder, "backups"))), 3)

    def test_nothing_is_changed_when_the_backup_cannot_be_made(self):
        open(os.path.join(self.folder, "backups"), "w").close()                 # a file where the folder should be
        with contextlib.redirect_stdout(io.StringIO()):
            ok, message = ad.create_department("X", "A", "Boss", "boss", "pw")
        self.assertFalse(ok)
        self.assertIn("backup", message)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM departments")[0][0], 0)

    def test_five_wrong_admin_passwords_lock_the_admin_for_a_while(self):
        for _ in range(4):
            ad.admin_record_failure()
        self.assertEqual(ad.admin_lock_seconds(), 0)
        ad.admin_record_failure()
        self.assertGreater(ad.admin_lock_seconds(), 0)
        ad.admin_clear_failures()
        self.assertEqual(ad.admin_lock_seconds(), 0)

    def test_generated_passwords_are_easy_to_read_out_loud(self):
        passwords = {ad.make_password() for _ in range(50)}
        self.assertEqual(len(passwords), 50)
        self.assertTrue(all(len(p) == 10 and not set(p) & set("0O1lI") for p in passwords))


class PageTests(AdminCase):
    def app(self, signed_in=True, with_password=True, **state):
        at = AppTest.from_file(os.path.join(HERE, "admin.py"), default_timeout=60)
        for key, value in state.items():
            at.session_state[key] = value
        at.secrets["admin"] = {"password_hash": ADMIN_HASH if with_password else ""}
        if signed_in:
            at.session_state["admin_ok"] = True
            at.session_state["active_section"] = state.get("active_section", "Departments & HODs")
        return at.run()

    def press(self, at, label):
        [b for b in at.button if b.label == label][0].click()
        return at.run()

    def test_without_an_admin_password_the_app_explains_how_to_make_one(self):
        at = self.app(signed_in=False, with_password=False)
        self.assertTrue(any("make_admin_password.py" in str(m.value) for m in at.markdown))
        self.assertEqual(len(at.text_input), 0)

    def test_a_wrong_password_is_refused_and_five_wrong_ones_lock_the_door(self):
        at = self.app(signed_in=False)
        for _ in range(5):
            at.text_input(key="admin_password").input("nope")
            self.press(at, "Sign in")
        self.assertFalse(at.session_state["admin_ok"] if "admin_ok" in at.session_state else False)
        self.assertGreater(ad.admin_lock_seconds(), 0)
        at.text_input(key="admin_password").input(ADMIN_PASSWORD)               # even the right one waits now
        self.press(at, "Sign in")
        self.assertTrue(any("Too many wrong attempts" in str(e.value) for e in at.error))

    def test_the_right_password_opens_the_pages(self):
        at = self.app(signed_in=False)
        at.text_input(key="admin_password").input(ADMIN_PASSWORD)
        self.press(at, "Sign in")
        self.assertTrue(at.session_state["admin_ok"])
        self.assertTrue(any("<h1>Home</h1>" in str(m.value) for m in at.markdown))

    def test_a_department_is_made_from_the_page_and_its_hod_can_sign_in(self):
        at = self.app()
        at.text_input(key="dept_name_0").input("Software Engineering")
        at.text_input(key="dept_sections_0").input("1, 2, 3")
        at.text_input(key="hod_name_0").input("Dr. Two")
        at.text_input(key="hod_user_0").input("Dr.Two")                         # no password typed: one is made
        self.press(at, "Create department")
        self.assertEqual(q.get_sections(self.rows("SELECT id FROM departments")[0][0]), ["1", "2", "3"])
        shown = str(at.code[0].value)
        password = re.search(r"Password:\s+(\S+)", shown).group(1)
        self.assertIn("Dr.Two", shown)
        self.assertIsNotNone(auth.verify_login("HOD", "Dr.Two", password))
        self.assertEqual(at.text_input(key="dept_name_1").value, "")             # a fresh empty form

    def test_a_mistake_shows_the_problem_and_keeps_what_was_typed(self):
        at = self.app()
        at.text_input(key="hod_name_0").input("Dr. Two")
        self.press(at, "Create department")
        self.assertTrue(any("department name" in str(e.value) for e in at.error))
        self.assertEqual(at.text_input(key="hod_name_0").value, "Dr. Two")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM departments")[0][0], 0)

    def test_sections_and_the_hod_are_edited_from_the_page(self):
        department = self.make_department(sections="A")
        hod = ad.get_hod(department)
        at = self.app(departments_mode="✏️ Edit a department")
        at.text_input(key=f"new_sections_{department}").input("B, C")
        self.press(at, "Add")
        self.assertEqual(q.get_sections(department), ["A", "B", "C"])
        at.text_input(key=f"edit_hod_name_{hod['id']}").input("Dr. Edited")
        self.press(at, "Save HOD")
        self.assertEqual(ad.get_hod(department)["full_name"], "Dr. Edited")

    def test_a_teacher_is_added_and_edited_from_the_page(self):
        department = self.make_department()
        at = self.app()
        at.session_state["active_section"] = "Teachers"
        at.run()
        at.text_input(key="teacher_name_0").input("Mam Sara")
        at.text_input(key="teacher_user_0").input("mam.sara")
        at.text_input(key="teacher_pass_0").input("typed-pw")
        self.press(at, "Add teacher")
        self.assertFalse(at.code)                                                # a password the admin typed is not echoed
        self.assertEqual(auth.verify_login("Teacher", "mam.sara", "typed-pw")["department_id"], department)
        teacher = ad.list_teachers(department)[0]
        at.session_state["teachers_mode"] = "✏️ Edit a teacher"
        at.run()
        at.text_input(key=f"edit_teacher_name_{teacher['id']}").input("Mam Sara Khan")
        self.press(at, "Save teacher")
        self.assertEqual(ad.list_teachers(department)[0]["full_name"], "Mam Sara Khan")

    def test_a_course_and_its_lab_are_added_and_edited_from_the_page(self):
        department = self.make_department()
        ad.create_teacher(department, "Mam Sara", "sara", "pw")
        at = self.app()
        at.session_state["active_section"] = "Courses"
        at.run()
        at.text_input(key="course_id_0").input("CS101")
        at.text_input(key="course_name_0").input("Intro to CS")
        self.press(at, "Add course")
        self.assertEqual(self.rows("SELECT teacher_username, department_id FROM courses WHERE course_id = 'CS101'")[0], ("sara", department))
        at.session_state["courses_mode"] = "➕ Add a lab"
        at.run()
        self.press(at, "Add lab")                                               # the lab form starts on the first course
        self.assertEqual(self.rows("SELECT course_name FROM courses WHERE course_id = 'CS101-L'")[0][0], "Intro to CS Lab")
        at.session_state["courses_mode"] = "✏️ Edit a course"
        at.run()
        at.text_input(key="edit_course_name_CS101").input("Intro Renamed")
        self.press(at, "Save course")
        self.assertEqual(self.rows("SELECT course_name FROM courses WHERE course_id = 'CS101'")[0][0], "Intro Renamed")

    def test_a_course_needs_a_teacher_first(self):
        self.make_department()
        at = self.app()
        at.session_state["active_section"] = "Courses"
        at.run()
        self.assertTrue(any("Add a teacher first" in str(i.value) for i in at.info))

    def test_a_student_is_added_and_edited_from_the_page(self):
        department = self.make_department(sections="A, B")
        ad.create_teacher(department, "Mam Sara", "sara", "pw")
        for course_id, name in (("C1", "First"), ("C2", "Second")):
            ad.create_course(department, course_id, name, "sara")
        at = self.app()
        at.session_state["active_section"] = "Students"
        at.run()
        at.text_input(key="student_name_0").input("Ali Raza")
        at.text_input(key="student_roll_0").input("R-1")
        at.text_input(key="student_user_0").input("ali")                        # no password typed: one is made
        at.text_input(key="student_cnic_add_0").input("1234512345671")
        self.press(at, "Add student")
        shown = str(at.code[0].value)
        password = re.search(r"Password:\s+(\S+)", shown).group(1)
        self.assertIsNotNone(auth.verify_login("Student", "ali", password))
        self.assertEqual(self.rows("SELECT cnic, section FROM students")[0], ("12345-1234567-1", "A"))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM attendance")[0][0], 2)       # both courses
        student_id = self.rows("SELECT id FROM students")[0][0]
        at.session_state["students_mode"] = "✏️ Edit a student"
        at.run()
        at.text_input(key=f"edit_student_name_{student_id}").input("Ali Khan")
        at.multiselect(key=f"edit_student_courses_{student_id}").set_value(["C1"])
        self.press(at, "Save student")
        self.assertEqual(ad.get_student(student_id)["full_name"], "Ali Khan")
        self.assertEqual(ad.get_student(student_id)["courses"], ["C1"])

    def test_an_account_is_turned_off_and_on_from_the_page(self):
        department = self.make_department(sections="A")
        ad.create_student(department, "Ali", "ali", "pw", "R1", "A", courses="none")
        at = self.app(active_section="Students", students_mode="✏️ Edit a student")
        self.press(at, "Turn off this account")
        self.assertIsNone(auth.verify_login("Student", "ali", "pw"))
        self.press(at, "Turn on this account")
        self.assertIsNotNone(auth.verify_login("Student", "ali", "pw"))

    def test_a_student_needs_a_section_first(self):
        self.make_department(sections="")
        at = self.app()
        at.session_state["active_section"] = "Students"
        at.run()
        self.assertTrue(any("Add a section first" in str(i.value) for i in at.info))
        self.assertFalse(at.exception)

    def test_the_teachers_page_asks_for_a_department_first(self):
        at = self.app()
        at.session_state["active_section"] = "Teachers"
        at.run()
        self.assertTrue(any("Add a department first" in str(i.value) for i in at.info))
 
if __name__ == "__main__":
    unittest.main()
