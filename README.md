# PharmaRoster

**An AI staff-planning agent for a pharmacy chain, built on [Relate by Neo4j](https://relatedb.ai), the embedded graph database.**

Planning a month of shifts for a pharmacy chain is a connected-data problem. Who can cover the
afternoon in Borgo Roma depends on where people are based, which stores are close enough, who is a
registered pharmacist (in Italy a pharmacy cannot open without one), who is on holiday, sick or on
strike, and how many hours they already worked that week. PharmaRoster keeps all of that in one
Relate graph and puts an agent on top of it that plans, validates, repairs and explains.

Built for the Relate by Neo4j Hackathon 2026. All data is synthetic.

## What it does

- **Plans the month.** A deterministic solver fills 618 shifts in 12 pharmacies (Milan, Monza,
  Verona) for January 2027 with 63 employees, honouring the manager's manual requests first.
- **Validates against rules stored in the graph.** Each `(:Rule)` node carries its own Cypher check.
  The validator reads the rules from the graph, runs them and writes `(:Issue)` nodes linked to the
  rule they violate and to the shift, employee or pharmacy involved.
- **Explains with graph paths.** "Why not send someone from Milan to Verona?" The agent answers with
  the path: no `NEAR` relationship, different `Region`.
- **What-if replanning.** "Laura is sick from the 10th to the 12th" becomes an `(:Absence)` node; the
  agent replans only that window in a new plan version and reports what changed.
- **Keeps history.** Every change creates a new `(:PlanVersion)` derived from the previous one, so any
  decision can be compared or rolled back.

The demo data contains deliberate problems: a regional strike in Veneto on 15 January that leaves two
Verona pharmacies without a registered pharmacist, a manual request that puts someone to work during
their holiday, a part-timer booked over contract hours, and two colleagues flagged as incompatible
in the same shift.

## Quick start

```bash
git clone <this repo> && cd pharmaroster
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then put your ANTHROPIC_API_KEY in .env
streamlit run app.py
```

Without an API key everything except the chat works: the plan, the issues, the calendar, the graph
views and the Cypher console. From the command line:

```bash
python cli.py seed     # rebuild data/pharma.rl from the synthetic data (fixed seed)
python cli.py plan     # generate and validate the plan, no LLM needed
python cli.py issues   # list the problems of the latest plan version
python cli.py chat     # talk to the agent in the terminal
```

Try asking the assistant (it answers in the language you write in):

- "Plan January and tell me which problems are left."
- "Why is Farmacia Borgo Roma uncovered on the afternoon of January 15? Can someone come from Milan?"
- "Laura Longo is on sick leave from January 10 to 12. Replan those days."
- "Fix the blocking problems that can be fixed, and tell me what is left for me to decide."

The app has six sections: **Home** (what it is and a 3-step guide), **Assistant** (chat, with the graph
tools it used for each answer), **Problems** (one card per issue, with the rule, who could cover it and a
link to the graph), **Schedule** (chain heatmap, one pharmacy, one person), **Graph explorer** (the ontology
of the Relate graph, click a type to open its instances, plus a Cypher console) and **Rules** (the rules as stored in the graph).

## How we use Relate, and why

**Mode: single file.** The whole chain lives in `data/pharma.rl`, committed to this repo so you can
inspect it directly. A single file fits the use case: a planning office keeps one store per chain on
a laptop or a shared drive, there is no server to run, and the file can be versioned, copied and
sent to a colleague. Every operation opens its own connection with `relate.connect("data/pharma.rl")`
(read-only where it only reads), because Relate connections belong to one thread and Streamlit runs
callbacks on several.

**Why a graph.** Every planning question here is a traversal:

| Question | Path in the graph |
| --- | --- |
| Can Marco cover this shift? | `(Employee)-[:HOME_STORE]->(Pharmacy)-[:NEAR]-(Pharmacy)-[:HAS_SHIFT]->(Shift)` |
| Is a registered pharmacist on duty? | `(Shift)<-[:ASSIGNED]-(Employee)-[:HAS_ROLE {registered: true}]->(Role)` |
| Is he available? | `(Employee)-[:HAS_ABSENCE]->(Absence)`, `(Employee)-[:JOINS]->(Strike)-[:AFFECTS]->(Region)` |
| Why is this a problem? | `(Issue)-[:VIOLATES]->(Rule)`, `(Issue)-[:ABOUT]->(Shift)` |
| What changed? | `(PlanVersion)-[:DERIVED_FROM]->(PlanVersion)` |

The rules themselves are data. Adding a rule means adding a `(:Rule {code, severity, title, text, source, check})`
node; the validator and the agent pick it up without code changes.

**Agent and connected context.** The agent (Claude, via the Anthropic Messages API with tool use)
gets the graph schema in its system prompt and ten tools that read and write the Relate store:
`query_graph` (read-only Cypher), `generate_plan`, `list_issues`, `find_substitutes`, `assign`,
`unassign`, `record_absence`, `record_strike`, `repair_plan`, `explain_assignment`. The LLM never
invents assignments: it decides what to do, the deterministic engine computes, and the answer cites
graph paths. The Graph explorer starts from the **ontology**: one box per entity type (Region, City, Pharmacy,
Employee, Role, Shift, Day, Absence, Strike, PlanVersion, Issue, Rule) and one arrow per relationship
type, with live counts read from the store. Click a type to open its instances around it; click an
instance to see its properties and its neighbours (large groups such as 50 shifts are folded into one
node you can open). "Show in graph" on a problem opens that Issue directly. A second mode runs any
read-only Cypher you type and draws the result with Relate's `relate.viz` helper and neo4j-viz.

You can also query the store with Relate's own CLI or MCP server, for example
`relate --database ./data/pharma.rl --read-only "MATCH (i:Issue)-[:VIOLATES]->(r:Rule) RETURN r.code, count(i)"`.

## Graph model

Nodes: `Region`, `City`, `Pharmacy`, `Employee`, `Role`, `Day`, `Shift`, `Absence`, `Strike`,
`Rule`, `Issue`, `PlanVersion`.

```
(:Region)<-[:IN]-(:City)<-[:IN]-(:Pharmacy)-[:NEAR {km, minutes}]-(:Pharmacy)
(:Employee)-[:HOME_STORE]->(:Pharmacy)
(:Employee)-[:HAS_ROLE {registered, license_no}]->(:Role)
(:Pharmacy)-[:HAS_SHIFT]->(:Shift)-[:ON]->(:Day)
(:Shift)-[:REQUIRES {min}]->(:Role)
(:Employee)-[:ASSIGNED {plan, locked, source}]->(:Shift)
(:Employee)-[:MANUAL {note}]->(:Shift)
(:Employee)-[:HAS_ABSENCE]->(:Absence)
(:Employee)-[:JOINS]->(:Strike)-[:AFFECTS]->(:Region|:Role)
(:Employee)-[:CANNOT_WORK_WITH]->(:Employee)
(:Employee)-[:PREFERS_OFF]->(:Day)
(:PlanVersion)-[:HAS_ISSUE]->(:Issue)-[:VIOLATES]->(:Rule)
(:Issue)-[:ABOUT]->(:Shift|:Employee|:Pharmacy)
(:PlanVersion)-[:DERIVED_FROM]->(:PlanVersion)
```

`NEAR` links only pharmacies within 25 km and in the same region, so "never send staff to another
region" is a property of the graph, not an `if` in the code.

## Rules

| Code | Severity | Rule |
| --- | --- | --- |
| REGISTERED_PHARMACIST | blocking | Every open shift has at least one pharmacist registered with the Order (albo) |
| MIN_STAFF | blocking | Minimum staff per role per shift |
| ABSENCE | blocking | Nobody works during holiday, sick leave or personal leave |
| STRIKE | blocking | Nobody works on a strike they declared they join |
| ONE_SHIFT_PER_DAY | blocking | At most one shift per day |
| DISTANCE | blocking | Only the home store or a `NEAR` store in the same region |
| WEEKLY_HOURS | blocking | Weekly hours within contract |
| CONSECUTIVE_DAYS | blocking | At most 6 consecutive working days |
| INCOMPATIBLE | warning | Flagged pairs should not share a shift |
| DAY_OFF_REQUEST | warning | Requested days off are respected when possible |

## Project layout

```
app.py                  Streamlit UI: home, assistant, problems, schedule, graph explorer, rules
cli.py                  command line
seed.py                 synthetic data -> data/pharma.rl
pharmaroster/db.py      Relate connection helpers
pharmaroster/rules.py   rules and their Cypher checks (written into the graph as :Rule nodes)
pharmaroster/planner.py solver, validator, plan versions, substitutes, what-if
pharmaroster/agent.py   Claude agent: system prompt, tools, loop
pharmaroster/graphview.py Cypher result views (relate.viz + neo4j-viz) and the colour palette
pharmaroster/ontology.py  ontology explorer: schema from the store, click to open instances
pharmaroster/static/      vis-network (bundled, see THIRD_PARTY.md)
data/pharma.rl          the Relate store, with plan P1 already generated and validated
```

## Notes and limits

- The agent uses `claude-opus-5-5` with server-side refusal fallbacks enabled.
- The solver is greedy, not optimal; it is fast and predictable, and the agent repairs what is left.
- Distances are straight-line; the official night-duty rota and the full collective agreement are
  out of scope.

## License

MIT
