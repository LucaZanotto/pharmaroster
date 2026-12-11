"""Planning rules. Each rule is stored in the graph as a (:Rule) node that carries its own
Cypher check, so the validator (and the agent) read the rules from the graph, not from code.

Every check receives $plan and returns rows with: shift, employee, pharmacy, msg.
"""

RULES = [
    {
        "code": "REGISTERED_PHARMACIST",
        "severity": "blocking",
        "title": "Registered pharmacist on duty",
        "text": "Every open shift needs at least one pharmacist registered with the Order of Pharmacists (albo).",
        "source": "Italian law (L. 475/1968, R.D. 1706/1938): a pharmacy operates under a registered pharmacist.",
        "check": """
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
WHERE NOT EXISTS {
  MATCH (e:Employee)-[a:ASSIGNED]->(s)
  MATCH (e)-[h:HAS_ROLE]->(:Role {name: 'Pharmacist'})
  WHERE a.plan = $plan AND h.registered = true
}
RETURN s.id AS shift, null AS employee, p.id AS pharmacy,
       'No registered pharmacist at ' + p.name + ' on ' + s.date + ' (' + s.slot + ')' AS msg
""",
    },
    {
        "code": "MIN_STAFF",
        "severity": "blocking",
        "title": "Minimum staff per role",
        "text": "Every shift needs the minimum number of people per role.",
        "source": "Staffing minimums set by the chain per store and time slot.",
        "check": """
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)-[r:REQUIRES]->(role:Role)
OPTIONAL MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s)
WHERE (e)-[:HAS_ROLE]->(role)
WITH p, s, r, role, count(e) AS n
WHERE n < r.min
RETURN s.id AS shift, null AS employee, p.id AS pharmacy,
       p.name + ' on ' + s.date + ' (' + s.slot + ') has ' + toString(n) + ' of ' + toString(r.min) + ' ' + toLower(role.name) + '(s) needed' AS msg
""",
    },
    {
        "code": "ABSENCE",
        "severity": "blocking",
        "title": "No work during absences",
        "text": "Nobody can be scheduled during holiday, sick leave or personal leave.",
        "source": "National collective agreement for private pharmacies; labour law.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:HAS_ABSENCE]->(ab:Absence)
WHERE ab.start <= s.date AND s.date <= ab.end
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + ' is scheduled at ' + p.name + ' on ' + s.date + ' but is on ' + ab.type AS msg
""",
    },
    {
        "code": "STRIKE",
        "severity": "blocking",
        "title": "Respect declared strikes",
        "text": "Someone who declared they join a strike cannot be scheduled that day.",
        "source": "Art. 40 of the Italian Constitution; L. 146/1990 on essential public services.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:JOINS]->(st:Strike)
WHERE st.date = s.date
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + ' joins the strike on ' + st.date + ' but is scheduled at ' + p.name AS msg
""",
    },
    {
        "code": "ONE_SHIFT_PER_DAY",
        "severity": "blocking",
        "title": "One shift per day",
        "text": "A person works at most one shift per day.",
        "source": "Chain policy (5.5-hour shifts, no double slots).",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, s.date AS date, collect(s.id) AS shifts
WHERE size(shifts) > 1
RETURN shifts[1] AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' has ' + toString(size(shifts)) + ' shifts on ' + date AS msg
""",
    },
    {
        "code": "DISTANCE",
        "severity": "blocking",
        "title": "Home store or a nearby store only",
        "text": "Staff work only in their home store or in a NEAR store of the same region.",
        "source": "Chain mobility policy: transfers within 25 km, never across regions.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:HOME_STORE]->(home:Pharmacy)
WHERE home <> p AND NOT EXISTS { MATCH (home)-[:NEAR]-(p) }
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + ' (based at ' + home.name + ') is scheduled at ' + p.name + ', which is not nearby or is in another region' AS msg
""",
    },
    {
        "code": "WEEKLY_HOURS",
        "severity": "blocking",
        "title": "Contract hours",
        "text": "Weekly hours cannot exceed the contract.",
        "source": "Individual contract; national collective agreement.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, s.week AS week, sum(s.hours) AS hours
WHERE hours > e.weekly_hours
RETURN null AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' has ' + toString(hours) + ' hours in week ' + toString(week) + ' (contract: ' + toString(e.weekly_hours) + ')' AS msg
""",
    },
    {
        "code": "CONSECUTIVE_DAYS",
        "severity": "blocking",
        "title": "Weekly rest",
        "text": "At most 6 consecutive working days.",
        "source": "D.Lgs. 66/2003 on working time and weekly rest.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, collect(DISTINCT s.day_n) AS days
UNWIND days AS d
WITH e, d, days
WHERE all(k IN range(d, d + 6) WHERE k IN days)
RETURN null AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' works 7 days in a row starting on day ' + toString(d) AS msg
""",
    },
    {
        "code": "INCOMPATIBLE",
        "severity": "warning",
        "title": "Incompatible colleagues",
        "text": "Pairs flagged as incompatible should not share a shift.",
        "source": "Reports from the HR manager.",
        "check": """
MATCH (x:Employee)-[:CANNOT_WORK_WITH]->(y:Employee)
MATCH (x)-[:ASSIGNED {plan: $plan}]->(s:Shift)<-[:ASSIGNED {plan: $plan}]-(y)
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s)
RETURN s.id AS shift, x.id AS employee, p.id AS pharmacy,
       x.name + ' and ' + y.name + ' share a shift (' + p.name + ', ' + s.date + ' ' + s.slot + ')' AS msg
""",
    },
    {
        "code": "DAY_OFF_REQUEST",
        "severity": "warning",
        "title": "Requested days off",
        "text": "Requested days off are respected when possible.",
        "source": "Preferences collected from staff.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)-[:ON]->(d:Day)
MATCH (e)-[:PREFERS_OFF]->(d)
RETURN s.id AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' asked for ' + d.date + ' off' AS msg
""",
    },
]
