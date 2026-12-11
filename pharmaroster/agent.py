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

SYSTEM = """You are PharmaRoster, the staff-planning assistant of the "Farmacie Riunite" pharmacy chain
(12 pharmacies in Milan, Monza and Verona, Italy). You work for the HR manager and plan the shifts of January 2027.

All data lives in a Relate graph (Cypher). Schema:
- (:Region)<-[:IN]-(:City)<-[:IN]-(:Pharmacy {id, name, lat, lon, flagship, opening})
- (:Pharmacy)-[:NEAR {km, minutes}]-(:Pharmacy)  only pharmacies within 25 km AND in the same region
- (:Employee {id, name, weekly_hours})-[:HOME_STORE]->(:Pharmacy)
- (:Employee)-[:HAS_ROLE {registered, license_no}]->(:Role {name: 'Pharmacist' | 'Clerk'})
- (:Pharmacy)-[:HAS_SHIFT]->(:Shift {id, date, slot, start, end, hours, week, day_n})-[:ON]->(:Day {date, weekday, sunday_or_holiday})
- (:Shift)-[:REQUIRES {min}]->(:Role)
- (:Employee)-[:ASSIGNED {plan, locked, source}]->(:Shift)   one copy per plan version
- (:Employee)-[:MANUAL {note}]->(:Shift)  manual requests from the manager
- (:Employee)-[:HAS_ABSENCE]->(:Absence {type, start, end}); (:Employee)-[:JOINS]->(:Strike {date})-[:AFFECTS]->(:Region|:Role)
- (:Employee)-[:CANNOT_WORK_WITH]->(:Employee); (:Employee)-[:PREFERS_OFF]->(:Day)
- (:PlanVersion {id, seq, note})-[:HAS_ISSUE]->(:Issue {severity, msg})-[:VIOLATES]->(:Rule {code, title, text, source, check})
- (:Issue)-[:ABOUT]->(:Shift|:Employee|:Pharmacy); (:PlanVersion)-[:DERIVED_FROM]->(:PlanVersion)
Dates are ISO 'YYYY-MM-DD'. Shift ids: '<pharmacy id>-<date>-M|A' (M = morning 08:30-14:00, A = afternoon 14:00-19:30).
In Italy a pharmacy cannot open unless a pharmacist registered with the Order (albo) is on duty.

How you work:
- Never invent people, shifts or rules: read the graph with your tools. To find an id from a name, use query_graph.
- Rules are :Rule nodes in the graph. When you report a problem, name the rule code and the reason.
- Explain choices with graph paths: home store, NEAR relationship and km, region, registration, hours that week.
- Every change creates a new plan version, so it is reversible: you may apply fixes for blocking problems without
  asking, and then say what you changed. Choices that break a rule (a double shift, closing a pharmacy for a slot)
  are for the manager: propose them and let the manager decide.
- Never move staff to another region or to a pharmacy that is not linked by NEAR.
- Answer in the language of the user (English by default). Be concise: the outcome first, then short bullet points.
  Use people's names and pharmacy names, not ids, in your answers.
"""

TOOLS = [
    {"name": "query_graph",
     "description": "Run a read-only Cypher query on the Relate store and return the rows (max 200).",
     "input_schema": {"type": "object", "properties": {
         "cypher": {"type": "string", "description": "Read-only Cypher query"},
         "params": {"type": "object", "description": "Values for $parameters in the query"}},
         "required": ["cypher"]}},
    {"name": "generate_plan",
     "description": "Generate the January 2027 plan from scratch (manager's locked requests first, then the greedy solver), save it as a new version and validate it against every rule.",
     "input_schema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "list_issues",
     "description": "List the problems (Issue nodes) of the latest plan version, optionally filtered by severity.",
     "input_schema": {"type": "object", "properties": {
         "severity": {"type": "string", "enum": ["blocking", "warning"]}}}},
    {"name": "find_substitutes",
     "description": "Candidates to cover a shift: home store or NEAR stores in the same region only, ranked by km and hours used. Also returns nearby people who are excluded and why, and the stores that are not reachable.",
     "input_schema": {"type": "object", "properties": {
         "shift": {"type": "string"},
         "role": {"type": "string", "enum": ["Pharmacist", "Clerk"]},
         "registered_only": {"type": "boolean", "description": "Only registered pharmacists (default true)"}},
         "required": ["shift"]}},
    {"name": "assign",
     "description": "Assign a person to a shift in a new plan version (optionally replacing someone) and revalidate.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"},
         "replace_employee": {"type": "string"}},
         "required": ["employee", "shift"]}},
    {"name": "unassign",
     "description": "Remove a person from a shift in a new plan version and revalidate.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"}},
         "required": ["employee", "shift"]}},
    {"name": "record_absence",
     "description": "Record a holiday, sick leave or personal leave in the graph. Then call repair_plan on that period.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"},
         "kind": {"type": "string", "enum": ["holiday", "sick leave", "personal leave"]},
         "start": {"type": "string"}, "end": {"type": "string"}},
         "required": ["employee", "kind", "start", "end"]}},
    {"name": "record_strike",
     "description": "Record a regional strike and who declared they join it. Then call repair_plan on that day.",
     "input_schema": {"type": "object", "properties": {
         "region": {"type": "string", "enum": ["Lombardy", "Veneto"]}, "date": {"type": "string"},
         "employees": {"type": "array", "items": {"type": "string"}}},
         "required": ["region", "date", "employees"]}},
    {"name": "repair_plan",
     "description": "Replan only the window [start, end]: drop assignments that now break a blocking rule, fill the gaps, save a new version and return the changes.",
     "input_schema": {"type": "object", "properties": {
         "start": {"type": "string"}, "end": {"type": "string"}},
         "required": ["start", "end"]}},
    {"name": "explain_assignment",
     "description": "Return the subgraph behind one assignment: role and registration, home store, NEAR and km, region, hours that week, open problems.",
     "input_schema": {"type": "object", "properties": {
         "employee": {"type": "string"}, "shift": {"type": "string"}},
         "required": ["employee", "shift"]}},
]

_WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL)\b", re.I)


def _query_graph(db, cypher, params=None):
    if _WRITE.search(cypher):
        return {"error": "query_graph is read-only; use the dedicated tools to change the graph"}
    with connect(db, read_only=True) as c:
        out = rows(c, cypher, params or {})
    return {"rows": out[:200], "truncated": len(out) > 200}


def _plan(db):
    p = planner.latest_plan(db)
    if not p:
        raise ValueError("No plan yet: call generate_plan")
    return p


def _compact(res: dict) -> dict:
    """Keep plan summaries short: the agent can list issues on demand."""
    if "issues" in res and len(res["issues"]) > 25:
        res = {**res, "issues": res["issues"][:25], "issues_omitted": len(res["issues"]) - 25}
    return res


def make_handlers(db=DEFAULT_DB) -> dict[str, Callable]:
    return {
        "query_graph": lambda i: _query_graph(db, i["cypher"], i.get("params")),
        "generate_plan": lambda i: _compact(planner.generate_plan(db, i.get("note", "Generated by the assistant"))),
        "list_issues": lambda i: planner.list_issues(_plan(db), i.get("severity"), db),
        "find_substitutes": lambda i: planner.find_substitutes(
            i["shift"], _plan(db), i.get("role", "Pharmacist"), i.get("registered_only", True), db),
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
                return "The model declined this request."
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
                    payload = payload[:MAX_TOOL_CHARS] + "... [truncated]"
                if self.on_tool:
                    self.on_tool(block.name, block.input, payload)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": payload, "is_error": is_error})
            self.messages.append({"role": "user", "content": results})
        return "I stopped after too many steps: try asking one step at a time."
