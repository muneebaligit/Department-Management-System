"""
admin_fees.py
What the admin does about fees (reading is in fees_data.py). No Streamlit in here. Like admin_data.py, every function checks
what it is given, returns (ok, message), makes a backup of the database first and writes the change to the activity log.

  set_settings        the fee of a department (a program of the fee catalog, or an amount of its own) and its fee term
  save_program / delete_program   the fee catalog: the fee structure of every program of the university
  generate_vouchers   a voucher for every student of the department who has none for the fee term
  record_payment      a payment the student made at the bank (the bank slip number is required)
  extend_due_date     a new due date for an installment, after the student's application (the application is written down)
  set_discount        the 10% discount (director's signature) on a voucher, or taking it off; only before the first payment
"""
import sqlite3
from datetime import date, datetime

import admin_data as ad
import database
import fees_data as fd
from constants import pk_now
from fee_catalog import LEVELS

METHODS = ("Bank deposit", "Cash")
MAX_FEE = 10_000_000


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _whole(value, label):
    """(number, None) or (None, problem): a whole number of rupees, not negative."""
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."
    return (number, None) if number >= 0 else (None, f"{label} cannot be negative.")


def set_settings(department_id: int, semester_fee, fee_term, program_id=None, advance_fee=None):
    """
    The fee of a department and its fee term. program_id = a program of the fee catalog: its tuition, other charges and
    admission charges and advance fee are used. Without it the department has a semester fee of its own (semester_fee) and
    an advance fee of its own (advance_fee, 0 = none). Vouchers already made keep their own fee. Returns (ok, message).
    """
    fee_term = ad._clean(fee_term)
    program, advance = None, 0
    if program_id:
        program = fd.get_program(program_id)
        fee, fee_problem = None, None
        if program is None:
            fee_problem = "Choose a program of the fee catalog."
        elif program["semester_total"] <= 0:
            fee_problem = f"The fee of {program['name']} is not announced yet (Rs 0). Enter it in the Fee catalog first."
    else:
        fee, fee_problem = _whole(semester_fee, "The semester fee")
        if fee_problem is None and not 1 <= fee <= MAX_FEE:
            fee_problem = f"The semester fee must be between 1 and {MAX_FEE:,}."
        advance, advance_problem = _whole(advance_fee, "The advance fee")
        fee_problem = fee_problem or advance_problem
        if fee_problem is None and advance >= fee:
            fee_problem = "The advance fee must be less than the semester fee."
    problem = ad._first(fee_problem, ad._required(fee_term, "fee term", 30))
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            old = conn.execute("SELECT name, semester_fee, fee_term, fee_program_id FROM departments WHERE id = ?",
                               (department_id,)).fetchone()
            if old is None:
                return False, "Department not found."
        problem = ad._backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            if program:
                conn.execute("UPDATE departments SET fee_program_id = ?, fee_term = ? WHERE id = ?",
                             (program["id"], fee_term, department_id))
            else:
                conn.execute("UPDATE departments SET fee_program_id = NULL, semester_fee = ?, advance_fee = ?, fee_term = ? WHERE id = ?",
                             (fee, advance, fee_term, department_id))
            ad._audit(conn, "Changed fee settings", old[0],
                      f"{'program ' + program['name'] if program else 'own fee ' + str(fee)}; term '{old[2]}' to '{fee_term}'")
        return True, (f"Saved: {program['name']} ({fd.money(program['semester_total'])} per semester), fee term {fee_term}."
                      if program else f"Saved: {fd.money(fee)} per semester, fee term {fee_term}.")
    except sqlite3.Error as e:
        print(f"Failed to save the fee settings: {e}")
        return False, "Could not save. Please try again."


def save_program(program_id, faculty, level, name, semesters, tuition_fee, other_charges, admission_fee, library_security,
                 misc_fee, extra_semester_fee, advance_fee, upcoming=False):
    """
    Adds a program to the fee catalog (program_id None) or changes one. Vouchers already made keep the fee they were made
    with, so a changed fee affects the next vouchers only. Returns (ok, message).
    """
    faculty, name = ad._clean(faculty), ad._clean(name)
    amounts, problems = {}, []
    for key, label, value in (("tuition_fee", "The tuition fee", tuition_fee), ("other_charges", "The other charges", other_charges),
                              ("admission_fee", "The admission fee", admission_fee),
                              ("library_security", "The library security", library_security),
                              ("misc_fee", "The miscellaneous fee", misc_fee),
                              ("extra_semester_fee", "The registration / clinical fee", extra_semester_fee),
                              ("advance_fee", "The advance fee", advance_fee)):
        number, problem = _whole(value, label)
        problems.append(problem or (f"{label} is too big." if number is not None and number > MAX_FEE else None))
        amounts[key] = number
    try:
        semesters = int(semesters)
    except (TypeError, ValueError):
        semesters = 0
    semester_total = (amounts["tuition_fee"] or 0) + (amounts["other_charges"] or 0)
    problem = ad._first(ad._required(faculty, "faculty", 100), ad._required(name, "program name", 120), *problems,
                        "The advance fee must be less than the semester fee (tuition + other charges)."
                        if amounts["advance_fee"] and amounts["advance_fee"] >= semester_total else None,
                        None if level in LEVELS else "Choose the level.",
                        None if 1 <= semesters <= 12 else "The number of semesters must be between 1 and 12.")
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            if program_id and conn.execute("SELECT 1 FROM fee_programs WHERE id = ?", (program_id,)).fetchone() is None:
                return False, "Program not found."
            if ad._taken(conn, "fee_programs", "name", name, skip_id=program_id):
                return False, f"There is already a program called {name}."
        problem = ad._backup_problem()
        if problem:
            return False, problem
        values = (faculty, level, name, semesters, amounts["tuition_fee"], amounts["other_charges"], amounts["admission_fee"],
                  amounts["library_security"], amounts["misc_fee"], amounts["extra_semester_fee"], amounts["advance_fee"],
                  int(bool(upcoming)))
        with database.get_connection() as conn:
            if program_id:
                conn.execute("UPDATE fee_programs SET faculty = ?, level = ?, name = ?, semesters = ?, tuition_fee = ?, "
                             "other_charges = ?, admission_fee = ?, library_security = ?, misc_fee = ?, "
                             "extra_semester_fee = ?, advance_fee = ?, upcoming = ? WHERE id = ?", values + (program_id,))
            else:
                conn.execute("INSERT INTO fee_programs (faculty, level, name, semesters, tuition_fee, other_charges, "
                             "admission_fee, library_security, misc_fee, extra_semester_fee, advance_fee, upcoming) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values)
            ad._audit(conn, "Changed fee catalog" if program_id else "Added to fee catalog", name,
                      f"tuition {amounts['tuition_fee']} + other {amounts['other_charges']}")
        return True, f"{name}: {fd.money(amounts['tuition_fee'] + amounts['other_charges'])} per semester is saved."
    except sqlite3.Error as e:
        print(f"Failed to save the program: {e}")
        return False, "Could not save. Please try again."


def delete_program(program_id: int):
    """Removes a program from the fee catalog, unless a department uses it. Returns (ok, message)."""
    try:
        with database.get_connection() as conn:
            row = conn.execute("SELECT name FROM fee_programs WHERE id = ?", (program_id,)).fetchone()
            if row is None:
                return False, "Program not found."
            used = [r[0] for r in conn.execute("SELECT name FROM departments WHERE fee_program_id = ?", (program_id,))]
            if used:
                return False, f"{row[0]} is the fee program of {', '.join(used)}. Choose another program there first."
        problem = ad._backup_problem()
        if problem:
            return False, problem
        with database.get_connection() as conn:
            conn.execute("DELETE FROM fee_programs WHERE id = ?", (program_id,))
            ad._audit(conn, "Removed from fee catalog", row[0])
        return True, f"{row[0]} was removed from the fee catalog."
    except sqlite3.Error as e:
        print(f"Failed to remove the program: {e}")
        return False, "Could not remove. Please try again."


def generate_vouchers(department_id: int, first_due=None):
    """
    A voucher for every turned-on student of the department who has none for the fee term (the advance fee is the first
    installment; there are no admission charges). first_due = the due date of the first installment (default 15 days from
    today). Returns (ok, message).
    """
    first_due = _as_date(first_due) if first_due else None
    if first_due and first_due < pk_now().date():
        return False, "The due date of the first installment cannot be in the past."
    settings = fd.get_settings(department_id)
    if settings is None:
        return False, "Department not found."
    if not settings["fee_term"]:
        return False, "Set the fee term first (Fee settings)."
    if settings["semester_total"] <= 0:
        return False, "This department has no fee yet (Fee settings)."
    missing = fd.students_without_voucher(department_id)
    if not missing:
        return True, f"Every student already has a voucher for {settings['fee_term']}."
    problem = ad._backup_problem()
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            made = sum(fd.create_voucher(conn, s["username"], department_id, first_due=first_due) for s in missing)
            ad._audit(conn, "Made fee vouchers", settings["fee_term"], f"{made} voucher(s); department id {department_id}")
        return True, f"{made} voucher(s) made for {settings['fee_term']}."
    except sqlite3.Error as e:
        print(f"Failed to make the vouchers: {e}")
        return False, "Could not save. Please try again."


def _installment(installment_id: int, today: date):
    """(voucher, installment) as they stand on `today`, or (None, None)."""
    voucher_id = fd.voucher_of_installment(installment_id)
    voucher = fd.get_voucher(voucher_id, today) if voucher_id else None
    if voucher is None:
        return None, None
    return voucher, next(i for i in voucher["installments"] if i["id"] == installment_id)


def record_payment(installment_id: int, amount, fine, paid_on, method, reference):
    """
    A payment of one installment: `amount` goes to the installment and `fine` to its fine. paid_on is the day the student
    paid at the bank (not in the future). The amount cannot be more than what is left, nor the fine more than the fine
    that had grown by that day. Returns (ok, message).
    """
    amount, amount_problem = _whole(amount, "The amount")
    fine, fine_problem = _whole(fine, "The fine")
    paid_on, reference = _as_date(paid_on), ad._clean(reference)
    today = pk_now().date()
    problem = ad._first(
        amount_problem, fine_problem,
        "Choose the day the student paid." if paid_on is None else None,
        "The payment day cannot be in the future." if paid_on and paid_on > today else None,
        "Choose how it was paid." if method not in METHODS else None,
        ad._required(reference, "bank slip / receipt number", 60),
        "Enter the amount (or the fine) that was paid." if amount is not None and fine is not None and amount + fine == 0 else None)
    if problem:
        return False, problem
    voucher, item = _installment(installment_id, paid_on)
    if item is None:
        return False, "Installment not found."
    if amount > item["balance"]:
        return False, f"Installment {item['no']} has only {fd.money(item['balance'])} left to pay."
    if fine > item["fine_due"]:
        return False, f"The fine due on {paid_on} is {fd.money(item['fine_due'])}."
    problem = ad._backup_problem()
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            conn.execute("INSERT INTO fee_payments (installment_id, amount, fine, paid_on, method, reference, received_by, "
                         "recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (installment_id, amount, fine, paid_on.isoformat(), method, reference, ad.ADMIN_NAME,
                          pk_now().strftime("%Y-%m-%d %H:%M")))
            ad._audit(conn, "Recorded payment", voucher["student_username"],
                      f"installment {item['no']} of {voucher['term']}: {fd.money(amount)} + fine {fd.money(fine)}; "
                      f"{method} {reference}; paid on {paid_on}")
        return True, f"Payment of {fd.money(amount + fine)} saved for installment {item['no']}."
    except sqlite3.Error as e:
        print(f"Failed to save the payment: {e}")
        return False, "Could not save. Please try again."


def extend_due_date(installment_id: int, new_date, application):
    """
    A later due date for an unpaid installment (the fine counts from the new date). `application` says which application
    this is (the student's, with the director's signature): it is required and stays on the installment. Returns (ok, message).
    """
    new_date, application = _as_date(new_date), ad._clean(application)
    problem = ad._first("Choose the new due date." if new_date is None else None,
                        ad._required(application, "application reference", 200))
    if problem:
        return False, problem
    voucher, item = _installment(installment_id, pk_now().date())
    if item is None:
        return False, "Installment not found."
    if item["balance"] <= 0:
        return False, "This installment is already paid."
    if new_date <= item["due"]:
        return False, f"The new date must be after the current due date ({item['due']})."
    problem = ad._backup_problem()
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            line = f"{item['due']} to {new_date}: {application}"
            conn.execute("UPDATE fee_installments SET due_date = ?, extension_note = "
                         "CASE WHEN extension_note IS NULL OR extension_note = '' THEN ? ELSE extension_note || '; ' || ? END "
                         "WHERE id = ?", (new_date.isoformat(), line, line, installment_id))
            ad._audit(conn, "Extended due date", voucher["student_username"],
                      f"installment {item['no']} of {voucher['term']}: {line}")
        return True, f"Installment {item['no']} is now due on {new_date}."
    except sqlite3.Error as e:
        print(f"Failed to extend the due date: {e}")
        return False, "Could not save. Please try again."


def set_discount(voucher_id: int, apply: bool, application="", percent=None, kind=None):
    """
    Puts a discount / scholarship on the semester fee of a voucher, or takes it off. The usual one is the director's 10%
    (percent=None, kind=None); a scholarship has its own percent and kind ("Alumni", ...). `application` is the reference of
    the signed application and is required to put it on. Only while no payment is recorded: the installments change with it.
    Returns (ok, message).
    """
    application, kind = ad._clean(application), ad._clean(kind) or "Director's discount"
    percent, percent_problem = _whole(percent if percent not in (None, "") else fd.DISCOUNT_PERCENT, "The percent")
    voucher = fd.get_voucher(voucher_id)
    if voucher is None:
        return False, "Voucher not found."
    if voucher["payments"]:
        return False, "A payment is already recorded on this voucher, so the discount can no longer be changed."
    if apply and voucher["discount_percent"]:
        return False, "This voucher already has a discount."
    if not apply and not voucher["discount_percent"]:
        return False, "This voucher has no discount."
    if apply:
        problem = ad._first(percent_problem, None if percent is None or 1 <= percent <= 100 else "The percent must be between 1 and 100.",
                            ad._required(application, "application reference", 200), ad._required(kind, "type", 60))
        if problem:
            return False, problem
    problem = ad._backup_problem()
    if problem:
        return False, problem
    try:
        with database.get_connection() as conn:
            conn.execute("UPDATE fee_vouchers SET discount_percent = ?, discount_type = ?, discount_note = ? WHERE id = ?",
                         (percent if apply else 0, kind if apply else None, application if apply else None, voucher_id))
            ad._audit(conn, "Put discount" if apply else "Removed discount", voucher["student_username"],
                      f"{voucher['term']}: {kind} {percent}%, {application}" if apply else voucher["term"])
        if not apply:
            return True, "The discount was removed."
        again = fd.get_voucher(voucher_id)
        return True, (f"{kind} {percent}% applied: the voucher is now {fd.money(again['payable'])}, installments "
                      f"{', '.join(fd.money(i['amount']) for i in again['installments'])}.")
    except sqlite3.Error as e:
        print(f"Failed to change the discount: {e}")
        return False, "Could not save. Please try again."
