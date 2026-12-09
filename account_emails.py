"""
account_emails.py
Two different lists of emails.

1) EMAILS - the registered (university) email of an account. A student, teacher or the HOD can sign in with it and
   it is shown on the profile. To add or change one: edit the list, then run once

       python account_emails.py

   This only updates the email column; nothing else in the database changes.
   (seed_data.py also runs it automatically after seeding.)

2) RESET_EMAILS - where the "forgot password" code of an account is sent. Today only one mailbox exists, so every
   account is linked to DEFAULT_RESET_EMAIL. When a person has an email of their own, add a line under their role:

       "Mam Sara": "sara@gmail.com",

   and that person's code goes there from then on (typing that email on the forgot-password screen then finds the
   account by itself). The app reads this list directly: save the file, no script to run.
"""

from database import get_connection

# username (exactly what the person types to sign in) -> registered email
EMAILS = {
    "HOD": {
        "Dr.Amina": "aminaiqbal@riphahfsd.edu.pk",
    },
    "Teacher": {
        "Sir Aqib": "aqibmehdi@riphahfsd.edu.pk",
        "Mam Tayabba": "tayyabaasim@riphahfsd.edu.pk",
        "Mam Sehrish": "sehrishramzan@riphahfsd.edu.pk",
        "Dr.Amina": "aminaiqbal@riphahfsd.edu.pk",
        "Mam Mariam": "mariamnoor@riphahfsd.edu.pk",
        "Sir Usama": "usamaashraf@riphahfsd.edu.pk",
        "Mam Sara": "saraanam@riphahfsd.edu.pk",
        "Mam Amina": "aminahabiba@riphahfsd.edu.pk",
    },
    "Student": {
        "Muneeb": "f1f25bsai0134@riphahfsd.edu.pk",
        "Rehan": "f1f25bsai0061@riphahfsd.edu.pk",
        "Awais": "f1f25bsai0103@riphahfsd.edu.pk",
    },
}

# The mailbox every account is linked to for now (the admin's). Accounts not listed in RESET_EMAILS use it.
DEFAULT_RESET_EMAIL = "contact@riphahfsd.edu.pk"

# username -> the email that receives that account's reset code (only for people with an email of their own)
RESET_EMAILS = {
    "HOD": {},
    "Teacher": {},
    "Student": {},
}


def apply_emails():
    """Writes the registered emails above into the database. Safe to run again after editing."""
    from auth import ROLE_TABLES, EMAIL_COLUMNS   # imported here: auth itself reads the lists above

    with get_connection() as conn:
        for role, accounts in EMAILS.items():
            table = ROLE_TABLES[role]
            column = EMAIL_COLUMNS[role]

            for username, email in accounts.items():
                cursor = conn.execute(
                    f"UPDATE {table} SET {column} = ? WHERE LOWER(username) = LOWER(?)",
                    (email.strip(), username),
                )
                if cursor.rowcount == 0:
                    print(f"No {role} account named '{username}' - its email was not saved.")

    print("Emails saved.")


if __name__ == "__main__":
    apply_emails()
