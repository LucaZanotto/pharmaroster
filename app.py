"""Streamlit UI: chat with the agent on the left, the plan and its problems on the right.
Run: streamlit run app.py
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from pharmaroster import planner
from pharmaroster.db import DEFAULT_DB, connect, rows

ROOT = Path(__file__).resolve().parent
env = ROOT / ".env"
if env.exists():
    for line in env.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))

st.set_page_config(page_title="PharmaRoster", layout="wide")

if not DEFAULT_DB.exists():
    import seed
    seed.build(DEFAULT_DB)


ISSUE_CONTEXT = """
MATCH (i:Issue {id: $id})
MATCH p1 = (i)-[:VIOLATES]->(:Rule)
OPTIONAL MATCH p2 = (i)-[:ABOUT]->(:Shift)<-[:HAS_SHIFT]-(:Pharmacy)-[:IN]->(:City)-[:IN]->(:Region)
OPTIONAL MATCH p3 = (i)-[:ABOUT]->(:Shift)<-[:HAS_SHIFT]-(:Pharmacy)-[:NEAR*0..1]-(:Pharmacy)
                    <-[:HOME_STORE]-(e:Employee)-[:HAS_ROLE {albo: true}]->(:Role {name: 'Farmacista'})
OPTIONAL MATCH p4 = (e)-[:HAS_ABSENCE|JOINS]->()
OPTIONAL MATCH p5 = (i)-[:ABOUT]->(:Employee)-[:HOME_STORE|HAS_ABSENCE]->()
RETURN p1, collect(DISTINCT p2) AS a, collect(DISTINCT p3) AS b, collect(DISTINCT p4) AS c, collect(DISTINCT p5) AS d
"""


def q(cypher, params=None):
    with connect(DEFAULT_DB, read_only=True) as c:
        return rows(c, cypher, params or {})


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("PharmaRoster")
    st.caption("Staff planning per Farmacie Riunite, gennaio 2027. Grafo Relate: `data/pharma.rl`")
    plans = q("MATCH (p:PlanVersion) RETURN p.id AS id, p.note AS note, p.seq AS seq ORDER BY p.seq DESC")
    if st.button("Genera piano del mese", type="primary", width="stretch"):
        planner.generate_plan(DEFAULT_DB, "Piano generato dall'interfaccia")
        st.rerun()
    if plans:
        labels = {p["id"]: f"{p['id']} · {p['note']}" for p in plans}
        plan = st.selectbox("Versione del piano", list(labels), format_func=labels.get)
    else:
        plan = None
        st.info("Nessun piano: generane uno o chiedi all'agente.")
    if st.button("Ripristina dati di esempio", width="stretch"):
        import seed
        seed.build(DEFAULT_DB)
        st.session_state.pop("agent", None)
        st.session_state.pop("chat", None)
        st.rerun()
    st.divider()
    stats = q("""MATCH (p:Pharmacy) WITH count(p) AS ph
                 MATCH (e:Employee) WITH ph, count(e) AS emp
                 MATCH (s:Shift) RETURN ph, emp, count(s) AS shifts""")[0]
    st.metric("Farmacie", stats["ph"])
    st.metric("Dipendenti", stats["emp"])
    st.metric("Turni da coprire", stats["shifts"])

chat_col, plan_col = st.columns([5, 7], gap="large")

# ------------------------------------------------------------------ agent chat
with chat_col:
    st.subheader("Agente")
    have_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    if not have_key:
        key = st.text_input("ANTHROPIC_API_KEY", type="password",
                            help="Oppure mettila nel file .env accanto ad app.py")
        if key:
            os.environ["ANTHROPIC_API_KEY"] = key
            st.rerun()
    st.session_state.setdefault("chat", [])
    for msg in st.session_state.chat:
        with st.chat_message(msg["role"]):
            for name, inp, out in msg.get("tools", []):
                with st.expander(f"tool: {name}"):
                    st.code(f"{inp}\n\n{out[:3000]}", language="json")
            st.markdown(msg["text"])
    examples = ["Pianifica gennaio e dimmi quali problemi restano",
                "Perche Borgo Roma e scoperta il 15 pomeriggio? Puoi mandare qualcuno da Milano?",
                "Laura Longo e in malattia dal 10 al 12 gennaio: ripianifica",
                "Correggi i problemi bloccanti che si possono risolvere"]
    pick = None
    with st.expander("Esempi di richieste"):
        for i, ex in enumerate(examples):
            if st.button(ex, key=f"ex{i}", width="stretch"):
                pick = ex
    prompt = st.chat_input("Scrivi all'agente") or pick
    if prompt and (have_key or os.environ.get("ANTHROPIC_API_KEY")):
        from pharmaroster.agent import Agent
        if "agent" not in st.session_state:
            st.session_state.agent = Agent(DEFAULT_DB)
        trace = []
        st.session_state.agent.on_tool = lambda n, i, o: trace.append((n, str(i), o))
        st.session_state.chat.append({"role": "user", "text": prompt})
        with st.spinner("L'agente sta leggendo il grafo..."):
            answer = st.session_state.agent.ask(prompt)
        st.session_state.chat.append({"role": "assistant", "text": answer, "tools": trace})
        st.rerun()
    elif prompt:
        st.warning("Serve una API key Anthropic per parlare con l'agente.")

# ------------------------------------------------------------------ plan view
with plan_col:
    if not plan:
        st.stop()
    tab_issues, tab_cal, tab_store, tab_graph = st.tabs(["Problemi", "Calendario", "Farmacia", "Grafo"])

    with tab_issues:
        issues = planner.list_issues(plan, None, DEFAULT_DB)
        b = sum(1 for i in issues if i["severity"] == "bloccante")
        c1, c2 = st.columns(2)
        c1.metric("Bloccanti", b)
        c2.metric("Avvisi", len(issues) - b)
        if issues:
            st.dataframe(pd.DataFrame(issues)[["severity", "rule", "msg", "shift"]],
                         hide_index=True, width="stretch")
        else:
            st.success("Nessun problema: il piano rispetta tutte le regole.")

    with tab_cal:
        cov = q("""MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
                   OPTIONAL MATCH (e:Employee)-[:ASSIGNED {plan: $plan}]->(s)
                   OPTIONAL MATCH (i:Issue {plan: $plan})-[:ABOUT]->(s)
                   RETURN p.name AS farmacia, s.date AS data, s.slot AS fascia,
                          count(DISTINCT e) AS persone, count(DISTINCT i) AS problemi""", {"plan": plan})
        df = pd.DataFrame(cov)
        df["giorno"] = df["data"].str[-2:]
        grid = df.groupby(["farmacia", "giorno"])["problemi"].sum().unstack(fill_value=0)
        staffed = df.groupby(["farmacia", "giorno"])["persone"].sum().unstack()
        st.caption("Persone assegnate per farmacia e giorno (mattina + pomeriggio). In rosso i giorni con problemi; vuoto = farmacia chiusa.")
        st.dataframe(staffed.style.apply(
            lambda col: ["background-color: #f8d0d0" if grid.loc[idx, col.name] > 0 else "" for idx in col.index]),
            width="stretch")

    with tab_store:
        stores = q("MATCH (p:Pharmacy)-[:IN]->(c:City) RETURN p.id AS id, p.name AS name, c.name AS city ORDER BY id")
        sid = st.selectbox("Farmacia", [s["id"] for s in stores],
                           format_func=lambda x: next(f"{s['name']} ({s['city']})" for s in stores if s["id"] == x))
        detail = q("""MATCH (p:Pharmacy {id: $p})-[:HAS_SHIFT]->(s:Shift)
                      OPTIONAL MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s)
                      OPTIONAL MATCH (e)-[h:HAS_ROLE]->(r:Role)
                      OPTIONAL MATCH (e)-[:HOME_STORE]->(home:Pharmacy)
                      WITH s, e, r, h, home ORDER BY r.name
                      RETURN s.date AS data, s.slot AS fascia,
                             collect(e.name + ' (' + r.name + CASE WHEN h.albo THEN ', albo' ELSE '' END +
                                     CASE WHEN home.id <> $p THEN ', da ' + home.name ELSE '' END + ')') AS staff
                      ORDER BY data, fascia""", {"p": sid, "plan": plan})
        if detail:
            d = pd.DataFrame(detail)
            d["staff"] = d["staff"].apply(lambda xs: ", ".join(x for x in xs if x))
            st.dataframe(d, hide_index=True, width="stretch", height=520)

    with tab_graph:
        st.caption("Il contesto di un problema nel grafo: regola violata, turno, farmacia, farmacie vicine (NEAR) "
                   "e farmacisti iscritti che potrebbero coprirlo, con assenze e scioperi.")
        if issues:
            iid = st.selectbox("Problema", [i["id"] for i in issues],
                               format_func=lambda x: next(i["msg"] for i in issues if i["id"] == x))
            if st.button("Mostra il sottografo"):
                from relate.viz import render_html, to_visualization_graph
                with connect(DEFAULT_DB, read_only=True) as c:
                    vg = to_visualization_graph(c.execute(ISSUE_CONTEXT, {"id": iid}))
                st.iframe(render_html(vg, height="520px").data, height=540)
        st.divider()
        st.caption("Query Cypher in sola lettura sullo store Relate.")
        default = ("MATCH (e:Employee)-[:HOME_STORE]->(home:Pharmacy)-[n:NEAR]-(p:Pharmacy {id: 'VR-BRO'})\n"
                   "MATCH (e)-[:HAS_ROLE {albo: true}]->(:Role {name: 'Farmacista'})\n"
                   "RETURN e.name AS farmacista, home.name AS sede, n.km AS km ORDER BY km")
        cy = st.text_area("Cypher", default, height=120)
        if st.button("Esegui"):
            try:
                with connect(DEFAULT_DB, read_only=True) as c:
                    st.dataframe(pd.DataFrame(rows(c, cy)), width="stretch")
            except Exception as e:
                st.error(str(e))
