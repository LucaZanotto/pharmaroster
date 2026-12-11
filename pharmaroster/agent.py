"""The PharmaRoster agent: Claude with tools over the Relate graph (Messages API, manual loop).

The loop runs in this process because every tool reads or writes the local Relate file.
"""
from __future__ import annotations

import json
import re
from typing import Callable

import anthropic

from . import planner
from .db import DEFAULT_DB, connect, rows

MODEL = "claude-opus-5-5"
MAX_TOOL_CHARS = 12000

SYSTEM = """Sei PharmaRoster, l'assistente di staff planning della catena "Farmacie Riunite" (12 farmacie a
Milano, Monza e Verona). Lavori per il responsabile del personale e pianifichi i turni di gennaio 2027.

Tutti i dati stanno in un grafo Relate (Cypher). Schema:
- (:Region)<-[:IN]-(:City)<-[:IN]-(:Pharmacy {id, name, lat, lon, flagship, opening})
- (:Pharmacy)-[:NEAR {km, minutes}]-(:Pharmacy)  solo farmacie entro 25 km e nella stessa regione
- (:Employee {id, name, weekly_hours})-[:HOME_STORE]->(:Pharmacy)
- (:Employee)-[:HAS_ROLE {albo, albo_n}]->(:Role {name: 'Farmacista' | 'Commesso'})
- (:Pharmacy)-[:HAS_SHIFT]->(:Shift {id, date, slot, start, end, hours, week, day_n})-[:ON]->(:Day {date, weekday, festivo})
- (:Shift)-[:REQUIRES {min}]->(:Role)
- (:Employee)-[:ASSIGNED {plan, locked, source}]->(:Shift)   assegnazioni, una copia per versione del piano
- (:Employee)-[:MANUAL {note}]->(:Shift)  richieste manuali del responsabile
- (:Employee)-[:HAS_ABSENCE]->(:Absence {type, start, end}); (:Employee)-[:JOINS]->(:Strike {date})-[:AFFECTS]->(:Region|:Role)
- (:Employee)-[:CANNOT_WORK_WITH]->(:Employee); (:Employee)-[:PREFERS_OFF]->(:Day)
- (:PlanVersion {id, seq, note})-[:HAS_ISSUE]->(:Issue {severity, msg})-[:VIOLATES]->(:Rule {code, text, source, check})
- (:Issue)-[:ABOUT]->(:Shift|:Employee|:Pharmacy); (:PlanVersion)-[:DERIVED_FROM]->(:PlanVersion)
Date ISO 'YYYY-MM-DD'. Id dei turni: '<farmacia>-<data>-M|P' (mattina 08:30-14:00, pomeriggio 14:00-19:30).

Come lavori:
- Non inventare mai persone, turni o regole: leggi il grafo con i tool. Per trovare un id da un nome usa query_graph.
- Le regole sono nodi :Rule nel grafo; quando segnali un problema cita il codice della regola e il motivo.
- Per spiegare una scelta usa i percorsi del grafo: sede, relazione NEAR con km, regione, iscrizione all'albo, ore della settimana.
- Ogni modifica crea una nuova versione del piano, quindi è reversibile: puoi applicare le correzioni che risolvono
  problemi bloccanti senza chiedere, e dire cosa hai cambiato. Le scelte che violano una regola (es. doppio turno,
  chiusura di una farmacia) proponile e lascia decidere il responsabile.
- Non spostare mai personale fuori regione o su farmacie non collegate da NEAR.
- Rispondi nella lingua dell'utente, in modo conciso: prima l'esito, poi i dettagli in elenco breve.
"""

TOOLS = [
    {"name": "query_graph",
     "description": "Esegue una query Cypher in sola lettura sullo store Relate e restituisce le righe (max 200).",
     "input_schema": {"type": "object", "properties": {
         "cypher": {"type": "string", "description": "Query Cypher di sola lettura"},
         "params": {"type": "object", "description": "Parametri $nome della query"}},
         "required": ["cypher"]}},
    {"name": "generate_plan",
     "description": "Genera da zero il piano di gennaio 2027 (richieste manuali bloccate + solver greedy), crea una nuova versione e la valida contro tutte le regole.",
     "input_schema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "list_issues",
     "description": "Elenca i problemi (Issue) dell'ultima versione del piano, opzionalmente filtrati per severita.",
     "input_schema": {"type": "object", "properties": {
         "severity": {"type": "string", "enum": ["bloccante", "avviso"]}}}},
    {"name": "find_substitutes",
     "description": "Candidati per coprire un turno: solo sede o farmacie NEAR della stessa regione, ordinati per km e ore usate. Restituisce anche chi e vicino ma escluso, con il motivo, e le farmacie non raggiungibili.",
     "input_schema": {"type": "object", "properties": {
         "shift": {"type": "string"},
         "role": {"type": "string", "enum": ["Farmacista", "Commesso"]},
         "albo_only": {"type": "boolean", "description": "Solo farmacisti iscritti all'albo (default true)"}},
         "required": ["shift"]}},
    {"name": "assign",
     "description": "Assegna una persona a un turno in una nuova versione del piano (opzionalmente sostituendo qualcuno) e rivalida.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"},
         "replace_employee": {"type": "string"}},
         "required": ["employee", "shift"]}},
    {"name": "unassign",
     "description": "Toglie una persona da un turno in una nuova versione del piano e rivalida.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"}},
         "required": ["employee", "shift"]}},
    {"name": "record_absence",
     "description": "Registra nel grafo ferie, malattia o permesso. Dopo, chiama repair_plan sul periodo.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"},
         "kind": {"type": "string", "enum": ["ferie", "malattia", "permesso"]},
         "start": {"type": "string"}, "end": {"type": "string"}},
         "required": ["employee", "kind", "start", "end"]}},
    {"name": "record_strike",
     "description": "Registra uno sciopero regionale e le adesioni dichiarate. Dopo, chiama repair_plan su quel giorno.",
     "input_schema": {"type": "object", "properties": {
         "region": {"type": "string"}, "date": {"type": "string"},
         "employees": {"type": "array", "items": {"type": "string"}}},
         "required": ["region", "date", "employees"]}},
    {"name": "repair_plan",
     "description": "Ripianifica solo il periodo [start, end]: toglie le assegnazioni che ora violano regole bloccanti, riempie i buchi, crea una nuova versione e restituisce i cambi.",
     "input_schema": {"type": "object", "properties": {
         "start": {"type": "string"}, "end": {"type": "string"}},
         "required": ["start", "end"]}},
    {"name": "explain_assignment",
     "description": "Restituisce il sottografo che giustifica un'assegnazione: ruolo e albo, sede, NEAR e km, regione, ore della settimana, problemi aperti.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"}},
         "required": ["employee", "shift"]}},
]

_WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL)\b", re.I)


def _query_graph(db, cypher, params=None):
    if _WRITE.search(cypher):
        return {"error": "query_graph accetta solo letture; usa i tool dedicati per modificare il grafo"}
    with connect(db, read_only=True) as c:
        out = rows(c, cypher, params or {})
    return {"rows": out[:200], "truncated": len(out) > 200}


def _plan(db):
    p = planner.latest_plan(db)
    if not p:
        raise ValueError("Nessun piano ancora: chiama generate_plan")
    return p


def _compact(res: dict) -> dict:
    """Keep plan summaries short: the agent can list issues on demand."""
    if "issues" in res and len(res["issues"]) > 25:
        res = {**res, "issues": res["issues"][:25], "issues_omitted": len(res["issues"]) - 25}
    return res


def make_handlers(db=DEFAULT_DB) -> dict[str, Callable]:
    return {
        "query_graph": lambda i: _query_graph(db, i["cypher"], i.get("params")),
        "generate_plan": lambda i: _compact(planner.generate_plan(db, i.get("note", "Piano generato dall'agente"))),
        "list_issues": lambda i: planner.list_issues(_plan(db), i.get("severity"), db),
        "find_substitutes": lambda i: planner.find_substitutes(
            i["shift"], _plan(db), i.get("role", "Farmacista"), i.get("albo_only", True), db),
        "assign": lambda i: _compact(planner.assign(_plan(db), i["employee"], i["shift"], i.get("replace_employee"), db)),
        "unassign": lambda i: _compact(planner.unassign(_plan(db), i["employee"], i["shift"], db)),
        "record_absence": lambda i: planner.record_absence(i["employee"], i["kind"], i["start"], i["end"], db),
        "record_strike": lambda i: planner.record_strike(i["region"], i["date"], i["employees"], db),
        "repair_plan": lambda i: _compact(planner.repair_plan(_plan(db), i["start"], i["end"], db)),
        "explain_assignment": lambda i: planner.explain_assignment(i["employee"], i["shift"], _plan(db), db),
    }


class Agent:
    """Keeps the conversation; each .ask() runs the tool loop until Claude answers."""

    def __init__(self, db=DEFAULT_DB, client: anthropic.Anthropic | None = None, on_tool=None):
        self.client = client or anthropic.Anthropic()
        self.handlers = make_handlers(db)
        self.messages: list = []
        self.on_tool = on_tool  # callback(name, input, result) for the UI / CLI trace

    def ask(self, text: str, max_steps: int = 25) -> str:
        self.messages.append({"role": "user", "content": text})
        for _ in range(max_steps):
            resp = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=SYSTEM,
                tools=TOOLS,
                messages=self.messages,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            self.messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                return "La richiesta è stata rifiutata dal modello."
            if resp.stop_reason != "tool_use":
                return "\n".join(b.text for b in resp.content if b.type == "text").strip()
            results = []
            for block in resp.content:
                if block.type != "tool_use":
                    continue
                try:
                    out = self.handlers[block.name](block.input)
                    payload, is_error = json.dumps(out, ensure_ascii=False, default=str), False
                except Exception as e:  # tool errors go back to the model, not to the user
                    payload, is_error = json.dumps({"error": f"{type(e).__name__}: {e}"}), True
                if len(payload) > MAX_TOOL_CHARS:
                    payload = payload[:MAX_TOOL_CHARS] + "... [troncato]"
                if self.on_tool:
                    self.on_tool(block.name, block.input, payload)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": payload, "is_error": is_error})
            self.messages.append({"role": "user", "content": results})
        return "Mi sono fermato dopo troppi passaggi: prova a chiedere un passo alla volta."
