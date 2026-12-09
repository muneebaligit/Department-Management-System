"""
fees_pdf.py
The fee challan of one installment as a PDF, laid out like the university's own challan: the student prints it (three copies:
account office, bank, student), pays at the bank and shows the slip at the department office. Needs reportlab (requirements.txt).
The bank account is the one printed on the university's challan; change the three lines below if it changes.
"""
import re
from datetime import timedelta
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import fees_data as fd
from constants import pk_now

UNIVERSITY = "Riphah International University"
COLLECTION_POINT = "Accounts Office In Campus Riphah"
BANK_NAME = "Muslim Commercial Bank"
ACCOUNT_NUMBER = "1324269461000179"
ACCOUNT_TITLE = "MUDASSIR AND SONS EDUCATIONAL SERVICES PVT LTD"
PAY_ONLINE = "https://riphahfsd.edu.pk"
COPIES = ("ACCOUNT OFFICE COPY", "BANK COPY", "STUDENT COPY")
TAX_LIMIT, TAX_PERCENT = 200_000, 5          # printed on the challan; the tax itself is not worked out here

INK = colors.HexColor("#222222")
GREY = colors.HexColor("#666666")


def department_title(name: str) -> str:
    """'BS Artificial Intelligence' -> 'Department of Artificial Intelligence'."""
    short = re.sub(r"^(BSc\.?|BS|MS|MPhil|PhD|BBA|BE Tech|Bachelor of|Bachelor in|Master of|Doctor of)\s+", "", (name or "").strip(), flags=re.I)
    return f"Department of {short}" if short else ""


def section_label(registration_no: str, term: str, section: str) -> str:
    """BSAI/3/B: the program code and the intake of the registration number (F1F25BSAI0134: Fall 2025), the semester, the section."""
    reg = re.fullmatch(r"[A-Z]\d([FS])(\d{2})([A-Z]+)\d+", (registration_no or "").strip().upper())
    now = re.fullmatch(r"(F|S)(\d{2})", (term or "").strip().upper())
    if not reg or not now:
        return section or ""

    def position(kind, year):             # Fall 25 = 50, Spring 26 = 51, Fall 26 = 52 ...
        return 2 * int(year) - (1 if kind == "S" else 0)

    semester = position(now.group(1), now.group(2)) - position(reg.group(1), reg.group(2)) + 1
    return "/".join(part for part in (reg.group(3), str(semester) if semester > 0 else "", section or "") if part)


def _styles():
    base = getSampleStyleSheet()["Normal"]
    return {
        "n": ParagraphStyle("n", parent=base, fontName="Helvetica", fontSize=9, leading=11.5, textColor=INK),
        "b": ParagraphStyle("b", parent=base, fontName="Helvetica-Bold", fontSize=9, leading=11.5, textColor=INK),
        "c": ParagraphStyle("c", parent=base, fontName="Helvetica", fontSize=9, leading=11.5, alignment=1, textColor=INK),
        "cb": ParagraphStyle("cb", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=13, alignment=1, textColor=INK),
        "r": ParagraphStyle("r", parent=base, fontName="Helvetica", fontSize=9, leading=11.5, alignment=2, textColor=INK),
        "rb": ParagraphStyle("rb", parent=base, fontName="Helvetica-Bold", fontSize=9, leading=11.5, alignment=2, textColor=INK),
        "small": ParagraphStyle("small", parent=base, fontName="Helvetica", fontSize=7.8, leading=10, textColor=INK),
        "grey": ParagraphStyle("grey", parent=base, fontName="Helvetica", fontSize=7.8, leading=10, textColor=GREY),
    }


def _p(text, style):
    return Paragraph(escape(str(text if text not in (None, "") else "-")), style)


def build_challan_pdf(profile: dict, voucher: dict, installment: dict, courses, *, department="", other_dues=0,
                      term_gpa=0.0, today=None) -> bytes:
    """
    The PDF (bytes) of the challan of one installment, three copies. profile = the student's profile, voucher and installment
    = as fees_data.get_student_fees gives them (worked out for today), courses = the courses the student takes (course_id,
    course_name), other_dues = what is still unpaid on the student's other vouchers.
    """
    today = today or pk_now().date()
    s = _styles()
    number = fd.challan_number(voucher, installment)
    due = installment["due"]
    expiry = due + timedelta(days=7 * fd.weeks_late(due, today))             # a fine week ends here: the amount holds until then
    previously_paid = sum(i["paid"] for i in voucher["installments"] if i["no"] != installment["no"])
    label = installment["label"]
    discount = voucher["discount_percent"]
    section = section_label(profile.get("registration_no") or profile.get("roll_no"), voucher["term"], profile.get("section"))
    semester_fee = sum(line["amount"] for line in voucher["lines"] if line["discountable"])

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=12 * mm, bottomMargin=10 * mm,
                            title=f"Challan {number}", author=UNIVERSITY)
    width = A4[0] - 32 * mm
    story = []
    for copy_no, copy in enumerate(COPIES):
        if copy_no:
            story.append(PageBreak())

        head = Table([[[_p(UNIVERSITY, s["cb"]), _p(f"({department})" if department else "", s["c"])],
                       [_p(copy, s["cb"]), _p(label, s["c"])]]],
                     colWidths=[width * 0.58, width * 0.42])
        head.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, INK), ("INNERGRID", (0, 0), (-1, -1), 0.8, INK),
                                  ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story += [head, Spacer(1, 3), _p(COLLECTION_POINT, s["cb"]),
                  _p(f"{BANK_NAME} {ACCOUNT_NUMBER} {ACCOUNT_TITLE}", s["c"]), Spacer(1, 8)]

        info = Table([[_p("Challan No.", s["b"]), _p(number, s["b"]), "", ""],
                      [_p("Reg #", s["b"]), _p(profile.get("registration_no") or profile.get("roll_no"), s["n"]),
                       _p("Prog", s["b"]), _p(profile.get("programme"), s["n"])],
                      [_p("Name", s["b"]), _p(str(profile.get("full_name") or "").upper(), s["b"]), "", ""],
                      [_p("CGPA", s["b"]), _p(profile.get("cgpa") or "0.00", s["n"]),
                       _p("GPA", s["b"]), _p(f"{term_gpa:.2f}", s["n"])],
                      [_p("Term", s["b"]), _p(fd.term_name(voucher["term"]), s["b"]), "", ""]],
                     colWidths=[width * 0.16, width * 0.34, width * 0.12, width * 0.38])
        info.setStyle(TableStyle([("SPAN", (1, 0), (3, 0)), ("SPAN", (1, 2), (3, 2)), ("SPAN", (1, 4), (3, 4)),
                                  ("LINEBELOW", (1, 0), (-1, -1), 0.4, GREY), ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                                  ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [info, Spacer(1, 8)]

        rows = [[_p("Course", s["cb"]), _p("Course Title", s["cb"]), _p("Section", s["cb"]), _p("Fee", s["cb"])]]
        rows += [[_p(c["course_id"], s["n"]), _p(c["course_name"], s["n"]), _p(section, s["n"]), _p("Semester Fee", s["n"])]
                 for c in courses]
        rows += [[_p(line["label"], s["b"]), "", "", _p(fd.money(line["amount"]), s["r"])] for line in voucher["lines"]]
        if discount:
            rows.append([_p(f"{voucher['discount_type'] or 'Discount'} {discount}% (on the semester fee)", s["b"]), "", "",
                         _p("- " + fd.money(voucher["discount_amount"]), s["r"])])
        first_lines = len(courses) + 1
        table = Table(rows, colWidths=[width * 0.14, width * 0.50, width * 0.16, width * 0.20])
        style = [("GRID", (0, 0), (-1, first_lines - 1), 0.6, INK), ("BOX", (0, 0), (-1, -1), 0.8, INK),
                 ("LINEABOVE", (0, first_lines), (-1, first_lines), 0.8, INK), ("TOPPADDING", (0, 0), (-1, -1), 2),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        style += [("SPAN", (0, i), (2, i)) for i in range(first_lines, len(rows))]
        table.setStyle(TableStyle(style))
        story += [table, Spacer(1, 5)]

        scholarship = f"{voucher['discount_type'] or 'Discount'}" if discount else "-"
        summary = [("Due Fee", fd.money(other_dues).replace("Rs ", "")),
                   ("Previously Paid", f"{previously_paid:,}"),
                   ("Payable Fee", f"{voucher['payable']:,}"),
                   ("Scholarship Type", f"{scholarship} {discount}%" if discount else "-"),
                   ("On Semester Fee", f"{discount}%" if discount else "-"),
                   ("Installment", f"{label} ({installment['amount']:,})"),
                   ("Remaining Fee", f"{installment['balance']:,}"),
                   ("Total Fine", f"{installment['fine']:,}"),
                   ("Payable Fine", f"{installment['fine_due']:,}"),
                   ("Tax", "-")]
        table = Table([[_p(k, s["b"]), _p(v, s["r"])] for k, v in summary], colWidths=[width * 0.30, width * 0.70])
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, INK), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [table, Spacer(1, 6)]

        notes = [f"Pay at any Branch of Accounts Office / {BANK_NAME} across Pakistan",
                 f"Pay Online by visiting {PAY_ONLINE} for following options. Credit &amp; Debit Card (Visa/Master)/ Easy Paisa; "
                 f"Online (internet) Bank Payment/Mobile Banking/ATM",
                 "Please Pay before Challan Expiry to avoid late payment charges. A fine of "
                 f"{fd.money(fd.FINE_PER_WEEK)} is added for every week after the due date.",
                 "The fee once paid will not be refunded under any circumstances (except the library security).",
                 f"If the total amount paid on account of fee / fine during the financial year exceeds Rs. {TAX_LIMIT:,}, "
                 f"the tax will be collected @ {TAX_PERCENT}% of total fee amount paid or to be paid."]
        story += [Paragraph("&bull; " + (note if "&amp;" in note else escape(note)), s["small"]) for note in notes]
        story.append(Spacer(1, 8))

        barcode = Code128(number, barWidth=0.38 * mm, barHeight=17 * mm, quiet=False)
        sign = Table([[_p("Riphah Finance Dept.", s["cb"])], [_p("Received By", s["c"])]], colWidths=[width * 0.42])
        sign.setStyle(TableStyle([("LINEABOVE", (0, 0), (0, 0), 0.6, INK), ("LINEABOVE", (0, 1), (0, 1), 0.6, INK),
                                  ("TOPPADDING", (0, 0), (-1, -1), 16)]))
        bottom = Table([[barcode, sign]], colWidths=[width * 0.54, width * 0.46])
        bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (0, 0), 0)]))
        story += [bottom, Spacer(1, 6)]

        pay = Table([[_p("Payable Amount:", s["b"]), _p(f"{installment['to_pay']:,}", s["cb"])],
                     [_p("Pay Order / Demand Draft #", s["n"]), ""], [_p("Bank", s["n"]), ""]],
                    colWidths=[width * 0.40, width * 0.60])
        pay.setStyle(TableStyle([("BOX", (1, 0), (1, 0), 0.8, INK), ("LINEBELOW", (1, 1), (1, 2), 0.5, INK),
                                 ("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("TOPPADDING", (0, 0), (-1, -1), 5)]))
        story += [pay, Spacer(1, 6),
                  Table([[_p(f"Printed on {pk_now():%d/%m/%Y %I:%M %p}", s["n"]), _p(f"Expiry Date: {expiry:%d-%b-%Y}", s["rb"])]],
                        colWidths=[width * 0.5, width * 0.5])]
    doc.build(story)
    return out.getvalue()
