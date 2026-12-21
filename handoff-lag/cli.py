"""Command line entry point: python -m handoff_lag --transitions ... --status-map ..."""
from __future__ import annotations

import argparse
import sys

from .core import analyse, load_status_map, load_transitions, parse_time, what_if
from .report import write_all


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="handoff_lag", description="Find where work waits between teams.")
    p.add_argument("--transitions", required=True, help="CSV: one row per status change (item_id, entered_at, status, team)")
    p.add_argument("--status-map", required=True, help="JSON mapping each status to active / wait / done")
    p.add_argument("--as-of", help="end time for items still in flight (default: latest event)")
    p.add_argument("--top", type=int, default=3, help="how many worst handoffs to use in the what-if (default 3)")
    p.add_argument("--out", default="out", help="output folder (default ./out)")
    a = p.parse_args(argv)

    analysis = analyse(load_transitions(a.transitions), load_status_map(a.status_map),
                       parse_time(a.as_of) if a.as_of else None)
    s = analysis.summary()
    wi = what_if(analysis, a.top)
    paths = write_all(analysis, a.out, a.top)

    print(f"{s['done']} finished items: median lead time {s['median_lead_days']} days, "
          f"{s['wait_share_pct']}% of it spent waiting.")
    print(f"Top 3 handoffs hold {s['top3_share_pct']}% of all waiting days:")
    for i, h in enumerate(analysis.handoffs[:3], 1):
        print(f"  {i}. {h.from_team} -> {h.to_team}: {h.total:.0f} days over {h.count} handoffs (median {h.median:.1f})")
    print(f"If the top {a.top} waited a typical {wi['typical_wait_days']} days, median lead time would drop "
          f"from {wi['median_before']} to {wi['median_after']} days ({wi['cut_pct']}% faster).")
    if analysis.unknown_statuses:
        print("Note: statuses missing from the status map were treated as active: " + ", ".join(analysis.unknown_statuses))
    for path in paths:
        print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
