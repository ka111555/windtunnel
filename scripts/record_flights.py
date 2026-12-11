"""Record live flights for the dashboard's Flight Replay and the demo video.

Flies one held-out task twice with the same model — once with the shipped
skill, once with the evolved skill — streaming each run live and saving the
event stream (with real timestamps) to web/data/flights/. Each pair is flown
once and kept as it came out; the trials are also written to the graph
(generation 55, "live flights").

    python scripts/record_flights.py relate/L3-vector-cities nemotron-lightning
"""
from __future__ import annotations

import json
import sys

from windtunnel.harness.live import run_live
from windtunnel.paths import DATA, WEB_DATA

LIVE_GEN = 55


def main(task: str, model: str) -> None:
    out_dir = WEB_DATA / "flights"
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = task.split("/")[-1]
    index_path = out_dir / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else []
    pair = {"task": task, "model": model, "runs": {}}
    for arm in ("shipped_skill", "evolved_skill"):
        print(f"\n===== {arm} =====")
        name = f"{slug}.{model}.{arm}.json"
        res = run_live(task, arm, model, store_path=str(DATA / "windtunnel.rl"),
                       record=str(out_dir / name), generation=LIVE_GEN)
        pair["runs"][arm] = {"file": f"flights/{name}", "passed": res["passed"],
                             "tokens": res["tokens"], "steps": res["steps"], "wall_s": res["wall_s"]}
    index = [p for p in index if not (p["task"] == task and p["model"] == model)] + [pair]
    index_path.write_text(json.dumps(index, indent=1))
    print("\nrecorded:", json.dumps(pair, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "relate/L3-vector-cities",
         sys.argv[2] if len(sys.argv) > 2 else "nemotron-lightning")
