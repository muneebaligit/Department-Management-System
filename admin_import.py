"""
Adding many students at once from an Excel (.xlsx) or CSV file, for the admin app. No Streamlit in here.

  make_template(department_id)   an .xlsx to fill in (its Help sheet lists the department's sections and course IDs)
  read_rows(data, filename)      the rows of a filled file, with the column names understood in any spelling
  import_students(...)           checks every row (the preview), and with commit=True adds the good ones

Every row is checked exactly like the "Add a student" form checks a student. The good rows are added together in one go
(after one backup of the database); a row with a problem is skipped and reported with its row number.
"""
import csv
import io
import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

import admin_data as ad
import auth
import database
import queries

MAX_ROWS = 500                       # students in one file (hashing every password takes time)
MAX_FILE_BYTES = 5_000_000
_READ_LIMIT = 5000                   # rows looked at in a sheet (the rest of a huge empty sheet is ignored)

# (heading, key, required, what to write)
COLUMNS = (
    ("Full name", "full_name", True, "The student's name."),
    ("Roll no", "roll_no", True, "Write it as text so leading zeros stay (the template does this for you)."),
    ("Section", "section", True, "One of the department's sections (listed below)."),
    ("Login name", "username", False, "What the student types to sign in. Empty = the roll no."),
    ("Password", "password", False, "Empty = a password is made for the student and shown to you once after the import."),
    ("Registration no", "registration_no", False, ""),
    ("Father's name", "father_name", False, ""),
    ("CNIC", "cnic", False, "13 digits, with or without dashes."),
    ("Email", "email", False, "The student can also sign in with it."),
    ("Programme", "programme", False, "Empty = the department's name."),
    ("Term", "term", False, "For example F26."),
    ("CGPA", "cgpa", False, "A number from 0 to 4."),
    ("Credit hours earned", "credit_earned", False, "A whole number."),
    ("Credit hours attempted", "credit_attempted", False, "A whole number."),
    ("Credit hours accepted", "credit_accepted", False, "A whole number."),
    ("Courses", "courses", False, "Empty = the same as the rest of the section. Or: all, none, or course IDs separated by commas."),
    ("New admission", "admission", False, "Yes or No. Empty = Yes: the admission charges (admission fee, library security, "
                                          "miscellaneous fee) are added to the first fee voucher. Write No for a student who joined earlier."),
)
_ALIASES = {"name": "full_name", "studentname": "full_name", "roll": "roll_no", "rollnumber": "roll_no",
            "login": "username", "loginid": "username", "user": "username", "regno": "registration_no",
            "registrationnumber": "registration_no", "fathername": "father_name", "father": "father_name",
            "emailaddress": "email", "program": "programme", "semester": "term", "creditearned": "credit_earned",
            "creditattempted": "credit_attempted", "creditaccepted": "credit_accepted", "course": "courses", "newadmission": "admission", "admission": "admission"}


def _norm(heading) -> str:
    return re.sub(r"[^a-z0-9]", "", str(heading or "").lower())


_HEADINGS = {_norm(heading): key for heading, key, _, _ in COLUMNS}
_HEADINGS.update(_ALIASES)


# ------------------------------------------------------------------ the template

def make_template(department_id: int) -> bytes:
    """An .xlsx with an empty Students sheet and a Help sheet that lists this department's sections and course IDs."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Students"
    bold, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="6C5CE7")
    for column, (heading, _key, required, _hint) in enumerate(COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column, value=heading)
        cell.font, cell.fill = bold, fill
        sheet.column_dimensions[cell.column_letter].width = max(14, len(heading) + 4)
        for row in range(2, MAX_ROWS + 2):                         # text, so a roll no like 0061 keeps its zeros
            sheet.cell(row=row, column=column).number_format = "@"
    sheet.freeze_panes = "A2"

    help_sheet = workbook.create_sheet("Help")
    help_sheet.column_dimensions["A"].width = 26
    help_sheet.column_dimensions["B"].width = 90
    sections = queries.get_sections(department_id)
    courses = [c for c in ad.list_courses(department_id) if not c["is_lab"]]
    lines = [("How to use this file", ""),
             ("1", "Fill the Students sheet: one student per row, starting at row 2. Do not change the headings."),
             ("2", "Required: Full name, Roll no and Section. Everything else can stay empty."),
             ("3", f"At most {MAX_ROWS} students in one file. Save it as .xlsx (or .csv) and upload it in the admin app."),
             ("4", "The admin app shows a preview first; nothing is saved until you press the Add button."),
             ("", ""), ("Column", "What to write")]
    lines += [(heading + (" *" if required else ""), hint) for heading, _key, required, hint in COLUMNS]
    lines += [("", ""), ("Sections of this department", ", ".join(sections) or "(none yet: add sections in the admin app first)"),
              ("", ""), ("Course IDs of this department", ""), *[(c["course_id"], c["course_name"]) for c in courses]]
    for row, (left, right) in enumerate(lines, start=1):
        help_sheet.cell(row=row, column=1, value=left).alignment = Alignment(vertical="top")
        help_sheet.cell(row=row, column=2, value=right).alignment = Alignment(wrap_text=True, vertical="top")
        if left in ("How to use this file", "Column", "Sections of this department", "Course IDs of this department"):
            help_sheet.cell(row=row, column=1).font = Font(bold=True)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


# --------------------------------------------------------------------- reading

def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _csv_table(data: bytes):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if first.count(";") > first.count(",") else ","       # Excel in some countries saves with semicolons
    return [(number, [_text(cell) for cell in cells]) for number, cells in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1)]


def _xlsx_table(data: bytes):
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheet = workbook["Students"] if "Students" in workbook.sheetnames else workbook.worksheets[0]
        table = []
        for number, cells in enumerate(sheet.iter_rows(values_only=True), start=1):
            if number > _READ_LIMIT:
                break
            table.append((number, [_text(cell) for cell in cells]))
        return table
    finally:
        workbook.close()


def read_rows(data: bytes, filename: str):
    """
    The students in a filled file: (rows, problem, ignored). Each row is a dict with the column keys and "row" (its row number
    in the file; the headings are row 1). problem is a message when the file cannot be used at all; ignored lists
    headings that were not understood.
    """
    name = str(filename or "").lower()
    if len(data) > MAX_FILE_BYTES:
        return [], "The file is too big (at most 5 MB).", []
    try:
        if name.endswith(".csv"):
            table = _csv_table(data)
        elif name.endswith(".xlsx"):
            table = _xlsx_table(data)
        else:
            return [], "Use an .xlsx or .csv file.", []
    except Exception as e:                                # a damaged or password-protected file
        print(f"Could not read the student file: {e}")
        return [], "That file could not be read. Save it again as .xlsx or .csv and upload it.", []
    header = next(((number, cells) for number, cells in table if any(cells)), None)
    if header is None:
        return [], "The file is empty.", []
    columns, ignored = {}, []
    for index, heading in enumerate(header[1]):
        key = _HEADINGS.get(_norm(heading))
        if key and key not in columns.values():
            columns[index] = key
        elif heading:
            ignored.append(heading)
    missing = [heading for heading, key, required, _ in COLUMNS if required and key not in columns.values()]
    if missing:
        return [], f"The file has no {' or '.join(missing)} column. Download the template and use its headings.", ignored
    rows = []
    for number, cells in table:
        if number <= header[0] or not any(cells):
            continue
        rows.append({"row": number, **{key: (cells[index] if index < len(cells) else "") for index, key in columns.items()}})
    return rows, None, ignored


# ------------------------------------------------------------------- importing

def _courses_spec(text: str, course_ids: dict):
    """'' -> like the section; 'all' / 'none'; or course ids -> (spec, problem)."""
    text = (text or "").strip()
    if not text:
        return "section", None
    if text.lower() in ("all", "none", "section"):
        return text.lower(), None
    wanted = [part for part in re.split(r"[,;\s]+", text) if part]
    unknown = [part for part in wanted if part.lower() not in course_ids]
    if unknown:
        return None, f"{', '.join(unknown)} is not a course of this department."
    return [course_ids[part.lower()] for part in wanted], None


def _yes_no(text: str):
    """'' / yes -> True, no -> False: (value, problem)."""
    text = (text or "").strip().lower()
    if text in ("", "yes", "y", "true", "1"):
        return True, None
    if text in ("no", "n", "false", "0"):
        return False, None
    return None, "New admission must be Yes or No."


def import_students(department_id: int, rows: list, commit: bool = False, filename: str = ""):
    """
    Checks every row like the "Add a student" form does. With commit=False nothing is written: it is the preview.
    With commit=True the good rows are added together (after one backup); a bad row is skipped and reported.
    Returns {"problem": a message when nothing could be done else None, "ready": [...], "errors": [...], "added": [...]}.
    """
    report = {"problem": None, "ready": [], "errors": [], "added": []}
    if len(rows) > MAX_ROWS:
        report["problem"] = f"The file has {len(rows)} students. Add at most {MAX_ROWS} at a time: split it into parts."
        return report
    course_ids = {c["course_id"].lower(): c["course_id"] for c in ad.list_courses(department_id) if not c["is_lab"]}
    good, seen = [], set()
    try:
        with database.get_connection() as conn:
            for row in rows:
                label = row.get("full_name") or f"row {row['row']}"
                courses, problem = _courses_spec(row.get("courses", ""), course_ids)
                admission, admission_problem = _yes_no(row.get("admission", ""))
                problem = problem or admission_problem
                prepared = None
                if problem is None:
                    typed = (row.get("password") or "").strip()
                    prepared, problem = ad._prepare_student(
                        conn, department_id, row.get("full_name"), row.get("username") or row.get("roll_no"),
                        typed or ad.make_password(), row.get("roll_no"), row.get("section"),
                        registration_no=row.get("registration_no", ""), father_name=row.get("father_name", ""),
                        cnic=row.get("cnic", ""), programme=row.get("programme", ""), term=row.get("term", ""),
                        email=row.get("email", ""), cgpa=row.get("cgpa", ""), credit_earned=row.get("credit_earned", ""),
                        credit_attempted=row.get("credit_attempted", ""), credit_accepted=row.get("credit_accepted", ""),
                        courses=courses, admission=admission, seen=seen)
                if problem:
                    report["errors"].append({"row": row["row"], "name": label, "message": problem})
                    continue
                prepared["row"], prepared["generated"] = row["row"], not typed
                good.append(prepared)
    except sqlite3.Error as e:
        print(f"Failed to check the students: {e}")
        report["problem"] = "Could not read the database. Please try again."
        return report
    report["ready"] = [{"row": p["row"], "name": p["fields"]["full_name"], "roll_no": p["fields"]["roll_no"],
                        "username": p["username"], "section": p["section"]} for p in good]
    if not commit or not good:
        return report
    problem = ad._backup_problem()
    if problem:
        report["problem"] = problem
        return report
    try:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:       # bcrypt is slow on purpose
            hashes = list(pool.map(auth.hash_password, [p["password"] for p in good]))
        with database.get_connection() as conn:
            for prepared, password_hash in zip(good, hashes):
                chosen = ad._insert_student(conn, prepared, password_hash)
                report["added"].append({"row": prepared["row"], "name": prepared["fields"]["full_name"],
                                        "roll_no": prepared["fields"]["roll_no"], "username": prepared["username"],
                                        "section": prepared["section"], "courses": len(chosen),
                                        "password": prepared["password"] if prepared["generated"] else ""})
            ad._audit(conn, "Imported students", filename or "file",
                      f"{len(good)} added, {len(report['errors'])} skipped; department id {department_id}")
    except sqlite3.Error as e:
        print(f"Failed to import the students: {e}")
        report["added"], report["problem"] = [], "Could not save, so nothing was added. Please try again."
    return report
