"""Command line entry point.

python cli.py seed            rebuild data/pharma.rl from synthetic data
python cli.py plan            generate and validate the January plan (no LLM needed)
python cli.py issues          list problems of the latest plan version
python cli.py chat            talk to the agent (needs ANTHROPIC_API_KEY)
"""
import sys

from pharmaroster import planner
from pharmaroster.db import DEFAULT_DB


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "chat"
    if cmd == "seed":
        import seed
        print(seed.build(DEFAULT_DB))
    elif cmd == "plan":
        r = planner.generate_plan(DEFAULT_DB, "Generated from the CLI")
        print(f"{r['plan']}: {r['assignments']} assignments, {r['blocking']} blocking, {r['warnings']} warnings")
        for i in r["issues"]:
            print(f"  [{i['severity']}] {i['rule']}: {i['msg']}")
    elif cmd == "issues":
        plan = planner.latest_plan(DEFAULT_DB)
        for i in planner.list_issues(plan, None, DEFAULT_DB):
            print(f"[{i['severity']}] {i['rule']}: {i['msg']}")
    elif cmd == "chat":
        from pharmaroster.agent import Agent
        agent = Agent(DEFAULT_DB, on_tool=lambda n, i, o: print(f"  - {n} {i}"))
        print("PharmaRoster assistant. Type a request (empty line to quit).")
        while True:
            text = input("> ").strip()
            if not text:
                break
            print(agent.ask(text), "\n")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
