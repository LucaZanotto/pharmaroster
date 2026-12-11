"""PharmaRoster web app.  Run:  streamlit run app.py"""
from __future__ import annotations

import html
import os
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from pharmaroster import graphview, ontology, planner
from pharmaroster.db import DEFAULT_DB, connect, rows

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
if ENV.exists():
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"'))

st.set_page_config(page_title="PharmaRoster", page_icon="💊", layout="wide")

# ---------------------------------------------------------------------------------------------- style
st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@24,500,0,0" rel="stylesheet">
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1320px;}
.msr {font-family: 'Material Symbols Rounded'; font-weight: normal; font-style: normal; line-height: 1; letter-spacing: normal;
      text-transform: none; display: inline-block; white-space: nowrap; direction: ltr; font-feature-settings: 'liga';
      -webkit-font-smoothing: antialiased; vertical-align: middle;}
/* sidebar */
section[data-testid="stSidebar"] .block-container, section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding-top: 1.2rem;}
.pr-brand {display:flex; gap:.75rem; align-items:center; margin: .2rem 0 1.1rem;}
.pr-logo {width:42px; height:42px; border-radius:12px; display:flex; align-items:center; justify-content:center; color:#fff;
          background: linear-gradient(135deg, #0F766E 0%, #14B8A6 100%); box-shadow: 0 6px 14px rgba(15,118,110,.28);}
.pr-logo .msr {font-size: 26px;}
.pr-brand b {font-size: 1.12rem; letter-spacing: -.01em; display:block; line-height:1.2;}
.pr-brand small {color:#64748B; font-size:.78rem;}
.pr-navlabel {font-size:.7rem; font-weight:700; letter-spacing:.08em; color:#94A3B8; text-transform:uppercase; margin:.4rem 0 .3rem .2rem;}
section[data-testid="stSidebar"] [data-testid="stRadio"], section[data-testid="stSidebar"] [data-testid="stRadio"] > div, section[data-testid="stSidebar"] [data-testid="stRadioGroup"] {gap: 2px; width: 100%;}
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div {width: 100% !important; max-width: none !important;}
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] {align-items: stretch !important;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] {padding: .45rem .75rem; border-radius: .65rem; margin: 0 !important; width: 100%; min-height: 0; transition: background .15s;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover {background: #F1F5F9;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) {display: none;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p {font-size: .95rem; font-weight: 500; color: #334155;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p span[role="img"] {color: #64748B; margin-right: .35rem; font-size: 1.15rem;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {background: #E6F4F1;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p,
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p span[role="img"] {color: #0F766E; font-weight: 700;}
.pr-plancard {background:#F8FAFC; border:1px solid #E2E8F0; border-radius: .9rem; padding:.75rem .85rem; margin-top:.2rem;}
.pr-status {display:flex; align-items:center; gap:.45rem; font-size:.82rem; color:#475569; margin:.2rem 0;}
.pr-dot {width:8px; height:8px; border-radius:50%; display:inline-block;}
/* page header */
.pr-head {display:flex; gap:1rem; align-items:center; margin: 0 0 1.4rem;}
.pr-ico {width:52px; height:52px; border-radius:14px; display:flex; align-items:center; justify-content:center; flex: 0 0 auto;}
.pr-ico .msr {font-size: 28px;}
.pr-head .t {font-size: 1.85rem; font-weight: 800; letter-spacing: -.02em; line-height: 1.15; color:#0F172A;}
.pr-head .s {color:#64748B; font-size: .98rem; margin-top: .25rem; max-width: 860px; line-height:1.5;}
/* hero */
.pr-hero {position:relative; overflow:hidden; border-radius: 1.4rem; padding: 2.4rem 2.6rem; color:#fff; margin-bottom: 1.2rem;
          background: radial-gradient(1200px 400px at 90% -20%, rgba(94,234,212,.35), transparent 60%),
                      linear-gradient(120deg, #0B3B3A 0%, #0F766E 55%, #14B8A6 100%);
          box-shadow: 0 18px 40px rgba(15,118,110,.25);}
.pr-hero .k {display:inline-flex; gap:.4rem; align-items:center; background: rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.22);
             padding:.3rem .75rem; border-radius:999px; font-size:.8rem; font-weight:600; letter-spacing:.01em;}
.pr-hero .h {font-size: 2.5rem; font-weight: 800; letter-spacing: -.03em; line-height: 1.1; margin: 1rem 0 .7rem; max-width: 760px;}
.pr-hero .p {font-size: 1.05rem; line-height: 1.6; color: rgba(255,255,255,.86); max-width: 720px;}
.pr-hero .chips {display:flex; gap:.5rem; flex-wrap:wrap; margin-top: 1.3rem;}
.pr-hero .chip {background: rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.2); padding:.35rem .7rem; border-radius:.6rem;
                font-size:.82rem; display:inline-flex; gap:.35rem; align-items:center;}
.pr-hero .chip .msr {font-size: 18px;}
.pr-hero .art {position:absolute; right: -30px; bottom: -40px; opacity:.12; font-size: 260px;}
/* KPI cards */
.pr-kpis {display:grid; grid-template-columns: repeat(5, 1fr); gap: .9rem; margin: .2rem 0 1.8rem;}
.pr-kpi {background:#fff; border:1px solid #E2E8F0; border-radius: 1rem; padding: 1rem 1.1rem; box-shadow: 0 1px 2px rgba(15,23,42,.04);}
.pr-kpi .top {display:flex; justify-content:space-between; align-items:center; color:#64748B; font-size:.82rem; font-weight:600;}
.pr-kpi .top .msr {font-size: 20px; padding:6px; border-radius:9px;}
.pr-kpi .v {font-size: 1.9rem; font-weight: 800; letter-spacing:-.02em; margin-top:.45rem; color:#0F172A;}
.pr-kpi .n {font-size: .78rem; color:#94A3B8; margin-top:.1rem;}
/* section titles */
.pr-sec {display:flex; justify-content:space-between; align-items:flex-end; margin: 1.6rem 0 .8rem;}
.pr-sec .t {font-size: 1.25rem; font-weight: 800; letter-spacing:-.01em;}
.pr-sec .s {color:#64748B; font-size:.9rem; margin-top:.2rem;}
/* bordered containers become cards */
div[data-testid="stVerticalBlockBorderWrapper"], div.stVerticalBlock[data-test-border="true"] {background:#fff; border-radius: 1rem;}
.st-key-card, [class*="st-key-card-"], [class*="st-key-issue-"], [class*="st-key-rule-"] {
    background:#fff; border:1px solid #E2E8F0 !important; border-radius: 1rem; box-shadow: 0 1px 2px rgba(15,23,42,.04);
    padding: 1.1rem 1.2rem 1.15rem !important;}
[class*="st-key-issue-blocking"] {border-left: 5px solid #EF4444 !important;}
[class*="st-key-issue-warning"] {border-left: 5px solid #F59E0B !important;}
[class*="st-key-rule-blocking"] {border-left: 5px solid #EF4444 !important;}
[class*="st-key-rule-warning"] {border-left: 5px solid #F59E0B !important;}
.pr-step {display:flex; align-items:center; gap:.7rem; margin-bottom:.55rem;}
.pr-step .n {width:34px; height:34px; border-radius:10px; display:flex; align-items:center; justify-content:center; font-weight:800;
             background:#E6F4F1; color:#0F766E;}
.pr-step .t {font-weight:700; font-size:1.02rem;}
.pr-text {color:#64748B; font-size:.92rem; line-height:1.55; min-height: 4.7rem; margin-bottom:.8rem;}
/* badges and chips */
.pr-badge {display:inline-flex; align-items:center; gap:.3rem; padding:.18rem .6rem; border-radius:999px; font-size:.74rem; font-weight:700;
           letter-spacing:.02em; margin-right:.35rem;}
.pr-blocking {background:#FEE2E2; color:#B91C1C;}
.pr-warning {background:#FEF3C7; color:#92400E;}
.pr-ok {background:#DCFCE7; color:#166534;}
.pr-rule {background:#F3E8FF; color:#6B21A8;}
.pr-neutral {background:#F1F5F9; color:#334155;}
.pr-issue-title {font-size:1.06rem; font-weight:700; margin:.55rem 0 .25rem; color:#0F172A;}
.pr-meta {display:flex; flex-wrap:wrap; gap:.45rem; margin:.45rem 0 .2rem;}
.pr-meta span {display:inline-flex; align-items:center; gap:.25rem; font-size:.8rem; color:#475569; background:#F8FAFC;
               border:1px solid #E2E8F0; padding:.15rem .5rem; border-radius:.5rem;}
.pr-meta .msr {font-size:16px; color:#64748B;}
.pr-why {color:#64748B; font-size:.88rem; line-height:1.5; margin-top:.35rem;}
.pr-summary {display:flex; gap:.6rem; flex-wrap:wrap; margin-bottom: 1rem;}
.pr-summary div {background:#fff; border:1px solid #E2E8F0; border-radius:.8rem; padding:.55rem .9rem; font-size:.9rem;}
.pr-summary b {font-size:1.1rem; margin-right:.25rem;}
/* buttons */
.stButton button, .stPopover button {font-weight: 600;}
div[data-testid="stPopoverBody"] {min-width: 520px;}
/* heatmap */
.pr-heat {border-collapse: separate; border-spacing: 2px; width:100%; table-layout: fixed; font-size:.74rem;}
.pr-heat col.namecol {width: 118px;}
.pr-heat th {font-weight:600; color:#64748B; text-align:center; padding: 0 0 .25rem; font-size:.72rem; line-height:1.15;}
.pr-heat th.we {color:#CBD5E1;}
.pr-heat td {height: 28px; text-align:center; border-radius:5px; font-weight:600; color:#14532D; padding:0; overflow:hidden;}
.pr-heat td.name {text-align:left; color:#0F172A; font-weight:600; padding-right:.6rem; white-space:nowrap; background:transparent;}
.pr-heat td.name small {color:#94A3B8; font-weight:500; display:block; font-size:.68rem; margin-top:-2px;}
.pr-heat td.city {text-align:left; color:#94A3B8; font-size:.7rem; letter-spacing:.08em; text-transform:uppercase; font-weight:700;
                  padding-top:.6rem; height:auto; background:transparent;}
.pr-heat td.ok1 {background:#DCFCE7;} .pr-heat td.ok2 {background:#BBF7D0;} .pr-heat td.ok3 {background:#86EFAC;}
.pr-heat td.bad {background:#EF4444; color:#fff; box-shadow: 0 2px 6px rgba(239,68,68,.35);}
.pr-heat td.closed {background: #F1F5F9; color:#CBD5E1; font-weight:400;}
.pr-legend {display:flex; gap:1rem; align-items:center; flex-wrap:wrap; font-size:.82rem; color:#475569; margin:.2rem 0 .8rem;}
.pr-legend i {display:inline-block; width:14px; height:14px; border-radius:4px; margin-right:.35rem; vertical-align:-2px;}
.pr-wrap {background:#fff; border:1px solid #E2E8F0; border-radius:1rem; padding: 1rem 1.1rem; overflow-x:auto;}
/* week board */
.pr-week {display:grid; grid-template-columns: repeat(7, minmax(120px, 1fr)); gap:.6rem;}
.pr-day {background:#fff; border:1px solid #E2E8F0; border-radius:.9rem; padding:.6rem; min-height: 120px;}
.pr-day.closed {background: repeating-linear-gradient(45deg, #F8FAFC, #F8FAFC 6px, #F1F5F9 6px, #F1F5F9 12px);}
.pr-day .d {font-weight:800; font-size:.9rem; margin-bottom:.4rem;}
.pr-day .d small {color:#94A3B8; font-weight:600; margin-left:.25rem;}
.pr-slot {border-radius:.6rem; padding:.4rem .45rem; margin-top:.35rem; background:#F8FAFC; border:1px solid #F1F5F9;}
.pr-slot.bad {background:#FEF2F2; border-color:#FECACA;}
.pr-slot .l {font-size:.66rem; font-weight:700; letter-spacing:.07em; color:#94A3B8; text-transform:uppercase; margin-bottom:.25rem;}
.pr-slot.bad .l {color:#DC2626;}
.pr-p {display:block; font-size:.76rem; padding:.16rem .4rem; border-radius:.4rem; margin-top:.18rem; line-height:1.3;}
.pr-p.ph {background:#E6F4F1; color:#115E59;}
.pr-p.cl {background:#EEF2FF; color:#3730A3;}
.pr-p .away {color:#B45309; font-weight:600;}
.pr-p .albo {font-size:.62rem; font-weight:800; color:#0F766E; margin-left:.2rem;}
.pr-none {font-size:.75rem; color:#DC2626; font-weight:700;}
/* chat */
[data-testid="stChatMessage"] {background:#fff; border:1px solid #E2E8F0; border-radius:1rem; padding: .9rem 1rem;}
/* ---------- premium layer ---------- */
.stApp {background:
  radial-gradient(1100px 500px at 85% -120px, rgba(45,212,191,.10), transparent 60%),
  radial-gradient(900px 420px at 20% -160px, rgba(99,102,241,.08), transparent 60%), #F4F6FA;}
h1, h2, h3, .pr-head .t, .pr-hero .h, .pr-sec .t, .pr-kpi .v, .pr-issue-title, .pr-step .t, .pr-brand b {font-family: "Plus Jakarta Sans", Inter, sans-serif !important;}
section[data-testid="stSidebar"] > div:first-child {background: linear-gradient(180deg, #0A1020 0%, #0B1726 60%, #0C2028 100%);}
section[data-testid="stSidebar"] .pr-brand b {color:#F8FAFC;}
section[data-testid="stSidebar"] .pr-brand small {color:#64748B;}
section[data-testid="stSidebar"] .pr-logo {box-shadow: 0 0 0 1px rgba(94,234,212,.35), 0 8px 26px rgba(45,212,191,.35);}
section[data-testid="stSidebar"] .pr-navlabel {color:#475569;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover {background: rgba(148,163,184,.08);}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p {color: #94A3B8;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p span[role="img"] {color: #64748B;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {
  background: linear-gradient(90deg, rgba(45,212,191,.18), rgba(99,102,241,.10)); box-shadow: inset 2px 0 0 #2DD4BF;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p,
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p span[role="img"] {color: #F8FAFC; font-weight: 700;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p span[role="img"] {color:#5EEAD4;}
section[data-testid="stSidebar"] .pr-status {color:#94A3B8;}
section[data-testid="stSidebar"] code {background: rgba(148,163,184,.12); color:#5EEAD4;}
section[data-testid="stSidebar"] .pr-blocking {background: rgba(239,68,68,.16); color:#FCA5A5;}
section[data-testid="stSidebar"] .pr-warning {background: rgba(245,158,11,.16); color:#FCD34D;}
section[data-testid="stSidebar"] .pr-ok {background: rgba(34,197,94,.16); color:#86EFAC;}
section[data-testid="stSidebar"] .stButton button {background: rgba(148,163,184,.08); border-color: rgba(148,163,184,.2); color:#E2E8F0;}
section[data-testid="stSidebar"] .stButton button:hover {border-color:#2DD4BF; color:#5EEAD4;}
section[data-testid="stSidebar"] [data-testid="stExpander"] details {background: rgba(148,163,184,.06); border-color: rgba(148,163,184,.18);}
/* page banner */
.pr-head {position:relative; overflow:hidden; background: linear-gradient(120deg, var(--bg) 0%, #FFFFFF 62%); border:1px solid #E6EAF0;
  border-radius: 22px; padding: 1.35rem 1.6rem; box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 18px 40px -28px rgba(15,23,42,.25);}
.pr-head .pr-ico {width:58px; height:58px; border-radius:16px; color:#fff !important; background: linear-gradient(135deg, var(--c) 0%, var(--c2) 100%) !important;
  box-shadow: 0 10px 24px -8px var(--c);}
.pr-head .t {font-size: 2rem;}
.pr-head .s {max-width: calc(100% - 150px) !important;}
button[data-testid="stBaseButton-primary"]:disabled {opacity: .42; filter: grayscale(.5); box-shadow: none;}
.pr-head .deco {position:absolute; right: 18px; top: 50%; transform: translateY(-50%); font-size: 130px; color: var(--c); opacity: .07;}
/* cards */
.st-key-card, [class*="st-key-card-"], [class*="st-key-issue-"], [class*="st-key-rule-"], .pr-kpi, .pr-wrap, .pr-day {
  border-radius: 20px !important; transition: transform .18s ease, box-shadow .18s ease;
  box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 14px 34px -26px rgba(15,23,42,.35) !important;}
[class*="st-key-card-"]:hover, [class*="st-key-issue-"]:hover, [class*="st-key-rule-"]:hover, .pr-kpi:hover {
  transform: translateY(-2px); box-shadow: 0 2px 4px rgba(15,23,42,.05), 0 22px 44px -24px rgba(15,23,42,.38) !important;}
.pr-kpi {position:relative; overflow:hidden;}
.pr-kpi::before {content:""; position:absolute; inset:0 0 auto 0; height:3px; background: var(--k, #0F766E);}
.pr-kpi .v {font-size: 2.1rem;}
.pr-kpi .top .msr {border-radius: 11px; padding: 7px;}
/* buttons */
button[data-testid="stBaseButton-primary"] {background: linear-gradient(135deg, #0F766E 0%, #14B8A6 100%) !important; border: 0 !important;
  box-shadow: 0 10px 22px -10px rgba(15,118,110,.7); color:#fff !important;}
button[data-testid="stBaseButton-primary"]:hover {filter: brightness(1.06); box-shadow: 0 14px 26px -10px rgba(15,118,110,.8);}
button[data-testid="stBaseButton-secondary"] {background:#fff; border-color:#E2E8F0;}
button[data-testid="stBaseButton-secondary"]:hover {border-color:#14B8A6; color:#0F766E;}
/* hero */
.pr-hero {border-radius: 28px; padding: 2.8rem 2.8rem 2.6rem;
  background: radial-gradient(700px 320px at 85% 20%, rgba(45,212,191,.35), transparent 65%),
              radial-gradient(600px 300px at 100% 100%, rgba(99,102,241,.35), transparent 60%),
              linear-gradient(125deg, #07131F 0%, #0B2A33 45%, #0F5F5A 100%);
  box-shadow: 0 30px 60px -30px rgba(7,19,31,.65);}
.pr-hero .h {font-size: 2.6rem; max-width: 640px; background: linear-gradient(90deg, #FFFFFF 0%, #CCFBF1 100%); -webkit-background-clip: text; background-clip: text; color: transparent;}
.pr-hero .p {max-width: 600px;}
.pr-hero {display:grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 1.5rem; align-items:center;}
.pr-hero svg.art {width: 100%; height: auto; position: static; opacity: 1; transform: none;}
@media (max-width: 1200px) {.pr-hero {grid-template-columns: 1fr;} .pr-hero svg.art {display:none;}}
/* heatmap palette */
.pr-heat td.ok1 {background:#E6FFFA; color:#115E59;} .pr-heat td.ok2 {background:#B2F5EA; color:#134E4A;} .pr-heat td.ok3 {background:#5EEAD4; color:#134E4A;}
.pr-heat td.bad {background: linear-gradient(135deg, #F87171, #DC2626); color:#fff; box-shadow: 0 4px 10px -2px rgba(220,38,38,.45);}
.pr-p.ph {background:#E6FFFA; color:#115E59;}
</style>
""", unsafe_allow_html=True)

PAGES = ["Home", "Assistant", "Problems", "Schedule", "Graph explorer", "Rules"]
NAV_ICONS = {"Home": "home", "Assistant": "forum", "Problems": "report", "Schedule": "calendar_month",
             "Graph explorer": "hub", "Rules": "gavel"}
EXAMPLES = [
    ("event_note", "Plan the month", "Plan January and tell me which problems are left."),
    ("help", "Explain a gap", "Why is Farmacia Borgo Roma uncovered on the afternoon of January 15? Can someone come from Milan?"),
    ("sick", "Report sick leave", "Laura Longo is on sick leave from January 10 to 12. Replan those days."),
    ("build", "Fix what can be fixed", "Fix the blocking problems that can be fixed, and tell me what is left for me to decide."),
]
HERO_ART = '<svg class="art" viewBox="0 0 420 300" xmlns="http://www.w3.org/2000/svg"><defs><filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter><linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="#5EEAD4" stop-opacity=".55"/><stop offset="1" stop-color="#A5B4FC" stop-opacity=".35"/></linearGradient></defs><line x1="90" y1="150" x2="210" y2="60" stroke="url(#ln)" stroke-width="1.6"/><line x1="90" y1="150" x2="300" y2="170" stroke="url(#ln)" stroke-width="1.6"/><line x1="210" y1="60" x2="300" y2="170" stroke="url(#ln)" stroke-width="1.6"/><line x1="215" y1="250" x2="300" y2="170" stroke="url(#ln)" stroke-width="1.6"/><line x1="215" y1="250" x2="330" y2="60" stroke="url(#ln)" stroke-width="1.6"/><line x1="215" y1="250" x2="90" y2="150" stroke="url(#ln)" stroke-width="1.6"/><line x1="210" y1="60" x2="60" y2="45" stroke="url(#ln)" stroke-width="1.6"/><line x1="300" y1="170" x2="360" y2="255" stroke="url(#ln)" stroke-width="1.6"/><line x1="90" y1="150" x2="70" y2="255" stroke="url(#ln)" stroke-width="1.6"/><line x1="300" y1="170" x2="70" y2="255" stroke="url(#ln)" stroke-width="1.6"/><line x1="215" y1="250" x2="210" y2="60" stroke="url(#ln)" stroke-width="1.6"/><circle cx="210" cy="60" r="15" fill="#34D399" fill-opacity=".18" stroke="#34D399" stroke-width="1.5" filter="url(#glow)"/><circle cx="210" cy="60" r="5" fill="#34D399"/><text x="210" y="91" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Pharmacy</text><circle cx="90" cy="150" r="15" fill="#60A5FA" fill-opacity=".18" stroke="#60A5FA" stroke-width="1.5" filter="url(#glow)"/><circle cx="90" cy="150" r="5" fill="#60A5FA"/><text x="90" y="181" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Employee</text><circle cx="300" cy="170" r="15" fill="#FBBF24" fill-opacity=".18" stroke="#FBBF24" stroke-width="1.5" filter="url(#glow)"/><circle cx="300" cy="170" r="5" fill="#FBBF24"/><text x="300" y="201" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Shift</text><circle cx="330" cy="60" r="15" fill="#C084FC" fill-opacity=".18" stroke="#C084FC" stroke-width="1.5" filter="url(#glow)"/><circle cx="330" cy="60" r="5" fill="#C084FC"/><text x="330" y="91" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Rule</text><circle cx="215" cy="250" r="15" fill="#F87171" fill-opacity=".18" stroke="#F87171" stroke-width="1.5" filter="url(#glow)"/><circle cx="215" cy="250" r="5" fill="#F87171"/><text x="215" y="281" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Issue</text><circle cx="60" cy="45" r="15" fill="#2DD4BF" fill-opacity=".18" stroke="#2DD4BF" stroke-width="1.5" filter="url(#glow)"/><circle cx="60" cy="45" r="5" fill="#2DD4BF"/><text x="60" y="76" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Region</text><circle cx="360" cy="255" r="15" fill="#FCD34D" fill-opacity=".18" stroke="#FCD34D" stroke-width="1.5" filter="url(#glow)"/><circle cx="360" cy="255" r="5" fill="#FCD34D"/><text x="360" y="286" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Day</text><circle cx="70" cy="255" r="15" fill="#818CF8" fill-opacity=".18" stroke="#818CF8" stroke-width="1.5" filter="url(#glow)"/><circle cx="70" cy="255" r="5" fill="#818CF8"/><text x="70" y="286" text-anchor="middle" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="#CBD5E1">Role</text></svg>'
TOOL_LABELS = {
    "query_graph": "querying the graph", "generate_plan": "generating the plan", "list_issues": "listing problems",
    "find_substitutes": "looking for substitutes", "assign": "assigning a shift", "unassign": "removing a shift",
    "record_absence": "recording an absence", "record_strike": "recording a strike",
    "repair_plan": "replanning the affected days", "explain_assignment": "tracing why",
}

if not DEFAULT_DB.exists():
    import seed
    seed.build(DEFAULT_DB)
    planner.generate_plan(DEFAULT_DB, "Initial plan")

st.session_state.setdefault("page", "Home")
st.session_state.setdefault("chat", [])
st.session_state.setdefault("graph_mode", "ontology")


def q(cypher, params=None):
    with connect(DEFAULT_DB, read_only=True) as c:
        return rows(c, cypher, params or {})


def go(page, prompt=None, **state):
    """Button callback: switch page, optionally queue a prompt for the assistant or set a graph focus."""
    st.session_state.page = page
    if prompt:
        st.session_state.pending_prompt = prompt
    for k, v in state.items():
        st.session_state[k] = v


def esc(x):
    return html.escape(str(x if x is not None else ""))


def badge(text, kind, icon=None):
    ic = f'<span class="msr" style="font-size:15px">{icon}</span>' if icon else ""
    return f'<span class="pr-badge pr-{kind}">{ic}{esc(text)}</span>'


def icon(name, size=None):
    style = ' style="font-size:%spx"' % size if size else ""
    return f'<span class="msr"{style}>{name}</span>'


GRADS = {"#2563EB": "#60A5FA", "#DC2626": "#FB7185", "#B45309": "#F59E0B", "#7C3AED": "#A78BFA", "#7E22CE": "#C084FC",
         "#0F766E": "#2DD4BF"}


def header(ic, title, subtitle, color="#0F766E", bg="#E6F4F1"):
    st.markdown(f'<div class="pr-head" style="--c:{color};--c2:{GRADS.get(color, color)};--bg:{bg}">'
                f'<div class="pr-ico">{icon(ic)}</div>'
                f'<div><div class="t">{esc(title)}</div><div class="s">{subtitle}</div></div>'
                f'<span class="msr deco">{ic}</span></div>', unsafe_allow_html=True)


def section(title, subtitle=""):
    st.markdown(f'<div class="pr-sec"><div><div class="t">{esc(title)}</div>'
                f'{f"<div class=s>{subtitle}</div>" if subtitle else ""}</div></div>', unsafe_allow_html=True)


def has_key():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def day_label(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')} {d.day}"


def short(name):
    return (name or "").replace("Farmacia ", "")


# ====================================================================== sidebar
plans = q("MATCH (p:PlanVersion) RETURN p.id AS id, p.note AS note, p.seq AS seq ORDER BY p.seq DESC")
blocking = warnings = 0
with st.sidebar:
    st.markdown('<div class="pr-brand"><div class="pr-logo">' + icon("local_pharmacy") + '</div>'
                '<div><b>PharmaRoster</b><small>Farmacie Riunite · Jan 2027</small></div></div>'
                '<div class="pr-navlabel">Navigate</div>', unsafe_allow_html=True)
    st.radio("Go to", PAGES, key="page", format_func=lambda p: f":material/{NAV_ICONS[p]}:  {p}",
             label_visibility="collapsed")
    st.markdown('<div class="pr-navlabel" style="margin-top:1.2rem">Plan</div>', unsafe_allow_html=True)
    if plans:
        plan = st.selectbox("Plan version", [p["id"] for p in plans], label_visibility="collapsed",
                            format_func=lambda x: next(f"{p['id']} · {p['note']}" for p in plans if p["id"] == x),
                            help="Every change creates a new version, so nothing is lost. The latest is shown first.")
        counts = {r["s"]: r["n"] for r in q("MATCH (i:Issue {plan: $p}) RETURN i.severity AS s, count(*) AS n",
                                            {"p": plan})}
        blocking, warnings = counts.get("blocking", 0), counts.get("warning", 0)
        st.markdown(badge(f"{blocking} blocking", "blocking" if blocking else "ok", "error" if blocking else "check")
                    + badge(f"{warnings} warning{'s' if warnings != 1 else ''}", "warning" if warnings else "ok"),
                    unsafe_allow_html=True)
        if plan != plans[0]["id"]:
            st.caption("You are viewing an older version.")
    else:
        plan = None
        st.warning("No plan yet.")
    st.button("Generate a new plan", icon=":material/autorenew:",
              on_click=lambda: planner.generate_plan(DEFAULT_DB, "Generated from the app"),
              width="stretch", help="Runs the solver from scratch and validates the result.")
    st.markdown('<div class="pr-navlabel" style="margin-top:1.2rem">System</div>'
                f'<div class="pr-status"><span class="pr-dot" style="background:{"#22C55E" if has_key() else "#CBD5E1"}">'
                f'</span>{"Assistant ready" if has_key() else "Assistant offline (no API key)"}</div>'
                '<div class="pr-status"><span class="pr-dot" style="background:#14B8A6"></span>'
                f'Relate store: <code>data/{DEFAULT_DB.name}</code></div>', unsafe_allow_html=True)
    with st.expander("Reset demo data", icon=":material/restart_alt:"):
        st.caption("Rebuilds the synthetic chain and the first plan. Plan versions and recorded absences are lost.")
        if st.button("Reset"):
            import seed
            seed.build(DEFAULT_DB)
            planner.generate_plan(DEFAULT_DB, "Initial plan")
            for k in ("agent", "chat", "pending_prompt"):
                st.session_state.pop(k, None)
            st.rerun()


# ====================================================================== home
def page_home():
    stats = q("""MATCH (p:Pharmacy) WITH count(p) AS ph
                 MATCH (e:Employee) WITH ph, count(e) AS emp
                 MATCH (s:Shift) RETURN ph, emp, count(s) AS shifts""")[0]
    graph = q("""MATCH (n) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS rels""")[0]
    clean = q("""MATCH (s:Shift) WHERE NOT EXISTS { MATCH (i:Issue {plan: $p})-[:ABOUT]->(s) }
                 RETURN count(s) AS n""", {"p": plan})[0]["n"] if plan else 0
    st.markdown(f"""
<div class="pr-hero"><div class="txt">
  <span class="k">{icon("hub", 16)} Built on Relate, the embedded graph database</span>
  <div class="h">Monthly staff planning, explained by the graph.</div>
  <div class="p">PharmaRoster plans the shifts of 12 pharmacies, checks them against legal and company rules,
  and tells you what is wrong and why. Stores, people, absences, strikes, rules and the plan itself live in
  one Relate file, and an AI assistant reasons on it.</div>
  <div class="chips">
    <span class="chip">{icon("verified_user")} A registered pharmacist always on duty</span>
    <span class="chip">{icon("near_me")} Moves only to nearby stores, same region</span>
    <span class="chip">{icon("beach_access")} Holidays, sick leave and strikes</span>
  </div></div>
  {HERO_ART}
</div>""", unsafe_allow_html=True)

    def kpi(ic, label, value, note, color, bg):
        return (f'<div class="pr-kpi" style="--k:linear-gradient(90deg,{color},{bg})"><div class="top">{esc(label)}<span class="msr" style="color:{color};background:{bg}">'
                f'{ic}</span></div><div class="v">{value}</div><div class="n">{note}</div></div>')
    ok_share = f"{clean / stats['shifts']:.1%}" if plan else "–"
    st.markdown('<div class="pr-kpis">'
                + kpi("storefront", "Pharmacies", stats["ph"], "Milan, Monza, Verona", "#0F766E", "#E6F4F1")
                + kpi("groups", "Staff", stats["emp"], "pharmacists and clerks", "#2563EB", "#DBEAFE")
                + kpi("schedule", "Shifts in January", stats["shifts"], "morning and afternoon", "#B45309", "#FEF3C7")
                + kpi("task_alt", "Shifts OK", ok_share, "no problem on them", "#15803D", "#DCFCE7")
                + kpi("error", "Blocking problems", blocking if plan else "–",
                      f"{warnings} warning{'s' if warnings != 1 else ''}", "#DC2626", "#FEE2E2")
                + '</div>', unsafe_allow_html=True)

    section("How to use it", "Three steps. You can start anywhere.")
    steps = [
        ("1", "Review the plan", "A plan for January is ready. See who works where and when, and spot the red days.",
         "Open the schedule", "Schedule", ":material/calendar_month:"),
        ("2", "Check the problems", "Each problem is linked to the rule it breaks. See who could cover it, "
         "or open it in the graph.", "See the problems", "Problems", ":material/report:"),
        ("3", "Ask the assistant", "Report sick leave or a strike, ask why something happens, or ask it to fix the plan.",
         "Talk to the assistant", "Assistant", ":material/forum:"),
    ]
    for col, (n, title, text, cta, target, ic) in zip(st.columns(3), steps):
        with col.container(key=f"card-step-{n}"):
            st.markdown(f'<div class="pr-step"><div class="n">{n}</div><div class="t">{title}</div></div>'
                        f'<div class="pr-text">{text}</div>', unsafe_allow_html=True)
            st.button(cta, key=f"home-{target}", on_click=go, args=(target,), width="stretch", icon=ic,
                      type="primary" if n == "3" else "secondary")

    section("What the graph knows",
            f"The ontology of the Relate store: {graph['nodes']:,} nodes and {graph['rels']:,} relationships. "
            "Click a card to open its instances, then an instance to see its connections.")
    st.iframe(ontology.render(plan, height=660), height=670)


# ====================================================================== assistant
def run_agent(prompt):
    from pharmaroster.agent import Agent
    if "agent" not in st.session_state:
        st.session_state.agent = Agent(DEFAULT_DB)
    before = planner.latest_plan(DEFAULT_DB)
    st.session_state.chat.append({"role": "user", "text": prompt})
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(prompt)
    trace = []
    with st.chat_message("assistant", avatar=":material/local_pharmacy:"):
        with st.status("Reading the graph...", expanded=True) as status:
            def on_tool(name, inp, out):
                trace.append((name, str(inp), out))
                status.write(f"`{name}` {TOOL_LABELS.get(name, '')}")
            st.session_state.agent.on_tool = on_tool
            try:
                answer = st.session_state.agent.ask(prompt)
            except Exception as e:  # show API problems in plain words
                answer = f"I could not reach the model: {type(e).__name__}: {e}"
            status.update(label=f"Done · {len(trace)} graph tool call(s)", state="complete", expanded=False)
    after = planner.latest_plan(DEFAULT_DB)
    st.session_state.chat.append({"role": "assistant", "text": answer, "tools": trace,
                                  "new_plan": after if after != before else None})
    st.rerun()


def page_assistant():
    header("forum", "Assistant", "Ask in plain language. The assistant reads and changes the Relate graph through "
           "tools, and every change becomes a new plan version you can compare or go back to.", "#2563EB", "#DBEAFE")
    if not has_key():
        with st.container(key="card-key"):
            st.markdown(f'<div class="pr-step"><div class="n" style="background:#FEF3C7;color:#B45309">{icon("key")}</div>'
                        '<div class="t">Connect the assistant</div></div><div class="pr-text">The assistant needs an '
                        'Anthropic API key. Put it in <code>.env</code> after <code>ANTHROPIC_API_KEY=</code> and '
                        'restart, or paste it below for this session only. Everything else works without it.</div>',
                        unsafe_allow_html=True)
            key = st.text_input("API key", type="password", placeholder="sk-ant-...", label_visibility="collapsed")
            if key:
                os.environ["ANTHROPIC_API_KEY"] = key
                st.rerun()

    for i, msg in enumerate(st.session_state.chat):
        with st.chat_message(msg["role"], avatar=":material/person:" if msg["role"] == "user"
                             else ":material/local_pharmacy:"):
            st.markdown(msg["text"])
            if msg.get("tools"):
                with st.expander(f"How I got this · {len(msg['tools'])} graph tool call(s)", icon=":material/hub:"):
                    for name, inp, out in msg["tools"]:
                        st.markdown(f"**{name}** `{inp[:300]}`")
                        st.code(out[:1500], language="json")
            if msg.get("new_plan"):
                st.success(f"The plan was updated: version {msg['new_plan']} is now the latest.",
                           icon=":material/check_circle:")
                st.button("See the problems left", key=f"np{i}", on_click=go, args=("Problems",))

    section("Try one of these" if not st.session_state.chat else "More ideas")
    for col, (ic, title, text) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        with col.container(key=f"card-ex-{ic}"):
            st.markdown(f'<div class="pr-step"><div class="n" style="background:#DBEAFE;color:#2563EB">{icon(ic, 20)}</div>'
                        f'<div class="t">{title}</div></div><div class="pr-text" style="min-height:6.4rem">“{esc(text)}”</div>',
                        unsafe_allow_html=True)
            st.button("Ask this", key=f"ex-{title}", on_click=go, args=("Assistant", text), width="stretch",
                      disabled=not has_key(), icon=":material/send:")

    typed = st.chat_input("Ask about the plan, report an absence, or ask for a fix", disabled=not has_key())
    prompt = typed or st.session_state.pop("pending_prompt", None)
    if prompt and has_key():
        run_agent(prompt)


# ====================================================================== problems
def page_problems():
    header("report", "Problems", "Each problem comes from a rule stored in the graph. Blocking problems make the plan "
           "illegal or impossible to run; warnings are preferences worth a look.", "#DC2626", "#FEE2E2")
    if not plan:
        st.info("Generate a plan first.")
        return
    issues = q("""MATCH (i:Issue {plan: $p})-[:VIOLATES]->(r:Rule)
                  OPTIONAL MATCH (i)-[:ABOUT]->(s:Shift)<-[:HAS_SHIFT]-(ph:Pharmacy)
                  OPTIONAL MATCH (i)-[:ABOUT]->(e:Employee)
                  RETURN i.id AS id, i.severity AS severity, i.msg AS msg, r.code AS rule, r.title AS title,
                         r.text AS text, r.source AS source, s.id AS shift, s.date AS date, s.slot AS slot,
                         ph.name AS pharmacy, collect(DISTINCT e.name) AS people
                  ORDER BY i.severity, i.id""", {"p": plan})
    if not issues:
        st.success("No problems: this plan follows every rule.", icon=":material/verified:")
        return
    nb = sum(i["severity"] == "blocking" for i in issues)
    st.markdown(f'<div class="pr-summary"><div><b style="color:#DC2626">{nb}</b>blocking</div>'
                f'<div><b style="color:#B45309">{len(issues) - nb}</b>warning{"s" if len(issues) - nb != 1 else ""}</div>'
                f'<div><b>{plan}</b>plan version</div></div>', unsafe_allow_html=True)
    flt = st.segmented_control("Show", ["All", "Blocking", "Warnings"], default="All", label_visibility="collapsed")
    if flt == "Blocking":
        issues = [i for i in issues if i["severity"] == "blocking"]
    elif flt == "Warnings":
        issues = [i for i in issues if i["severity"] == "warning"]

    for it in issues:
        with st.container(key=f"issue-{it['severity']}-{it['id']}"):
            left, right = st.columns([3, 1.35], gap="large", vertical_alignment="center")
            with left:
                meta = []
                if it["pharmacy"]:
                    meta.append(f'<span>{icon("storefront")}{esc(short(it["pharmacy"]))}</span>')
                if it["date"]:
                    meta.append(f'<span>{icon("event")}{esc(day_label(it["date"]))} Jan · {esc(it["slot"])}</span>')
                for p in it["people"] or []:
                    meta.append(f'<span>{icon("person")}{esc(p)}</span>')
                st.markdown(badge(it["severity"].upper(), it["severity"], "error" if it["severity"] == "blocking"
                                  else "warning") + badge(it["title"], "rule", "gavel")
                            + f'<div class="pr-issue-title">{esc(it["msg"])}</div>'
                            + f'<div class="pr-meta">{"".join(meta)}</div>'
                            + f'<div class="pr-why">{esc(it["text"])} <i>Source: {esc(it["source"])}</i></div>',
                            unsafe_allow_html=True)
            with right:
                if it["shift"]:
                    with st.popover("Who could cover it?", width="stretch", icon=":material/person_search:"):
                        sub = planner.find_substitutes(it["shift"], plan, "Pharmacist", True, DEFAULT_DB)
                        st.markdown(f"**{sub['pharmacy']}, {day_label(sub['date'])} Jan ({sub['slot']})**  \n"
                                    "Registered pharmacists from this store or nearby stores in the same region.")
                        if sub["candidates"]:
                            st.dataframe(pd.DataFrame(sub["candidates"])[["name", "home", "km", "week_hours"]],
                                         hide_index=True)
                        else:
                            st.markdown(":red[**Nobody nearby is free.**]")
                        if sub["excluded_nearby"]:
                            st.markdown("Nearby but not available:")
                            st.dataframe(pd.DataFrame(sub["excluded_nearby"])[["name", "home", "km", "reason"]],
                                         hide_index=True)
                        if sub["not_reachable_stores"]:
                            st.caption("Not reachable (too far or another region): "
                                       + ", ".join(sub["not_reachable_stores"]))
                st.button("Show in graph", key=f"g-{it['id']}", on_click=go, width="stretch", icon=":material/hub:",
                          args=("Graph explorer",),
                          kwargs={"graph_mode": "ontology",
                                  "graph_focus": ontology.find_element("Issue", "id", it["id"], DEFAULT_DB)})
                st.button("Ask the assistant", key=f"ask-{it['id']}", on_click=go, width="stretch",
                          icon=":material/forum:", type="primary",
                          args=("Assistant", f"Explain this problem and fix it if you can: {it['msg']}"),
                          disabled=not has_key(), help=None if has_key() else "Needs an API key")


# ====================================================================== schedule
def heatmap(plan):
    cov = q("""MATCH (c:City)<-[:IN]-(p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
               OPTIONAL MATCH (e:Employee)-[:ASSIGNED {plan: $plan}]->(s)
               OPTIONAL MATCH (i:Issue {plan: $plan})-[:ABOUT]->(s)
               RETURN c.name AS city, p.id AS pid, p.name AS pharmacy, s.date AS date,
                      count(DISTINCT e) AS people, count(DISTINCT i) AS problems""", {"plan": plan})
    df = pd.DataFrame(cov)
    days = sorted(df["date"].unique())
    agg = df.groupby(["city", "pharmacy", "date"]).agg(people=("people", "sum"), problems=("problems", "sum"))
    head = "".join(
        f'<th class="{"we" if date.fromisoformat(d).weekday() == 6 else ""}">{date.fromisoformat(d).strftime("%a")[:2]}'
        f'<br>{date.fromisoformat(d).day}</th>' for d in days)
    out = [f'<table class="pr-heat"><colgroup><col class="namecol">{"<col>" * len(days)}</colgroup><tr><th></th>{head}</tr>']
    for city in sorted(df["city"].unique()):
        out.append(f'<tr><td class="city" colspan="{len(days) + 1}">{esc(city)}</td></tr>')
        for ph in sorted(df[df["city"] == city]["pharmacy"].unique()):
            cells = []
            for d in days:
                if (city, ph, d) not in agg.index:
                    cells.append(f'<td class="closed" title="{esc(short(ph))}, {day_label(d)}: closed">–</td>')
                    continue
                r = agg.loc[(city, ph, d)]
                n, bad = int(r["people"]), int(r["problems"])
                cls = "bad" if bad else ("ok3" if n >= 5 else "ok2" if n >= 4 else "ok1")
                tip = f"{short(ph)}, {day_label(d)} Jan: {n} people on duty" + (f", {bad} problem(s)" if bad else "")
                cells.append(f'<td class="{cls}" title="{esc(tip)}">{"!" if bad else n}</td>')
            out.append(f'<tr><td class="name">{esc(short(ph))}</td>{"".join(cells)}</tr>')
    out.append("</table>")
    return "".join(out)


def page_schedule():
    header("calendar_month", "Schedule", "Who works where and when in January. Red cells have a problem; "
           "hover a cell for details.", "#B45309", "#FEF3C7")
    if not plan:
        st.info("Generate a plan first.")
        return
    tab_chain, tab_store, tab_person = st.tabs([":material/grid_view: Whole chain", ":material/storefront: One pharmacy",
                                                ":material/person: One person"])

    with tab_chain:
        st.markdown('<div class="pr-legend"><span><i style="background:#BBF7D0"></i>people on duty, no problems</span>'
                    '<span><i style="background:#EF4444"></i>has a problem</span>'
                    '<span><i style="background:#F1F5F9;border:1px solid #E2E8F0"></i>closed (Sunday or holiday rota)</span>'
                    '<span><i style="background:#86EFAC"></i>5 or more people</span></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="pr-wrap">{heatmap(plan)}</div>', unsafe_allow_html=True)
        st.caption("Numbers are people on duty that day (morning and afternoon). Open Problems to fix a red day.")

    with tab_store:
        stores = q("""MATCH (p:Pharmacy)-[:IN]->(c:City) RETURN p.id AS id, p.name AS name, c.name AS city
                      ORDER BY c.name, p.name""")
        c1, c2 = st.columns([2, 3], gap="large")
        default = next((i for i, s in enumerate(stores) if s["id"] == "VR-SZE"), 0)
        sid = c1.selectbox("Pharmacy", [s["id"] for s in stores], index=default,
                           format_func=lambda x: next(f"{s['name']} ({s['city']})" for s in stores if s["id"] == x))
        wk = {r["w"]: (r["a"], r["b"]) for r in q("MATCH (s:Shift) RETURN s.week AS w, min(s.date) AS a, max(s.date) AS b")}
        order = sorted(wk, key=lambda w: wk[w][0])
        label = lambda w: f"{date.fromisoformat(wk[w][0]).day}–{date.fromisoformat(wk[w][1]).day} Jan"
        focus_week = next((w for w in order if wk[w][0] <= "2027-01-15" <= wk[w][1]), order[0])
        week = c2.select_slider("Week", options=order, value=focus_week, format_func=label)
        store_name = next(s["name"] for s in stores if s["id"] == sid)
        detail = q("""MATCH (p:Pharmacy {id: $p})-[:HAS_SHIFT]->(s:Shift) WHERE s.week = $w
                      OPTIONAL MATCH (e:Employee)-[:ASSIGNED {plan: $plan}]->(s)
                      OPTIONAL MATCH (e)-[h:HAS_ROLE]->(r:Role)
                      OPTIONAL MATCH (e)-[:HOME_STORE]->(home:Pharmacy)
                      OPTIONAL MATCH (i:Issue {plan: $plan})-[:ABOUT]->(s)
                      RETURN s.date AS date, s.slot AS slot, r.name AS role, e.name AS name,
                             h.registered AS reg, home.name AS home, count(i) AS problems
                      ORDER BY date, slot DESC""", {"p": sid, "plan": plan, "w": week})
        week_days = [r["date"] for r in q("MATCH (s:Shift) WHERE s.week = $w RETURN DISTINCT s.date AS date", {"w": week})]
        by = {}
        for r in detail:
            by.setdefault(r["date"], {}).setdefault(r["slot"], {"people": [], "bad": False})
            slot = by[r["date"]][r["slot"]]
            slot["bad"] = slot["bad"] or r["problems"] > 0
            if r["name"]:
                slot["people"].append(r)
        all_days = sorted(set(by) | set(week_days))
        if not all_days:
            st.info("This pharmacy has no shifts that week.")
        else:
            cards = []
            for d in all_days:
                dd = date.fromisoformat(d)
                if d not in by:
                    cards.append(f'<div class="pr-day closed"><div class="d">{dd.strftime("%a")}<small>{dd.day} Jan</small>'
                                 f'</div><div class="pr-text" style="min-height:0">Closed</div></div>')
                    continue
                slots = []
                for sl in ("morning", "afternoon"):
                    if sl not in by[d]:
                        continue
                    s = by[d][sl]
                    ppl = sorted(s["people"], key=lambda r: (r["role"] != "Pharmacist", r["name"]))
                    chips = "".join(
                        f'<span class="pr-p {"ph" if r["role"] == "Pharmacist" else "cl"}">{esc(r["name"])}'
                        + ('<span class="albo">ALBO</span>' if r["reg"] and r["role"] == "Pharmacist" else "")
                        + (f'<br><span class="away">from {esc(short(r["home"]))}</span>'
                           if r["home"] and r["home"] != store_name else "") + '</span>' for r in ppl)
                    if not any(r["role"] == "Pharmacist" and r["reg"] for r in ppl):
                        chips += '<div class="pr-none">No registered pharmacist</div>'
                    slots.append(f'<div class="pr-slot{" bad" if s["bad"] else ""}"><div class="l">{sl}</div>{chips}</div>')
                cards.append(f'<div class="pr-day"><div class="d">{dd.strftime("%a")}<small>{dd.day} Jan</small></div>'
                             f'{"".join(slots)}</div>')
            st.markdown('<div class="pr-legend"><span><i style="background:#E6F4F1"></i>pharmacist</span>'
                        '<span><i style="background:#EEF2FF"></i>clerk</span><span><b style="color:#0F766E">ALBO</b> '
                        'registered with the Order</span><span><b style="color:#B45309">from ...</b> sent from a nearby store</span>'
                        '</div><div class="pr-week">' + "".join(cards) + '</div>', unsafe_allow_html=True)

    with tab_person:
        people = q("""MATCH (e:Employee)-[:HAS_ROLE]->(r:Role), (e)-[:HOME_STORE]->(p:Pharmacy)
                      RETURN e.id AS id, e.name AS name, r.name AS role, p.name AS home ORDER BY e.name""")
        eid = st.selectbox("Person", [p["id"] for p in people],
                           format_func=lambda x: next(f"{p['name']} · {p['role']} · {p['home']}"
                                                      for p in people if p["id"] == x))
        shifts = q("""MATCH (e:Employee {id: $e})-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
                      RETURN s.week AS week, s.date AS date, s.slot AS slot, p.name AS pharmacy, s.hours AS hours,
                             a.source AS planned_by ORDER BY date""", {"e": eid, "plan": plan})
        info = q("""MATCH (e:Employee {id: $e}) OPTIONAL MATCH (e)-[:HAS_ABSENCE]->(a:Absence)
                    RETURN e.weekly_hours AS cap, collect(a.type + ' ' + a.start + ' to ' + a.end) AS absences""",
                 {"e": eid})[0]
        st.markdown('<div class="pr-kpis" style="grid-template-columns:repeat(3,1fr)">'
                    f'<div class="pr-kpi"><div class="top">Shifts in January{icon("schedule")}</div><div class="v">{len(shifts)}</div></div>'
                    f'<div class="pr-kpi"><div class="top">Contract{icon("badge")}</div><div class="v">{info["cap"]} h</div>'
                    '<div class="n">per week</div></div>'
                    f'<div class="pr-kpi"><div class="top">Absences{icon("beach_access")}</div><div class="v">{len(info["absences"])}</div>'
                    f'<div class="n">{esc("; ".join(info["absences"])) or "none"}</div></div></div>', unsafe_allow_html=True)
        if shifts:
            sd = pd.DataFrame(shifts)
            weekly = sd.groupby("week").agg(hours=("hours", "sum"), a=("date", "min"), b=("date", "max")).reset_index()
            weekly = weekly.sort_values("a")
            bounds = {r["w"]: (r["a"], r["b"]) for r in q("MATCH (s:Shift) RETURN s.week AS w, min(s.date) AS a, max(s.date) AS b")}
            weekly["week"] = [f"{date.fromisoformat(bounds[w][0]).day}–{date.fromisoformat(bounds[w][1]).day} Jan" for w in weekly["week"]]
            c1, c2 = st.columns([2, 3], gap="large")
            with c1:
                st.markdown("**Hours per week**")
                st.bar_chart(weekly, x="week", y="hours", height=260, color="#0F766E", sort=False, x_label="", y_label="hours")
            with c2:
                sd["date"] = sd["date"].map(day_label)
                st.markdown("**Shifts**")
                st.dataframe(sd.drop(columns=["week", "hours"]), hide_index=True, width="stretch", height=260)


# ====================================================================== graph explorer
def page_graph():
    header("hub", "Graph explorer", "The Relate graph the assistant reasons on. Start from the ontology, open an entity "
           "type to see its instances, then follow the relationships of any instance.", "#7C3AED", "#EDE9FE")
    modes = {"ontology": ":material/account_tree: Ontology explorer", "cypher": ":material/terminal: Your own Cypher"}
    if st.session_state.get("graph_mode") not in modes:
        st.session_state.graph_mode = "ontology"
    mode = st.segmented_control("View", list(modes), format_func=modes.get, key="graph_mode",
                                label_visibility="collapsed") or "ontology"
    params = {"plan": plan}

    if mode == "ontology":
        focus = st.session_state.pop("graph_focus", None)
        st.iframe(ontology.render(plan, focus=focus, height=720), height=730)
        return

    st.caption("Read-only. Return nodes, relationships or paths to draw them; anything else is shown as a table. "
               "$plan is set to the plan version selected in the sidebar.")
    cypher = st.text_area("Cypher", height=120, value=(
        "MATCH strike = (e:Employee)-[:JOINS]->(:Strike)-[:AFFECTS]->(:Region)\n"
        "MATCH home = (e)-[:HOME_STORE]->(:Pharmacy)\nRETURN strike, home"))
    if not st.button("Run", type="primary", icon=":material/play_arrow:"):
        return
    try:
        out, stats = graphview.render(cypher, params)
        st.iframe(out, height=640)
        st.caption(f"{stats['nodes']} nodes · {stats['relationships']} relationships · "
                   + ", ".join(f"{n} {k}" for k, n in sorted(stats["by_label"].items())))
    except ValueError:
        try:
            with connect(DEFAULT_DB, read_only=True) as c:
                st.dataframe(pd.DataFrame(rows(c, cypher, params)), width="stretch")
        except Exception as e:
            st.error(f"Query failed: {e}")
    except Exception as e:
        st.error(f"Query failed: {e}")


# ====================================================================== rules
def page_rules():
    header("gavel", "Rules", "Rules are data: each one is a <code>(:Rule)</code> node in the graph with its own Cypher "
           "check. The validator and the assistant read them from the graph, so adding a rule needs no code change.",
           "#7E22CE", "#F3E8FF")
    rules = q("""MATCH (r:Rule) OPTIONAL MATCH (i:Issue {plan: $p})-[:VIOLATES]->(r)
                 RETURN r.code AS code, r.title AS title, r.severity AS severity, r.text AS text,
                        r.source AS source, r.check AS check, count(i) AS open
                 ORDER BY r.severity, r.code""", {"p": plan})
    cols = st.columns(2, gap="medium")
    for k, r in enumerate(rules):
        with cols[k % 2].container(key=f"rule-{r['severity']}-{r['code']}"):
            state = (badge(f"{r['open']} open", "blocking" if r["severity"] == "blocking" else "warning", "error")
                     if r["open"] else badge("satisfied", "ok", "check"))
            st.markdown(badge(r["severity"].upper(), "neutral") + state
                        + f'<div class="pr-issue-title">{esc(r["title"])}</div>'
                        + f'<div class="pr-why" style="color:#334155">{esc(r["text"])}</div>'
                        + f'<div class="pr-meta"><span>{icon("menu_book")}{esc(r["source"])}</span>'
                        + f'<span><code>{esc(r["code"])}</code></span></div>', unsafe_allow_html=True)
            with st.expander("Cypher check", icon=":material/code:"):
                st.code(r["check"].strip(), language="cypher")


{"Home": page_home, "Assistant": page_assistant, "Problems": page_problems, "Schedule": page_schedule,
 "Graph explorer": page_graph, "Rules": page_rules}[st.session_state.page]()
