"""
fees_data.py
Student fees: the rules, and everything the pages need to READ (no Streamlit in here). What the admin changes (payments,
due dates, the discount, the settings) is in admin_fees.py.

  - the fee catalog (fee_programs) holds the fee structure of every program of the university; the admin edits it
  - a department is linked to one program of the catalog (or has a semester fee of its own) and has a fee term
  - a student gets one voucher per term, made automatically when the student is added; a voucher has 3 installments;
    the voucher of a newly admitted student also carries the one-time admission charges (admission fee, library security,
    miscellaneous fee)
  - the first installment of a voucher is the ADVANCE FEE of the program (the fee paid before the semester starts, which the
    student pays at the end of the previous semester); the rest is split in the two main installments. A newly admitted
    student pays no advance: the admission voucher is split in three equal installments
  - the discount or scholarship (10% with the director's signature, or any other percent the admin gives) is on the semester fee
    only and is applied by the admin, only before the first payment
  - fine: Rs 1000 for every week (a started week counts) an installment stays unpaid after its due date
  - the balance, the fine and the status are never stored: they are worked out from the voucher and its payments
"""
import json
import re
from datetime import date, timedelta

import sqlite3

from constants import pk_now
from database import get_connection
from queries import _fetch

FINE_PER_WEEK = 1000
DISCOUNT_PERCENT = 10
INSTALLMENTS = 3
FIRST_DUE_DAYS, DAYS_BETWEEN = 15, 30       # the first installment is due 15 days after the voucher, the others 30 days apart


def money(value) -> str:
    return f"Rs {int(value):,}"


# ------------------------------------------------------------------ the rules

def installment_amounts(total, discount_percent=0, extra=0, advance=0):
    """
    The amount of each installment. total = the semester fee (the discount is taken off this), extra = the charges that are
    not discounted (admission charges, registration), advance = the advance fee, which is the first installment.
    Without an advance the payable amount is split in three: 100000 -> [33334, 33333, 33333] (the extra rupee is in the first
    one). With an advance of 25000 on 90250 the other 65250 is split in two: [25000, 32625, 32625].
    """
    payable = int(total) - round(int(total) * discount_percent / 100) + int(extra)
    if 0 < advance < payable:
        rest = payable - int(advance)
        base = rest // (INSTALLMENTS - 1)
        return [int(advance), rest - base * (INSTALLMENTS - 2)] + [base] * (INSTALLMENTS - 2)
    base = payable // INSTALLMENTS
    return [payable - base * (INSTALLMENTS - 1)] + [base] * (INSTALLMENTS - 1)


_ORDINALS = {1: "1st", 2: "2nd", 3: "3rd"}


def installment_label(number: int, advance: int = 0) -> str:
    """The name printed on the challan: 'Advance Fee', 'Main 1st Installment', 'Main 2nd Installment' ..."""
    if advance:
        return "Advance Fee" if number == 1 else f"Main {_ORDINALS.get(number - 1, str(number - 1))} Installment"
    return f"Main {_ORDINALS.get(number, str(number))} Installment"


def term_name(term: str) -> str:
    """F26 -> Fall 2026, S27 -> Spring 2027, SU27 -> Summer 2027; anything else is returned as typed."""
    found = re.fullmatch(r"(SU|F|S)(\d{2})", (term or "").strip().upper())
    if not found:
        return term or ""
    return f"{ {'F': 'Fall', 'S': 'Spring', 'SU': 'Summer'}[found.group(1)] } 20{found.group(2)}"


def challan_number(voucher: dict, installment: dict) -> str:
    """A 12-digit challan number: the day the voucher was made (yymmdd), the voucher and the installment."""
    made = date.fromisoformat(voucher["created_at"])
    return f"{made:%y%m%d}{voucher['id']:04d}{installment['no']:02d}"


def weeks_late(due: date, until: date) -> int:
    """Started weeks after the due date: 1 to 7 days late = 1, 8 to 14 days = 2 ..."""
    days = (until - due).days
    return -(-days // 7) if days > 0 else 0


def installment_state(amount, due: date, payments, today: date):
    """
    One installment, worked out. payments: this installment's payments (id, amount, fine, paid_on).
    The fine grows until the day the installment was paid in full (or until today while it is not).
    """
    paid = sum(p["amount"] for p in payments)
    fine_paid = sum(p["fine"] for p in payments)
    balance = max(0, amount - paid)
    until = today
    if balance == 0:
        running = 0
        for p in sorted(payments, key=lambda p: (p["paid_on"], p["id"])):
            running += p["amount"]
            if running >= amount:
                until = min(today, date.fromisoformat(p["paid_on"]))
                break
    fine = weeks_late(due, until) * FINE_PER_WEEK
    fine_due = max(0, fine - fine_paid)
    if balance == 0 and fine_due == 0:
        status = "Paid"
    elif balance == 0:
        status = "Fine due"
    elif today > due:
        status = "Overdue"
    elif paid:
        status = "Partial"
    else:
        status = "Unpaid"
    return {"amount": amount, "due": due, "paid": paid, "balance": balance, "fine": fine, "fine_paid": fine_paid,
            "fine_due": fine_due, "to_pay": balance + fine_due, "status": status}


# ---------------------------------------------------------------------- reading

def _voucher(row: dict, today: date):
    installments = _fetch("SELECT id, no, due_date, original_due_date, extension_note FROM fee_installments "
                          "WHERE voucher_id = ? ORDER BY no", (row["id"],), what="installments")
    payments = _fetch("SELECT p.id, p.installment_id, p.amount, p.fine, p.paid_on, p.method, p.reference, p.received_by "
                      "FROM fee_payments p JOIN fee_installments i ON i.id = p.installment_id "
                      "WHERE i.voucher_id = ? ORDER BY p.paid_on, p.id", (row["id"],), what="payments")
    amounts = installment_amounts(row["total"], row["discount_percent"], row["extra_total"], row["advance"])
    try:
        lines = [{"label": label, "amount": amount, "discountable": bool(discountable)}
                 for label, amount, discountable in json.loads(row["breakdown"] or "[]")]
    except (TypeError, ValueError):
        lines = []
    lines = lines or [{"label": "Semester fee", "amount": row["total"], "discountable": True}]
    voucher = dict(row, installments=[], payments=payments, payable=sum(amounts), lines=lines,
                   discount_amount=round(row["total"] * row["discount_percent"] / 100))
    for item, amount in zip(installments, amounts):
        own = [p for p in payments if p["installment_id"] == item["id"]]
        state = installment_state(amount, date.fromisoformat(item["due_date"]), own, today)
        voucher["installments"].append(dict(item, **state, label=installment_label(item["no"], row["advance"])))
    for key in ("paid", "balance", "fine", "fine_due", "to_pay"):
        voucher[key] = sum(i[key] for i in voucher["installments"])
    states = {i["status"] for i in voucher["installments"]}
    voucher["status"] = ("Paid" if voucher["to_pay"] == 0 else "Overdue" if states & {"Overdue", "Fine due"}
                         else "Partial" if voucher["paid"] else "Unpaid")
    return voucher


_VOUCHER_COLUMNS = ("v.id, v.student_username, v.department_id, v.term, v.total, v.extra_total, v.breakdown, "
                    "v.advance, v.discount_percent, v.discount_type, v.discount_note, v.created_at")


def get_student_fees(username: str, today=None):
    """Every voucher of one student (newest first) with its installments and payments."""
    today = today or pk_now().date()
    rows = _fetch(f"SELECT {_VOUCHER_COLUMNS} FROM fee_vouchers v WHERE LOWER(v.student_username) = LOWER(?) "
                  f"ORDER BY v.id DESC", (username,), what="fee vouchers")
    return [_voucher(row, today) for row in rows]


def get_voucher(voucher_id: int, today=None):
    row = _fetch(f"SELECT {_VOUCHER_COLUMNS} FROM fee_vouchers v WHERE v.id = ?", (voucher_id,), one=True, what="a voucher")
    return _voucher(row, today or pk_now().date()) if row else None


def voucher_of_installment(installment_id: int):
    """The voucher id an installment belongs to, or None."""
    row = _fetch("SELECT voucher_id FROM fee_installments WHERE id = ?", (installment_id,), one=True, what="an installment")
    return row["voucher_id"] if row else None


def get_fee_report(department_id: int, today=None):
    """Every voucher of the department with the student's name, roll no and section (for the admin report)."""
    today = today or pk_now().date()
    rows = _fetch(f"SELECT {_VOUCHER_COLUMNS}, s.full_name, s.roll_no, s.section, s.active FROM fee_vouchers v "
                  f"JOIN students s ON LOWER(s.username) = LOWER(v.student_username) WHERE v.department_id = ? "
                  f"ORDER BY s.section, s.roll_no, v.id", (department_id,), what="the fee report")
    return [_voucher(row, today) for row in rows]


def program_charges(program):
    """The charges of a program: (every semester, one time at admission), each a list of (label, amount, discountable)."""
    every = [("Tuition fee", program["tuition_fee"], True), ("Other charges", program["other_charges"], True),
             ("Registration / clinical practice", program["extra_semester_fee"], False)]
    once = [("Admission fee", program["admission_fee"], False),
            ("Library security (refundable)", program["library_security"], False),
            ("Miscellaneous fee", program["misc_fee"], False)]
    return [line for line in every if line[1] > 0], [line for line in once if line[1] > 0]


def _department_fee(conn, department_id: int):
    """The fee settings of a department (read inside any connection): its program, or its own semester fee."""
    row = conn.execute("SELECT semester_fee, fee_term, fee_program_id, advance_fee FROM departments WHERE id = ?",
                       (department_id,)).fetchone()
    if row is None:
        return None
    semester_fee, fee_term, program_id, own_advance = row
    program = None
    if program_id:
        found = conn.execute("SELECT id, faculty, level, name, semesters, tuition_fee, other_charges, admission_fee, "
                             "library_security, misc_fee, extra_semester_fee, advance_fee, upcoming FROM fee_programs WHERE id = ?",
                             (program_id,)).fetchone()
        if found:
            program = dict(zip(("id", "faculty", "level", "name", "semesters", "tuition_fee", "other_charges", "admission_fee",
                                "library_security", "misc_fee", "extra_semester_fee", "advance_fee", "upcoming"), found))
    if program:
        semester_lines, admission_lines = program_charges(program)
    else:
        semester_lines, admission_lines = ([("Semester fee", semester_fee, True)] if semester_fee > 0 else []), []
    return {"semester_fee": semester_fee, "fee_term": fee_term, "fee_program_id": program_id if program else None,
            "advance_fee": program["advance_fee"] if program else own_advance,
            "program": program, "semester_lines": semester_lines, "admission_lines": admission_lines,
            "semester_total": sum(line[1] for line in semester_lines), "admission_total": sum(line[1] for line in admission_lines)}


def get_settings(department_id: int):
    """
    The fee settings of a department, or None when there is no such department: semester_fee (its own amount), fee_term,
    fee_program_id, program (the catalog row or None), semester_lines / admission_lines (label, amount, discountable)
    and semester_total / admission_total, which are what a voucher is made of.
    """
    try:
        with get_connection() as conn:
            return _department_fee(conn, department_id)
    except sqlite3.Error as e:
        print(f"Failed to fetch the fee settings: {e}")
        return None


def list_programs():
    """The fee catalog, by faculty, level and name."""
    rows = _fetch("SELECT id, faculty, level, name, semesters, tuition_fee, other_charges, admission_fee, library_security, "
                  "misc_fee, extra_semester_fee, advance_fee, upcoming FROM fee_programs ORDER BY faculty, "
                  "CASE level WHEN 'Undergraduate' THEN 1 WHEN 'Graduate' THEN 2 ELSE 3 END, name COLLATE NOCASE",
                  what="the fee catalog")
    for row in rows:
        row["semester_total"] = row["tuition_fee"] + row["other_charges"]
        row["admission_total"] = row["admission_fee"] + row["library_security"] + row["misc_fee"]
    return rows


def get_program(program_id: int):
    return next((p for p in list_programs() if p["id"] == program_id), None)


def students_without_voucher(department_id: int):
    """The turned-on students who have no voucher for the department's fee term yet."""
    settings = get_settings(department_id)
    if not settings or not settings["fee_term"]:
        return []
    return _fetch("SELECT username, full_name, roll_no FROM students WHERE department_id = ? AND active = 1 AND NOT EXISTS "
                  "(SELECT 1 FROM fee_vouchers v WHERE LOWER(v.student_username) = LOWER(students.username) AND v.term = ?) "
                  "ORDER BY section, roll_no", (department_id, settings["fee_term"]), what="students without a voucher")


# ------------------------------------------- inside the caller's transaction

def create_voucher(conn, username: str, department_id: int, today=None, admission: bool = False, first_due=None) -> bool:
    """
    The voucher of the department's fee term for one student, written inside the caller's transaction (it is called when a
    student is added). admission=True is a newly admitted student: the one-time admission charges are added and there is no
    advance fee (three equal installments). Otherwise the first installment is the advance fee of the program.
    first_due = the due date of the first installment (default: 15 days from today); the others follow 30 days apart.
    False when the department has no fee term or no fee yet, or the student already has that voucher.
    """
    settings = _department_fee(conn, department_id)
    if settings is None or not settings["fee_term"]:
        return False
    lines = settings["semester_lines"] + (settings["admission_lines"] if admission else [])
    total = sum(amount for _, amount, discountable in lines if discountable)
    if total <= 0:
        return False
    extra = sum(amount for _, amount, discountable in lines if not discountable)
    advance = 0 if admission else int(settings["advance_fee"] or 0)
    if not 0 < advance < total + extra:
        advance = 0
    term = settings["fee_term"]
    if conn.execute("SELECT 1 FROM fee_vouchers WHERE LOWER(student_username) = LOWER(?) AND term = ?",
                    (username, term)).fetchone():
        return False
    today = today or pk_now().date()
    first_due = first_due or today + timedelta(days=FIRST_DUE_DAYS)
    voucher_id = conn.execute(
        "INSERT INTO fee_vouchers (student_username, department_id, term, total, extra_total, advance, breakdown, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (username, department_id, term, total, extra, advance,
         json.dumps([[label, amount, int(discountable)] for label, amount, discountable in lines]), today.isoformat())).lastrowid
    for number in range(1, INSTALLMENTS + 1):
        due = (first_due + timedelta(days=DAYS_BETWEEN * (number - 1))).isoformat()
        conn.execute("INSERT INTO fee_installments (voucher_id, no, due_date, original_due_date) VALUES (?, ?, ?, ?)",
                     (voucher_id, number, due, due))
    return True


def get_term_gpa(username: str, term: str) -> float:
    """The GPA of one term from the results card (0 while no result of that term is entered)."""
    row = _fetch("SELECT SUM(course_credits * points) AS weighted, SUM(course_credits) AS credits FROM results "
                 "WHERE LOWER(student_username) = LOWER(?) AND term = ? AND points IS NOT NULL AND course_credits IS NOT NULL",
                 (username, term), one=True, what="the term GPA")
    return row["weighted"] / row["credits"] if row and row["credits"] else 0.0


def delete_student_fees(conn, username: str):
    """Removes the vouchers, installments and payments of a student who is removed for good."""
    conn.execute("DELETE FROM fee_payments WHERE installment_id IN (SELECT i.id FROM fee_installments i "
                 "JOIN fee_vouchers v ON v.id = i.voucher_id WHERE LOWER(v.student_username) = LOWER(?))", (username,))
    conn.execute("DELETE FROM fee_installments WHERE voucher_id IN "
                 "(SELECT id FROM fee_vouchers WHERE LOWER(student_username) = LOWER(?))", (username,))
    conn.execute("DELETE FROM fee_vouchers WHERE LOWER(student_username) = LOWER(?)", (username,))
