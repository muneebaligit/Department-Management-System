"""
fee_catalog.py
The fee structure of Riphah International University, Faisalabad (https://riphahfsd.edu.pk/fee-structure/), as data.
database.py copies it into the `fee_programs` table the first time that table is made; from then on the admin edits the
catalog in the admin app (Fees -> Fee catalog), so this file is only the starting point.

Per program: tuition fee + other charges = the fee per semester (the page's "Total per Semester"; where the page's own total
does not match its two parts, the parts are used: see CHECK_THESE). The one-time charges of the "Fee Policy" notes (admission,
library security, miscellaneous) are added to a student's FIRST voucher only.
"""

import math

LEVELS = ("Undergraduate", "Graduate", "Postgraduate")

ADMISSION_FEE, ADMISSION_FEE_NURSING = 20_000, 80_000
MISC_FEE, MISC_FEE_NURSING = 5_000, 10_000
LIBRARY_SECURITY, LIBRARY_SECURITY_LARGE = 3_000, 5_000            # the larger one: BS Nursing and Pharm-D
NURSING_REGISTRATION = 10_000                                     # BS Nursing, every semester

# (faculty, program, tuition, other charges). "(Upcoming Program)" in the name marks a program that is not running yet.
_PROGRAMS = (
    ("Faculty of Computing", (
        ("BS Computer Sciences", 55_000, 35_000), ("BS Software Engineering", 50_000, 40_000),
        ("BS Bioinformatics", 40_000, 35_000), ("Bachelor in Computer Arts", 28_000, 32_000),
        ("BS Cyber Security", 45_000, 35_000), ("BS Data Science", 45_000, 30_000),
        ("BS Information Technology", 45_000, 35_000), ("BS Artificial Intelligence", 60_000, 35_000),
        ("BS Computer Application", 45_000, 30_000), ("BS Computer Graphics", 40_000, 30_000),
        ("MS Computer Science (MSCS)", 45_000, 35_000), ("MS Software Engineering (MSSE)", 45_000, 35_000),
        ("MS Information Technology (MSIT)", 45_000, 35_000))),
    ("Faculty of Management Sciences", (
        ("Bachelor of Business Administration (4 years)", 35_000, 35_000),
        ("Bachelor of Business Administration (2 years)", 35_000, 35_000),
        ("BS Management Science", 35_000, 35_000), ("BS Digital Marketing", 28_000, 32_000),
        ("BS Accounting & Finance (BSAF)", 35_000, 35_000), ("BS Islamic Banking & Finance", 35_000, 35_000),
        ("Executive Master of Business Administration", 40_000, 35_000), ("MS Management Science", 40_000, 35_000),
        ("MS Accounting & Finance", 40_000, 35_000), ("PhD Management Science", 55_000, 44_000))),
    ("Faculty of Pharmaceutical Sciences", (
        ("Doctor of Pharmacy", 80_000, 110_000), ("MPhil Pharmaceutics", 45_000, 35_000),
        ("MPhil Pharmacology", 45_000, 35_000), ("PhD Pharmacology (Upcoming Program)", 0, 0))),
    ("Faculty of Social Sciences", (
        ("BS English", 28_000, 32_000), ("BS Urdu", 28_000, 32_000), ("BS Islamic Studies", 20_000, 20_000),
        ("BS Sociology", 20_000, 20_000), ("BS Criminology", 28_000, 32_000), ("BS Economics", 20_000, 30_000),
        ("BS Home Economics (BSHE)", 20_000, 20_000), ("BS International Relations (BSIR)", 20_000, 20_000),
        ("BS Fine Arts (Upcoming Program)", 50_000, 30_000), ("BS Public Policy (Upcoming Program)", 0, 0),
        ("BS Applied Psychology", 28_000, 32_000), ("BS Clinical Psychology", 30_000, 35_000),
        ("BS Special Education", 20_000, 20_000), ("Bachelor of Education", 0, 0),
        ("BS Mass Communication", 28_000, 32_000), ("BS Media Studies", 28_000, 32_000),
        ("BS Sports Sciences & Physical Education", 20_000, 20_000),
        ("MPhil English Literature", 50_000, 40_000), ("MPhil English Linguistics", 45_000, 40_000),
        ("MPhil Urdu", 30_000, 30_000), ("MPhil Islamic Studies", 30_000, 30_000),
        ("PGD Criminology", 10_000, 15_000), ("MPhil Sociology", 30_000, 30_000),
        ("MPhil Criminology & Criminal Justice", 40_000, 35_000), ("MPhil Political Science (Upcoming Program)", 0, 0),
        ("MPhil Clinical Psychology", 50_000, 40_000),
        ("Advance Diploma in Cognitive Behavioral Therapy", 50_000, 35_000),
        ("Advance Diploma in Media Psychology", 45_000, 40_000),
        ("Advance Diploma in Applied Behavior Analysis (ADABA)", 45_000, 40_000),
        ("Advanced Diploma in Clinical Psychology", 60_000, 40_000),
        ("MS Health Psychology (Upcoming Program)", 0, 0), ("MPhil Psychology (Upcoming Program)", 0, 0),
        ("MPhil Education", 30_000, 30_000), ("B.Ed. Education", 10_000, 20_000), ("MS Media Sciences", 30_000, 30_000),
        ("MPhil Sports Science & Physical Education", 45_000, 40_000),
        ("PhD English Linguistics", 75_000, 55_000), ("PhD English Literature (Upcoming Program)", 0, 0),
        ("PhD Urdu", 75_000, 55_000), ("PhD Islamic Studies", 75_000, 55_000), ("PhD Sociology", 75_000, 55_000),
        ("PhD Criminology (Upcoming Program)", 0, 0), ("PhD Psychology", 75_000, 55_000),
        ("PhD Education", 55_000, 44_000), ("PhD Sports Science & Physical Education (Upcoming Program)", 0, 0))),
    ("Faculty of Engineering & Applied Sciences", (
        ("BS Physics", 20_000, 30_000), ("BS Chemistry", 20_000, 30_000), ("BS Biochemistry", 20_000, 30_000),
        ("BS Environmental Sciences", 20_000, 30_000), ("BS Botany", 20_000, 30_000), ("BS Zoology", 20_000, 30_000),
        ("BS Mathematics (BSM)", 20_000, 30_000), ("BSc Electrical Engineering", 55_000, 40_000),
        ("BE Tech (Electrical) (BETE)", 28_000, 32_000), ("BE Tech (Information Security)", 28_000, 32_000),
        ("BS Quantum Computing & Electronics", 20_000, 35_000), ("BS Robotics & Intelligent System", 35_000, 35_000),
        ("BS Computer System (BSCS)", 35_000, 35_000), ("BS Aerospace Engineering (Upcoming Program)", 0, 0),
        ("BS Biomedical Engineering (Upcoming Program)", 0, 0),
        ("MPhil Physics", 45_000, 35_000), ("MPhil Chemistry", 45_000, 35_000),
        ("MPhil Pharmaceutical Chemistry (Upcoming Program)", 0, 0), ("MPhil Biochemistry", 35_000, 35_000),
        ("MPhil Zoology", 35_000, 35_000), ("MS Environment & Disaster Management (Upcoming Program)", 0, 0),
        ("MPhil Botany (Upcoming Program)", 35_000, 35_000), ("MPhil Mathematics", 45_000, 35_000),
        ("MS Electrical Engineering", 45_000, 35_000), ("MS Engineering Management", 35_000, 35_000),
        ("PhD Physics", 55_000, 44_000), ("PhD Chemistry", 55_000, 44_000), ("PhD Biochemistry", 55_000, 44_000),
        ("PhD Zoology (Upcoming Program)", 0, 0), ("PhD Mathematics", 55_000, 44_000))),
    ("Faculty of Rehabilitation & Allied Health Sciences", (
        ("Doctor of Physical Therapy", 75_000, 75_000), ("BS Respiratory Therapy", 0, 0),
        ("BS Medical Laboratory Technology", 40_000, 35_000), ("BS Speech & Language Pathology (BSLP)", 40_000, 35_000),
        ("BS Biotechnology (BSB)", 25_000, 35_000), ("BS Human Nutrition & Dietetics (BHND)", 40_000, 35_000),
        ("BS Food Science & Technology", 30_000, 35_000), ("BS Medical Imaging Technology (MIT)", 60_000, 45_000),
        ("BS Renal Dialysis Technology", 0, 0), ("BS Anesthesia Technology", 45_000, 35_000),
        ("BS Optometry and Orthoptics", 50_000, 35_000), ("BS Operation Theater Technology (BSOTT)", 40_000, 35_000),
        ("BS Prosthetic & Orthotics", 0, 0), ("BS Dental Technology (Upcoming Program)", 60_000, 25_000),
        ("BS Audiology (Upcoming Program)", 0, 0), ("MS Physical Therapy (Upcoming Program)", 0, 0),
        ("MS Medical Laboratory Sciences", 45_000, 35_000), ("MS Biotechnology", 35_000, 35_000),
        ("MS Human Nutrition & Dietetics", 40_000, 35_000), ("MS Food Science & Technology", 35_000, 35_000),
        ("MS Medical Ultrasound Technology", 0, 0), ("PhD Medical Lab Technology (Upcoming Program)", 0, 0),
        ("PhD Human Nutrition & Dietetics", 55_000, 44_000))),
    ("Faculty of Health & Medical Sciences", (
        ("BS Nursing", 80_000, 80_000), ("BS Cardiology Technology (BSCT)", 45_000, 35_000),
        ("BS Dermal Sciences (BSDS)", 65_000, 65_000), ("BS Aesthetics & Skin Care (Upcoming Program)", 60_000, 50_000),
        ("BS Public Health (Upcoming Program)", 28_000, 32_000),
        ("BS Emergency and Intensive Care Sciences (Upcoming Program)", 0, 0))),
)

# programs where the page's own "Total per Semester" is not tuition + other charges (the parts are used here)
CHECK_THESE = {
    "Doctor of Physical Therapy": 140_000, "PhD Physics": 90_000, "PhD Chemistry": 90_000,
    "PhD Biochemistry": 70_000, "PhD Mathematics": 70_000,
}

_SEMESTERS = {"Doctor of Pharmacy": 10, "Doctor of Physical Therapy": 10,
              "Bachelor of Business Administration (2 years)": 4, "PGD Criminology": 2, "B.Ed. Education": 3,
              "Advance Diploma in Cognitive Behavioral Therapy": 2, "Advance Diploma in Media Psychology": 2,
              "Advance Diploma in Applied Behavior Analysis (ADABA)": 2, "Advanced Diploma in Clinical Psychology": 2}


def advance_fee_for(semester_total: int) -> int:
    """
    The advance fee a student pays before the next semester starts (it is the first installment of that semester).
    BS Artificial Intelligence pays Rs 25,000 (printed on a real challan). The page does not list the others, so this is an
    estimate for them: a quarter of the semester fee, rounded up to the next Rs 5,000. The admin edits it in the fee catalog.
    """
    return math.ceil(semester_total / 4 / 5000) * 5000 if semester_total > 0 else 0


def level_of(name: str) -> str:
    """The page does not label the levels: PhD = Postgraduate; MS, MPhil, EMBA, PGD, diplomas and B.Ed = Graduate; the rest = Undergraduate."""
    if name.startswith("PhD"):
        return "Postgraduate"
    if name.startswith(("MS ", "MPhil", "Executive Master", "PGD", "Advance", "B.Ed.")):
        return "Graduate"
    return "Undergraduate"


def programs():
    """The catalog as a list of dicts, ready for the fee_programs table."""
    rows = []
    for faculty, items in _PROGRAMS:
        for raw_name, tuition, other in items:
            upcoming = "(Upcoming Program)" in raw_name
            name = raw_name.replace(" (Upcoming Program)", "")
            level = level_of(name)
            nursing, large_library = name == "BS Nursing", name in ("BS Nursing", "Doctor of Pharmacy")
            rows.append({
                "faculty": faculty, "level": level, "name": name, "upcoming": int(upcoming),
                "semesters": _SEMESTERS.get(name, {"Undergraduate": 8, "Graduate": 4, "Postgraduate": 6}[level]),
                "tuition_fee": tuition, "other_charges": other,
                "admission_fee": ADMISSION_FEE_NURSING if nursing else ADMISSION_FEE,
                "library_security": (LIBRARY_SECURITY_LARGE if large_library
                                     else LIBRARY_SECURITY if level == "Undergraduate" else 0),
                "misc_fee": MISC_FEE_NURSING if nursing else MISC_FEE,
                "extra_semester_fee": NURSING_REGISTRATION if nursing else 0,
                "advance_fee": advance_fee_for(tuition + other),
            })
    return rows
