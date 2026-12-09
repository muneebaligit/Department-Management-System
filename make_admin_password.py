"""
Makes the admin password for admin.py. Run it once:

    python make_admin_password.py

Type the password you want (nothing is shown while you type). It prints two lines: paste them into
.streamlit/secrets.toml on the machine that runs admin.py. Only the hash is stored, never the password itself.
"""
import getpass
import sys

import bcrypt

password = getpass.getpass("New admin password: ").strip()
if len(password) < 8:
    sys.exit("Use at least 8 characters for the admin password.")
if getpass.getpass("Type it again: ").strip() != password:
    sys.exit("The two passwords are not the same. Nothing was made.")

# the same way every other password is hashed in auth.py (bcrypt reads at most 72 bytes)
hashed = bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("ascii")
print("\nPaste this into .streamlit/secrets.toml:\n")
print("[admin]")
print(f'password_hash = "{hashed}"')
