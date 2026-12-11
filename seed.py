"""Build the synthetic "Farmacie Riunite" graph in data/pharma.rl.

Fixed random seed, so every run produces the same store. Everything is fictional.
Usage: python seed.py [--db path]
"""
from __future__ import annotations

import argparse
import math
import random
from datetime import date, timedelta
from pathlib import Path

from pharmaroster.db import DEFAULT_DB, connect, run
from pharmaroster.rules import RULES

MONTH = (2027, 1)
NEAR_KM = 25.0
SHIFT_HOURS = 5.5
HOLIDAYS = {"2027-01-01": "Capodanno", "2027-01-06": "Epifania"}

REGIONS = ["Lombardia", "Veneto"]
CITIES = [("MI", "Milano", "Lombardia"), ("MB", "Monza", "Lombardia"), ("VR", "Verona", "Veneto")]
PHARMACIES = [
    ("MI-DUO", "Farmacia Duomo", "MI", 45.4642, 9.1900, True),
    ("MI-NAV", "Farmacia Navigli", "MI", 45.4520, 9.1750, False),
    ("MI-ISO", "Farmacia Isola", "MI", 45.4870, 9.1890, False),
    ("MI-CST", "Farmacia Citta Studi", "MI", 45.4780, 9.2270, False),
    ("MI-PRO", "Farmacia Porta Romana", "MI", 45.4510, 9.2030, False),
    ("MI-SSI", "Farmacia San Siro", "MI", 45.4780, 9.1240, False),
    ("MB-CEN", "Farmacia Monza Centro", "MB", 45.5845, 9.2744, False),
    ("MB-SFR", "Farmacia San Fruttuoso", "MB", 45.5700, 9.2600, False),
    ("VR-BRA", "Farmacia Bra", "VR", 45.4386, 10.9916, True),
    ("VR-BTR", "Farmacia Borgo Trento", "VR", 45.4500, 10.9900, False),
    ("VR-SZE", "Farmacia San Zeno", "VR", 45.4420, 10.9790, False),
    ("VR-BRO", "Farmacia Borgo Roma", "VR", 45.4150, 10.9960, False),
]
ROLES = ["Farmacista", "Commesso"]

# (home store, role, albo, weekly hours) per employee; names are generated.
STAFF_PLAN = {
    # store: (full-time pharmacists, part-time pharmacists, full-time clerks)
    "MI-DUO": (3, 0, 2), "MI-NAV": (2, 1, 2), "MI-ISO": (2, 0, 2), "MI-CST": (2, 0, 2),
    "MI-PRO": (2, 1, 2), "MI-SSI": (2, 0, 3),
    "MB-CEN": (2, 1, 3), "MB-SFR": (3, 0, 3),
    "VR-BRA": (3, 0, 3), "VR-BTR": (2, 0, 2), "VR-SZE": (3, 1, 2), "VR-BRO": (3, 0, 3),
}
FIRST = ["Giulia", "Marco", "Chiara", "Luca", "Sara", "Andrea", "Francesca", "Matteo", "Elena", "Davide",
         "Martina", "Simone", "Valentina", "Alessandro", "Federica", "Lorenzo", "Silvia", "Paolo",
         "Anna", "Stefano", "Laura", "Giorgio", "Elisa", "Riccardo", "Marta", "Fabio", "Irene",
         "Nicola", "Alice", "Tommaso", "Beatrice", "Emanuele", "Camilla", "Pietro", "Serena", "Filippo"]
LAST = ["Ferri", "Rossi", "Bianchi", "Colombo", "Galli", "Conti", "Ricci", "Marino", "Greco", "Bruno",
        "Gallo", "Fontana", "Moretti", "Barbieri", "Lombardi", "Rinaldi", "Caruso", "Ferrara", "Santoro",
        "Mariani", "Rizzi", "Testa", "Villa", "Pellegrini", "Cattaneo", "Longo", "Sala", "Gentile"]


def km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)), 1)


def month_days():
    d = date(*MONTH, 1)
    while d.month == MONTH[1]:
        yield d
        d += timedelta(days=1)


def build(db: Path) -> dict:
    rng = random.Random(2027)
    if db.exists():
        db.unlink()
    db.parent.mkdir(parents=True, exist_ok=True)

    city_region = {c[0]: c[2] for c in CITIES}
    ph_city = {p[0]: p[2] for p in PHARMACIES}

    # --- employees -------------------------------------------------------------------
    names = set()
    employees = []
    n = 0
    for store, (ft_ph, pt_ph, ft_cl) in STAFF_PLAN.items():
        spec = [("Farmacista", True, 40)] * ft_ph + [("Farmacista", True, 24)] * pt_ph + [("Commesso", False, 40)] * ft_cl
        for role, albo, hours in spec:
            while True:
                name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
                if name not in names:
                    names.add(name)
                    break
            n += 1
            employees.append({"id": f"E{n:03d}", "name": name, "role": role, "albo": albo,
                              "weekly_hours": hours, "home": store, "max_km": NEAR_KM})
    # One graduate pharmacist not yet registered with the albo (Milano Isola).
    n += 1
    employees.append({"id": f"E{n:03d}", "name": "Tommaso Neri", "role": "Farmacista", "albo": False,
                      "weekly_hours": 40, "home": "MI-ISO", "max_km": NEAR_KM})
    by_name = {e["name"]: e for e in employees}

    def emp(store: str, role: str, idx: int = 0, hours: int | None = None) -> dict:
        pool = [e for e in employees if e["home"] == store and e["role"] == role and e["albo"]
                and (hours is None or e["weekly_hours"] == hours)]
        return pool[idx]

    # --- days and shifts ------------------------------------------------------------
    days, shifts = [], []
    sunday_turn = {"MI": 0, "MB": 0, "VR": 0}
    for i, d in enumerate(month_days(), start=1):
        iso = d.isoformat()
        festivo = d.weekday() == 6 or iso in HOLIDAYS
        days.append({"date": iso, "weekday": ["lun", "mar", "mer", "gio", "ven", "sab", "dom"][d.weekday()],
                     "festivo": festivo, "holiday": HOLIDAYS.get(iso, ""), "day_n": i, "week": d.isocalendar()[1]})
        for city in ("MI", "MB", "VR"):
            stores = [p for p in PHARMACIES if p[2] == city]
            if festivo:
                open_stores = [stores[sunday_turn[city] % len(stores)]]
                sunday_turn[city] += 1
            else:
                open_stores = stores
            for p in open_stores:
                for slot, start, end in (("mattina", "08:30", "14:00"), ("pomeriggio", "14:00", "19:30")):
                    req = {"Farmacista": 2 if (p[5] and slot == "mattina" and not festivo) else 1, "Commesso": 1}
                    shifts.append({"id": f"{p[0]}-{iso}-{slot[0].upper()}", "pharmacy": p[0], "date": iso,
                                   "slot": slot, "start": start, "end": end, "hours": SHIFT_HOURS,
                                   "day_n": i, "week": d.isocalendar()[1], "turno_festivo": festivo, "req": req})

    # --- absences, strike, constraints ----------------------------------------------
    vr_ph = [e for e in employees if e["home"].startswith("VR") and e["role"] == "Farmacista"]
    giulia = next(e for e in employees if e["home"] == "MI-NAV" and e["role"] == "Farmacista")
    absences = [
        {"emp": giulia["id"], "type": "ferie", "start": "2027-01-18", "end": "2027-01-22"},
        {"emp": vr_ph[0]["id"], "type": "ferie", "start": "2027-01-11", "end": "2027-01-17"},
        {"emp": vr_ph[3]["id"], "type": "malattia", "start": "2027-01-14", "end": "2027-01-16"},
        {"emp": emp("MI-DUO", "Farmacista", 1)["id"], "type": "ferie", "start": "2027-01-04", "end": "2027-01-08"},
        {"emp": emp("MI-CST", "Farmacista", 0)["id"], "type": "malattia", "start": "2027-01-25", "end": "2027-01-27"},
        {"emp": emp("MB-CEN", "Farmacista", 0)["id"], "type": "ferie", "start": "2027-01-26", "end": "2027-01-29"},
        {"emp": emp("MI-SSI", "Farmacista", 1)["id"], "type": "permesso", "start": "2027-01-13", "end": "2027-01-13"},
        {"emp": emp("VR-BTR", "Farmacista", 1)["id"], "type": "ferie", "start": "2027-01-25", "end": "2027-01-29"},
        {"emp": next(e for e in employees if e["home"] == "MI-PRO" and e["role"] == "Commesso")["id"],
         "type": "ferie", "start": "2027-01-11", "end": "2027-01-15"},
        {"emp": next(e for e in employees if e["home"] == "VR-SZE" and e["role"] == "Commesso")["id"],
         "type": "malattia", "start": "2027-01-07", "end": "2027-01-09"},
    ]
    strike = {"id": "S-2027-01-15-VEN", "date": "2027-01-15", "scope": "regionale",
              "category": "Farmacisti dipendenti", "region": "Veneto",
              "joins": [vr_ph[1]["id"], vr_ph[5]["id"], vr_ph[6]["id"]]}

    duo_cl = [e for e in employees if e["home"] == "MI-DUO" and e["role"] == "Commesso"]
    cannot = [(duo_cl[0]["id"], emp("MI-DUO", "Farmacista", 2)["id"])]
    prefers_off = [(emp("MI-ISO", "Farmacista", 0)["id"], "2027-01-09"),
                   (emp("VR-BRA", "Farmacista", 2)["id"], "2027-01-23"),
                   (emp("MB-SFR", "Farmacista", 1)["id"], "2027-01-30")]

    # Manager's manual requests, imported as locked assignments. Some of them conflict.
    pt_nav = emp("MI-NAV", "Farmacista", hours=24)
    manual = [
        (giulia["id"], "MI-NAV-2027-01-20-M", "Richiesta responsabile: inventario"),        # during ferie
        (duo_cl[0]["id"], "MI-DUO-2027-01-12-P", "Formazione nuovo gestionale"),
        (emp("MI-DUO", "Farmacista", 2)["id"], "MI-DUO-2027-01-12-P", "Formazione nuovo gestionale"),
    ] + [(pt_nav["id"], f"MI-NAV-2027-01-{d}-M", "Copertura promozione") for d in (25, 26, 27, 28, 29)]

    # --- write the graph --------------------------------------------------------------
    with connect(db) as c:
        for label, key in (("Pharmacy", "id"), ("Employee", "id"), ("Shift", "id"), ("Day", "date"),
                           ("Rule", "code"), ("Role", "name"), ("City", "id"), ("Region", "name")):
            run(c, f"CREATE INDEX FOR (n:{label}) ON (n.{key})")
        run(c, "UNWIND $xs AS r CREATE (:Region {name: r})", {"xs": REGIONS})
        run(c, "UNWIND $xs AS r CREATE (:Role {name: r})", {"xs": ROLES})
        run(c, """UNWIND $xs AS x MATCH (r:Region {name: x.region})
                  CREATE (:City {id: x.id, name: x.name})-[:IN]->(r)""",
            {"xs": [{"id": a, "name": b, "region": r} for a, b, r in CITIES]})
        run(c, """UNWIND $xs AS x MATCH (c:City {id: x.city})
                  CREATE (:Pharmacy {id: x.id, name: x.name, lat: x.lat, lon: x.lon, flagship: x.flag,
                          opening: '08:30-19:30'})-[:IN]->(c)""",
            {"xs": [{"id": a, "name": b, "city": cc, "lat": la, "lon": lo, "flag": f}
                    for a, b, cc, la, lo, f in PHARMACIES]})
        near = []
        for i, a in enumerate(PHARMACIES):
            for b in PHARMACIES[i + 1:]:
                d = km(a[3:5], b[3:5])
                if d <= NEAR_KM and city_region[a[2]] == city_region[b[2]]:
                    near.append({"a": a[0], "b": b[0], "km": d, "min": round(d * 2.4 + 5)})
        run(c, """UNWIND $xs AS x MATCH (a:Pharmacy {id: x.a}), (b:Pharmacy {id: x.b})
                  CREATE (a)-[:NEAR {km: x.km, minutes: x.min}]->(b)""", {"xs": near})

        run(c, """UNWIND $xs AS x MATCH (p:Pharmacy {id: x.home}), (r:Role {name: x.role})
                  CREATE (e:Employee {id: x.id, name: x.name, weekly_hours: x.weekly_hours, max_km: x.max_km})
                  CREATE (e)-[:HOME_STORE]->(p)
                  CREATE (e)-[:HAS_ROLE {albo: x.albo, albo_n: CASE WHEN x.albo THEN 'OF-' + x.id ELSE null END}]->(r)""",
            {"xs": employees})

        run(c, """UNWIND $xs AS x CREATE (:Day {date: x.date, weekday: x.weekday, festivo: x.festivo,
                  holiday: x.holiday, day_n: x.day_n, week: x.week})""", {"xs": days})
        run(c, """UNWIND $xs AS x MATCH (p:Pharmacy {id: x.pharmacy}), (d:Day {date: x.date})
                  CREATE (p)-[:HAS_SHIFT]->(s:Shift {id: x.id, date: x.date, slot: x.slot, start: x.start,
                          end: x.end, hours: x.hours, day_n: x.day_n, week: x.week, turno_festivo: x.turno_festivo})
                  CREATE (s)-[:ON]->(d)""", {"xs": shifts})
        reqs = [{"shift": s["id"], "role": r, "min": m} for s in shifts for r, m in s["req"].items()]
        run(c, """UNWIND $xs AS x MATCH (s:Shift {id: x.shift}), (r:Role {name: x.role})
                  CREATE (s)-[:REQUIRES {min: x.min}]->(r)""", {"xs": reqs})

        run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x.emp})
                  CREATE (e)-[:HAS_ABSENCE]->(:Absence {type: x.type, start: x.start, end: x.end})""",
            {"xs": absences})
        run(c, """MATCH (r:Region {name: $region})
                  CREATE (s:Strike {id: $id, date: $date, scope: $scope, category: $category})-[:AFFECTS]->(r)
                  WITH s MATCH (role:Role {name: 'Farmacista'}) CREATE (s)-[:AFFECTS]->(role)""",
            {k: strike[k] for k in ("id", "date", "scope", "category", "region")})
        run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x}), (s:Strike {id: $sid})
                  CREATE (e)-[:JOINS {declared_on: '2027-01-08'}]->(s)""", {"xs": strike["joins"], "sid": strike["id"]})
        run(c, """UNWIND $xs AS x MATCH (a:Employee {id: x[0]}), (b:Employee {id: x[1]})
                  CREATE (a)-[:CANNOT_WORK_WITH {reason: 'Conflitto segnalato dal responsabile'}]->(b)""",
            {"xs": [list(p) for p in cannot]})
        run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x[0]}), (d:Day {date: x[1]})
                  CREATE (e)-[:PREFERS_OFF]->(d)""", {"xs": [list(p) for p in prefers_off]})
        run(c, """UNWIND $xs AS x MATCH (e:Employee {id: x[0]}), (s:Shift {id: x[1]})
                  CREATE (e)-[:MANUAL {note: x[2]}]->(s)""", {"xs": [list(m) for m in manual]})
        run(c, """UNWIND $xs AS x CREATE (:Rule {code: x.code, severity: x.severity, text: x.text,
                  source: x.source, check: x.check})""", {"xs": RULES})

    return {"employees": len(employees), "pharmacies": len(PHARMACIES), "shifts": len(shifts),
            "near_links": len(near), "absences": len(absences), "rules": len(RULES)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = ap.parse_args()
    print(build(args.db))
