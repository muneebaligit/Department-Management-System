"""
teacher_dashboard.py
Teacher view. Sidebar: Home, Attendance, Coursework, Results, Courses, Timetable, plus Notifications and Change Password.
  Home        today's classes, latest announcements, the teacher's own classes
              (total lectures, lectures held = the teacher's own attendance) and the
              students who are below 75% in them
  Attendance  the one place for student attendance: a card to mark today's lecture (Present / Absent,
              Save, then it minimises), and a card with every student's attendance that can be edited
  Coursework  assignments, quizzes and labs, week by week: post them, see the uploads, grade them
  Results     mid, sessional and final marks of a course (the grade and the CGPA are worked out)
  Courses     detail and outline of each course
  Timetable   the teacher's weekly timetable (read-only, only the HOD changes it)
A teacher sees and edits only their own courses. A lab teacher has the same pages as a theory teacher: they mark the
lab days, the theory teacher marks the theory days, and both count in the same course.
"""

import streamlit as st
from results_ui import render_teacher_results
from constants import pk_now
from queries import (
    get_teacher_courses, get_timetable, get_courses_with_content, get_all_attendance, mark_faculty_attendance,
)
from shared_ui import (
    theme_colors, attendance_frame, page_header, empty_state, render_course_table, render_shortage_table,
    render_today_classes, render_latest_announcements, render_timetable_grid,
    render_notices, render_course_details, render_change_password,
)
from layout import render_sidebar
from marking_ui import render_attendance_page
from tasks_ui import render_teacher_tasks

SECTIONS = ["Home", "Attendance", "Coursework", "Results", "Courses", "Timetable"]

def render(user: dict):
    c = theme_colors()
    section = render_sidebar(SECTIONS, user)
    mark_faculty_attendance(user)  # the teacher's own attendance is marked when they open the dashboard (once a class has begun)
    courses = get_teacher_courses(user["username"])                  # the courses whose attendance they look after
    timetable_courses = get_teacher_courses(user["username"], with_labs=True)

    if section == "Home":
        _render_home(user, courses, timetable_courses)
    elif section == "Attendance":
        page_header("Attendance", "Mark today's lecture, then see and fix the attendance of every student.")
        render_attendance_page(user, courses)
    elif section == "Coursework":
        render_teacher_tasks(user)
    elif section == "Results":
        render_teacher_results(user)
    elif section == "Courses":
        _render_courses(user, courses)
    elif section == "Timetable":
        _render_timetable(user, timetable_courses, c)
    elif section == "Notifications":
        render_notices(user)
    elif section == "Change Password":
        render_change_password(user)


def _my_timetable(user, courses):
    ids = {course["course_id"] for course in courses}
    return [e for e in (get_timetable(user.get("department_id")) or []) if e.get("course_id") in ids]


# ---------------------------------------------------------------- Home

def _render_home(user, courses, timetable_courses):
    now = pk_now()
    page_header(f"Welcome back, {user['full_name']}", f"{now.strftime('%A, %B %d, %Y')} · Faculty")

    if not timetable_courses:
        empty_state("No courses assigned yet", "Courses will appear here once the HOD assigns them to you.", icon="book")
        return

    left, right = st.columns([3, 2])
    with left:
        render_today_classes(_my_timetable(user, timetable_courses), now, show_teacher=False, show_section=True)
    with right:
        render_latest_announcements(user.get("department_id"))

    if not courses:
        st.write("")
        empty_state("No attendance to take", "Courses with attendance appear here once the HOD assigns them to you.", icon="check")
        return

    ids = {course["course_id"] for course in courses}
    df = attendance_frame(get_all_attendance(user.get("department_id"), list(ids)))

    st.write("")
    with st.container(border=True):
        st.markdown("#### My Classes · Attendance")
        render_course_table(courses, df, show_teacher=False)

    st.write("")
    with st.container(border=True):
        st.markdown("#### Students with Attendance Shortage")
        render_shortage_table(df, short_names=False)


# ------------------------------------------------------------- Courses

def _render_courses(user, courses):
    page_header("Courses", "Detail and outline of the courses you teach.")
    ids = {course["course_id"] for course in courses}
    render_course_details([x for x in get_courses_with_content(user.get("department_id")) if x["course_id"] in ids], show_teacher=False)


# ----------------------------------------------------------- Timetable

def _render_timetable(user, courses, c):
    page_header("Timetable", "Your classes across all sections. Only the HOD changes the timetable.")
    render_timetable_grid(c, _my_timetable(user, courses), title="My Weekly Timetable", show_section=True)
