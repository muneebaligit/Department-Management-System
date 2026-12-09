"""
auth.py
Login for HOD / Teacher / Student. Each role is checked only against its own table.

Passwords are stored as salted bcrypt hashes. The old SHA-256 hashes from the
first version of the project still work once and are upgraded to bcrypt at
that login, so no account has to be re-created.

Also in this file:
  - login lock: 5 wrong passwords lock that account for 15 minutes
  - change password (a signed-in user types a new one, no code and no email)
  - forgot password: the person types their username or their email, a 6-digit code is emailed to the email
    linked to that account (account_emails.RESET_EMAILS; for now every account is linked to the admin's mailbox),
    they type the code, press Next, choose a new password, and the password of that account changes
    (the code is valid 10 minutes, works once, 5 wrong tries cancel it)
"""

import hashlib
import hmac
import math
import secrets
import sqlite3
import threading
import time

import bcrypt

from account_emails import DEFAULT_RESET_EMAIL, RESET_EMAILS
from database import get_connection, upgrade_schema
from mailer import send_reset_code

ROLE_TABLES = {
    "HOD": "hod",
    "Teacher": "teachers",
    "Student": "students",
}

# The column that holds the registered email in each table
EMAIL_COLUMNS = {
    "HOD": "email",
    "Teacher": "email",
    "Student": "approved_email",
}

# What a person may type in the first box: the username, or (for students) the roll no,
# registration no or university email; teachers and the HOD may use their email.
IDENTIFIER_COLUMNS = {
    "HOD": ["username", "email"],
    "Teacher": ["username", "email"],
    "Student": ["username", "roll_no", "registration_no", "approved_email"],
}

MAX_FAILED_LOGINS = 5         # wrong passwords before the account is locked
LOCK_MINUTES = 15
CODE_VALID_MINUTES = 10
CODE_MAX_TRIES = 5
CODE_COOLDOWN_SECONDS = 60    # one new code per minute (stops email spam)
# The reset email is sent in the background, so the screen answers equally fast whether or not the account
# exists (sending takes seconds; answering at different speeds would tell which usernames are real).
SEND_IN_BACKGROUND = True

# Adds the new tables / email columns to an older database (safe to repeat)
upgrade_schema()


# ------------------------------------------------------------ passwords

def _password_bytes(password: str) -> bytes:
    """bcrypt only reads the first 72 bytes of a password."""
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    """Salted bcrypt hash (the salt is stored inside the hash text)."""
    return bcrypt.hashpw(_password_bytes(password), bcrypt.gensalt()).decode("ascii")


_DUMMY = []


def _dummy_hash() -> str:
    """A bcrypt hash nobody knows the password of, made once. An unknown login ID is checked against it, so it costs the
    same time as a real one and the speed of the answer does not tell which login IDs exist."""
    if not _DUMMY:
        _DUMMY.append(hash_password(secrets.token_hex(16)))
    return _DUMMY[0]


def _is_old_hash(stored_hash: str) -> bool:
    """bcrypt hashes start with '$2'; the old SHA-256 ones are plain hex text."""
    return not stored_hash.startswith("$2")


def _password_matches(stored_hash: str, password: str) -> bool:
    if _is_old_hash(stored_hash):
        old_hash = hashlib.sha256(password.encode()).hexdigest()
        return hmac.compare_digest(old_hash, stored_hash)
    try:
        return bcrypt.checkpw(_password_bytes(password), stored_hash.encode("ascii"))
    except ValueError:
        return False


def password_problem(password: str):
    """No password rules: any password that is not empty is accepted."""
    return None if password else "Enter a password."


# ------------------------------------------------------------ login lock

def _key(username: str) -> str:
    return username.strip().lower()[:64]   # a very long typed name cannot bloat the table


def _find_account(conn, role: str, identifier: str, columns: str = "*"):
    """
    The account that matches what was typed (username, roll no, registration no or email), or None.
    conn.row_factory must be sqlite3.Row. An exact username match wins over the other columns.
    """
    table = ROLE_TABLES.get(role)
    identifier = identifier.strip()
    if table is None or not identifier:
        return None
    fields = IDENTIFIER_COLUMNS[role]
    where = " OR ".join(f"LOWER({field}) = LOWER(?)" for field in fields)
    return conn.execute(
        f"SELECT {columns} FROM {table} WHERE {where} "
        f"ORDER BY CASE WHEN LOWER(username) = LOWER(?) THEN 0 ELSE 1 END LIMIT 1",
        (identifier,) * len(fields) + (identifier,),
    ).fetchone()


def get_lock_seconds(role: str, username: str) -> int:
    """Seconds until this account may try again (0 = not locked)."""
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            account = _find_account(conn, role, username, "username")
            key = account["username"] if account else username
            row = conn.execute(
                "SELECT locked_until FROM login_attempts WHERE role = ? AND username = ?",
                (role, _key(key)),
            ).fetchone()
    except sqlite3.Error as e:
        print(f"Lock check failed: {e}")
        return 0

    if row is None:
        return 0
    return max(0, row[0] - int(time.time()))


def lock_message(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return f"Too many wrong attempts. This account is locked, try again in {minutes} {unit}."


def _record_failure(conn, role: str, username: str):
    """Counts one wrong password. The 5th wrong one locks the account for 15 minutes."""
    now = int(time.time())
    row = conn.execute(
        "SELECT fail_count, last_fail FROM login_attempts WHERE role = ? AND username = ?",
        (role, _key(username)),
    ).fetchone()

    count = 1
    if row is not None and now - row[1] < LOCK_MINUTES * 60:
        count = row[0] + 1  # wrong passwords older than 15 minutes are forgotten

    locked_until = 0
    if count >= MAX_FAILED_LOGINS:
        locked_until = now + LOCK_MINUTES * 60
        count = 0  # fresh start when the lock ends

    conn.execute(
        "INSERT OR REPLACE INTO login_attempts (role, username, fail_count, last_fail, locked_until) "
        "VALUES (?, ?, ?, ?, ?)",
        (role, _key(username), count, now, locked_until),
    )


def _purge_old(conn):
    """Forgets finished locks, old wrong-password counts and expired reset codes, so these tables stay small."""
    now = int(time.time())
    conn.execute("DELETE FROM login_attempts WHERE locked_until < ? AND last_fail < ?", (now, now - LOCK_MINUTES * 60))
    conn.execute("DELETE FROM password_resets WHERE expires_at < ?", (now,))


def _clear_failures(conn, role: str, username: str):
    conn.execute(
        "DELETE FROM login_attempts WHERE role = ? AND username = ?",
        (role, _key(username)),
    )


# ---------------------------------------------------------------- login

def _check_credentials(role: str, username: str, password: str):
    """
    Returns the account row (dict) when what was typed (username, roll no, registration no or
    email) and the password are right and the account is not locked, otherwise None.
    A wrong password counts towards the lock (one counter per account, however it was typed).
    An old SHA-256 hash is upgraded to bcrypt after a correct login.
    """
    username = username.strip()
    password = password.strip()

    table = ROLE_TABLES.get(role)
    if table is None or not username or not password:
        return None

    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            _purge_old(conn)
            row = _find_account(conn, role, username)
            key = row["username"] if row else username

            lock = conn.execute(
                "SELECT locked_until FROM login_attempts WHERE role = ? AND username = ?", (role, _key(key))
            ).fetchone()
            if lock is not None and lock[0] > int(time.time()):
                return None

            if row is None:
                _password_matches(_dummy_hash(), password)     # the same work as for a real account
                _record_failure(conn, role, key)
                return None
            if not _password_matches(row["password_hash"], password):
                _record_failure(conn, role, key)
                return None

            if not row["active"]:          # the right password, but the admin has turned this account off
                return None

            _clear_failures(conn, role, key)
            if _is_old_hash(row["password_hash"]):
                conn.execute(
                    f"UPDATE {table} SET password_hash = ? WHERE id = ?",
                    (hash_password(password), row["id"]),
                )
            return dict(row)

    except sqlite3.Error as e:
        print(f"Login check failed: {e}")
        return None


def verify_login(role: str, username: str, password: str):
    """
    Checks username/password against the correct role's table ONLY.
    Wrong role, wrong username, wrong password and a locked account all
    return None, so the UI never reveals which part was wrong. (The UI
    asks get_lock_seconds() afterwards to tell a locked account to wait.)
    """
    record = _check_credentials(role, username, password)
    if record is not None:
        record.pop("password_hash", None)  # the hash never goes into the session
    return record


# ------------------------------------------------------- change password

def _set_password(conn, role: str, username: str, new_password: str, must_change: bool = False) -> bool:
    """Sets a password. must_change=True (the admin chose it) makes the person replace it at their next sign-in."""
    table = ROLE_TABLES[role]
    cursor = conn.execute(
        f"UPDATE {table} SET password_hash = ?, must_change_password = ? WHERE LOWER(username) = LOWER(?)",
        (hash_password(new_password), 1 if must_change else 0, username.strip()),
    )
    return cursor.rowcount > 0


def change_password(role: str, username: str, new_password: str):
    """A signed-in user chooses a new password for their own account (no code, no email). Returns (ok, message)."""
    new_password = new_password.strip()
    problem = password_problem(new_password)
    if problem:
        return False, problem

    try:
        with get_connection() as conn:
            if not _set_password(conn, role, username, new_password):
                return False, "Something went wrong. Please try again."
        return True, "Your password has been changed."
    except sqlite3.Error as e:
        print(f"Password change failed: {e}")
        return False, "Something went wrong. Please try again."


def choose_new_password(role: str, username: str, new_password: str):
    """
    A person whose password was set by the admin chooses their own (the first-sign-in screen). It has to be different from
    the password they were given. Returns (ok, message).
    """
    new_password = new_password.strip()
    problem = password_problem(new_password)
    if problem:
        return False, problem
    try:
        with get_connection() as conn:
            row = conn.execute(f"SELECT password_hash FROM {ROLE_TABLES[role]} WHERE LOWER(username) = LOWER(?)",
                               (username.strip(),)).fetchone()
            if row is None:
                return False, "Something went wrong. Please try again."
            if _password_matches(row[0], new_password):
                return False, "Choose a password different from the one you were given."
            _set_password(conn, role, username, new_password)
        return True, "Your password has been changed."
    except sqlite3.Error as e:
        print(f"Password change failed: {e}")
        return False, "Something went wrong. Please try again."


# --------------------------------------------------------- forgot password
#
# Step 1 request_reset_code: the person types their username, their email, or both, and a 6-digit code is emailed
#        to the email linked to that account (account_emails.RESET_EMAILS, else the shared admin mailbox).
# Step 2 check_reset_code: they type the code and press Next (the code stays valid for step 3).
# Step 3 reset_password_with_code: they choose a new password; the password of THAT account changes.

WRONG_CODE = "That code is not correct or has expired. Go back and ask for a new one."
SHARED_EMAIL = "shared"   # request_reset_code answers this when the typed email alone belongs to several accounts


def reset_email_of(role: str, username: str, own_email: str = "") -> str:
    """Reset code ka email: RESET_EMAILS, phir account ka apna (admin app wala) email, phir shared."""
    for name, email in RESET_EMAILS.get(role, {}).items():
        if name.lower() == username.lower():
            return email
    return (own_email or "").strip() or DEFAULT_RESET_EMAIL


def _email_matches(role: str, account, email: str) -> bool:
    email = email.strip().lower()
    own = (account["own_email"] or "").strip().lower()
    return email == reset_email_of(role, account["username"], own).lower() or (bool(own) and email == own)


def _find_reset_account(conn, role: str, username: str, email: str):
    """
    Who is asking? Returns (account, problem). account is the row (username, full_name) or None; problem is None,
    "none" (nobody matches) or SHARED_EMAIL (only an email was typed and several accounts are linked to it).
    A username finds the account by itself; an email typed with it has to belong to that account: its own
    registered email (the one it signs in with) or the email its reset code goes to.
    conn.row_factory must be sqlite3.Row.
    """
    table, username, email = ROLE_TABLES.get(role), username.strip(), email.strip()
    if table is None or not (username or email):
        return None, "none"
    select = f"SELECT username, full_name, {EMAIL_COLUMNS[role]} AS own_email FROM {table}"

    if username:
        account = conn.execute(f"{select} WHERE LOWER(username) = LOWER(?) AND active = 1", (username,)).fetchone()
        if account is None or (email and not _email_matches(role, account, email)):
            return None, "none"
        return account, None

    matches = [a for a in conn.execute(f"{select} WHERE active = 1").fetchall() if _email_matches(role, a, email)]
    if not matches:
        return None, "none"
    if len(matches) > 1:
        return None, SHARED_EMAIL
    return matches[0], None


def request_reset_code(role: str, username: str = "", email: str = ""):
    """
    Step 1. Emails a 6-digit code for the account to the email linked to it.
    Returns None, or SHARED_EMAIL when only an email was typed and it belongs to several accounts (the person
    must type their username too). Otherwise the screen shows the same message whether or not the account exists,
    so nobody can use this to find out which usernames are real. A mail problem is printed in the terminal.
    """
    code = f"{secrets.randbelow(10 ** 6):06d}"
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            _purge_old(conn)
            account, problem = _find_reset_account(conn, role, username, email)
            if problem == SHARED_EMAIL:
                return SHARED_EMAIL
            if account is None:
                hash_password(code)          # the same work as for a real account, so both answer equally fast
                return None

            key = _key(account["username"])
            now = int(time.time())

            cursor.execute(
                "SELECT MAX(created_at) FROM password_resets WHERE role = ? AND username = ?",
                (role, key),
            )
            last_request = cursor.fetchone()[0]
            if last_request is not None and now - last_request < CODE_COOLDOWN_SECONDS:
                hash_password(code)
                return None

            # one live code per account: a new request replaces the old code
            cursor.execute("DELETE FROM password_resets WHERE role = ? AND username = ?", (role, key))
            cursor.execute(
                "INSERT INTO password_resets (role, username, code_hash, expires_at, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (role, key, hash_password(code), now + CODE_VALID_MINUTES * 60, now),
            )
    except sqlite3.Error as e:
        print(f"Could not create a reset code: {e}")
        return None

    mail = (reset_email_of(role, account["username"], account["own_email"]), role, account["username"],
            account["full_name"], code, CODE_VALID_MINUTES)
    if SEND_IN_BACKGROUND:
        threading.Thread(target=_deliver_reset_code, args=mail, daemon=True).start()
    else:
        _deliver_reset_code(*mail)
    return None


def _deliver_reset_code(*mail):
    sent, reason = send_reset_code(*mail)
    if not sent:
        print(f"Reset code email was not sent: {reason}")


def _check_code(conn, role: str, username: str, code: str):
    """Is this the live code of the account? A wrong code counts as a try. Returns the reset row, or None."""
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM password_resets WHERE role = ? AND username = ?", (role, _key(username)))
    reset = cursor.fetchone()
    if reset is None or reset["expires_at"] < int(time.time()) or reset["attempts"] >= CODE_MAX_TRIES:
        return None
    if not _password_matches(reset["code_hash"], code.strip()):
        cursor.execute("UPDATE password_resets SET attempts = attempts + 1 WHERE id = ?", (reset["id"],))
        return None
    return reset


def check_reset_code(role: str, username: str, email: str, code: str):
    """Step 2 (the Next button): is the code right for this account? The code is not used up. Returns (ok, message)."""
    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            account, _problem = _find_reset_account(conn, role, username, email)
            if account is None or _check_code(conn, role, account["username"], code) is None:
                return False, WRONG_CODE
        return True, ""
    except sqlite3.Error as e:
        print(f"Reset code check failed: {e}")
        return False, "Something went wrong. Please try again."


def reset_password_with_code(role: str, username: str, email: str, code: str, new_password: str):
    """Step 3. Sets a new password for the account if the code is right (and uses the code up). Returns (ok, message)."""
    new_password = new_password.strip()

    try:
        with get_connection() as conn:
            conn.row_factory = sqlite3.Row
            account, _problem = _find_reset_account(conn, role, username, email)
            if account is None:
                return False, WRONG_CODE
            username = account["username"]          # from here on: the account's own username

            problem = password_problem(new_password)
            if problem:
                return False, problem

            reset = _check_code(conn, role, username, code)
            if reset is None or not _set_password(conn, role, username, new_password):
                return False, WRONG_CODE

            conn.execute("DELETE FROM password_resets WHERE id = ?", (reset["id"],))
            _clear_failures(conn, role, username)  # a reset also unlocks the account

        return True, "Your password has been changed. You can sign in now."

    except sqlite3.Error as e:
        print(f"Password reset failed: {e}")
        return False, "Something went wrong. Please try again."
