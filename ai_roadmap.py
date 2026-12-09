"""
ai_roadmap.py
"AI Roadmap" tab for Academic Planning. The content lives in ai_roadmap.txt
(edit that text file to change the roadmap, keep its headings and "- " bullets);
this module reads it and shows: learning path at a glance, 12-month plan,
stage-by-stage topics, career paths, portfolio projects.
"""

import html
import re
from pathlib import Path

import streamlit as st

from shared_ui import alert

ROADMAP_FILE = Path(__file__).parent / "ai_roadmap.txt"

TITLES = [
    "Understand AI", "Python", "Mathematics for AI", "Data Science", "Machine Learning",
    "Deep Learning", "PyTorch", "Computer Vision", "Natural Language Processing", "Transformers",
    "Large Language Models (LLMs)", "Generative AI", "Embeddings and Vector Databases",
    "RAG (Retrieval-Augmented Generation)", "AI Engineering", "AI Agents", "Fine-tuning LLMs",
    "MLOps", "Cloud and AI", "AI Safety and Security", "Advanced AI Research",
    "Reinforcement Learning", "Reading AI Research Papers",
]


def _to_markdown(body):
    """One stage of the txt -> markdown: 'Heading:' bold, '- x' bullets, 'A -> B' as arrows."""
    out, prev, i = [], None, 0
    while i < len(body):
        line = body[i].strip()
        nxt = body[i + 1].strip() if i + 1 < len(body) else ""
        i += 1
        if not line:
            out.append("")
            prev = "blank"
        elif line.startswith("- "):
            out.append(line)
            prev = "bullet"
        elif nxt.startswith("->"):  
            chain = [line]
            while i < len(body) and body[i].strip().startswith("->"):
                chain.append(body[i].strip()[2:].strip())
                i += 1
            out += [" → ".join(chain), ""]
            prev = "chain"
        elif line.endswith(":"):
            out += ["", f"**{line}**", ""]
            prev = "heading"
        elif prev in ("heading", "autobullet"): 
            out.append("- " + line.replace(" -> ", " → "))
            prev = "autobullet"
        else:
            out.append(line.replace(" -> ", " → "))
            prev = "text"
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


@st.cache_data
def _load(modified_at):
    """Reads ai_roadmap.txt (re-read automatically when the file changes)."""
    lines = ROADMAP_FILE.read_text(encoding="utf-8").replace("\r", "").split("\n")
    where = lambda heading: next(i for i, l in enumerate(lines) if l.strip() == heading)
    i_order, i_months = where("COMPLETE LEARNING ORDER"), where("12-MONTH PRACTICAL ROADMAP")
    i_careers, i_path, i_note = where("AI CAREER PATHS"), where("MOST IMPORTANT PATH"), where("IMPORTANT:")

    starts = []
    for i, line in enumerate(lines[:i_order]):
        if line.startswith(f"{len(starts)}. "):
            starts.append(i)
    ends = starts[1:] + [i_order]
    bodies = [lines[s + 1:e] for s, e in zip(starts, ends)]
    stages = [(n, TITLES[n] if n < len(TITLES) else lines[starts[n]].split(". ", 1)[1].title(),
               _to_markdown(bodies[n])) for n in range(len(starts) - 1)]

    portfolio, level, number = [], None, 1
    for line in map(str.strip, bodies[-1]):
        if line.endswith(":"):
            level = (line[:-1], [])
            portfolio.append(level)
        elif line and level:
            level[1].append((number, re.sub(r"^\d+\.\s*", "", line)))
            number += 1

    months = []
    for line in map(str.strip, lines[i_months + 1:i_careers]):
        if line.startswith("Month"):
            months.append((int(re.search(r"\d+", line).group()), []))
        elif line.startswith("- ") and months:
            months[-1][1].append(line[2:])

    careers = [(lines[i].strip()[:-1], [s.strip() for s in lines[i + 1].split("->")])
               for i in range(i_careers + 1, i_path) if lines[i].strip().endswith(":")]

    return {
        "path": [l.strip().lstrip("->").strip() for l in lines[i_path + 1:i_note] if l.strip()],
        "months": [(n, " / ".join(topics)) for n, topics in months],
        "stages": stages,
        "careers": careers,
        "portfolio": portfolio,
        "note": " ".join(l.strip() for l in lines[i_note + 1:] if l.strip()),
        "tree": "\n".join(lines[i_order + 1:i_months]).strip("\n"),
    }


def _chain(items):
    arrow = "<span class='rm-arrow'>→</span>"
    pills = arrow.join(f"<span class='rm-pill'>{html.escape(i)}</span>" for i in items)
    return f"<div class='rm-chain'>{pills}</div>"


def render_ai_roadmap():
    try:
        data = _load(ROADMAP_FILE.stat().st_mtime)
    except (OSError, StopIteration, IndexError, ValueError):
        alert("error", f"The roadmap could not be loaded. Keep {ROADMAP_FILE.name} in the project "
                       "folder, next to app.py, with its original headings.")
        return

    st.markdown("#### Learning path at a glance")
    with st.container(border=True):
        st.markdown(_chain(data["path"]), unsafe_allow_html=True)

    st.write("")
    st.markdown("#### 12-month plan")
    for row in range(0, len(data["months"]), 4):
        for col, (month, topic) in zip(st.columns(4), data["months"][row:row + 4]):
            with col, st.container(border=True):
                st.markdown(
                    f"<div class='kpi-label'>Month {month}</div>"
                    f"<div style='font-weight:600; min-height:2.9em;'>{html.escape(topic)}</div>",
                    unsafe_allow_html=True,
                )

    st.write("")
    st.markdown("#### Topics, stage by stage")
    for number, title, body in data["stages"]:
        with st.expander(f"{number}. {title}"):
            st.markdown(body)

    st.write("")
    st.markdown("#### Career paths")
    for row in range(0, len(data["careers"]), 2):  # two per row, so the cards of a row are equally tall
        for col, (name, steps) in zip(st.columns(2), data["careers"][row:row + 2]):
            with col, st.container(border=True):
                st.markdown(f"**{name}**")
                st.markdown(_chain(steps), unsafe_allow_html=True)

    st.write("")
    st.markdown("#### Portfolio projects")
    for col, (level, projects) in zip(st.columns(len(data["portfolio"])), data["portfolio"]):
        with col, st.container(border=True):
            st.markdown(f"**{level}**")
            for n, text in projects:
                st.markdown(f"{n}. {text}")

    st.write("")
    with st.expander("Complete learning order"):
        st.code(data["tree"], language=None)

    alert("info", data["note"])
