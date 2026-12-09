"""
export_data.py
The HOD's attendance report as an Excel file (no Streamlit in here): one workbook with three sheets.

  Summary       every course: teacher, lectures, students, average attendance and how many students are below the minimum
  All students  every student in every course: lectures attended, total, attendance and status
  Shortage      the students below the minimum with the fine (credit hours x the fine per credit hour)

The numbers come from queries.get_all_attendance / get_all_courses, the same ones the HOD pages show.
"""
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from constants import pk_now
from queries import get_all_attendance, get_all_courses, percent

HEADER_FILL = PatternFill("solid", fgColor="6C5CE7")
STATUS_FILL = {"Good": PatternFill("solid", fgColor="C8F2DC"), "Warning": PatternFill("solid", fgColor="FFE9B8"),
               "Shortage": PatternFill("solid", fgColor="F9C9CD")}


def _status(value, shortage_limit, good_limit):
    return "Good" if value >= good_limit else "Warning" if value >= shortage_limit else "Shortage"


def _sheet(workbook, title, headers, rows, widths, first=False, percent_columns=(), money_columns=(), status_column=None):
    sheet = workbook.active if first else workbook.create_sheet()
    sheet.title = title
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in rows:
        sheet.append(row)
    for number, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = width
    for column in percent_columns:
        for cell in sheet[get_column_letter(column)][1:]:
            cell.number_format = "0.0%"
    for column in money_columns:
        for cell in sheet[get_column_letter(column)][1:]:
            cell.number_format = '"Rs" #,##0'
    if status_column:
        for cell in sheet[get_column_letter(status_column)][1:]:
            if cell.value in STATUS_FILL:
                cell.fill = STATUS_FILL[cell.value]
    sheet.freeze_panes = "A2"
    if rows:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    return sheet


def attendance_workbook(department_id: int, department_name: str, shortage_limit: int, good_limit: int,
                        fine_per_credit_hour: int, now=None) -> bytes:
    """The workbook (bytes) of one department's attendance. A percentage is stored as a fraction and shown as a percent."""
    now = now or pk_now()
    records = get_all_attendance(department_id)
    courses = get_all_courses(department_id)
    for record in records:
        record["percent"] = percent(record["lectures_attended"], record["total_lectures"])

    workbook = Workbook()
    summary = []
    for course in courses:
        mine = [r for r in records if r["course_id"] == course["course_id"]]
        average = sum(r["percent"] for r in mine) / len(mine) / 100 if mine else 0
        total = course["total_lectures"]
        held = course["lectures_held"] if course["lectures_held"] is not None else total
        summary.append([course["course_id"], course["course_name"], course["teacher_name"], total, held, len(mine), average,
                        sum(1 for r in mine if r["percent"] < shortage_limit)])
    sheet = _sheet(workbook, "Summary", ["Course ID", "Course", "Teacher", "Total lectures", "Lectures held", "Students",
                                         "Average attendance", f"Students below {shortage_limit}%"],
                   summary, [12, 46, 22, 14, 14, 10, 18, 18], first=True, percent_columns=(7,))
    sheet.append([])
    sheet.append([f"{department_name} · attendance report · {now:%d %b %Y %I:%M %p}"])
    sheet.cell(row=sheet.max_row, column=1).font = Font(italic=True, color="666666")

    everyone = [[r["course_name"], r["reg_no"], r["student_name"], r["section"], r["lectures_attended"], r["total_lectures"],
                 r["percent"] / 100, _status(r["percent"], shortage_limit, good_limit)] for r in records]
    _sheet(workbook, "All students", ["Course", "Reg. No", "Student", "Section", "Lectures attended", "Total lectures",
                                      "Attendance", "Status"],
           everyone, [44, 18, 24, 10, 16, 14, 12, 12], percent_columns=(7,), status_column=8)

    short = sorted((r for r in records if r["percent"] < shortage_limit), key=lambda r: (r["percent"], r["reg_no"]))
    rows = [[r["reg_no"], r["student_name"], r["section"], r["course_name"], r["lectures_attended"], r["total_lectures"],
             r["total_lectures"] - r["lectures_attended"], r["percent"] / 100, r["credit_hours"],
             r["credit_hours"] * fine_per_credit_hour] for r in short]
    sheet = _sheet(workbook, "Shortage", ["Reg. No", "Student", "Section", "Course", "Lectures attended", "Total lectures",
                                          "Lectures missed", "Attendance", "Credit hours", "Fine"],
                   rows, [18, 24, 10, 44, 16, 14, 14, 12, 12, 14], percent_columns=(8,), money_columns=(10,))
    if rows:
        sheet.append(["Total fine"] + [None] * 8 + [f"=SUM(J2:J{len(rows) + 1})"])
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
        sheet.cell(row=sheet.max_row, column=10).number_format = '"Rs" #,##0'

    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()
