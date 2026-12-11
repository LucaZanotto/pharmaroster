"""Interactive graph views of the Relate store, rendered with Relate's viz helper (neo4j-viz)."""
from __future__ import annotations

from .db import DEFAULT_DB, connect

# One colour per label, used in every view and in the legend.
COLORS = {
    "Region": "#0F766E", "City": "#0D9488", "Pharmacy": "#10B981", "Employee": "#2563EB",
    "Role": "#6366F1", "Absence": "#0EA5E9", "Strike": "#DB2777", "Shift": "#F59E0B",
    "Day": "#CA8A04", "PlanVersion": "#64748B", "Issue": "#EF4444", "Rule": "#A855F7",
}
ICONS = {
    "Region": "🗺️", "City": "🏙️", "Pharmacy": "💊", "Employee": "👤", "Role": "🎓", "Absence": "🌴",
    "Strike": "✊", "Shift": "🕒", "Day": "📅", "PlanVersion": "🗂️", "Issue": "⚠️", "Rule": "📜",
}
DOMAINS = {
    "Chain": ["Region", "City", "Pharmacy"], "People": ["Employee", "Role", "Absence", "Strike"],
    "Calendar": ["Shift", "Day"], "Plan & rules": ["PlanVersion", "Issue", "Rule"],
}
SIZES = {"Region": 46, "City": 40, "Pharmacy": 36, "Rule": 34, "Issue": 34, "Strike": 32,
         "Employee": 28, "Role": 30, "Shift": 26, "Day": 22, "Absence": 26, "PlanVersion": 28}
CAPTIONS = {"Shift": "id", "Issue": "rule", "Rule": "code", "Day": "date", "Absence": "type",
            "Strike": "id", "PlanVersion": "id", "Role": "name"}

VIEWS = {
    "overview": {
        "title": "Everything except shifts",
        "help": "The whole chain in one picture: regions, cities, pharmacies and NEAR links, every employee with "
                "their home store and role, absences, the strike, the rules and the open problems of this plan. "
                "Shifts are left out (there are 618); open a person or a problem to see them.",
        "cypher": """
MATCH p = (:Pharmacy)-[:IN]->(:City)-[:IN]->(:Region) RETURN p
UNION ALL MATCH p = (:Pharmacy)-[:NEAR]->(:Pharmacy) RETURN p
UNION ALL MATCH p = (:Role)<-[:HAS_ROLE]-(:Employee)-[:HOME_STORE]->(:Pharmacy) RETURN p
UNION ALL MATCH p = (:Employee)-[:HAS_ABSENCE|CANNOT_WORK_WITH]->() RETURN p
UNION ALL MATCH p = (:Employee)-[:JOINS]->(:Strike)-[:AFFECTS]->() RETURN p
UNION ALL MATCH p = (:PlanVersion {id: $plan})-[:HAS_ISSUE]->(:Issue)-[:VIOLATES]->(:Rule) RETURN p
UNION ALL MATCH p = (:PlanVersion {id: $plan})-[:HAS_ISSUE]->(:Issue)-[:ABOUT]->(x) WHERE x:Employee OR x:Pharmacy RETURN p""",
    },
    "chain": {
        "title": "Chain map",
        "help": "Regions, cities and pharmacies. NEAR links connect stores within 25 km in the same region: "
                "this is what decides where staff can be sent.",
        "cypher": """
MATCH p1 = (:Pharmacy)-[:IN]->(:City)-[:IN]->(:Region)
OPTIONAL MATCH p2 = (:Pharmacy)-[:NEAR]->(:Pharmacy)
RETURN collect(DISTINCT p1) AS a, collect(DISTINCT p2) AS b""",
    },
    "pharmacy": {
        "title": "A pharmacy and its team",
        "help": "The store, its city and region, the people based there with their roles, their absences "
                "and strikes, and the nearby stores they can be sent to.",
        "cypher": """
MATCH (p:Pharmacy {id: $id})
MATCH p1 = (p)-[:IN]->(:City)-[:IN]->(:Region)
OPTIONAL MATCH p2 = (p)<-[:HOME_STORE]-(e:Employee)-[:HAS_ROLE]->(:Role)
OPTIONAL MATCH p3 = (e)-[:HAS_ABSENCE|JOINS|CANNOT_WORK_WITH]->()
OPTIONAL MATCH p4 = (p)-[:NEAR]-(:Pharmacy)
RETURN p1, collect(DISTINCT p2) AS a, collect(DISTINCT p3) AS b, collect(DISTINCT p4) AS c""",
    },
    "employee": {
        "title": "A person",
        "help": "Home store, role and registration, absences, strikes, requests, and the shifts this person "
                "works in the selected plan during the selected week.",
        "cypher": """
MATCH (e:Employee {id: $id})
MATCH p1 = (e)-[:HOME_STORE]->(:Pharmacy)-[:IN]->(:City)
MATCH p2 = (e)-[:HAS_ROLE]->(:Role)
OPTIONAL MATCH p3 = (e)-[:HAS_ABSENCE|JOINS|CANNOT_WORK_WITH|PREFERS_OFF]->()
OPTIONAL MATCH p4 = (e)-[a:ASSIGNED]->(s:Shift)<-[:HAS_SHIFT]-(:Pharmacy)
WHERE a.plan = $plan AND s.week = $week
RETURN p1, p2, collect(DISTINCT p3) AS a, collect(DISTINCT p4) AS b""",
    },
    "issue": {
        "title": "A problem in context",
        "help": "The rule that is violated, the shift and pharmacy involved, the stores nearby, and the "
                "registered pharmacists who could cover it, with their absences and strikes.",
        "cypher": """
MATCH (i:Issue {id: $id})
MATCH p1 = (i)-[:VIOLATES]->(:Rule)
OPTIONAL MATCH p2 = (i)-[:ABOUT]->(:Shift)<-[:HAS_SHIFT]-(:Pharmacy)-[:IN]->(:City)-[:IN]->(:Region)
OPTIONAL MATCH p3 = (i)-[:ABOUT]->(:Shift)<-[:HAS_SHIFT]-(:Pharmacy)-[:NEAR*0..1]-(:Pharmacy)
                    <-[:HOME_STORE]-(e:Employee)-[:HAS_ROLE {registered: true}]->(:Role {name: 'Pharmacist'})
OPTIONAL MATCH p4 = (e)-[:HAS_ABSENCE|JOINS]->()
OPTIONAL MATCH p5 = (i)-[:ABOUT]->(:Employee)-[:HOME_STORE|HAS_ABSENCE]->()
RETURN p1, collect(DISTINCT p2) AS a, collect(DISTINCT p3) AS b, collect(DISTINCT p4) AS c, collect(DISTINCT p5) AS d""",
    },
}


def render(cypher: str, params: dict | None = None, height: int = 620, db=DEFAULT_DB) -> tuple[str, dict]:
    """Run a query and return (standalone HTML, stats). Raises ValueError if nothing graph-like comes back."""
    from relate.viz import render_html, to_visualization_graph

    with connect(db, read_only=True) as c:
        vg = to_visualization_graph(c.execute(cypher, params or {}), node_caption=CAPTIONS)
    counts: dict[str, int] = {}
    sizes = {}
    for n in vg.nodes:
        labels = n.properties.get("labels") or []
        label = labels[0] if labels else ""
        counts[label] = counts.get(label, 0) + 1
        n.color = COLORS.get(label, "#868E96")
        if label == "Pharmacy":
            n.caption = n.caption.replace("Farmacia ", "")
        elif label == "Employee":
            first, _, last = n.caption.partition(" ")
            n.caption = f"{first[0]}. {last}" if last else first
        n.caption_size = 2
        sizes[n.id] = SIZES.get(label, 14)
    vg.resize_nodes(sizes=sizes, node_radius_min_max=None)
    vg.set_legend(nodes={k: COLORS.get(k, "#868E96") for k in sorted(counts)})
    html = render_html(vg, height=f"{height}px", theme="light", fit=True).data
    return html, {"nodes": len(vg.nodes), "relationships": len(vg.relationships), "by_label": counts}
