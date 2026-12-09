"""
reset_passwords.py
Run ONCE after login.txt is as you want it:   python reset_passwords.py        (the app can stay closed)

Sets the password of every account to the one written in login.txt, so that file is always true.
A line of login.txt is:   login ID   password      (a login ID may have spaces, like "Mam Sehrish")
The accounts are the lines under the headings HOD, TEACHERS and STUDENTS, up to the next empty line.
"""

from pathlib import Path

import auth

HEADINGS = {"HOD": "HOD", "TEACHERS": "Teacher", "STUDENTS": "Student"}


def main():
    role, done, missing = None, 0, []
    for line in (Path(__file__).parent / "login.txt").read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text in HEADINGS:
            role = HEADINGS[text]
            continue
        parts = text.rsplit(None, 1)
        if not text:
            role = None                               # an empty line ends a group
            continue
        if role is None or len(parts) != 2:
            continue                                  # a title or a note
        login_id, password = parts
        if auth.change_password(role, login_id, password)[0]:
            done += 1
        else:
            missing.append(f"{role} {login_id}")
    print(f"Passwords set for {done} accounts.")
    if missing:
        print("No such account in the database:", ", ".join(missing))


if __name__ == "__main__":
    main()
