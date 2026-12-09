"""
sections_data.py
Adds Section A and fills the missing data of the Section B students.

    python sections_data.py      (safe to run again: it only adds what is missing)

Section B = the three existing students (Muneeb, Rehan, Awais).
Section A = four new students: Ali, Ahmad, Abdullah, Hamza  (password for all: 123).
Section A also gets its own timetable: the same classes and teachers as Section B, at other times.

How the numbers are made. Muneeb's real records are the model:
  mean   - share of each exam part (mid / sessional / final) in the total marks;
           centre of the total marks and of the attendance ratio
  median - credit hours
  mode   - programme, term, degree status, and the points of each grade
  stdev  - spread around the mean, so the new students are not copies of each other
A fixed random seed makes the result the same every time.

The two Section B students whose records had gaps (Rehan, Awais) get:
  - mid / sessional / final marks: their known total split with Muneeb's mean shares
  - registration no, father name, CNIC, degree records
All CNICs, father names and registration numbers made here are sample data.
"""

import random
import statistics

from auth import hash_password
from constants import CLASS_SLOTS, START_TIMES, END_TIMES, PRAYER_START, parse_time
from database import get_connection, link_departments, upgrade_schema

SEED = 2025
MODEL = "Muneeb"            # the student whose records are the model
NEW_PASSWORD = "123"
NEW_FIRST_NAMES = ["Ali", "Ahmad", "Abdullah", "Hamza"]   # also their usernames
SURNAMES = ["Raza", "Hassan", "Khan", "Malik", "Butt", "Chaudhry", "Iqbal", "Shah", "Siddiqui", "Mirza"]
FATHERS = [
    "Muhammad Aslam", "Muhammad Tariq", "Abdul Rehman", "Muhammad Nadeem", "Muhammad Younas",
    "Ghulam Mustafa", "Muhammad Saleem", "Muhammad Javed", "Muhammad Imran", "Muhammad Farooq",
    "Muhammad Akram", "Muhammad Ashraf", "Abdul Majeed", "Rana Shahid",
]
MARK_CAPS = {"mid_term": 30, "sessional": 40, "final_marks": 40}   # largest a part can be
PARTS = ["mid_term", "sessional", "final_marks"]


# ------------------------------------------------------------ small helpers

def _clamp(value, low, high):
    return max(low, min(high, value))


def _split_marks(total, shares, rng=None, spreads=None):
    """
    Splits total marks into (mid, sessional, final) using the mean shares. With rng, each share
    gets some noise. The three parts always add up exactly to the total and stay under MARK_CAPS.
    """
    weights = list(shares)
    if rng is not None:
        weights = [max(0.05, w + rng.gauss(0, s)) for w, s in zip(shares, spreads)]
    scale = total / sum(weights)
    exact = [w * scale for w in weights]

    parts = [int(x) for x in exact]                    # round down, then give the leftover
    leftover = total - sum(parts)                      # marks to the biggest remainders
    for i in sorted(range(3), key=lambda i: exact[i] - parts[i], reverse=True)[:leftover]:
        parts[i] += 1

    caps = [MARK_CAPS[p] for p in PARTS]
    for i in range(3):                                 # move any overflow to a part with room
        while parts[i] > caps[i]:
            room = [j for j in range(3) if j != i and parts[j] < caps[j]]
            parts[i] -= 1
            parts[max(room, key=lambda j: caps[j] - parts[j])] += 1
    return parts


def _grade_scale(rows):
    """From (total, grade, points) rows: the lowest total of each grade, and its most common points (mode)."""
    lowest, points = {}, {}
    for total, grade, pts in rows:
        lowest[grade] = min(total, lowest.get(grade, total))
        points.setdefault(grade, []).append(pts)
    order = sorted(lowest, key=lambda g: lowest[g], reverse=True)
    return order, lowest, {g: statistics.mode(p) for g, p in points.items()}


def _cnic(rng, prefix):
    """Sample CNIC like 33102-1234567-3. The last digit is odd, like Muneeb's (male)."""
    return f"{prefix}-{rng.randint(1000000, 9999999)}-{rng.choice([1, 3, 5, 7, 9])}"


def _fetch(conn, sql, args=()):
    cursor = conn.execute(sql, args)
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


# --------------------------------------------------- Section A timetable

def _add_section_a_timetable():
    """
    Section A gets the same classes, teachers and rooms as Section B, at different times.
    Each class stays on its day and moves to the nearest free slot, so that
      - no two Section A classes overlap, and none runs through the prayer break
      - a teacher is never in Section A and Section B at the same time
      - a room is never used by both sections at the same time
    Returns how many classes were made (0 if Section A already has a timetable).
    """
    def minutes(text):
        t = parse_time(text)
        return t.hour * 60 + t.minute

    last = len(CLASS_SLOTS) - 1
    after_prayer = minutes(PRAYER_START)
    # slot -> which side of the prayer break it is on (a class must stay on one side)
    side = [0 if minutes(slot[1]) <= after_prayer else 1 for slot in CLASS_SLOTS]

    with get_connection() as conn:
        if conn.execute("SELECT COUNT(*) FROM timetable WHERE section = 'A'").fetchone()[0]:
            return 0
        b_rows = _fetch(conn, "SELECT * FROM timetable WHERE section = 'B'")
        if not b_rows:
            return 0

        def slots_of(row):
            return START_TIMES.index(row["start_time"]), END_TIMES.index(row["end_time"])

        busy_teacher, busy_room = {}, {}              # (day, name) -> slots Section B uses
        for r in b_rows:
            first, final = slots_of(r)
            busy_teacher.setdefault((r["day"], r["teacher_name"]), set()).update(range(first, final + 1))
            busy_room.setdefault((r["day"], r["room"]), set()).update(range(first, final + 1))

        used = {}                                     # day -> slots already taken in Section A
        offsets = [1, 2, -1, -2, 3, -3, 4, -4, 5, -5, 6, -6, 7, -7]
        order = {d: i for i, d in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])}
        made = []
        for r in sorted(b_rows, key=lambda r: (order.get(r["day"], 9), slots_of(r)[0])):
            first, final = slots_of(r)
            length = final - first + 1
            teacher = r["teacher_name"].replace("Section B", "Section A")

            def free(start):
                if start < 0 or start + length - 1 > last or side[start] != side[start + length - 1]:
                    return False
                wanted = set(range(start, start + length))
                return not (wanted & used.get(r["day"], set())
                            or wanted & busy_teacher.get((r["day"], r["teacher_name"]), set())
                            or wanted & busy_room.get((r["day"], r["room"]), set()))

            new_start = next((first + o for o in offsets if free(first + o)), None)
            if new_start is None:                     # very unlikely: keep the original time
                new_start = first
            used.setdefault(r["day"], set()).update(range(new_start, new_start + length))
            made.append((r["day"], START_TIMES[new_start], END_TIMES[new_start + length - 1], r["subject"],
                         teacher, r["room"], r["course_id"], "A"))

        conn.executemany(
            "INSERT INTO timetable (day, start_time, end_time, subject, teacher_name, room, course_id, section) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", made)
    return len(made)


# ------------------------------------------------------------- main routine

def add_section_a():
    upgrade_schema()
    rng = random.Random(SEED)

    with get_connection() as conn:
        students = _fetch(conn, "SELECT * FROM students")
        model = next((s for s in students if s["username"].lower() == MODEL.lower()), None)
        if model is None:
            print(f"'{MODEL}' not found, nothing to do.")
            return
        results = _fetch(conn, "SELECT * FROM results ORDER BY id")
        model_results = [r for r in results if r["student_username"] == MODEL and r["mid_term"] is not None]
        courses = _fetch(conn, "SELECT course_id, total_lectures FROM courses ORDER BY course_id")
        model_att = {r["course_id"]: r for r in _fetch(
            conn, "SELECT course_id, lectures_attended FROM attendance WHERE student_username = ?", (MODEL,))}
        model_degrees = _fetch(conn, "SELECT * FROM degrees WHERE student_username = ?", (MODEL,))

        # ---- numbers taken from Muneeb's records
        shares = [statistics.mean(r[p] / r["total_marks"] for r in model_results) for p in PARTS]
        share_sd = [statistics.stdev(r[p] / r["total_marks"] for r in model_results) for p in PARTS]
        total_sd = statistics.stdev(r["total_marks"] for r in model_results)
        lowest_total = min(r["total_marks"] for r in results if r["total_marks"] is not None)
        ratios = [model_att[c["course_id"]]["lectures_attended"] / c["total_lectures"]
                  for c in courses if c["course_id"] in model_att and c["total_lectures"] > 0]
        ratio_mean, ratio_sd = statistics.mean(ratios), statistics.stdev(ratios)
        programme = statistics.mode(s["programme"] for s in students if s["programme"])
        term = statistics.mode(s["term"] for s in students if s["term"])
        credit_hours = int(statistics.median(s["credit_earned"] for s in students if s["credit_earned"]))
        cnic_prefix = statistics.mode(s["cnic"][:5] for s in students if s["cnic"])
        order, lowest, points = _grade_scale(
            [(r["total_marks"], r["grade"], r["points"]) for r in results if r["total_marks"] is not None])

        def grade_for(total):
            for g in order:
                if total >= lowest[g]:
                    return g, points[g]
            return "F", 0.0

        taken = {x["father_name"] for x in students if x["father_name"]}
        fathers = [f for f in FATHERS if f not in taken]
        rng.shuffle(fathers)
        # drawn only so the random numbers after it stay the same as before: a name is the first name only now
        surnames = rng.sample(SURNAMES, len(NEW_FIRST_NAMES))
        used_rolls = {s["roll_no"] for s in students}
        added = filled = 0

        # ---- Section B: fill the gaps of the existing students
        for s in students:
            if s["username"].lower() == MODEL.lower():
                continue
            updates = {}
            # registration no follows the roll no, like Muneeb's (Rehan 0061 -> F1F25BSAI0061)
            if s["roll_no"].isdigit():
                wanted = f"F1F25BSAI{s['roll_no'].zfill(4)}"
                if s["registration_no"] != wanted:
                    updates["registration_no"] = wanted
            elif not s["registration_no"]:
                updates["registration_no"] = s["roll_no"]
            if not s["father_name"]:
                updates["father_name"] = fathers.pop()
            if not s["cnic"]:
                updates["cnic"] = _cnic(rng, cnic_prefix)
            if updates:
                sets = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(f"UPDATE students SET {sets} WHERE id = ?", (*updates.values(), s["id"]))
                filled += 1

            for r in (x for x in results if x["student_username"] == s["username"] and x["mid_term"] is None
                      and x["total_marks"] is not None):
                mid, sess, final = _split_marks(r["total_marks"], shares)
                conn.execute("UPDATE results SET mid_term = ?, sessional = ?, final_marks = ? WHERE id = ?",
                             (mid, sess, final, r["id"]))
                filled += 1

            if not _fetch(conn, "SELECT id FROM degrees WHERE student_username = ?", (s["username"],)):
                for d in model_degrees:
                    conn.execute(
                        "INSERT INTO degrees (student_username, degree_level, degree_name, verification_status, remarks) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (s["username"], d["degree_level"], d["degree_name"], d["verification_status"], d["remarks"]))
                filled += 1

        # ---- Section A: four new students
        existing = {s["username"].lower() for s in students}
        for first, _surname in zip(NEW_FIRST_NAMES, surnames):
            if first.lower() in existing:
                continue
            roll = rng.choice([n for n in range(1, 200) if f"F1F25BSAI{n:04d}" not in used_rolls
                               and f"{n:04d}" not in used_rolls and n not in (160, 103, 61)])
            roll_no = f"F1F25BSAI{roll:04d}"
            used_rolls.add(roll_no)

            student_effect = rng.gauss(0, total_sd * 0.5)
            attendance_base = _clamp(rng.gauss(ratio_mean, ratio_sd), 0.55, 1.0)

            new_results, weighted = [], 0.0
            for r in model_results:
                total = round(_clamp(r["total_marks"] + student_effect + rng.gauss(0, total_sd * 0.5), lowest_total, 99))
                mid, sess, final = _split_marks(total, shares, rng, share_sd)
                grade, pts = grade_for(total)
                weighted += pts * r["course_credits"]
                new_results.append((first, r["term"], r["course_code"], r["course_title"], r["teacher_name"],
                                    r["course_credits"], mid, sess, final, total, grade, pts))
            cgpa = f"{weighted / sum(r['course_credits'] for r in model_results):.2f}"

            # the student row first: results / degrees / attendance point to it
            conn.execute(
                "INSERT INTO students (username, password_hash, full_name, roll_no, registration_no, "
                "father_name, cnic, programme, term, cgpa, credit_earned, credit_attempted, credit_accepted, "
                "approved_email, section) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'A')",
                (first, hash_password(NEW_PASSWORD), first, roll_no, roll_no, fathers.pop(),
                 _cnic(rng, cnic_prefix), programme, term, cgpa, credit_hours, credit_hours, credit_hours,
                 f"{roll_no.lower()}@riphahfsd.edu.pk"))

            conn.executemany(
                "INSERT INTO results (student_username, term, course_code, course_title, teacher_name, "
                "course_credits, mid_term, sessional, final_marks, total_marks, grade, points) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", new_results)

            for d in model_degrees:
                conn.execute(
                    "INSERT INTO degrees (student_username, degree_level, degree_name, verification_status, remarks) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (first, d["degree_level"], d["degree_name"], d["verification_status"], d["remarks"]))

            ratio_of = {}
            for c in courses:                       # theory courses come first; a lab uses its theory course's ratio
                cid, held = c["course_id"], c["total_lectures"]
                base_id = cid[:-2] if cid.endswith("-L") and cid[:-2] in ratio_of else cid
                if base_id not in ratio_of:
                    ratio_of[base_id] = _clamp(attendance_base + rng.gauss(0, 0.06), 0.4, 1.0)
                count = min(held, round(ratio_of[base_id] * held))
                conn.execute(
                    "INSERT INTO attendance (course_id, student_username, lectures_attended) VALUES (?, ?, ?)",
                    (cid, first, count))
            added += 1

    timetable_rows = _add_section_a_timetable()
    print(f"Section A: {added} student(s) added, {timetable_rows} timetable class(es) made. "
          f"Section B: {filled} gap(s) filled.")
    with get_connection() as conn:
        link_departments(conn)  # the new students and classes join the department of the HOD


if __name__ == "__main__":
    add_section_a()
