"""Regenerate the synthetic sample data. Deterministic (fixed seed).

"Harbor Lane" is a fictional organisation; teams are generic functions.
Three handoffs are deliberately slow so you can check the tool finds them:
Design -> Build, Build -> Risk & Compliance, Test -> Release.

    python scripts/make_sample_data.py
"""
import csv
import json
import os
import random
from datetime import datetime, timedelta

SEED = 7
START = datetime(2026, 7, 1, 9, 0)
AS_OF = datetime(2026, 12, 4, 17, 0)
N_ITEMS = 120
OUT = os.path.join(os.path.dirname(__file__), "..", "sample_data")

STATUS_MAP = {
    "active": ["Triage", "Design", "Build", "Risk Review", "Test", "Release"],
    "wait": ["Ready for Design", "Ready for Build", "Awaiting Risk Review", "Ready for Test",
             "Awaiting Release Window"],
    "done": ["Done"],
}

SEEDED_BOTTLENECKS = [("Design", "Build"), ("Build", "Risk & Compliance"), ("Test", "Release")]


def days(rng, lo, hi, skew=1.0):
    """Right-skewed duration in days between lo and hi."""
    return lo + (hi - lo) * (rng.random() ** skew)


def main():
    rng = random.Random(SEED)
    rows = []
    for n in range(1, N_ITEMS + 1):
        iid = f"HL-{2000 + n}"
        t = START + timedelta(days=rng.uniform(0, 140), hours=rng.randint(0, 6))
        steps = [("Triage", "Intake", days(rng, 0.3, 1.5)),
                 ("Ready for Design", "Design", days(rng, 0.5, 2.5, 1.5)),
                 ("Design", "Design", days(rng, 1.5, 5)),
                 ("Ready for Build", "Build", days(rng, 3, 14, 1.3)),          # seeded: no build capacity planned
                 ("Build", "Build", days(rng, 2, 8))]
        if rng.random() < 0.6:
            steps += [("Awaiting Risk Review", "Risk & Compliance", days(rng, 4, 18, 1.2)),  # seeded: one reviewer
                      ("Risk Review", "Risk & Compliance", days(rng, 0.3, 1.2))]
        steps += [("Ready for Test", "Test", days(rng, 0.5, 2.5, 1.5)),
                  ("Test", "Test", days(rng, 1, 3))]
        if rng.random() < 0.2:  # rework loop
            steps += [("Ready for Build", "Build", days(rng, 0.5, 2.5)),
                      ("Build", "Build", days(rng, 0.5, 2)),
                      ("Ready for Test", "Test", days(rng, 0.3, 1.5)),
                      ("Test", "Test", days(rng, 0.5, 1.5))]
        steps += [("Awaiting Release Window", "Release", days(rng, 2.5, 12, 1.1)),  # seeded: fortnightly window
                  ("Release", "Release", days(rng, 0.1, 0.4))]
        for status, team, dur in steps:
            if t > AS_OF:
                break
            rows.append([iid, t.strftime("%Y-%m-%dT%H:%M:%S"), status, team])
            t += timedelta(days=dur)
        else:
            if t <= AS_OF:
                rows.append([iid, t.strftime("%Y-%m-%dT%H:%M:%S"), "Done", "Release"])

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "transitions.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["item_id", "entered_at", "status", "team"])
        w.writerows(rows)
    with open(os.path.join(OUT, "status_map.json"), "w") as fh:
        json.dump(STATUS_MAP, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(OUT, "seeded_bottlenecks.json"), "w") as fh:
        json.dump([{"from_team": a, "to_team": b} for a, b in SEEDED_BOTTLENECKS], fh, indent=2)
        fh.write("\n")
    print(f"wrote {len(rows)} transitions for {N_ITEMS} items to {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()
