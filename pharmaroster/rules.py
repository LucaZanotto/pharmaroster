"""Planning rules. Each rule is stored in the graph as a (:Rule) node that carries its own
Cypher check, so the validator (and the agent) read the rules from the graph, not from code.

Every check receives $plan and returns rows with: shift, employee, pharmacy, msg.
"""

RULES = [
    {
        "code": "ALBO",
        "severity": "bloccante",
        "text": "In ogni turno aperto deve esserci almeno un farmacista iscritto all'albo.",
        "source": "L. 475/1968 e R.D. 1706/1938: la farmacia opera sotto la responsabilità di un farmacista abilitato e iscritto all'albo.",
        "check": """
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)
WHERE NOT EXISTS {
  MATCH (e:Employee)-[a:ASSIGNED]->(s)
  MATCH (e)-[h:HAS_ROLE]->(:Role {name: 'Farmacista'})
  WHERE a.plan = $plan AND h.albo = true
}
RETURN s.id AS shift, null AS employee, p.id AS pharmacy,
       "Nessun farmacista iscritto all'albo: " + p.name + ', ' + s.date + ' ' + s.slot AS msg
""",
    },
    {
        "code": "COPERTURA",
        "severity": "bloccante",
        "text": "Ogni turno deve avere il numero minimo di persone richiesto per ruolo.",
        "source": "Fabbisogno minimo definito dalla catena per farmacia e fascia oraria.",
        "check": """
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s:Shift)-[r:REQUIRES]->(role:Role)
OPTIONAL MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s)
WHERE (e)-[:HAS_ROLE]->(role)
WITH p, s, r, role, count(e) AS n
WHERE n < r.min
RETURN s.id AS shift, null AS employee, p.id AS pharmacy,
       'Copertura insufficiente: ' + p.name + ', ' + s.date + ' ' + s.slot + ' ha ' + toString(n) + ' ' + role.name + ' su ' + toString(r.min) + ' richiesti' AS msg
""",
    },
    {
        "code": "ASSENZA",
        "severity": "bloccante",
        "text": "Nessuno può essere assegnato durante ferie, malattia o permesso.",
        "source": "CCNL farmacie private e normativa su ferie e malattia.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:HAS_ABSENCE]->(ab:Absence)
WHERE ab.start <= s.date AND s.date <= ab.end
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + " è assegnato a " + p.name + ' il ' + s.date + " ma è in " + ab.type AS msg
""",
    },
    {
        "code": "SCIOPERO",
        "severity": "bloccante",
        "text": "Chi ha dichiarato adesione a uno sciopero non può essere assegnato quel giorno.",
        "source": "Art. 40 Costituzione; L. 146/1990 sui servizi pubblici essenziali.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:JOINS]->(st:Strike)
WHERE st.date = s.date
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + ' aderisce allo sciopero del ' + st.date + " ma è assegnato a " + p.name AS msg
""",
    },
    {
        "code": "DOPPIO_TURNO",
        "severity": "bloccante",
        "text": "Una persona fa al massimo un turno al giorno.",
        "source": "Regola interna della catena (turni da 5,5 ore, niente doppie fasce).",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, s.date AS date, collect(s.id) AS shifts
WHERE size(shifts) > 1
RETURN shifts[1] AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' ha ' + toString(size(shifts)) + ' turni il ' + date AS msg
""",
    },
    {
        "code": "DISTANZA",
        "severity": "bloccante",
        "text": "Si può lavorare solo nella propria farmacia o in una farmacia vicina (NEAR) della stessa regione.",
        "source": "Politica di mobilita della catena: trasferte entro 25 km, mai fuori regione.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)<-[:HAS_SHIFT]-(p:Pharmacy)
MATCH (e)-[:HOME_STORE]->(home:Pharmacy)
WHERE home <> p AND NOT EXISTS { MATCH (home)-[:NEAR]-(p) }
RETURN s.id AS shift, e.id AS employee, p.id AS pharmacy,
       e.name + ' (sede ' + home.name + ") è assegnato a " + p.name + ", che non è vicina o è in un'altra regione" AS msg
""",
    },
    {
        "code": "ORE_SETTIMANALI",
        "severity": "bloccante",
        "text": "Le ore settimanali non possono superare quelle del contratto.",
        "source": "Contratto individuale; CCNL farmacie private.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, s.week AS week, sum(s.hours) AS hours
WHERE hours > e.weekly_hours
RETURN null AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' ha ' + toString(hours) + ' ore nella settimana ' + toString(week) + ' su ' + toString(e.weekly_hours) + ' da contratto' AS msg
""",
    },
    {
        "code": "GIORNI_CONSECUTIVI",
        "severity": "bloccante",
        "text": "Al massimo 6 giorni lavorativi consecutivi.",
        "source": "D.Lgs. 66/2003, riposo settimanale.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)
WITH e, collect(DISTINCT s.day_n) AS days
UNWIND days AS d
WITH e, d, days
WHERE all(k IN range(d, d + 6) WHERE k IN days)
RETURN null AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' lavora 7 giorni di fila a partire dal giorno ' + toString(d) AS msg
""",
    },
    {
        "code": "INCOMPATIBILI",
        "severity": "avviso",
        "text": "Le coppie segnalate come incompatibili non dovrebbero lavorare nello stesso turno.",
        "source": "Segnalazioni del responsabile del personale.",
        "check": """
MATCH (x:Employee)-[:CANNOT_WORK_WITH]->(y:Employee)
MATCH (x)-[:ASSIGNED {plan: $plan}]->(s:Shift)<-[:ASSIGNED {plan: $plan}]-(y)
MATCH (p:Pharmacy)-[:HAS_SHIFT]->(s)
RETURN s.id AS shift, x.id AS employee, p.id AS pharmacy,
       x.name + " e " + y.name + ' sono nello stesso turno (' + p.name + ', ' + s.date + ' ' + s.slot + ')' AS msg
""",
    },
    {
        "code": "PREFERENZE",
        "severity": "avviso",
        "text": "Quando possibile si rispettano i giorni liberi richiesti.",
        "source": "Preferenze raccolte dai dipendenti.",
        "check": """
MATCH (e:Employee)-[a:ASSIGNED {plan: $plan}]->(s:Shift)-[:ON]->(d:Day)
MATCH (e)-[:PREFERS_OFF]->(d)
RETURN s.id AS shift, e.id AS employee, null AS pharmacy,
       e.name + ' aveva chiesto il ' + d.date + ' libero' AS msg
""",
    },
]
