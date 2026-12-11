"""PharmaRoster web app.  Run:  streamlit run app.py"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from pharmaroster import graphview, planner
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

st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1400px;}
.pr-hero h1 {margin-bottom: .2rem;}
.pr-muted {color: #5f6b7a; font-size: .95rem;}
.pr-badge {display:inline-block; padding:.12rem .55rem; border-radius:999px; font-size:.75rem; font-weight:600;
           letter-spacing:.02em; margin-right:.4rem;}
.pr-blocking {background:#ffe3e3; color:#c92a2a;}
.pr-warning {background:#fff3bf; color:#8f5b00;}
.pr-ok {background:#d3f9d8; color:#2b8a3e;}
.pr-rule {background:#efeafc; color:#5c3d99;}
.pr-step {font-size:2rem; font-weight:700; color:#0b7a75; line-height:1;}
.pr-legend span {display:inline-block; width:.9rem; height:.9rem; border-radius:.2rem; margin:0 .3rem -.1rem .9rem;}
</style>
""", unsafe_allow_html=True)

PAGES = ["Home", "Assistant", "Problems", "Schedule", "Graph explorer", "Rules"]
ICONS = {"Home": "🏠", "Assistant": "💬", "Problems": "⚠️", "Schedule": "📅", "Graph explorer": "🕸️", "Rules": "📜"}
EXAMPLES = [
    ("Plan the month", "Plan January and tell me which problems are left."),
    ("Explain a gap", "Why is Farmacia Borgo Roma uncovered on the afternoon of January 15? Can someone come from Milan?"),
    ("Report sick leave", "Laura Longo is on sick leave from January 10 to 12. Replan those days."),
    ("Fix what can be fixed", "Fix the blocking problems that can be fixed, and tell me what is left for me to decide."),
]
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
st.session_state.setdefault("graph_mode", "overview")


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


def badge(text, kind):
    return f'<span class="pr-badge pr-{kind}">{text}</span>'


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
    st.markdown("## 💊 PharmaRoster")
    st.caption("Staff planning for the Farmacie Riunite chain · January 2027")
    st.radio("Go to", PAGES, key="page", format_func=lambda p: f"{ICONS[p]}  {p}", label_visibility="collapsed")
    st.divider()
    if plans:
        plan = st.selectbox("Plan version", [p["id"] for p in plans],
                            format_func=lambda x: next(f"{p['id']} · {p['note']}" for p in plans if p["id"] == x),
                            help="Every change creates a new version, so nothing is lost. The latest is shown first.")
        counts = {r["s"]: r["n"] for r in q("MATCH (i:Issue {plan: $p}) RETURN i.severity AS s, count(*) AS n",
                                            {"p": plan})}
        blocking, warnings = counts.get("blocking", 0), counts.get("warning", 0)
        st.markdown(badge(f"{blocking} blocking", "blocking" if blocking else "ok")
                    + badge(f"{warnings} warnings", "warning" if warnings else "ok"), unsafe_allow_html=True)
        if plan != plans[0]["id"]:
            st.info("You are viewing an older version.")
    else:
        plan = None
        st.warning("No plan yet.")
    st.button("Generate a new plan", on_click=lambda: planner.generate_plan(DEFAULT_DB, "Generated from the app"),
              width="stretch", help="Runs the solver from scratch and validates the result.")
    st.divider()
    st.caption(("🟢 Assistant ready" if has_key() else "⚪ Assistant offline: add ANTHROPIC_API_KEY to .env")
               + f"  \nGraph store: `data/{DEFAULT_DB.name}` (Relate, single file)")
    with st.expander("Reset demo data"):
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
    st.markdown('<div class="pr-hero"><h1>Monthly staff planning, explained by the graph</h1></div>',
                unsafe_allow_html=True)
    st.markdown('<p class="pr-muted">PharmaRoster plans the shifts of 12 pharmacies, checks them against legal and '
                'company rules, and tells you what is wrong and why. Everything lives in one Relate graph: '
                'stores, people, absences, strikes, rules and the plan itself.</p>', unsafe_allow_html=True)

    stats = q("""MATCH (p:Pharmacy) WITH count(p) AS ph
                 MATCH (e:Employee) WITH ph, count(e) AS emp
                 MATCH (s:Shift) RETURN ph, emp, count(s) AS shifts""")[0]
    clean = q("""MATCH (s:Shift) WHERE NOT EXISTS { MATCH (i:Issue {plan: $p})-[:ABOUT]->(s) }
                 RETURN count(s) AS n""", {"p": plan})[0]["n"] if plan else 0
    c = st.columns(5)
    c[0].metric("Pharmacies", stats["ph"])
    c[1].metric("Staff", stats["emp"])
    c[2].metric("Shifts in January", stats["shifts"])
    c[3].metric("Shifts without problems", f"{clean / stats['shifts']:.1%}" if plan else "–")
    c[4].metric("Blocking problems", blocking if plan else "–")

    st.subheader("How to use it")
    steps = [
        ("1", "Review the plan", "A plan for January is ready. See who works where and when, and spot the red days.",
         "Open the schedule", "Schedule"),
        ("2", "Check the problems", "Each problem is linked to the rule it breaks. See who could cover it, "
         "or look at it in the graph.", "See the problems", "Problems"),
        ("3", "Ask the assistant", "Report sick leave or a strike, ask why something happens, or ask it to fix the plan.",
         "Talk to the assistant", "Assistant"),
    ]
    for col, (n, title, text, cta, target) in zip(st.columns(3), steps):
        with col.container(border=True):
            st.markdown(f'<div class="pr-step">{n}</div>', unsafe_allow_html=True)
            st.markdown(f"**{title}**")
            st.caption(text)
            st.button(cta, key=f"home-{target}", on_click=go, args=(target,), width="stretch",
                      type="primary" if n == "3" else "secondary")

    st.subheader("The chain at a glance")
    st.caption("Drag nodes, scroll to zoom, click a node to see its data. NEAR links decide where staff can be sent: "
               "Milan and Monza are connected, Verona is on its own.")
    html, _ = graphview.render(graphview.VIEWS["chain"]["cypher"], height=440)
    st.iframe(html, height=460)


# ====================================================================== assistant
def run_agent(prompt):
    from pharmaroster.agent import Agent
    if "agent" not in st.session_state:
        st.session_state.agent = Agent(DEFAULT_DB)
    before = planner.latest_plan(DEFAULT_DB)
    st.session_state.chat.append({"role": "user", "text": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    trace = []
    with st.chat_message("assistant"):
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
    st.title("💬 Assistant")
    st.caption("Ask in plain language. The assistant reads and changes the graph through tools; "
               "every change becomes a new plan version you can compare or go back to.")
    if not has_key():
        st.warning("The assistant needs an Anthropic API key. Copy `.env.example` to `.env`, put your key after "
                   "`ANTHROPIC_API_KEY=` and restart the app. Everything else works without it.")
        key = st.text_input("Or paste a key for this session only", type="password")
        if key:
            os.environ["ANTHROPIC_API_KEY"] = key
            st.rerun()

    for i, msg in enumerate(st.session_state.chat):
        with st.chat_message(msg["role"]):
            st.markdown(msg["text"])
            if msg.get("tools"):
                with st.expander(f"How I got this · {len(msg['tools'])} graph tool call(s)"):
                    for name, inp, out in msg["tools"]:
                        st.markdown(f"**{name}** `{inp[:300]}`")
                        st.code(out[:1500], language="json")
            if msg.get("new_plan"):
                st.success(f"The plan was updated: version {msg['new_plan']} is now the latest.")
                st.button("See the problems left", key=f"np{i}", on_click=go, args=("Problems",))

    st.markdown("**Try one of these:**" if not st.session_state.chat else "**More ideas:**")
    for col, (title, text) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)
            st.button("Ask", key=f"ex-{title}", on_click=go, args=("Assistant", text), width="stretch",
                      disabled=not has_key())

    typed = st.chat_input("Ask about the plan, report an absence, or ask for a fix", disabled=not has_key())
    prompt = typed or st.session_state.pop("pending_prompt", None)
    if prompt and has_key():
        run_agent(prompt)


# ====================================================================== problems
def page_problems():
    st.title("⚠️ Problems")
    if not plan:
        st.info("Generate a plan first.")
        return
    st.caption(f"Plan version {plan}. Each problem comes from a rule stored in the graph. "
               "Blocking problems make the plan illegal or impossible; warnings are preferences.")
    issues = q("""MATCH (i:Issue {plan: $p})-[:VIOLATES]->(r:Rule)
                  OPTIONAL MATCH (i)-[:ABOUT]->(s:Shift)
                  RETURN i.id AS id, i.severity AS severity, i.msg AS msg, r.code AS rule, r.title AS title,
                         r.text AS text, r.source AS source, s.id AS shift
                  ORDER BY i.severity, i.id""", {"p": plan})
    if not issues:
        st.success("No problems: this plan follows every rule.")
        return
    flt = st.segmented_control("Show", ["All", "Blocking", "Warnings"], default="All")
    if flt == "Blocking":
        issues = [i for i in issues if i["severity"] == "blocking"]
    elif flt == "Warnings":
        issues = [i for i in issues if i["severity"] == "warning"]

    for it in issues:
        with st.container(border=True):
            left, right = st.columns([3, 2])
            with left:
                st.markdown(badge(it["severity"].upper(), it["severity"]) + badge(it["title"], "rule"),
                            unsafe_allow_html=True)
                st.markdown(f"**{it['msg']}**")
                st.caption(f"{it['text']} Source: {it['source']}")
            with right:
                a1, a2 = st.columns(2)
                a1.button("Ask the assistant", key=f"ask-{it['id']}", on_click=go, width="stretch",
                          args=("Assistant", f"Explain this problem and fix it if you can: {it['msg']}"),
                          disabled=not has_key(), help=None if has_key() else "Needs an API key")
                a2.button("Show in graph", key=f"g-{it['id']}", on_click=go, width="stretch",
                          args=("Graph explorer",), kwargs={"graph_mode": "issue", "graph_issue": it["id"]})
                if it["shift"]:
                    with st.popover("Who could cover it?", width="stretch"):
                        sub = planner.find_substitutes(it["shift"], plan, "Pharmacist", True, DEFAULT_DB)
                        st.markdown(f"**{sub['pharmacy']}, {sub['date']} ({sub['slot']})**  \n"
                                    "Registered pharmacists from this store or nearby stores in the same region.")
                        if sub["candidates"]:
                            st.dataframe(pd.DataFrame(sub["candidates"])[["name", "home", "km", "week_hours"]],
                                         hide_index=True)
                        else:
                            st.markdown("**Nobody nearby is free.**")
                        if sub["excluded_nearby"]:
                            st.markdown("Nearby but not available:")
                            st.dataframe(pd.DataFrame(sub["excluded_nearby"])[["name", "home", "km", "reason"]],
                                         hide_index=True)
                        if sub["not_reachable_stores"]:
                            st.caption("Not reachable (too far or another region): "
                                       + ", ".join(sub["not_reachable_stores"]))


# ====================================================================== schedule
def page_schedule():
    st.title("📅 Schedule")
    if not plan:
        st.info("Generate a plan first.")
        return
    tab_chain, tab_store, tab_person = st.tabs(["Whole chain", "One pharmacy", "One person"])

    with tab_chain:
        st.caption("People on duty per pharmacy and day (morning + afternoon).")
        st.markdown('<div class="pr-legend pr-muted">'
                    '<span style="background:#d3f9d8"></span>no problems'
                    '<span style="background:#ffc9c9"></span>has a problem'
                    '<span style="background:#f1f3f5"></span>closed (Sunday or holiday rota)</div>',
                    unsafe_allow_html=True)
        cov = q("""MATCH (c:City)<-[:IN]-(p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
                   OPTIONAL MATCH (e:Employee)-[:ASSIGNED {plan: $plan}]->(s)
                   OPTIONAL MATCH (i:Issue {plan: $plan})-[:ABOUT]->(s)
                   RETURN c.name AS city, p.name AS pharmacy, s.date AS date,
                          count(DISTINCT e) AS people, count(DISTINCT i) AS problems""", {"plan": plan})
        df = pd.DataFrame(cov)
        df["row"] = df["city"] + " · " + df["pharmacy"].map(short)
        df["day"] = df["date"].map(day_label)
        cols = [day_label(d) for d in sorted(df["date"].unique())]
        people = df.groupby(["row", "day"])["people"].sum().unstack().reindex(columns=cols)
        probs = df.groupby(["row", "day"])["problems"].sum().unstack().reindex(columns=cols)

        people.index.name = "Pharmacy"
        shown = people.apply(lambda col: col.map(lambda v: "closed" if pd.isna(v) else str(int(v))))

        def colour(col):
            out = []
            for r in col.index:
                v, p = people.loc[r, col.name], probs.loc[r, col.name]
                out.append("background-color:#f1f3f5;color:#adb5bd" if pd.isna(v)
                           else "background-color:#ffc9c9;font-weight:700" if p > 0
                           else "background-color:#d3f9d8")
            return out
        st.dataframe(shown.style.apply(colour), width="stretch", height=470)
        st.caption("To see what is wrong on a red day, open Problems or the 'One pharmacy' tab.")

    with tab_store:
        stores = q("""MATCH (p:Pharmacy)-[:IN]->(c:City) RETURN p.id AS id, p.name AS name, c.name AS city
                      ORDER BY c.name, p.name""")
        c1, c2 = st.columns([2, 3])
        sid = c1.selectbox("Pharmacy", [s["id"] for s in stores],
                           format_func=lambda x: next(f"{s['name']} ({s['city']})" for s in stores if s["id"] == x))
        week = c2.select_slider("Week", options=[1, 2, 3, 4, 5], value=3, format_func=lambda w: f"Week {w}")
        store_name = next(s["name"] for s in stores if s["id"] == sid)
        detail = q("""MATCH (p:Pharmacy {id: $p})-[:HAS_SHIFT]->(s:Shift) WHERE s.week = $w
                      OPTIONAL MATCH (e:Employee)-[:ASSIGNED {plan: $plan}]->(s)
                      OPTIONAL MATCH (e)-[h:HAS_ROLE]->(r:Role)
                      OPTIONAL MATCH (e)-[:HOME_STORE]->(home:Pharmacy)
                      OPTIONAL MATCH (i:Issue {plan: $plan})-[:ABOUT]->(s)
                      RETURN s.date AS date, s.slot AS slot, r.name AS role, e.name AS name,
                             h.registered AS reg, home.name AS home, count(i) AS problems
                      ORDER BY date, slot DESC""", {"p": sid, "plan": plan, "w": week})
        if not detail:
            st.info("This pharmacy has no shifts that week.")
        else:
            d = pd.DataFrame(detail)
            out = []
            for (dt, slot), g in d.groupby(["date", "slot"], sort=False):
                def fmt(role):
                    names = []
                    for _, r in g[g["role"] == role].iterrows():
                        tag = " (albo)" if r["reg"] and role == "Pharmacist" else ""
                        away = f" from {short(r['home'])}" if r["home"] and r["home"] != store_name else ""
                        names.append(f"{r['name']}{tag}{away}")
                    return ", ".join(names) or "nobody"
                out.append({"Day": day_label(dt), "Slot": slot, "Pharmacists": fmt("Pharmacist"),
                            "Clerks": fmt("Clerk"), "Status": "⚠️ problem" if g["problems"].max() > 0 else "OK"})
            st.dataframe(pd.DataFrame(out), hide_index=True, width="stretch")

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
        c1, c2, c3 = st.columns(3)
        c1.metric("Shifts in January", len(shifts))
        c2.metric("Contract", f"{info['cap']} h/week")
        c3.metric("Absences", len(info["absences"]))
        if info["absences"]:
            st.caption("Absences: " + "; ".join(info["absences"]))
        if shifts:
            sd = pd.DataFrame(shifts)
            weekly = sd.groupby("week")["hours"].sum().reset_index()
            weekly["week"] = "Week " + weekly["week"].astype(str)
            st.bar_chart(weekly, x="week", y="hours", height=200)
            sd["date"] = sd["date"].map(day_label)
            st.dataframe(sd.drop(columns=["week", "hours"]), hide_index=True, width="stretch")


# ====================================================================== graph explorer
def page_graph():
    st.title("🕸️ Graph explorer")
    st.caption("This is the Relate graph the assistant reasons on. Pick a view, then drag nodes, scroll to zoom and "
               "click any node or link to see its properties. The search button inside the graph finds a node.")
    modes = {"overview": "Whole graph", "chain": "Stores and distances", "pharmacy": "One pharmacy",
             "employee": "One person", "issue": "One problem", "cypher": "Your own Cypher"}
    mode = st.segmented_control("Choose what to look at", list(modes), format_func=modes.get,
                                key="graph_mode") or "overview"
    params, cypher = {"plan": plan}, None

    if mode == "pharmacy":
        stores = q("""MATCH (p:Pharmacy)-[:IN]->(c:City) RETURN p.id AS id, p.name AS name, c.name AS city
                      ORDER BY c.name, p.name""")
        params["id"] = st.selectbox("Pharmacy", [s["id"] for s in stores],
                                    format_func=lambda x: next(f"{s['name']} ({s['city']})"
                                                               for s in stores if s["id"] == x))
    elif mode == "employee":
        people = q("""MATCH (e:Employee)-[:HOME_STORE]->(p:Pharmacy) RETURN e.id AS id, e.name AS name,
                      p.name AS home ORDER BY e.name""")
        c1, c2 = st.columns([3, 2])
        params["id"] = c1.selectbox("Person", [p["id"] for p in people],
                                    format_func=lambda x: next(f"{p['name']} · {p['home']}"
                                                               for p in people if p["id"] == x))
        params["week"] = c2.select_slider("Shifts of", [1, 2, 3, 4, 5], value=3, format_func=lambda w: f"Week {w}")
    elif mode == "issue":
        issues = q("MATCH (i:Issue {plan: $p}) RETURN i.id AS id, i.msg AS msg ORDER BY i.severity, i.id",
                   {"p": plan})
        if not issues:
            st.success("This plan has no problems to show.")
            return
        ids = [i["id"] for i in issues]
        focus = st.session_state.get("graph_issue")
        params["id"] = st.selectbox("Problem", ids, index=ids.index(focus) if focus in ids else 0,
                                    format_func=lambda x: next(i["msg"] for i in issues if i["id"] == x))
    elif mode == "cypher":
        st.caption("Read-only. Return nodes, relationships or paths to draw them; anything else is shown as a table. "
                   "$plan is set to the plan version selected in the sidebar.")
        cypher = st.text_area("Cypher", height=120, value=(
            "MATCH strike = (e:Employee)-[:JOINS]->(:Strike)-[:AFFECTS]->(:Region)\n"
            "MATCH home = (e)-[:HOME_STORE]->(:Pharmacy)\nRETURN strike, home"))
        if not st.button("Run", type="primary"):
            return

    if mode != "cypher":
        view = graphview.VIEWS[mode]
        st.info(view["help"])
        cypher = view["cypher"]
    try:
        html, stats = graphview.render(cypher, params)
        st.iframe(html, height=640)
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
    with st.expander("Cypher behind this view"):
        st.code(cypher.strip(), language="cypher")


# ====================================================================== rules
def page_rules():
    st.title("📜 Rules")
    st.caption("Rules are data: each one is a (:Rule) node in the graph with its own Cypher check. "
               "The validator and the assistant read them from the graph, so adding a rule needs no code change.")
    rules = q("""MATCH (r:Rule) OPTIONAL MATCH (i:Issue {plan: $p})-[:VIOLATES]->(r)
                 RETURN r.code AS code, r.title AS title, r.severity AS severity, r.text AS text,
                        r.source AS source, r.check AS check, count(i) AS open
                 ORDER BY r.severity, r.code""", {"p": plan})
    for r in rules:
        with st.container(border=True):
            state = (badge(f"{r['open']} open", "blocking" if r["severity"] == "blocking" else "warning")
                     if r["open"] else badge("satisfied", "ok"))
            st.markdown(badge(r["severity"].upper(), r["severity"]) + state
                        + f"<b>{r['title']}</b> &nbsp;<code>{r['code']}</code>", unsafe_allow_html=True)
            st.markdown(r["text"])
            st.caption(r["source"])
            with st.expander("Cypher check"):
                st.code(r["check"].strip(), language="cypher")


{"Home": page_home, "Assistant": page_assistant, "Problems": page_problems, "Schedule": page_schedule,
 "Graph explorer": page_graph, "Rules": page_rules}[st.session_state.page]()
