"""
fees_ui.py
The student's Fees page (the database side is fees_data.py, the PDF is fees_pdf.py): the voucher of each term with its
installments, the fine, the payments the department office has recorded, and the challan of every unpaid installment to download. Read only: a student
cannot change anything here, only the admin records payments.
"""
import csv
import io

import streamlit as st

import fees_data as fd

from constants import spreadsheet_safe
from fees_pdf import build_challan_pdf, department_title
from queries import get_student_attendance, get_student_profile, is_lab
from shared_ui import alert, empty_state, esc, html_table, kpi, page_header, pill

TONE = {"Paid": "ok", "Partial": "warn", "Unpaid": "muted", "Overdue": "bad", "Fine due": "bad"}


def _pill(status):
    return pill(esc(status), TONE.get(status, "muted"))


def _department_name(profile, voucher):
    from queries import _fetch
    row = _fetch("SELECT name FROM departments WHERE id = ?", (voucher["department_id"],), one=True, what="the department")
    return row["name"] if row else (profile.get("programme") or "")


@st.cache_data(ttl=300, show_spinner=False)
def _challan_bytes(profile, voucher, item, courses, department, other_dues, term_gpa):
    """The challan PDF of one installment, kept for a few minutes: the page runs again at every click, and building three
    copies of every open installment each time would make it slow."""
    return build_challan_pdf(profile, voucher, item, courses, department=department, other_dues=other_dues, term_gpa=term_gpa)

def _voucher_card(user, voucher, others):
    with st.container(border=True):
        st.markdown(f"#### {esc(voucher['term'])} · Voucher V-{voucher['id']}")
        cols = st.columns(3)
        kpi(cols[0], "Total payable", fd.money(voucher["payable"]), caption=f"{len(voucher['installments'])} installments",
            icon="book")
        kpi(cols[1], "Paid so far", fd.money(voucher["paid"]), icon="check", tone="ok" if voucher["paid"] else None)
        kpi(cols[2], "Still to pay", fd.money(voucher["to_pay"]),
            caption=f"includes a fine of {fd.money(voucher['fine_due'])}" if voucher["fine_due"] else None, icon="alert",
            tone="ok" if voucher["to_pay"] == 0 else "bad" if voucher["status"] == "Overdue" else "warn")

        if voucher["status"] == "Overdue":
            alert("warning", f"An installment is overdue. A fine of {fd.money(fd.FINE_PER_WEEK)} is added for every week "
                             f"it stays unpaid. Pay at the bank and show the slip at the department office.")

        st.markdown("**Fee**")
        rows = [[esc(line["label"]), fd.money(line["amount"])] for line in voucher["lines"]]
        if voucher["discount_percent"]:
            rows.append([f"{esc(voucher['discount_type'] or 'Discount')} {voucher['discount_percent']}% on the semester fee "
                         f"({esc(voucher['discount_note'])})", "- " + fd.money(voucher["discount_amount"])])
        rows.append(["<span class='strong'>Total payable</span>", f"<b>{fd.money(voucher['payable'])}</b>"])
        html_table(["Charge", "Amount"], rows, ["l", "r"])

        st.markdown("**Installments**")
        rows = [[esc(i["label"]), f"{i['due']:%d %b %Y}", fd.money(i["amount"]), fd.money(i["paid"]), fd.money(i["fine_due"]),
                 f"<b>{fd.money(i['to_pay'])}</b>", _pill(i["status"])] for i in voucher["installments"]]
        html_table(["Installment", "Due date", "Amount", "Paid", "Fine", "To pay", "Status"], rows,
                   ["l", "l", "r", "r", "r", "r", "l"])
        if voucher["advance"]:
            st.caption("The advance fee is paid before the semester starts and is the first installment of the semester.")
        for i in voucher["installments"]:
            if i["extension_note"]:
                st.caption(f"Installment {i['no']}: due date extended ({i['extension_note']}).")

        if voucher["payments"]:
            st.markdown("**Payments recorded by the department office**")
            numbers = {i["id"]: i["no"] for i in voucher["installments"]}
            rows = [[f"{p['paid_on']}", f"Installment {numbers.get(p['installment_id'], '')}", fd.money(p["amount"]),
                     fd.money(p["fine"]), esc(p["method"]), esc(p["reference"])] for p in voucher["payments"]]
            html_table(["Paid on", "For", "Amount", "Fine", "Paid by", "Slip / receipt no"], rows, ["l", "l", "r", "r", "l", "l"])

        open_items = [i for i in voucher["installments"] if i["to_pay"] > 0]
        if open_items:
            st.write("")
            st.markdown("**Challan to pay at the bank** (print three copies)")
            profile = get_student_profile(user["username"]) or {}
            courses = sorted((c for c in get_student_attendance(user["username"]) if not is_lab(c["course_name"])),
                             key=lambda c: c["course_id"])
            gpa = fd.get_term_gpa(user["username"], voucher["term"])
            department = _department_name(profile, voucher)

            for item in open_items:
                st.download_button(f"{item['label']} · {fd.money(item['to_pay'])} · due {item['due']:%d %b %Y}",
                                   _challan_bytes(profile, voucher, item, courses, department_title(department), others, gpa),
                                   file_name=f"challan-{fd.challan_number(voucher, item)}.pdf", mime="application/pdf",
                                   icon=":material/download:", key=f"fee_pdf_{item['id']}")


def render_student_fees(user):
    page_header("Fees", "Your fee voucher in installments. Download the challan, pay at the bank and show the slip at the "
                        "department office: it is marked here once the office has recorded it.")
    vouchers = fd.get_student_fees(user["username"])
    if not vouchers:
        empty_state("No fee voucher yet", "Your voucher appears here as soon as the department office issues it.", icon="book")
        return
    for voucher in vouchers:
        _voucher_card(user, voucher, sum(v["to_pay"] for v in vouchers if v["id"] != voucher["id"]))
        st.write("")


# ---------------------------------------------------------------------- HOD

def render_hod_fees(user):
    """The HOD's read-only look at the fees of the department: who has paid, who still has to pay, who is overdue."""
    page_header("Fees", "Who has paid and who is overdue in your department. You can only look here: the admin issues the "
                        "vouchers and records the payments.")
    department = user.get("department_id")
    rows = [r for r in fd.get_fee_report(department) if r["active"]]
    if not rows:
        empty_state("No fee vouchers yet", "Vouchers appear here once the admin has issued them to the students.", icon="book")
        return
    settings = fd.get_settings(department) or {}
    program = (settings.get("program") or {}).get("name")
    st.markdown(f"<p class='subtle-text' style='margin:-0.4rem 0 0.6rem 0; font-size:0.85rem;'>"
                f"{esc(program or 'Own fee')} · {fd.money(settings.get('semester_total', 0))} per semester · "
                f"fee term {esc(fd.term_name(settings.get('fee_term')) or 'not set')}</p>", unsafe_allow_html=True)

    terms = list(dict.fromkeys(r["term"] for r in sorted(rows, key=lambda r: -r["id"])))
    term = st.selectbox("Term", ["All terms"] + terms, index=1, key="hf_term",
                        format_func=lambda value: value if value == "All terms" else fd.term_name(value))
    rows = [r for r in rows if term in ("All terms", r["term"])]

    overdue = [r for r in rows if r["status"] == "Overdue"]
    paid = sum(1 for r in rows if r["status"] == "Paid")
    cols = st.columns(4)
    kpi(cols[0], "Expected", fd.money(sum(r["payable"] for r in rows)), caption=f"{len(rows)} voucher(s)", icon="book")
    kpi(cols[1], "Collected", fd.money(sum(r["paid"] for r in rows)), caption=f"{paid} fully paid", icon="check", tone="ok")
    kpi(cols[2], "Still to pay", fd.money(sum(r["to_pay"] for r in rows)), icon="inbox",
        tone="warn" if any(r["to_pay"] for r in rows) else "ok")
    kpi(cols[3], "Students overdue", len(overdue), caption="past a due date", icon="alert", tone="bad" if overdue else "ok")

    st.write("")
    show = st.radio("Show", ["Still to pay", "Overdue", "Everyone"], horizontal=True, key="hf_show")
    shown = [r for r in rows if show == "Everyone" or (show == "Overdue" and r["status"] == "Overdue")
             or (show == "Still to pay" and r["to_pay"] > 0)]
    if not shown:
        empty_state("Nobody here", "No student matches this filter.", icon="check")
        return
    shown.sort(key=lambda r: (r["status"] != "Overdue", -r["to_pay"], r["roll_no"]))
    table = []
    for r in shown:
        next_due = min((i["due"] for i in r["installments"] if i["to_pay"] > 0), default=None)
        table.append([esc(r["roll_no"]), f"<span class='strong'>{esc(r['full_name'])}</span>", esc(r["section"]),
                      esc(fd.term_name(r["term"])), fd.money(r["payable"]), fd.money(r["paid"]), fd.money(r["fine_due"]),
                      f"<b>{fd.money(r['to_pay'])}</b>", f"{next_due:%d %b %Y}" if next_due else "—", _pill(r["status"])])
    with st.container(border=True):
        html_table(["Roll no", "Student", "Section", "Term", "Payable", "Paid", "Fine due", "To pay", "Next due", "Status"], table,
                   ["l", "l", "l", "l", "r", "r", "r", "r", "l", "l"])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Roll no", "Student", "Section", "Term", "Payable", "Paid", "Fine due", "To pay", "Status"])
    for r in shown:
        writer.writerow(spreadsheet_safe(value) for value in [r["roll_no"], r["full_name"], r["section"], r["term"], r["payable"],                                                  r["paid"], r["fine_due"], r["to_pay"], r["status"]])
    st.download_button("Download this list (CSV)", out.getvalue(), file_name="fees-report.csv", mime="text/csv",
                       icon=":material/download:", key="hf_csv")
