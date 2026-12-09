"""
results_ui.py
The teacher's Results page (the database side is results_data.py): pick a course and a term, type the marks of every
student, save. The student sees the result on the Profile page (Results tab) at once.
"""
import streamlit as st

from queries import get_teacher_courses
from results_data import MAX_MID, MAX_SESSIONAL, MAX_FINAL, default_term, get_result_sheet, save_results
from shared_ui import esc, pill, page_header, empty_state, alert


def _grade_tone(grade):
    return "ok" if grade.startswith("A") else "warn" if grade[:1] in ("B", "C") else "bad"


def render_teacher_results(user):
    page_header("Results", "Enter the mid, sessional and final marks. The total, grade and CGPA are worked out for you.")

    flash = st.session_state.pop("rs_flash", None)
    if flash:
        st.toast(flash, icon=":material/check_circle:")

    courses = get_teacher_courses(user["username"])
    if not courses:
        empty_state("No courses assigned yet", "You can enter marks once the HOD gives you a course.", icon="book")
        return

    labels = {c["course_id"]: f"{c['course_name']} ({c['course_id']})" for c in courses}
    left, right = st.columns([3, 1])
    course_id = left.selectbox("Subject", list(labels), format_func=labels.get, key="rs_course")
    term = right.text_input("Term", value=default_term(course_id), key=f"rs_term_{course_id}").strip()
    if not term:
        alert("info", "Type the term (for example F26) to open the marks sheet.")
        return

    rows = get_result_sheet(user, course_id, term)
    if not rows:
        empty_state("No students enrolled", "No student is enrolled in this course yet.", icon="users")
        return

    version = st.session_state.get("rs_version", 0)
    with st.container(border=True):
        st.markdown(f"#### Marks · {term}")
        st.markdown(f"<p class='subtle-text' style='margin:-0.4rem 0 0.6rem 0; font-size:0.82rem;'>"
                    f"Mid out of {MAX_MID}, Sessional out of {MAX_SESSIONAL}, Final out of {MAX_FINAL}. "
                    f"Whole numbers only.</p>", unsafe_allow_html=True)
        with st.form(f"rs_form_{course_id}_{term}_{version}", border=False):
            widths = [1.7, 2.6, 0.8, 1.2, 1.2, 1.2, 1.6]
            head = st.columns(widths)
            for col, text in zip(head, ["Reg. No", "Student", "Section", "Mid", "Sessional", "Final", "Saved"]):
                col.markdown(f"<div class='edit-head'>{text}</div>", unsafe_allow_html=True)

            entered = {}
            for r in rows:
                cols = st.columns(widths, vertical_alignment="center")
                cols[0].markdown(f"<div class='edit-cell'>{esc(r['reg_no'])}</div>", unsafe_allow_html=True)
                cols[1].markdown(f"<div class='edit-cell strong'>{esc(r['full_name'])}</div>", unsafe_allow_html=True)
                cols[2].markdown(f"<div class='edit-cell'>{esc(r['section'])}</div>", unsafe_allow_html=True)
                key = f"rs_{course_id}_{term}_{r['username']}_{version}"
                mid = cols[3].number_input("Mid", min_value=0, max_value=MAX_MID, step=1, value=int(r["mid_term"] or 0),
                                           key=f"{key}_mid", label_visibility="collapsed")
                sessional = cols[4].number_input("Sessional", min_value=0, max_value=MAX_SESSIONAL, step=1,
                                                 value=int(r["sessional"] or 0), key=f"{key}_sess",
                                                 label_visibility="collapsed")
                final = cols[5].number_input("Final", min_value=0, max_value=MAX_FINAL, step=1,
                                             value=int(r["final_marks"] or 0), key=f"{key}_final",
                                             label_visibility="collapsed")
                entered[r["username"]] = (mid, sessional, final)
                saved = (pill(f"{r['total_marks']} · {esc(r['grade'])}", _grade_tone(r["grade"] or "F"))
                         if r["total_marks"] is not None else pill("Not entered", "muted"))
                cols[6].markdown(f"<div class='edit-cell pill-cell'>{saved}</div>", unsafe_allow_html=True)
            go = st.form_submit_button("Save marks", type="primary")

    if go:
        ok, message = save_results(user, course_id, term, entered)
        if ok:
            st.session_state.rs_flash = message
            st.session_state.rs_version = version + 1
            st.rerun()
        else:
            alert("error", message)