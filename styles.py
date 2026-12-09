"""
styles.py
The look of the whole app: colours for the light / dark theme and the CSS of every
component (page header, KPI cards, tables, status pills, bars, empty states, sidebar,
buttons, inputs, timetable grid, attendance rings), the motion of the app (MOTION_CSS: the entrance of a
page, the answers to clicks, the loading line and the theme cross-fade) and the finishing effects (EFFECTS_CSS:
heading font, depth, sidebar glow, button sheen, segmented choices, glass sign-in card, the admin app's own look).
inject_css() applies it. The top bar itself (search, bell, Dark switch) is drawn by topbar.py; its CSS is here.

The CSS is written as a normal string with __TOKENS__ (no f-string), so the many { } in it
need no escaping. Colours reach the HTML of the dashboards through CSS variables
(var(--ok), var(--bad) ...), so one piece of HTML looks right in both themes.
"""

import streamlit as st

THEMES = {
    "dark": {
        "bg": "#13111F",
        "card_bg": "#1E1B33",
        "text": "#F2F1FA",
        "subtext": "#A29FBF",
        "accent": "#7B6BDE",       # purple — primary
        "accent_hover": "#8F81E6",
        "accent_text": "#FFFFFF",
        "accent2": "#3DDC84",      # green — secondary
        "border": "#2E2A4A",
        # status colours (attendance): good / watch / short
        "ok": "#3DDC84", "warn": "#F5B83D", "bad": "#F2545B",
        "input_bg": "#2A2647",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.35), 0 8px 24px rgba(0, 0, 0, 0.25)",
        "card_border": "#2E2A4A",
    },
    "light": {
        "bg": "#F5F5F5",
        "card_bg": "#FFFFFF",
        "text": "#4A4863",
        "subtext": "#8E8BA8",
        "accent": "#7B6BDE",       # purple — primary
        "accent_hover": "#6858CC",
        "accent_text": "#FFFFFF",
        "accent2": "#3DDC84",      # green — secondary
        "border": "#E8E6F5",
        # darker status colours so the text stays readable on white
        "ok": "#12915F", "warn": "#B7791F", "bad": "#D13B4A",
        "input_bg": "#F1F0F8",
        "shadow": "0 1px 2px rgba(31, 27, 70, 0.06), 0 6px 20px rgba(31, 27, 70, 0.07)",
        "card_border": "transparent",
    },
}

# Sidebar is always purple (like the reference), in both themes.
SIDEBAR = {
    "bg": "#7B6BDE",
    "text": "#FFFFFF",
    "subtext": "#E3DFFA",
    "border": "#9488E8",
}


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

:root {
    --bg: __BG__;
    --card: __CARD__;
    --text: __TEXT__;
    --sub: __SUB__;
    --accent: __ACCENT__;
    --border: __BORDER__;
    --ok: __OK__;
    --warn: __WARN__;
    --bad: __BAD__;
    --font: 'Inter', 'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Arial, sans-serif;
    --font-head: 'Plus Jakarta Sans', 'Inter', 'Segoe UI', system-ui, sans-serif;   /* titles and big numbers */
}

/* ================= base ================= */
body, .stApp { background-color: __BG__; }

html, body, .stApp, .stMarkdown, p, label, h1, h2, h3, h4, h5,
button, input, textarea, select, th, td, [data-testid="stMarkdownContainer"] {
    font-family: var(--font) !important;
}
h1, h2, h3, h4, p, span, label, .stMarkdown { color: __TEXT__; }
h4 { font-size: 1.05rem; font-weight: 650; letter-spacing: -0.005em; }
.subtle-text { color: __SUB__ !important; }
hr { border-color: __BORDER__; }

/* the "Press Enter to submit form" hint sits on top of the password text */
[data-testid="InputInstructions"] { display: none !important; }

/* the little link icon next to every heading is not needed */
[data-testid="stHeaderActionElements"] { display: none !important; }

/* Streamlit's own bar: keep the sidebar arrow, drop the menu / deploy button */
[data-testid="stHeader"] { background: transparent; pointer-events: none; }
[data-testid="stHeader"] button, [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { pointer-events: auto; }
[data-testid="stMainMenu"], [data-testid="stToolbarActions"], [data-testid="stAppDeployButton"],
[data-testid="stDecoration"], [data-testid="stStatusWidget"] { display: none !important; }
/* what is left of Streamlit's toolbar is an empty strip across the top of the page that would catch the clicks
   meant for the search box, the bell and the Dark switch in our top bar */
[data-testid="stToolbar"] { pointer-events: none !important; }

/* sidebar expand arrow must be visible in both themes */
[data-testid="stExpandSidebarButton"], [data-testid="stExpandSidebarButton"] *,
[data-testid="stSidebarCollapsedControl"], [data-testid="stSidebarCollapsedControl"] *,
[data-testid="collapsedControl"], [data-testid="collapsedControl"] * {
    color: __TEXT__ !important; fill: __TEXT__ !important;
}

/* page body: content never wider than 1280px */
[data-testid="stMainBlockContainer"], .block-container {
    padding-top: 1rem !important;
    padding-bottom: 3rem !important;
    max-width: 1280px;
}

/* ================= sticky top bar ================= */
/* the wrapper is what must be sticky (newer Streamlit wraps a keyed container, older does not) */
[class*="st-key-topbar"],
[data-testid="stLayoutWrapper"]:has(> [class*="st-key-topbar"]),
[data-testid="stElementContainer"]:has(> [class*="st-key-topbar"]) {
    position: sticky; top: 0.6rem; z-index: 999;
}
[class*="st-key-topbar"] {
    padding: 6px 18px !important; border-radius: 14px; background: __CARD__; border: 1px solid __BORDER__;
}
[data-testid="stLayoutWrapper"]:has(> .st-key-topbar), [data-testid="stElementContainer"]:has(> .st-key-topbar) {
    top: 0; padding: 0.6rem 0; margin: -0.6rem 0; background: __BG__;
}
/* app pages: page colour all round the bar, so scrolled content never shows beside it */
.st-key-topbar { box-shadow: 0 0 0 0.6rem __BG__; }
[class*="st-key-topbar"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; align-items: center; gap: 0.75rem; }
[class*="st-key-topbar"] [data-testid="stColumn"] { min-width: 0 !important; }
[class*="st-key-topbar"] [data-testid="stColumn"]:first-child { flex: 1 1 auto !important; width: auto !important; }
[class*="st-key-topbar"] [data-testid="stColumn"]:not(:first-child) {
    flex: 0 0 auto !important; width: auto !important; display: flex; justify-content: flex-end;
}
[class*="st-key-topbar"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }  /* Streamlit pulls markdown up by 1rem */
[class*="st-key-topbar"] label p { font-size: 0.8rem; font-weight: 500; color: __SUB__; white-space: nowrap; }
.tb-title { display: flex; align-items: center; gap: 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 0.95rem; }
.tb-brand { font-weight: 700; color: __TEXT__; }
.tb-sep { color: __SUB__; opacity: 0.6; }
.tb-page { font-weight: 500; color: __SUB__; }
/* search box: a fixed-width column; the box fills it. Hidden on phones, where the bar has no room. */
[class*="st-key-topbar"] [data-testid="stColumn"]:has([class*="st-key-tb_search"]) { flex: 0 0 min(440px, 38vw) !important; width: min(440px, 38vw) !important; }
[class*="st-key-tb_search"] { width: 100% !important; }
[class*="st-key-tb_search"] [data-baseweb="select"] > div { min-height: 40px; }
@media (max-width: 760px) { [class*="st-key-topbar"] [data-testid="stColumn"]:has([class*="st-key-tb_search"]) { display: none !important; } }
/* bell: icon button, the unread count is a red pill (written as `3` in the label) */
[class*="st-key-tb_bell"] button { min-height: 40px; padding: 0 12px; gap: 6px; }
[class*="st-key-tb_bell"] button p { margin: 0; }
[class*="st-key-tb_bell"] button code {
    background: #E5484D !important; color: #FFFFFF !important; border-radius: 999px; padding: 1px 7px;
    font-size: 0.72rem; font-weight: 700; line-height: 1.4;
}
/* narrow screens: keep clear of Streamlit's own "open sidebar" arrow in the top-left corner */
@media (max-width: 991px) { [class*="st-key-topbar"] { padding-left: 52px !important; } }

/* ================= equal-height cards =================
   Cards side by side (st.columns) take the height of the tallest one. Only columns that hold a card
   are stretched, so rows of inputs keep their own vertical alignment. */
[data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"] > :is([data-testid="stLayoutWrapper"], [data-testid="stVerticalBlockBorderWrapper"])) {
    align-self: stretch;
}
[data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"] > :is([data-testid="stLayoutWrapper"], [data-testid="stVerticalBlockBorderWrapper"])) > [data-testid="stVerticalBlock"] {
    height: 100%;
}
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] > :is([data-testid="stLayoutWrapper"], [data-testid="stVerticalBlockBorderWrapper"]):last-child {
    flex: 1 1 auto; display: flex; flex-direction: column;
}
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] > :is([data-testid="stLayoutWrapper"], [data-testid="stVerticalBlockBorderWrapper"]):last-child > div {
    flex: 1 1 auto;
}
/* KPI cards are plain HTML: stretch them through their Streamlit wrappers */
[data-testid="stColumn"]:has(.kpi) { align-self: stretch; }
[data-testid="stColumn"]:has(.kpi) > [data-testid="stVerticalBlock"] { height: 100%; }
[data-testid="stColumn"]:has(.kpi) > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"],
[data-testid="stColumn"]:has(.kpi) [data-testid="stElementContainer"] > div,
[data-testid="stColumn"]:has(.kpi) [data-testid="stElementContainer"] > div > div,
[data-testid="stColumn"]:has(.kpi) [data-testid="stMarkdownContainer"] {
    flex: 1 1 auto; align-self: stretch; align-items: stretch; display: flex; width: 100%; margin-bottom: 0 !important;
}
.kpi { flex: 1 1 auto; align-self: stretch; }

/* ================= sidebar ================= */
[data-testid="stSidebar"] { background-color: __SB_BG__; border-right: 1px solid __SB_BORDER__; }
[data-testid="stSidebar"] * { color: __SB_TEXT__ !important; }
[data-testid="stSidebar"] div.stButton > button, [data-testid="stSidebar"] button[kind="secondary"] {
    background-color: transparent; border: 1px solid transparent;
}
[data-testid="stSidebar"] div.stButton > button:hover, [data-testid="stSidebar"] button[kind="secondary"]:hover {
    background-color: rgba(255, 255, 255, 0.14); border-color: transparent; color: #FFFFFF !important; transform: none;
}
[data-testid="stSidebar"] hr { border-color: __SB_BORDER__; }
[data-testid="stSidebar"] button[kind="primary"] {
    background: rgba(255, 255, 255, 0.25) !important; box-shadow: none !important; transform: none !important;
}
[data-testid="stSidebar"] div.stButton > button { text-align: left; justify-content: flex-start; }

/* ================= cards ================= */
/* st.container(border=True) — 1st selector = older Streamlit, 2nd = newer one.
   Containers that have a key= (role / login screens, theme switch) are skipped on purpose. */
div[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"]:not([class*="st-key-"]):not(:has(> [data-testid="stElementContainer"] .mk-root)) {
    background-color: __CARD__;
    border: 1px solid __CARD_BORDER__ !important;
    border-radius: 14px !important;
    box-shadow: __SHADOW__;
}

/* expanders (the marking cards, the AI roadmap): same look as a card */
[data-testid="stExpander"] details {
    background-color: __CARD__; border: 1px solid __CARD_BORDER__ !important; border-radius: 14px !important; box-shadow: __SHADOW__;
}
[data-testid="stExpander"] summary { border-radius: 14px; }

/* ================= page header ================= */
.page-head { margin: 0 0 1.1rem 0; }
.page-head h1 {
    margin: 0; padding: 0; font-size: 1.6rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.25;
    color: __TEXT__;
}
.page-head p { margin: 0.25rem 0 0 0; font-size: 0.92rem; color: __SUB__; }

/* ================= KPI cards ================= */
.kpi {
    display: flex; align-items: center; gap: 14px;
    background: __CARD__; border: 1px solid __CARD_BORDER__; border-radius: 14px;
    padding: 16px 18px; box-shadow: __SHADOW__; height: 100%;
}
.kpi-icon {
    flex: 0 0 44px; height: 44px; border-radius: 12px; display: grid; place-items: center;
    background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent);
}
.kpi-icon svg { width: 22px; height: 22px; stroke: currentColor; fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.kpi-icon.bad  { background: color-mix(in srgb, var(--bad) 14%, transparent);  color: var(--bad); }
.kpi-icon.warn { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.kpi-icon.ok   { background: color-mix(in srgb, var(--ok) 14%, transparent);   color: var(--ok); }
.kpi-label { color: __SUB__; font-size: 0.8rem; font-weight: 500; }
.kpi-value { font-size: 1.75rem; font-weight: 700; line-height: 1.2; color: __TEXT__; letter-spacing: -0.02em; }
.kpi-cap { color: __SUB__; font-size: 0.75rem; margin-top: 1px; }

/* ================= tables ================= */
.table-wrap { overflow-x: auto; }
.data-table { width: 100%; border-collapse: separate !important; border-spacing: 0; font-size: 0.9rem; margin: 0; border: 0 !important; }
.data-table th {
    text-align: left; padding: 10px 14px; background: transparent !important;
    color: __SUB__; font-size: 0.72rem; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase;
    border: 0 !important; border-bottom: 1px solid __BORDER__ !important; white-space: nowrap;
}
.data-table td {
    padding: 12px 14px; color: __TEXT__; vertical-align: middle;
    border: 0 !important; border-bottom: 1px solid __BORDER__ !important; background: transparent !important;
}
.data-table tr:last-child td { border-bottom: 0 !important; }
.data-table tbody tr:hover td { background: color-mix(in srgb, var(--accent) 6%, transparent) !important; }
.data-table .r { text-align: right; font-variant-numeric: tabular-nums; }
.data-table .c { text-align: center; }
.data-table .strong { font-weight: 600; }

/* percentage with a small bar */
.pct { display: flex; align-items: center; gap: 10px; min-width: 130px; }
.pct b { display: inline-block; min-width: 4.7em; font-variant-numeric: tabular-nums; }
.pct-track { flex: 1; height: 6px; border-radius: 99px; background: __BORDER__; overflow: hidden; }
.pct-fill { height: 100%; border-radius: 99px; }

/* status pills */
.pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.74rem; font-weight: 600; white-space: nowrap; }
.pill.ok   { color: var(--ok);   background: color-mix(in srgb, var(--ok) 14%, transparent); }
.pill.warn { color: var(--warn); background: color-mix(in srgb, var(--warn) 16%, transparent); }
.pill.bad  { color: var(--bad);  background: color-mix(in srgb, var(--bad) 14%, transparent); }
.pill.muted { color: __SUB__;    background: color-mix(in srgb, var(--sub) 14%, transparent); }

/* empty state */
.empty {
    text-align: center; padding: 26px 16px; border: 1px dashed __BORDER__; border-radius: 12px; color: __SUB__;
}
.empty svg { width: 28px; height: 28px; stroke: __SUB__; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.empty .empty-title { font-weight: 600; color: __TEXT__; margin-top: 6px; }
.empty .empty-text { font-size: 0.85rem; margin-top: 2px; }

/* attendance editor rows */
.edit-head { font-size: 0.72rem; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase; color: __SUB__; padding: 4px 0 6px 0; border-bottom: 1px solid __BORDER__; }
.edit-cell { font-size: 0.9rem; color: __TEXT__; padding: 6px 0; }

/* daily attendance: one block per class */
.mk-head { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 6px 16px; margin-bottom: 0.4rem; }
.mk-title { font-size: 1.02rem; font-weight: 700; letter-spacing: -0.005em; color: __TEXT__; }
.mk-meta { font-size: 0.82rem; color: __SUB__; margin-top: 1px; }
.mk-state { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
/* the marking part of the page is a fragment: its own wrapper is not a card, and the marker that says so is invisible */
[data-testid="stElementContainer"]:has(.mk-root) { display: none; }
/* Present / Absent switch: green when on, red when off, in both themes */
[class*="st-key-mk_"] [data-testid="stCheckbox"] label > div:first-of-type { background-color: var(--bad) !important; }
[class*="st-key-mk_"] [data-testid="stCheckbox"][data-selected="true"] label > div:first-of-type { background-color: var(--ok) !important; }
.edit-cell.pill-cell { padding: 4px 0; }
[data-testid="stElementContainer"][class*="st-key-mk_"]:has([data-testid="stCheckbox"]) { margin-top: 14px; }

/* ================= buttons ================= */
div.stButton > button, button[kind="secondary"], button[kind="secondaryFormSubmit"],
[data-testid="stDownloadButton"] button {
    background-color: __CARD__; color: __TEXT__ !important; border: 1px solid __BORDER__;
    border-radius: 10px; font-weight: 600; padding: 0.5rem 1rem; transition: all 0.15s ease;
}
div.stButton > button:hover, button[kind="secondary"]:hover, button[kind="secondaryFormSubmit"]:hover,
[data-testid="stDownloadButton"] button:hover {
    border-color: __ACCENT__; color: __ACCENT__ !important; transform: translateY(-1px);
}
button[kind="primary"], button[kind="primaryFormSubmit"] {
    background: linear-gradient(135deg, __ACCENT__, __ACCENT_HOVER__) !important;
    color: __ACCENT_TEXT__ !important; border: none !important; border-radius: 10px; font-weight: 700;
}
button[kind="primary"] *, button[kind="primaryFormSubmit"] * { color: __ACCENT_TEXT__ !important; }
button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {
    box-shadow: 0 6px 18px color-mix(in srgb, __ACCENT__ 35%, transparent); transform: translateY(-1px);
}

/* ================= inputs ================= */
div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="textarea"],
div[data-baseweb="select"] > div,
[data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stNumberInputContainer"], [data-testid="stSelectbox"] > div > div {
    background-color: __INPUT_BG__ !important; border-color: __BORDER__ !important;
}
input, textarea { color: __TEXT__ !important; -webkit-text-fill-color: __TEXT__ !important; }
[data-testid="stSelectbox"] div, [data-baseweb="select"] div, [data-baseweb="select"] span { color: __TEXT__ !important; }
[data-testid="stSelectbox"] svg, [data-baseweb="select"] svg,
[data-testid="stTextInputRootElement"] button, [data-testid="stTextInputRootElement"] svg,
[data-testid="stNumberInputContainer"] button, [data-testid="stNumberInputContainer"] svg {
    color: __SUB__ !important; fill: __SUB__ !important;
}
input::placeholder, textarea::placeholder { color: __SUB__ !important; -webkit-text-fill-color: __SUB__ !important; opacity: 1; }
div[data-baseweb="input"] { border-radius: 10px; transition: all 0.2s ease; }
div[data-baseweb="input"]:focus-within { box-shadow: 0 0 0 3px color-mix(in srgb, __ACCENT__ 22%, transparent); }

/* alert(kind, text): success / error / warning / info, tinted with the status colours of the theme */
.alert {
    --tone: var(--accent);
    display: flex; align-items: flex-start; gap: 10px; margin: 0.25rem 0 0.6rem 0; padding: 11px 14px;
    border-radius: 12px; font-size: 0.9rem; line-height: 1.45; color: __TEXT__;
    border: 1px solid color-mix(in srgb, var(--tone) 38%, transparent);
    background: color-mix(in srgb, var(--tone) 12%, __CARD__);
}
.alert.success { --tone: var(--ok); }
.alert.error   { --tone: var(--bad); }
.alert.warning { --tone: var(--warn); }
.alert svg { flex: 0 0 18px; width: 18px; height: 18px; margin-top: 2px; stroke: var(--tone); fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }

/* ================= weekly timetable grid (days as rows, like the printed one) ================= */
.timetable-grid { width: 100%; min-width: 980px; border-collapse: collapse; table-layout: fixed; font-size: 0.82rem; }
.timetable-grid th {
    background: color-mix(in srgb, __ACCENT__ 10%, transparent); color: __TEXT__; padding: 8px 6px; text-align: center;
    border: 1px solid __BORDER__; font-size: 0.74rem; font-weight: 600;
}
.timetable-grid .tt-corner, .timetable-grid th.tt-day { width: 96px; }
.timetable-grid th.tt-day { font-size: 0.85rem; background: color-mix(in srgb, __ACCENT__ 7%, transparent); }
.timetable-grid th.tt-day.tt-today { background: __ACCENT__; color: #FFFFFF; }
.timetable-grid .tt-prayer-head { width: 64px; font-size: 0.68rem; }
.timetable-grid .tt-head-time { font-weight: 400; color: __SUB__; margin-top: 2px; }
.timetable-grid td.tt-cell {
    border: 1px solid __BORDER__; padding: 8px 10px; height: 92px; vertical-align: top;
    background: color-mix(in srgb, __BORDER__ 20%, transparent);
}
.timetable-grid td.tt-cell.tt-today { background: color-mix(in srgb, __ACCENT__ 15%, transparent); }
.timetable-grid td.tt-prayer {
    border: 1px solid __BORDER__; background: color-mix(in srgb, __BORDER__ 38%, transparent);
    text-align: center; vertical-align: middle; color: __SUB__; font-weight: 600; letter-spacing: 0.08em;
}
.timetable-grid td.tt-prayer span { writing-mode: vertical-rl; transform: rotate(180deg); display: inline-block; }
.timetable-grid .tt-subject { font-weight: 700; font-size: 0.76rem; margin-bottom: 2px; color: __TEXT__; }
.timetable-grid .tt-meta { color: __SUB__; font-size: 0.68rem; }

/* ================= attendance rings (pure CSS) ================= */
.ring-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 20px 12px; }
.ring-item { text-align: center; }
.ring { width: 96px; height: 96px; border-radius: 50%; margin: 0 auto; display: flex; align-items: center; justify-content: center; }
.ring-inner {
    width: 72px; height: 72px; border-radius: 50%; background: __CARD__;
    display: flex; align-items: center; justify-content: center; font-size: 1.05rem; font-weight: 700; color: __TEXT__;
}
.ring-name { font-weight: 700; font-size: 0.8rem; margin-top: 8px; color: __TEXT__; }
.ring-sub { color: __SUB__; font-size: 0.68rem; }

/* ================= student profile ================= */
.profile-head { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
.profile-avatar {
    width: 64px; height: 64px; flex: 0 0 64px; border-radius: 50%; display: grid; place-items: center;
    font-size: 1.5rem; font-weight: 700; color: #FFFFFF;
    background: linear-gradient(135deg, __ACCENT__, __ACCENT_HOVER__);
}
.profile-main { flex: 1 1 240px; min-width: 0; }
.profile-name { font-size: 1.25rem; font-weight: 700; letter-spacing: -0.01em; line-height: 1.25; color: __TEXT__; }
.profile-meta { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 4px; font-size: 0.85rem; color: __SUB__; }
.info-row {
    display: flex; justify-content: space-between; gap: 16px; padding: 9px 0; font-size: 0.9rem;
    border-bottom: 1px solid __BORDER__;
}
.info-row:last-child { border-bottom: 0; }
.info-row span { color: __SUB__; }
.info-row b { color: __TEXT__; font-weight: 600; text-align: right; }

/* ================= AI Roadmap: step chains ================= */
.rm-chain { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; margin-bottom: 1rem; }  /* Streamlit pulls markdown up by 1rem */
.rm-pill {
    background: color-mix(in srgb, __ACCENT__ 12%, transparent); border: 1px solid color-mix(in srgb, __ACCENT__ 33%, transparent);
    color: __TEXT__; border-radius: 999px; padding: 3px 12px; font-size: 0.82rem; font-weight: 500;
}
.rm-arrow { color: __SUB__; font-size: 0.85rem; }

/* Mobile: stop the whole page from swiping sideways (laptop/desktop are not affected) */
@media (max-width: 768px) {
    html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        overflow-x: hidden !important;
        max-width: 100vw !important;
    }
    [data-testid="stMainBlockContainer"], .block-container {
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        max-width: 100% !important;
    }
    .table-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
    img, svg, canvas, iframe { max-width: 100% !important; height: auto; }
    [data-testid="stPlotlyChart"], .js-plotly-plot { max-width: 100% !important; }
}

</style>
"""


# Dark theme only. config.toml keeps Streamlit's own widgets on the "light" base, so the pop-ups
# they draw themselves (dropdown lists, date picker, code boxes, expanders, toasts ...) would stay
# white on the dark page. This repaints them.
DARK_CSS = """
<style>
:root, .stApp { color-scheme: dark; }

/* dropdown lists, tooltips and every other pop-up */
div[data-baseweb="popover"], div[data-baseweb="popover"] > div {
    background-color: __INPUT_BG__ !important; color: __TEXT__ !important;
}
div[data-baseweb="popover"] > div { border: 1px solid __BORDER__; border-radius: 10px; box-shadow: __SHADOW__; }
[data-baseweb="menu"], [data-baseweb="menu"] ul, ul[role="listbox"], div[role="listbox"],
[data-testid="stSelectboxVirtualDropdown"] { background-color: __INPUT_BG__ !important; }
[data-baseweb="menu"] li, [role="option"] { background-color: transparent !important; color: __TEXT__ !important; }
[data-baseweb="menu"] li *, [role="option"] * { color: __TEXT__ !important; }
[data-baseweb="menu"] li:hover, [role="option"]:hover,
[role="option"][aria-selected="true"], [data-baseweb="menu"] li[aria-selected="true"] {
    background-color: color-mix(in srgb, __ACCENT__ 28%, transparent) !important;
}

/* date picker */
[data-baseweb="calendar"], [data-baseweb="datepicker"] { background-color: __INPUT_BG__ !important; color: __TEXT__ !important; }
[data-baseweb="calendar"] div, [data-baseweb="calendar"] button, [data-baseweb="calendar"] span { background-color: transparent; color: __TEXT__ !important; }
[data-baseweb="calendar"] svg { fill: __TEXT__ !important; }
[data-baseweb="calendar"] [aria-selected="true"], [data-baseweb="calendar"] [aria-label^="Selected"],
[data-baseweb="calendar"] [aria-label*="Selected"] { background-color: __ACCENT__ !important; color: #FFFFFF !important; }
[data-baseweb="calendar"] [role="button"]:hover { background-color: color-mix(in srgb, __ACCENT__ 28%, transparent); }

[data-testid="stDateInputField"] *, [data-testid="stDateInputCalendar"], [data-testid="stDateInputCalendar"] * { color: __TEXT__ !important; }
[data-testid="stDateInputCalendar"] [aria-disabled="true"], [data-testid="stDateInputCalendar"] [aria-disabled="true"] * { opacity: 0.45; }
[data-testid="stDateInputCalendar"] [aria-selected="true"], [data-testid="stDateInputCalendar"] [aria-selected="true"] * { color: #FFFFFF !important; }
[data-testid="stDateInputField"] [data-selected="true"], [data-testid="stDateInputField"] [aria-selected="true"] { background-color: __ACCENT__ !important; }

/* inputs: +/- buttons of the number box, disabled state, form border */
[data-testid="stNumberInputStepUp"], [data-testid="stNumberInputStepDown"] { background-color: __INPUT_BG__ !important; color: __SUB__ !important; }
[data-testid="stNumberInputStepUp"] svg, [data-testid="stNumberInputStepDown"] svg { fill: __SUB__ !important; }
[data-testid="stForm"] { border-color: __BORDER__ !important; }
[data-testid="stDateInputField"], [data-testid="stDateInputCalendar"],
[data-testid="stDateInput"] [role="group"], [data-testid="stMultiSelect"] [role="group"] { background-color: __INPUT_BG__ !important; }
[data-testid="stRadioOption"]:not([data-selected="true"]) > div > div:first-child,
[data-testid="stCheckbox"] label:not([data-selected="true"]) > div:empty { background-color: __INPUT_BG__ !important; border-color: __SUB__ !important; }

/* tabs and expanders */
[data-baseweb="tab-border"] { background-color: __BORDER__ !important; }
[data-testid="stExpander"] details { background-color: __CARD__ !important; border-color: __BORDER__ !important; }
[data-testid="stExpander"] summary { background-color: transparent !important; }
[data-testid="stExpander"] summary svg { color: __TEXT__ !important; fill: __TEXT__ !important; }

/* code boxes (st.code) */
[data-testid="stCode"], [data-testid="stCode"] pre, [data-testid="stCodeBlock"], [data-testid="stCodeBlock"] pre, pre, code {
    background-color: __INPUT_BG__ !important; color: __TEXT__ !important;
}
[data-testid="stCode"] code span, [data-testid="stCodeBlock"] code span { color: __TEXT__; }

/* toasts */
[data-testid="stToast"], [data-testid="stToastContainer"] [data-baseweb="toast"], [data-testid="stToast"] > div {
    background-color: __INPUT_BG__ !important; color: __TEXT__ !important; border: 1px solid __BORDER__;
}
</style>
"""


# Finishing layer: small, consistent details on top of CSS (readable tables, clear focus, tabs, form fields,
# a calmer sidebar). Everything uses the same tokens, so light and dark both follow.
POLISH_CSS = """
<style>
html { scroll-behavior: smooth; }
body { -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility; }
::selection { background: color-mix(in srgb, __ACCENT__ 30%, transparent); }

/* Streamlit's own footer ("Made with Streamlit") is not part of this product */
footer, [data-testid="stFooter"] { visibility: hidden; height: 0; }

/* thin scrollbars that match the theme */
* { scrollbar-width: thin; scrollbar-color: color-mix(in srgb, __SUB__ 45%, transparent) transparent; }
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-thumb {
    background: color-mix(in srgb, __SUB__ 40%, transparent); border-radius: 99px;
    border: 2px solid transparent; background-clip: content-box;
}

/* keyboard users always see where they are */
:is(button, a, input, textarea, [role="tab"], [role="option"]):focus-visible { outline: 2px solid __ACCENT__; outline-offset: 2px; }
[data-testid="stSidebar"] :focus-visible { outline-color: #FFFFFF; }

/* the sidebar is a calm vertical gradient of the same purple */
[data-testid="stSidebar"] { background-image: linear-gradient(180deg, __SB_BG__ 0%, color-mix(in srgb, __SB_BG__ 78%, #1B1450) 100%); }

/* page title: one accent bar, the only decoration */
.page-head { padding-left: 14px; border-left: 4px solid __ACCENT__; border-radius: 2px; }
.kpi-value { font-variant-numeric: tabular-nums; }

/* tables: framed, light header, quiet zebra, clear hover */
.table-wrap { border: 1px solid __BORDER__; border-radius: 12px; }
.table-wrap:has(.timetable-grid) { border: 0; }
.data-table thead th { background: color-mix(in srgb, __ACCENT__ 6%, transparent) !important; }
.data-table tbody tr:nth-child(even) td { background: color-mix(in srgb, __ACCENT__ 3%, transparent) !important; }
.data-table tbody tr:hover td { background: color-mix(in srgb, __ACCENT__ 10%, transparent) !important; }

/* messages get a coloured edge, so the kind is clear at a glance */
.alert { border-left: 4px solid var(--tone); }

/* tabs */
[data-baseweb="tab-list"] { gap: 4px; }
button[data-baseweb="tab"] { padding: 0.55rem 0.9rem; }
button[data-baseweb="tab"] p { font-size: 0.92rem; font-weight: 600; color: __SUB__; }
button[data-baseweb="tab"][aria-selected="true"] p { color: __ACCENT__; }
[data-baseweb="tab-highlight"] { background-color: __ACCENT__ !important; height: 3px; border-radius: 3px 3px 0 0; }

/* form fields: clear labels and a clear focus state */
[data-testid="stWidgetLabel"] p { font-size: 0.85rem; font-weight: 600; }
div[data-baseweb="input"], div[data-baseweb="textarea"] { border-radius: 10px; }
div[data-baseweb="input"]:focus-within, div[data-baseweb="textarea"]:focus-within,
div[data-baseweb="select"] > div:focus-within {
    border-color: __ACCENT__ !important; box-shadow: 0 0 0 3px color-mix(in srgb, __ACCENT__ 22%, transparent);
}

/* buttons and expanders */
div.stButton > button:active, [data-testid="stDownloadButton"] button:active { transform: translateY(0); }
[data-testid="stExpander"] summary p { font-weight: 600; }
[data-testid="stExpander"] summary:hover { background: color-mix(in srgb, __ACCENT__ 6%, transparent); }

/* footer line at the end of every dashboard page */
.app-footer {
    margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid __BORDER__;
    text-align: center; font-size: 0.78rem; color: __SUB__;
}

@media (max-width: 768px) { .page-head h1 { font-size: 1.35rem; } }
@media (prefers-reduced-motion: reduce) {
    * { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
}
</style>
"""


# Motion: the entrance of a page and the answers to what the person does. Same tokens as above, so both themes follow.
MOTION_CSS = """
<style>
/* ================= motion =================
   One timing system for the whole portal. Two kinds of motion only:
     1. one entrance sequence when a page opens: title, then the numbers, then the data fills in
        (attendance bars grow, rings sweep round);
     2. answers to what the person does: pressing, focusing, switching a tab, opening a card, saving,
        waiting for the page, switching the theme.
   Nothing bounces, nothing loops (except the loading line while the page is busy), nothing is longer than 0.9s.
   An element animates only when its content is new, so a rerun that changes nothing replays nothing.
   Everything stops for people who ask their system for less motion (end of this block and POLISH_CSS). */
:root {
    --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
    --ease-std: cubic-bezier(0.4, 0, 0.2, 1);
    --t-fast: 140ms;
    --t-base: 240ms;
    --t-slow: 420ms;
}

@keyframes m-rise { from { opacity: 0; transform: translateY(8px); } }
@keyframes m-fade { from { opacity: 0; } }
@keyframes m-slide { from { opacity: 0; transform: translateX(-8px); } }
@keyframes m-pop { from { opacity: 0; transform: scale(0.9); } }
@keyframes m-grow { from { width: 0; } }
@keyframes m-show { to { opacity: 1; } }
@keyframes m-loading { from { background-position: -70% 0; } to { background-position: 170% 0; } }

/* the ring sweep: a cover in the track colour turns away clockwise and shows the ring underneath */
@property --m-sweep { syntax: '<angle>'; inherits: false; initial-value: 360deg; }
@keyframes m-sweep { from { --m-sweep: 0deg; } to { --m-sweep: 360deg; } }

/* ---------- 1. the entrance of a page ---------- */
.page-head { animation: m-rise var(--t-slow) var(--ease-out) backwards; }
.page-head p { animation: m-fade var(--t-slow) var(--ease-out) 90ms backwards; }

.kpi { animation: m-rise var(--t-slow) var(--ease-out) 80ms backwards; }
[data-testid="stColumn"]:nth-child(2) .kpi { animation-delay: 140ms; }
[data-testid="stColumn"]:nth-child(3) .kpi { animation-delay: 200ms; }
[data-testid="stColumn"]:nth-child(4) .kpi { animation-delay: 260ms; }
[data-testid="stColumn"]:nth-child(5) .kpi { animation-delay: 320ms; }

.table-wrap, .empty, .profile-head, .rm-chain { animation: m-fade var(--t-slow) var(--ease-out) 120ms backwards; }
.profile-avatar { animation: m-pop var(--t-slow) var(--ease-out) backwards; }

/* the data fills in: percentage bars grow to their value */
.pct-fill { animation: m-grow 850ms var(--ease-out) 250ms backwards; }

/* attendance rings sweep round to their value, one after the other */
.ring { position: relative; }
.ring::before {
    content: ""; position: absolute; inset: 0; border-radius: 50%; pointer-events: none;
    background: conic-gradient(transparent 0deg var(--m-sweep), __BORDER__ var(--m-sweep) 360deg);
    animation: m-sweep 900ms var(--ease-out) 200ms backwards;
}
.ring-inner { position: relative; z-index: 1; }
.ring-item:nth-child(2) .ring::before { animation-delay: 270ms; }
.ring-item:nth-child(3) .ring::before { animation-delay: 340ms; }
.ring-item:nth-child(4) .ring::before { animation-delay: 410ms; }
.ring-item:nth-child(5) .ring::before { animation-delay: 480ms; }
.ring-item:nth-child(n+6) .ring::before { animation-delay: 550ms; }

/* sign-in screens: the card settles into place once */
[class*="st-key-authcard_login_"], .st-key-authcard_first_password {
    animation: m-rise 520ms var(--ease-out) backwards;
}

/* ---------- 2. answers to what the person does ---------- */
/* buttons: a quick lift on hover, a small press when clicked */
div.stButton > button, button[kind="secondary"], button[kind="secondaryFormSubmit"],
[data-testid="stDownloadButton"] button, button[kind="primary"], button[kind="primaryFormSubmit"] {
    transition: transform var(--t-fast) var(--ease-out), box-shadow var(--t-base) var(--ease-out),
                border-color var(--t-fast) var(--ease-std), color var(--t-fast) var(--ease-std),
                background-color var(--t-fast) var(--ease-std);
}
div.stButton > button:active, button[kind="secondaryFormSubmit"]:active, button[kind="primaryFormSubmit"]:active,
[data-testid="stDownloadButton"] button:active, button[kind="primary"]:active {
    transform: translateY(0) scale(0.98); transition-duration: 60ms;
}

/* boxes: the focus ring fades in instead of snapping */
div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
    transition: border-color var(--t-base) var(--ease-std), box-shadow var(--t-base) var(--ease-std),
                background-color var(--t-slow) var(--ease-std);
}

/* Present / Absent switch: the colour follows the knob */
[class*="st-key-mk_"] [data-testid="stCheckbox"] label > div:first-of-type { transition: background-color var(--t-base) var(--ease-std); }

/* tabs: the label colour follows, and the new tab's content fades in */
button[data-baseweb="tab"] p { transition: color var(--t-base) var(--ease-std); }
button[data-baseweb="tab"]:hover p { color: __TEXT__; }
button[data-baseweb="tab"][aria-selected="true"]:hover p { color: __ACCENT__; }
[data-baseweb="tab-panel"] { animation: m-fade var(--t-base) var(--ease-out) backwards; }

/* expanders (marking cards, roadmap): the content fades in when opened */
[data-testid="stExpander"] summary { transition: background-color var(--t-fast) var(--ease-std); }
[data-testid="stExpanderDetails"] { animation: m-rise var(--t-base) var(--ease-out) backwards; }

/* messages slide in from their coloured edge */
.alert { animation: m-slide var(--t-base) var(--ease-out) backwards; }

/* tables: the row under the pointer is highlighted softly */
.data-table tbody td { transition: background-color var(--t-fast) var(--ease-std); }
.timetable-grid td.tt-cell { transition: background-color var(--t-fast) var(--ease-std), box-shadow var(--t-fast) var(--ease-std); }
.timetable-grid td.tt-cell:has(.tt-subject):hover {
    background: color-mix(in srgb, __ACCENT__ 20%, transparent);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, __ACCENT__ 40%, transparent);
}

/* sidebar: the icon leans towards the page it opens, the open page's edge fades in */
[data-testid="stSidebar"] button[kind] {
    transition: background-color var(--t-fast) var(--ease-std), box-shadow var(--t-base) var(--ease-out);
}
[data-testid="stSidebar"] button[kind] [data-testid="stIconMaterial"] { transition: transform var(--t-base) var(--ease-out); }
[data-testid="stSidebar"] button[kind]:hover [data-testid="stIconMaterial"] { transform: translateX(2px); }

/* a new unread count pops in (bell and sidebar) */
[class*="st-key-tb_bell"] button code, [data-testid="stSidebar"] button[kind] p code {
    display: inline-block; animation: m-pop var(--t-base) var(--ease-out) backwards;
}

/* ---------- 3. the system ---------- */
/* the light / dark switch cross-fades instead of flashing */
body, .stApp, .kpi, [class*="st-key-topbar"], [data-testid="stSidebar"],
div[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"]:not([class*="st-key-"]),
[data-testid="stExpander"] details {
    transition: background-color var(--t-slow) var(--ease-std), border-color var(--t-slow) var(--ease-std),
                box-shadow var(--t-slow) var(--ease-std);
}

/* a thin moving line at the very top while the page is busy (Streamlit's own "Running" sign is hidden).
   It appears only after 0.4s, so quick clicks never flash it. */
.stApp[data-test-script-state="running"]::before,
[data-testid="stApp"][data-test-script-state="running"]::before {
    content: ""; position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 1000001; pointer-events: none;
    background: linear-gradient(90deg, transparent, __ACCENT__, transparent) no-repeat;
    background-size: 40% 100%;
    opacity: 0;
    animation: m-show 1ms linear 400ms forwards, m-loading 1.1s var(--ease-std) infinite;
}

/* less motion asked for: no entrance, no sweep, no loading line (POLISH_CSS stops the rest) */
@media (prefers-reduced-motion: reduce) {
    *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
"""


# Effects: the finishing look on top of the CSS above (same tokens, so both themes follow).
EFFECTS_CSS = """
<style>
/* ================= effects =================
   The same purple theme, finished: a heading font, more depth, a glowing sidebar, a sheen on the main buttons,
   segmented choices instead of radio dots, a glass sign-in card, and a darker sidebar that marks the admin app.
   `.stApp` in front of a selector makes it win over the CSS of layout.py and auth_ui.py, which is injected later. */

/* ---------- type: titles and big numbers in the heading font ---------- */
.stApp .page-head h1, .stApp h3, .stApp h4, .stApp .kpi-value, .stApp .profile-name, .stApp .mk-title,
.stApp .tb-brand, .stApp .sb-brand-name, .stApp .auth-title, .stApp .login-title, .stApp .badge-name,
.stApp .ring-inner {
    font-family: var(--font-head) !important;
}
.page-head h1 { font-size: 1.7rem; font-weight: 800; letter-spacing: -0.025em; }
.stApp h3 { font-size: 1.15rem; font-weight: 700; letter-spacing: -0.01em; color: __TEXT__; }
.stApp h4 { font-weight: 700; letter-spacing: -0.01em; }
.kpi-value { font-weight: 800; letter-spacing: -0.03em; }

/* ---------- page title: the accent bar is a gradient that grows down when the page opens ---------- */
@keyframes e-bar { from { transform: scaleY(0); } }
.page-head { border-left: 0 !important; padding-left: 16px; position: relative; }
.page-head::before {
    content: ""; position: absolute; left: 0; top: 3px; bottom: 3px; width: 4px; border-radius: 4px;
    background: linear-gradient(180deg, __ACCENT__, color-mix(in srgb, __ACCENT__ 40%, #FFFFFF));
    transform-origin: top; animation: e-bar 520ms var(--ease-out) backwards;
}

/* ---------- depth: cards get a softer edge, KPI cards a quiet glow in their corner ---------- */
div[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"]:not([class*="st-key-"]):not(:has(> [data-testid="stElementContainer"] .mk-root)) {
    border-radius: 16px !important;
    box-shadow: __SHADOW__, inset 0 1px 0 rgba(255, 255, 255, 0.05);
}
.kpi { position: relative; overflow: hidden; border-radius: 16px; }
.kpi::after {
    content: ""; position: absolute; width: 150px; height: 150px; right: -60px; top: -70px; border-radius: 50%;
    pointer-events: none; background: radial-gradient(circle, color-mix(in srgb, __ACCENT__ 14%, transparent), transparent 70%);
}
.kpi:has(.kpi-icon.bad)::after  { background: radial-gradient(circle, color-mix(in srgb, var(--bad) 14%, transparent), transparent 70%); }
.kpi:has(.kpi-icon.warn)::after { background: radial-gradient(circle, color-mix(in srgb, var(--warn) 14%, transparent), transparent 70%); }
.kpi:has(.kpi-icon.ok)::after   { background: radial-gradient(circle, color-mix(in srgb, var(--ok) 12%, transparent), transparent 70%); }
.kpi > * { position: relative; z-index: 1; }
.kpi-icon {
    background: linear-gradient(135deg, color-mix(in srgb, var(--accent) 22%, transparent), color-mix(in srgb, var(--accent) 8%, transparent));
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 20%, transparent);
}
.kpi-icon.bad  { background: linear-gradient(135deg, color-mix(in srgb, var(--bad) 22%, transparent), color-mix(in srgb, var(--bad) 8%, transparent));
                 box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--bad) 22%, transparent); }
.kpi-icon.warn { background: linear-gradient(135deg, color-mix(in srgb, var(--warn) 24%, transparent), color-mix(in srgb, var(--warn) 8%, transparent));
                 box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--warn) 24%, transparent); }
.kpi-icon.ok   { background: linear-gradient(135deg, color-mix(in srgb, var(--ok) 22%, transparent), color-mix(in srgb, var(--ok) 8%, transparent));
                 box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ok) 22%, transparent); }

/* ---------- status pills carry a dot, tables mark the row under the pointer ---------- */
.pill.ok::before, .pill.warn::before, .pill.bad::before {
    content: ""; display: inline-block; width: 6px; height: 6px; margin-right: 6px; border-radius: 50%;
    background: currentColor; vertical-align: middle; transform: translateY(-1px);
}
.data-table tbody tr:hover td:first-child { box-shadow: inset 3px 0 0 __ACCENT__; }
.timetable-grid th.tt-day.tt-today { background: linear-gradient(135deg, __ACCENT__, __ACCENT_HOVER__); }

/* ---------- main buttons: a light sheen passes over them on hover ---------- */
[data-testid="stMain"] button[kind="primary"], [data-testid="stMain"] button[kind="primaryFormSubmit"] {
    position: relative; overflow: hidden;
}
[data-testid="stMain"] button[kind="primary"]::after, [data-testid="stMain"] button[kind="primaryFormSubmit"]::after {
    content: ""; position: absolute; inset: 0; pointer-events: none;
    background: linear-gradient(115deg, transparent 30%, rgba(255, 255, 255, 0.32) 50%, transparent 70%);
    transform: translateX(-120%); transition: transform 650ms var(--ease-out);
}
[data-testid="stMain"] button[kind="primary"]:hover::after,
[data-testid="stMain"] button[kind="primaryFormSubmit"]:hover::after { transform: translateX(120%); }

/* ---------- boxes: a hint of the accent on hover, the full ring on focus ---------- */
div[data-baseweb="input"]:hover, div[data-baseweb="textarea"]:hover, div[data-baseweb="select"] > div:hover {
    border-color: color-mix(in srgb, __ACCENT__ 40%, __BORDER__) !important;
}
div[data-baseweb="input"]:focus-within, div[data-baseweb="textarea"]:focus-within, div[data-baseweb="select"] > div:focus-within {
    border-color: __ACCENT__ !important;
}

/* ---------- choices (st.radio): segmented buttons instead of radio dots ---------- */
[data-testid="stRadio"] [role="radiogroup"] { gap: 6px; flex-wrap: wrap; }
[data-testid="stRadio"] label[data-baseweb="radio"] {
    margin: 0 !important; padding: 7px 14px; border-radius: 10px; cursor: pointer;
    border: 1px solid __BORDER__; background: __CARD__;
    transition: background-color var(--t-fast) var(--ease-std), border-color var(--t-fast) var(--ease-std),
                box-shadow var(--t-base) var(--ease-out);
}
[data-testid="stRadio"] label[data-baseweb="radio"] > div:not(:has(p)):not(:has([data-testid="stMarkdownContainer"])) { display: none; }
[data-testid="stRadio"] label[data-baseweb="radio"] p { font-size: 0.88rem; font-weight: 600; color: __SUB__; }
[data-testid="stRadio"] label[data-baseweb="radio"]:hover { border-color: color-mix(in srgb, __ACCENT__ 45%, __BORDER__); }
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
    background: color-mix(in srgb, __ACCENT__ 12%, __CARD__); border-color: __ACCENT__;
    box-shadow: 0 0 0 3px color-mix(in srgb, __ACCENT__ 14%, transparent);
}
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) p { color: __ACCENT__; }
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:focus-visible) { outline: 2px solid __ACCENT__; outline-offset: 2px; }

/* ---------- Streamlit's own messages (used by the admin app) match alert() ---------- */
[data-testid="stAlert"] { animation: m-slide var(--t-base) var(--ease-out) backwards; }
[data-testid="stAlertContainer"], [data-testid="stAlert"] [role="alert"] { border-radius: 12px !important; }

/* ---------- sidebar: a soft light from the top corner, a glass profile block, a glowing open page ---------- */
.stApp [data-testid="stSidebar"] {
    background-image: radial-gradient(120% 55% at 0% 0%, rgba(255, 255, 255, 0.18), transparent 60%),
                      linear-gradient(180deg, __SB_BG__ 0%, color-mix(in srgb, __SB_BG__ 72%, #1B1450) 100%);
}
.stApp .sb-profile {
    background: rgba(255, 255, 255, 0.12); border: 1px solid rgba(255, 255, 255, 0.18);
    backdrop-filter: blur(6px); box-shadow: 0 8px 20px rgba(20, 12, 60, 0.18);
}
.stApp .sb-avatar {
    background: linear-gradient(135deg, rgba(255, 255, 255, 0.45), rgba(255, 255, 255, 0.15));
    box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.35);
}
.stApp .sb-logo { box-shadow: 0 4px 14px rgba(20, 12, 60, 0.28); }
.stApp [data-testid="stSidebar"] button[kind="primary"] {
    background: rgba(255, 255, 255, 0.22) !important;
    box-shadow: inset 3px 0 0 #FFFFFF, 0 6px 16px rgba(20, 12, 60, 0.22) !important;
}

/* ---------- sign-in screens ---------- */
.stApp .auth-title {
    background: linear-gradient(135deg, var(--a-text, __TEXT__) 30%, var(--a-accent, __ACCENT__));
    -webkit-background-clip: text; background-clip: text; color: transparent; font-weight: 800;
}
.stApp [class*="st-key-authcard_pick_"]:hover {
    box-shadow: 0 18px 38px -14px color-mix(in srgb, var(--a-accent, __ACCENT__) 55%, transparent);
}
.stApp .badge-avatar { box-shadow: 0 0 0 4px color-mix(in srgb, var(--a-accent, __ACCENT__) 18%, transparent); }
/* the sign-in card is frosted glass: the purple circles behind it show through, softened */
.stApp [class*="st-key-authcard_login_"], .stApp .st-key-authcard_first_password {
    padding: 1.6rem !important;
    background: linear-gradient(to bottom, #5a49c6 0, var(--a-accent, __ACCENT__) 6px,
                color-mix(in srgb, var(--a-card, __CARD__) 84%, transparent) 6px) !important;
    backdrop-filter: blur(14px) saturate(140%); -webkit-backdrop-filter: blur(14px) saturate(140%);
    border: 1px solid color-mix(in srgb, var(--a-accent, __ACCENT__) 16%, transparent) !important;
}
.stApp .st-key-authcard_first_password::before { display: none; }

/* ---------- the admin app: its sidebar is a deep indigo, so it is clear at once that this is admin mode ---------- */
/* (the admin app is recognised by its Teachers menu item, which no page of the main app has) */
.stApp:has(.st-key-nav_teachers) [data-testid="stSidebar"] {
    background-color: #241D47 !important;
    background-image: radial-gradient(120% 55% at 0% 0%, color-mix(in srgb, __ACCENT__ 40%, transparent), transparent 60%),
                      linear-gradient(180deg, #2E2660 0%, #17122F 100%) !important;
    border-right-color: #3A3170 !important;
}
/* its forms are cards */
.stApp:has(.st-key-nav_teachers) [data-testid="stForm"] {
    background: __CARD__; border: 1px solid __CARD_BORDER__ !important; border-radius: 16px !important;
    padding: 1.2rem 1.3rem !important; box-shadow: __SHADOW__, inset 0 1px 0 rgba(255, 255, 255, 0.05);
    animation: m-rise var(--t-slow) var(--ease-out) backwards;
}
.stApp:has(.st-key-nav_teachers) h3 { margin-top: 1.6rem; padding-top: 1.1rem; border-top: 1px solid __BORDER__; }
</style>
"""


def inject_css(theme: str):
    """Injects global CSS for the given theme ('dark' or 'light')."""
    c = THEMES.get(theme, THEMES["dark"])
    values = {
        "__BG__": c["bg"], "__CARD__": c["card_bg"], "__TEXT__": c["text"], "__SUB__": c["subtext"],
        "__ACCENT__": c["accent"], "__ACCENT_HOVER__": c["accent_hover"], "__ACCENT_TEXT__": c["accent_text"],
        "__ACCENT2__": c["accent2"], "__BORDER__": c["border"], "__CARD_BORDER__": c["card_border"],
        "__OK__": c["ok"], "__WARN__": c["warn"], "__BAD__": c["bad"],
        "__INPUT_BG__": c["input_bg"], "__SHADOW__": c["shadow"],
        "__SB_BG__": SIDEBAR["bg"], "__SB_TEXT__": SIDEBAR["text"], "__SB_BORDER__": SIDEBAR["border"],
    }
    css = CSS + POLISH_CSS + MOTION_CSS + EFFECTS_CSS + (DARK_CSS if theme == "dark" else "")
    for token, value in values.items():
        css = css.replace(token, value)
    st.markdown(css, unsafe_allow_html=True)
