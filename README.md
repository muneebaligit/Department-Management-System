# Department Management System

A Streamlit app for a university department with three roles: **HOD**, **Teacher** and **Student**.
Teachers mark daily attendance, students see their attendance, profile and results, and the HOD
monitors the whole department (attendance, fines, timetable, announcements, problem reports).

## Run it

Needs **Python 3.10 or newer** (checked on 3.12 with Streamlit 1.67).

```
pip install -r requirements.txt
python database.py         # first time only: makes the empty department_system.db
streamlit run app.py
```

The database starts empty. Everything is added in the **admin app** (below): a department with its HOD and sections, then its
teachers, courses and students. Nobody can sign in to the main app before that.

`seed_data.py`, `sections_data.py`, `reset_passwords.py` and `login.txt` are sample data that only the tests use
(`test_department.py` builds its own temporary database from them). They hold a well-known password (`123`): never put them on
a real server, and never run `seed_data.py` against the real database (it deletes it, after you type `RESET`).

## Admin app (departments, HODs, teachers)

A second, separate app adds departments (with their HOD and sections), teachers, courses and students, so nothing has to be typed into the
database or the seed scripts. It is not part of the main app: students, teachers and HODs can never reach it.

1. Make the admin password once: `python make_admin_password.py`. It prints two lines; paste them into
   `.streamlit/secrets.toml` on the machine that runs the admin app (only a hash is stored).
2. Run it on the machine that holds the database:
   ```
   streamlit run admin.py --server.address 127.0.0.1 --server.port 8502
   ```
   and open http://localhost:8502. The app refuses to answer on any other address. On a server, reach it through an SSH
   tunnel: `ssh -L 8502:localhost:8502 user@server`, then open http://localhost:8502 on your own computer.
3. **Departments & HODs:** add a department (name, any number of sections such as `A, B` or `1, 2, 3`, and its HOD),
   rename it, add or remove sections (only a section nobody uses can be removed), and edit the HOD.
   **Teachers:** pick a department, add teachers, edit their name, email or password.
   **Courses:** pick a department, add a course (ID, name and teacher; the lectures given so far, the outline and the
   detail are optional), add its lab, or edit a course's name, teacher, outline and detail. A new name or teacher also
   changes the timetable. A course whose outline is not written yet is still shown to students, with a note.
   **Students:** pick a department (and a section to narrow the list), add a student. The name, roll no, login name,
   section and password are required; the registration no, father's name, CNIC, programme, term, email, CGPA and credit
   hours are optional ("More details"). Courses: the same as the rest of the section (the default), all courses of the
   department, or none yet. Attendance starts at 0 and is edited in the main app. When editing a student you can change the
   details, the section, the password and the courses taken; taking a course away deletes the attendance recorded in it, so
   you must tick a box first. A student signs in with the login name, roll no, registration no or email, so no two students
   may share any of them.
4. Only the name and a login name are required; an email is optional. Leave the password empty and one is made for you
   and shown once. A new HOD sees an empty department of their own, nothing of any other department.
5. **Passwords:** a password set here (for a new account, or in an edit form) is simply the person's password: they sign in with
   it and nothing more is asked. They can change it later on their Change Password page. If you want every new person to
   choose their own at the first sign-in instead, set `ASK_FOR_NEW_PASSWORD = True` at the top of `admin_data.py`: they then
   see only a "Choose your own password" screen after signing in (someone already signed in sees it at the next click).
6. **Importing many students:** Students -> Import from Excel. Download the template (its Help sheet lists the department's
   sections and course IDs), fill it in with one student per row (only Full name, Roll no and Section are required), save it
   as .xlsx or .csv and upload it. A preview shows which rows are ready and which have a problem (with the row number and the
   reason); nothing is saved until you press the Add button, and the rows with a problem are skipped. Passwords left empty
   are made for each student and shown once, with a CSV download of all the new logins. At most 500 students per file.
7. **Turning an account off:** the edit part of every HOD, teacher and student has a button that turns the account off or on
   again. A turned-off person cannot sign in (someone already signed in is signed out at the next click) and is left out of
   the attendance lists, counts, search and the teachers' marking sheets. Nothing is deleted, so turning the account on again
   gives everything back. A teacher who still teaches a course cannot be turned off until the course is given to someone else.
8. Before every change the database is copied into a `backups` folder next to it (the newest 30 are kept, plus the newest copy
   of each of the last 30 days, so one busy day cannot push the older restore points out), and every change is written to the
   activity log. Five wrong admin passwords lock the admin app for 15 minutes.

9. **Fees:** the admin app has a **Fees** page. The **Fee catalog** holds the fee structure of the university (every program: tuition,
   other charges, the advance fee, and the one-time admission charges: admission fee, library security, miscellaneous fee; it starts
   from `fee_catalog.py` and is edited in the admin app). Each department is linked to one program (a department named like a program
   is linked automatically) or has a fee of its own (then it stays on its own fee, even after a restart), and has a **fee term**
   (for example F26 or S27) in **Fee settings**. From then on
   every student added (one by one or from Excel) gets a **voucher** with 3 installments. A newly admitted student pays the one-time
   admission charges and the voucher is split in three equal installments (untick "Newly admitted" / write No in the "New admission"
   column for a student who joined earlier). For every other voucher the **first installment is the advance fee**, paid before the
   semester starts, and the rest is split in two main installments (as on the university's challan). "Generate the missing vouchers"
   makes the vouchers of the students who were there before (for a new semester: set the next fee term, then generate, with the due
   date of the advance fee). The admin records the payment from the bank slip (**Record a payment**), extends a due date on an
   application signed by the director (**Extend a due date**) and gives the director's 10% discount, or a scholarship with its own
   type and percent, on the semester fee (**Discount**, only before the first payment). Every week an installment stays unpaid after its
   due date adds Rs 1000 (`FINE_PER_WEEK` in `fees_data.py`); the fine stops on the day the installment is paid. The **Report** page lists
   who has paid and who is overdue (CSV download). Students see their voucher, installments and payments on **Fees** and download the
   **challan** of every unpaid installment as a PDF (three copies, laid out like the university's challan; the bank account is in
   `fees_pdf.py`). Balances and fines are worked out, never stored; a voucher keeps the fee it was made with. The tax the university
   collects when the fee of a year is above Rs 200,000 is printed as a note on the challan but not worked out. The HOD sees the fees of the department, read only, on the **Fees** page of the HOD dashboard (expected, collected, still to pay, who is overdue; CSV download).
   The advance fee of every program except BS Artificial Intelligence is an estimate (see `fee_catalog.py`): check it in the Fee catalog.
10. **Semester dates and backup:** in **Departments & HODs -> Edit a department** the admin sets the first and the last day of the
   semester; the weeks of the Coursework pages (Week 1, Week 2 ...) are counted from these dates, for the courses of that department
   (until they are set, the defaults at the top of `tasks_data.py` are used). The admin **Home** page has a **Backup** part: "Download a
   backup of the database" gives the whole database file, and "Make a backup now" adds a copy to the `backups` folder. A copy is also made
   before every change. The `.db` file is not in git (`.gitignore`), so download a copy now and then: it is what brings the data back if
   the app is moved to another computer or reinstalled.

## Passwords

- **Change Password** (sidebar, Account group, all three roles): type a new password and confirm it. No current
  password, no code, no email.
- **Forgot password** (login screen, all three roles), in three steps:
  1. Type your **username or your email** (one is enough) and press *Send code*. A 6-digit code is emailed to the
     email linked to that account.
  2. Type the code and press *Next*.
  3. Type a new password twice. The password of **that username** changes.

  The code is valid for 10 minutes, works once, and 5 wrong tries cancel it.
- **Which email gets the code** is set in `account_emails.py` (`RESET_EMAILS`), and otherwise it is the email saved on the account
  in the admin app. An account with neither uses `DEFAULT_RESET_EMAIL` (the admin's mailbox: set it to the department's own
  address). Because that email is shared, typing it alone on the Student or Teacher screen asks for the username too. When a
  person gets an email of their own, add it in the admin app (or a line such as `"Mam Sara": "sara@gmail.com",` under their role in
  `RESET_EMAILS`): their code then goes there, and typing that email alone finds them.
- **Sending the email** needs `.streamlit/secrets.toml` (the sender can be the same Gmail, with a Google *app password*):

```toml
[smtp]
host = "smtp.gmail.com"
port = 587
username = "sender@gmail.com"
password = "16-letter-app-password"
```

- **Locked out and no email set up?** From the project folder run (use the login ID of the account):

```
python -c "import auth; print(auth.change_password('Student', 'Muneeb', 'newpassword'))"
```

The roles are `'HOD'`, `'Teacher'` and `'Student'`. It prints `(True, 'Your password has been changed.')`.

## How the project is organised

| File | What it does |
|---|---|
| `app.py` | entry point: top bar, theme, login, routing to a dashboard |
| `auth.py`, `auth_ui.py` | login, lock after 5 wrong passwords, change / forgot password |
| `student_dashboard.py`, `teacher_dashboard.py`, `hod_dashboard.py` | one dashboard per role |
| `marking_ui.py` | marking daily attendance and the "All Students" attendance card |
| `profile_ui.py` | a student's profile (attendance, information, degrees, results) |
| `shared_ui.py`, `styles.py`, `layout.py`, `topbar.py` | shared pieces, CSS, sidebar, top bar |
| `queries.py` | every database query; changes check the caller's role here |
| `database.py`, `constants.py` | SQLite connection and schema; timetable slots, the Pakistan clock and `spreadsheet_safe` |
| `seed_data.py`, `sections_data.py` | sample data, for the tests only |
| `account_emails.py` | registered emails, and which email receives each account's reset code |
| `reset_passwords.py` | sets every password to what `login.txt` says (sample data, for the tests only) |
| `ai_roadmap.py`, `ai_roadmap.txt` | the AI roadmap tab of Academic Planning (only for the Artificial Intelligence programme) |
| `admin.py`, `admin_data.py`, `admin_import.py`, `make_admin_password.py` | the admin app: its pages, everything it does to the database, the Excel/CSV import of students, and the admin password |
| `fee_catalog.py`, `fees_data.py`, `admin_fees.py`, `fees_ui.py`, `fees_pdf.py` | fees: the starting fee catalog, the rules and reading, what the admin changes, the student's Fees page, the voucher PDF |
| `results_data.py`, `results_ui.py` | the teacher's Results page (marks, grade and CGPA) |
| `tasks_data.py`, `tasks_ui.py` | Coursework: weekly assignments, quizzes and labs, uploads and grading |
| `export_data.py` | the HOD's attendance report as an Excel file |
| `mailer.py` | sends problem reports and password reset codes by email |
| `test_department.py`, `test_admin.py` | tests (they build their own temporary database) |

## Rules worth knowing

- **Attendance** is stored as lectures attended and total lectures; the percentage is always worked out
  (`queries.percent`). The minimum is `SHORTAGE_LIMIT` in `shared_ui.py` (75%).
- **Marking** is for teachers only (the sessions they take themselves). It opens once the last lecture of the day has begun, and a save
  counts every lecture of that day. The teacher can edit the numbers afterwards, and so can the HOD, who does not mark.
  What a teacher saves is in the database at once, so students, the HOD and the profiles show it on their next page load.
- **Faculty attendance** (a teacher's own) counts only the lectures that have already begun: opening the dashboard before a class
  starts marks nothing. Only the HOD can correct it.
- **Labs:** the theory teacher and the lab teacher (for example Sir Aqib and Mam Amina for PAI) have the same pages. Each
  marks the days of their own sessions: theory on the theory days, lab on the lab days. Both count in the same
  course, so a student has one total and one attended number for the subject. Either teacher (and the HOD) can edit it.
- **Departments:** every HOD, teacher, student, course, timetable class, announcement and problem report belongs to one
  department (`department_id`), and the HOD of a department sees and changes only that department. A department has its
  own sections (A, B, 1, 2, ... any number, listed in the `sections` table), and two departments may use the same section
  name. A person's login name and a course id stay unique across the whole database. A database made before departments
  existed becomes one department (that of its HOD) the first time the app starts: nothing is lost or moved
  (`database.link_departments`). Every query that returns department data takes the `department_id`, so a new page cannot
  forget it by accident.
- **Turned-off accounts:** HODs, teachers and students have an `active` flag (1 = can sign in). A turned-off account
  cannot sign in or get a reset code, is signed out at its next click, and is left out of every attendance list, count and
  search (`... AND active = 1` in `queries.py`); its rows stay in the database.
- **Signed-in people** are checked again at every click (`queries.account_flags`): a turned-off account is signed out, and a new
  name, section or password set by the admin applies at once, not only at the next sign-in.
- **First password (off by default):** HODs, teachers and students have a `must_change_password` flag. While it is 1, `app.py`
  shows only the "Choose your own password" screen (`auth_ui.show_first_password_screen`); choosing a password
  (`auth.choose_new_password`) or resetting it with the emailed code clears the flag. The admin app sets the flag only when
  `ASK_FOR_NEW_PASSWORD` in `admin_data.py` is True; it is False, so nobody is asked.
- **Uploads** (Coursework): a teacher's task file is PDF or Word; a student's solution may also be a text, code, notebook, zip,
  spreadsheet, slide or image file. Anything else is refused, at most 5 MB each (`TASK_FILE_TYPES` and `SUBMISSION_FILE_TYPES`
  in `tasks_data.py`).
- **Spreadsheet downloads** (Excel and CSV) never run a cell as a formula: text that starts with `=`, `+`, `-` or `@` gets a
  leading `'` (`constants.spreadsheet_safe`).
- **Time** is always Pakistan time (`constants.pk_now`), whatever the server's own time zone is.
- **Names:** students and teachers use their first name; teachers are written "Mam ..." / "Sir ...".
- **Passwords** have no rules; 5 wrong passwords lock an account for 15 minutes.

## Tests

```
python -m unittest test_department -v     # the main app
python -m unittest test_admin -v          # the admin app
```