"""Deterministic planning engine: greedy solver, rule validator, plan versions, what-if.

The LLM agent never invents assignments: it calls these functions as tools, and they read
and write the Relate graph.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from .db import DEFAULT_DB, connect, rows, run

MAX_CONSECUTIVE = 6


# ----------------------------------------------------------------------------- loading
def _load(c, plan: str | None = None) -> dict:
    emps = {r["id"]: r for r in rows(c, """
        MATCH (e:Employee)-[h:HAS_ROLE]->(r:Role), (e)-[:HOME_STORE]->(p:Pharmacy)
        RETURN e.id AS id, e.name AS name, e.weekly_hours AS weekly_hours, r.name AS role,
               h.registered AS registered, p.id AS home""")}
    near = defaultdict(dict)
    for r in rows(c, "MATCH (a:Pharmacy)-[n:NEAR]->(b:Pharmacy) RETURN a.id AS a, b.id AS b, n.km AS km"):
        near[r["a"]][r["b"]] = r["km"]
        near[r["b"]][r["a"]] = r["km"]
    shifts = {r["id"]: r for r in rows(c, """
        MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
        RETURN s.id AS id, p.id AS pharmacy, p.name AS pharmacy_name, s.date AS date, s.slot AS slot,
               s.hours AS hours, s.day_n AS day_n, s.week AS week""")}
    req = defaultdict(dict)
    for r in rows(c, "MATCH (s:Shift)-[q:REQUIRES]->(r:Role) RETURN s.id AS s, r.name AS role, q.min AS min"):
        req[r["s"]][r["role"]] = r["min"]
    unavailable = {}
    for r in rows(c, """MATCH (e:Employee)-[:HAS_ABSENCE]->(a:Absence)
                        RETURN e.id AS e, a.type AS type, a.start AS start, a.end AS end"""):
        for s in shifts.values():
            if r["start"] <= s["date"] <= r["end"]:
                unavailable[(r["e"], s["date"])] = r["type"]
    for r in rows(c, "MATCH (e:Employee)-[:JOINS]->(s:Strike) RETURN e.id AS e, s.date AS date"):
        unavailable[(r["e"], r["date"])] = "strike"
    incompat = set()
    for r in rows(c, "MATCH (a:Employee)-[:CANNOT_WORK_WITH]-(b:Employee) RETURN a.id AS a, b.id AS b"):
        incompat.add((r["a"], r["b"]))
    prefers_off = {(r["e"], r["d"]) for r in rows(
        c, "MATCH (e:Employee)-[:PREFERS_OFF]->(d:Day) RETURN e.id AS e, d.date AS d")}
    data = {"emps": emps, "near": near, "shifts": shifts, "req": req, "unavailable": unavailable,
            "incompat": incompat, "prefers_off": prefers_off}
    if plan:
        data["assigned"] = rows(c, """MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
                                      RETURN e.id AS emp, s.id AS shift, a.locked AS locked, a.source AS source""",
                                {"plan": plan})
    data["manual"] = rows(c, "MATCH (e:Employee)-[m:MANUAL]->(s:Shift) RETURN e.id AS emp, s.id AS shift, m.note AS note")
    return data


class _State:
    """Running bookkeeping for the greedy solver."""

    def __init__(self, data):
        self.d = data
        self.by_shift = defaultdict(list)
        self.days = defaultdict(set)            # emp -> set(day_n)
        self.dates = defaultdict(set)           # emp -> set(date)
        self.week_hours = defaultdict(float)    # (emp, week) -> hours
        self.count = defaultdict(int)

    def add(self, emp, sid):
        s = self.d["shifts"][sid]
        self.by_shift[sid].append(emp)
        self.days[emp].add(s["day_n"])
        self.dates[emp].add(s["date"])
        self.week_hours[(emp, s["week"])] += s["hours"]
        self.count[emp] += 1

    def remove(self, emp, sid):
        s = self.d["shifts"][sid]
        self.by_shift[sid].remove(emp)
        self.days[emp].discard(s["day_n"])
        self.dates[emp].discard(s["date"])
        self.week_hours[(emp, s["week"])] -= s["hours"]
        self.count[emp] -= 1

    def run_length(self, emp, day_n):
        """Length of the consecutive run that would include day_n."""
        days = self.days[emp] | {day_n}
        lo = day_n
        while lo - 1 in days:
            lo -= 1
        hi = day_n
        while hi + 1 in days:
            hi += 1
        return hi - lo + 1

    def why_not(self, emp, sid) -> str | None:
        """None if emp can take shift sid, else the reason (used for explanations too)."""
        d, s, e = self.d, self.d["shifts"][sid], self.d["emps"][emp]
        if e["home"] != s["pharmacy"] and s["pharmacy"] not in d["near"][e["home"]]:
            return "store not nearby or in another region"
        if (emp, s["date"]) in d["unavailable"]:
            return d["unavailable"][(emp, s["date"])]
        if s["date"] in self.dates[emp]:
            return "already has a shift that day"
        if self.week_hours[(emp, s["week"])] + s["hours"] > e["weekly_hours"]:
            return "would exceed weekly contract hours"
        if self.run_length(emp, s["day_n"]) > MAX_CONSECUTIVE:
            return "would exceed 6 consecutive days"
        if any((emp, o) in d["incompat"] for o in self.by_shift[sid]):
            return "incompatible with a colleague on that shift"
        return None

    def score(self, emp, sid) -> float:
        d, s, e = self.d, self.d["shifts"][sid], self.d["emps"][emp]
        dist = 0.0 if e["home"] == s["pharmacy"] else 8.0 + d["near"][e["home"]][s["pharmacy"]]
        load = self.week_hours[(emp, s["week"])] / max(e["weekly_hours"], 1) * 10
        pref = 15.0 if (emp, s["date"]) in d["prefers_off"] else 0.0
        streak = self.run_length(emp, s["day_n"]) * 1.5  # spread rest days
        return dist + load + pref + streak


def _missing(state, sid):
    """Open slots for a shift as (role, need_registered). The first pharmacist slot must be filled by a
    registered pharmacist if nobody registered is there yet; if all pharmacist slots are taken by
    non-registered staff, one extra registered slot is opened."""
    d = state.d
    present = state.by_shift[sid]
    has_registered = any(d["emps"][p]["role"] == "Pharmacist" and d["emps"][p]["registered"] for p in present)
    out = []
    for role, mn in sorted(d["req"][sid].items()):
        have = sum(1 for p in present if d["emps"][p]["role"] == role)
        for _ in range(max(mn - have, 0)):
            out.append([role, False])
    if not has_registered:
        ph = [o for o in out if o[0] == "Pharmacist"]
        if ph:
            ph[0][1] = True
        else:
            out.append(["Pharmacist", True])
    out.sort(key=lambda o: (not o[1], o[0] != "Pharmacist"))
    return [tuple(o) for o in out]


def _fill(state, shift_ids, source="solver"):
    """Greedy fill of the given shifts. Returns new assignments [(emp, sid)]."""
    d = state.d
    new = []
    order = sorted(shift_ids, key=lambda sid: (d["shifts"][sid]["day_n"], d["shifts"][sid]["slot"] != "morning",
                                                -sum(d["req"][sid].values())))
    for sid in order:
        for role, need_registered in _missing(state, sid):
            cands = [e for e, info in d["emps"].items()
                     if info["role"] == role and (info["registered"] or not need_registered)
                     and e not in state.by_shift[sid] and state.why_not(e, sid) is None]
            if not cands:
                continue
            best = min(cands, key=lambda e: (state.score(e, sid), e))
            state.add(best, sid)
            new.append((best, sid))
    return new


# ----------------------------------------------------------------------------- plans
def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _next_plan_id(c) -> str:
    r = rows(c, "MATCH (p:PlanVersion) RETURN count(p) AS n")[0]["n"]
    return f"P{r + 1}"


def latest_plan(db=DEFAULT_DB) -> str | None:
    with connect(db, read_only=True) as c:
        r = rows(c, "MATCH (p:PlanVersion) RETURN p.id AS id ORDER BY p.seq DESC LIMIT 1")
    return r[0]["id"] if r else None


def _write_assignments(c, plan, items):
    run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x.emp}), (s:Shift {id: x.shift})
              CREATE (e)-[:ASSIGNED {plan: $plan, locked: x.locked, source: x.source}]->(s)""",
        {"plan": plan, "xs": items})


def generate_plan(db=DEFAULT_DB, note: str = "Generated plan") -> dict:
    """Full month plan: manager's locked requests first, then greedy fill. Validates at the end."""
    with connect(db) as c:
        data = _load(c)
        st = _State(data)
        items = []
        for m in data["manual"]:
            st.add(m["emp"], m["shift"])
            items.append({"emp": m["emp"], "shift": m["shift"], "locked": True, "source": "manager"})
        for emp, sid in _fill(st, list(data["shifts"])):
            items.append({"emp": emp, "shift": sid, "locked": False, "source": "solver"})
        plan = _next_plan_id(c)
        seq = int(plan[1:])
        run(c, "CREATE (:PlanVersion {id: $id, seq: $seq, month: '2027-01', created: $t, note: $note, status: 'draft'})",
            {"id": plan, "seq": seq, "t": _now(), "note": note})
        _write_assignments(c, plan, items)
    summary = validate_plan(plan, db)
    summary["assignments"] = len(items)
    return summary


def _copy_plan(c, src: str, note: str) -> str:
    plan = _next_plan_id(c)
    run(c, "CREATE (:PlanVersion {id: $id, seq: $seq, month: '2027-01', created: $t, note: $note, status: 'draft'})",
        {"id": plan, "seq": int(plan[1:]), "t": _now(), "note": note})
    run(c, "MATCH (p:PlanVersion {id: $new}), (q:PlanVersion {id: $src}) CREATE (p)-[:DERIVED_FROM]->(q)",
        {"new": plan, "src": src})
    run(c, """MATCH (e:Employee)-[a:ASSIGNED {plan: $src}]->(s:Shift)
              CREATE (e)-[:ASSIGNED {plan: $new, locked: a.locked, source: a.source}]->(s)""",
        {"src": src, "new": plan})
    return plan


def validate_plan(plan: str, db=DEFAULT_DB) -> dict:
    """Run every (:Rule) check stored in the graph and materialise (:Issue) nodes."""
    with connect(db) as c:
        run(c, "MATCH (i:Issue {plan: $plan}) DETACH DELETE i", {"plan": plan})
        issues = []
        for rule in rows(c, "MATCH (r:Rule) RETURN r.code AS code, r.severity AS severity, r.check AS check"):
            for i, r in enumerate(rows(c, rule["check"], {"plan": plan})):
                issues.append({"id": f"{plan}-{rule['code']}-{i + 1}", "rule": rule["code"],
                               "severity": rule["severity"], "msg": r["msg"], "shift": r["shift"],
                               "employee": r["employee"], "pharmacy": r["pharmacy"]})
        run(c, """UNWIND $xs AS x MATCH (r:Rule {code: x.rule}), (p:PlanVersion {id: $plan})
                  CREATE (i:Issue {id: x.id, plan: $plan, rule: x.rule, severity: x.severity, msg: x.msg})
                  CREATE (i)-[:VIOLATES]->(r)
                  CREATE (p)-[:HAS_ISSUE]->(i)""", {"plan": plan, "xs": issues})
        for key, label in (("shift", "Shift"), ("employee", "Employee"), ("pharmacy", "Pharmacy")):
            run(c, f"""UNWIND $xs AS x MATCH (i:Issue {{id: x.id}}), (n:{label} {{id: x.ref}})
                       CREATE (i)-[:ABOUT]->(n)""",
                {"xs": [{"id": i["id"], "ref": i[key]} for i in issues if i[key]]})
    by = defaultdict(int)
    for i in issues:
        by[i["severity"]] += 1
    return {"plan": plan, "blocking": by["blocking"], "warnings": by["warning"],
            "issues": [{k: i[k] for k in ("id", "rule", "severity", "msg")} for i in issues]}


def list_issues(plan: str, severity: str | None = None, db=DEFAULT_DB) -> list[dict]:
    with connect(db, read_only=True) as c:
        return rows(c, """MATCH (i:Issue {plan: $plan})-[:VIOLATES]->(r:Rule)
                          WHERE $sev IS NULL OR i.severity = $sev
                          OPTIONAL MATCH (i)-[:ABOUT]->(s:Shift)
                          RETURN i.id AS id, i.severity AS severity, r.code AS rule, i.msg AS msg,
                                 s.id AS shift ORDER BY i.severity, i.id""", {"plan": plan, "sev": severity})


def find_substitutes(shift: str, plan: str, role: str = "Pharmacist", registered_only: bool = True,
                     db=DEFAULT_DB, limit: int = 8) -> dict:
    """Candidates for a shift ranked by distance and spare hours, plus who was excluded and why."""
    with connect(db, read_only=True) as c:
        data = _load(c, plan)
    st = _State(data)
    for a in data["assigned"]:
        st.add(a["emp"], a["shift"])
    s = data["shifts"][shift]
    ok, excluded = [], []
    for e, info in data["emps"].items():
        if info["role"] != role or (registered_only and not info["registered"]) or e in st.by_shift[shift]:
            continue
        if info["home"] != s["pharmacy"] and s["pharmacy"] not in data["near"][info["home"]]:
            continue  # far away: not even listed
        reason = st.why_not(e, shift)
        km = 0.0 if info["home"] == s["pharmacy"] else data["near"][info["home"]][s["pharmacy"]]
        row = {"employee": e, "name": info["name"], "home": info["home"], "km": km,
               "week_hours": st.week_hours[(e, s["week"])], "weekly_hours": info["weekly_hours"]}
        if reason:
            excluded.append({**row, "reason": reason})
        else:
            ok.append(row)
    ok.sort(key=lambda r: (r["km"], r["week_hours"]))
    far = sorted({i["home"] for e, i in data["emps"].items() if i["role"] == role
                  and i["home"] != s["pharmacy"] and s["pharmacy"] not in data["near"][i["home"]]})
    return {"shift": shift, "pharmacy": s["pharmacy_name"], "date": s["date"], "slot": s["slot"],
            "candidates": ok[:limit], "excluded_nearby": excluded[:limit],
            "not_reachable_stores": far}


def assign(plan: str, employee: str, shift: str, replace_employee: str | None = None,
           db=DEFAULT_DB) -> dict:
    """Manual change on a new plan version (keeps history), then revalidate."""
    with connect(db) as c:
        new = _copy_plan(c, plan, f"Change: {employee} on {shift}")
        if replace_employee:
            run(c, """MATCH (:Employee {id: $e})-[a:ASSIGNED {plan: $p}]->(:Shift {id: $s}) DELETE a""",
                {"e": replace_employee, "p": new, "s": shift})
        _write_assignments(c, new, [{"emp": employee, "shift": shift, "locked": True, "source": "agent"}])
    return validate_plan(new, db)


def unassign(plan: str, employee: str, shift: str, db=DEFAULT_DB) -> dict:
    with connect(db) as c:
        new = _copy_plan(c, plan, f"Removal: {employee} from {shift}")
        run(c, "MATCH (:Employee {id: $e})-[a:ASSIGNED {plan: $p}]->(:Shift {id: $s}) DELETE a",
            {"e": employee, "p": new, "s": shift})
    return validate_plan(new, db)


def record_absence(employee: str, kind: str, start: str, end: str, db=DEFAULT_DB) -> dict:
    with connect(db) as c:
        run(c, """MATCH (e:Employee {id: $e})
                  CREATE (e)-[:HAS_ABSENCE]->(:Absence {type: $t, start: $s, end: $end, recorded: $now})""",
            {"e": employee, "t": kind, "s": start, "end": end, "now": _now()})
        name = rows(c, "MATCH (e:Employee {id: $e}) RETURN e.name AS n", {"e": employee})
    return {"recorded": True, "employee": name[0]["n"] if name else employee, "type": kind, "start": start, "end": end}


def record_strike(region: str, date: str, employees: list[str], db=DEFAULT_DB) -> dict:
    sid = f"S-{date}-{region[:3].upper()}"
    with connect(db) as c:
        run(c, """MATCH (r:Region {name: $region})
                  MERGE (s:Strike {id: $id}) SET s.date = $date, s.scope = 'regional'
                  MERGE (s)-[:AFFECTS]->(r)""", {"region": region, "id": sid, "date": date})
        run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x}), (s:Strike {id: $id}) MERGE (e)-[:JOINS]->(s)""",
            {"xs": employees, "id": sid})
    return {"strike": sid, "region": region, "date": date, "joins": employees}


def repair_plan(plan: str, start: str, end: str, db=DEFAULT_DB) -> dict:
    """What-if replanning: new version where only the window [start, end] is touched.
    Assignments in the window that now break a hard rule are dropped, then open slots are refilled."""
    with connect(db) as c:
        new = _copy_plan(c, plan, f"Replan {start} to {end}")
        data = _load(c, new)
        st = _State(data)
        for a in data["assigned"]:
            st.add(a["emp"], a["shift"])
        dropped = []
        for a in data["assigned"]:
            s = data["shifts"][a["shift"]]
            if not (start <= s["date"] <= end):
                continue
            st.remove(a["emp"], a["shift"])
            if st.why_not(a["emp"], a["shift"]) is not None:
                dropped.append(a)
            else:
                st.add(a["emp"], a["shift"])
        run(c, """UNWIND $xs AS x MATCH (:Employee {id: x.emp})-[a:ASSIGNED {plan: $p}]->(:Shift {id: x.shift})
                  DELETE a""", {"xs": dropped, "p": new})
        window = [sid for sid, s in data["shifts"].items() if start <= s["date"] <= end]
        added = _fill(st, window, source="replan")
        _write_assignments(c, new, [{"emp": e, "shift": s, "locked": False, "source": "replan"}
                                    for e, s in added])
    res = validate_plan(new, db)
    names = data["emps"]
    res["changes"] = {
        "removed": [f"{names[a['emp']]['name']} removed from {a['shift']}" for a in dropped],
        "added": [f"{names[e]['name']} added to {s}" for e, s in added],
    }
    return res


def explain_assignment(employee: str, shift: str, plan: str, db=DEFAULT_DB) -> dict:
    """The subgraph that justifies (or contradicts) one assignment."""
    with connect(db, read_only=True) as c:
        base = rows(c, """
            MATCH (e:Employee {id: $e})-[h:HAS_ROLE]->(r:Role), (e)-[:HOME_STORE]->(home:Pharmacy)-[:IN]->(hc:City)-[:IN]->(hr:Region)
            MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift {id: $s}), (p)-[:IN]->(pc:City)-[:IN]->(pr:Region)
            OPTIONAL MATCH (home)-[n:NEAR]-(p)
            OPTIONAL MATCH (e)-[a:ASSIGNED {plan: $plan}]->(s)
            RETURN e.name AS employee, r.name AS role, h.registered AS registered, h.license_no AS license_no,
                   home.name AS home, hc.name AS home_city, hr.name AS home_region,
                   p.name AS pharmacy, pc.name AS city, pr.name AS region, s.date AS date, s.slot AS slot,
                   n.km AS km, n.minutes AS minutes, a.source AS assigned_by, a.locked AS locked""",
                    {"e": employee, "s": shift, "plan": plan})
        hours = rows(c, """MATCH (e:Employee {id: $e})-[:ASSIGNED {plan: $plan}]->(x:Shift), (s:Shift {id: $s})
                           WHERE x.week = s.week RETURN sum(x.hours) AS h, e.weekly_hours AS cap""",
                     {"e": employee, "s": shift, "plan": plan})
        issues = rows(c, """MATCH (i:Issue {plan: $plan})-[:ABOUT]->(:Employee {id: $e})
                            RETURN i.rule AS rule, i.msg AS msg""", {"e": employee, "plan": plan})
    out = base[0] if base else {}
    out["week_hours"] = hours[0] if hours else None
    out["issues_for_employee"] = issues
    return out
