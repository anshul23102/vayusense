"""Ask the live agents a fixed set of questions: `python -m agents.evaluate [n]`.

For each, did they call the tool the question needs, and does every figure in the
answer appear in what the tools returned? Needs a Gemini key; each question costs
several model calls. Writes benchmark/agents.json."""
from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

OUT = Path(__file__).resolve().parents[1] / "benchmark" / "agents.json"

QUESTIONS = [
    # (question, tools of which at least one must be called)
    ("Is it safe for my child to play outside in Delhi?", {"get_city_snapshot"}),
    ("Has Mumbai's air really improved since last year, or was it just the weather?", {"get_analysis"}),
    ("Is very bad air expected in Delhi in the next few days?", {"get_analysis", "get_forecast"}),
    ("When should I wear an N95 mask?", {"retrieve_guidelines"}),
    ("Why is India's PM2.5 standard higher than the WHO one?", {"retrieve_guidelines"}),
    ("Which parts of Bengaluru have the worst air?", {"get_worst_stations"}),
    ("Will Pune's air be worse tomorrow?", {"get_forecast"}),
    ("Which cities need attention right now?", {"get_active_alerts_tool", "get_live_ranking"}),
    ("Which city has the worst air right now?", {"get_live_ranking"}),
]


def main() -> None:
    load_dotenv()
    from fastapi.testclient import TestClient
    from app import main as app

    count = int(sys.argv[1]) if len(sys.argv) > 1 else len(QUESTIONS)
    rows = []
    with TestClient(app.app) as client:  # one event loop for the whole run
        for i, (question, expected) in enumerate(QUESTIONS[:count]):
            if i:
                time.sleep(30)  # free-tier requests per minute
            reply = client.post("/api/ask", json={"question": question}, headers={"x-forwarded-for": f"10.0.0.{i}"}).json()
            if "error" in reply:
                print(f"{question}\n  failed: {reply['error']}", flush=True)
                rows.append({"question": question, "error": reply["error"]})
                continue
            called = [t["tool"] for t in reply["trace"]]
            rows.append({"question": question, "tools": called, "right_tool": bool(expected & set(called)),
                         **reply["check"], "answer": reply["answer"]})
            print(f"{question}\n  {called}\n  right tool: {rows[-1]['right_tool']}  figures: {reply['check']}", flush=True)
    done = [r for r in rows if "error" not in r]
    OUT.write_text(json.dumps({
        "run_on": str(date.today()), "model": app.root_agent.sub_agents[0].model,
        "asked": len(rows), "answered": len(done),
        "right_tool": sum(r["right_tool"] for r in done),
        "figures_checked": sum(r["checked"] for r in done),
        "figures_unsupported": sum(len(r["unsupported"]) for r in done),
        "rows": rows,
    }, indent=1) + "\n")
    print({k: v for k, v in json.loads(OUT.read_text()).items() if k != "rows"})


if __name__ == "__main__":
    main()
