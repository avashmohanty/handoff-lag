import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime

from handoff_lag import cli
from handoff_lag.core import (analyse, item_flow, load_rows, load_status_map, load_transitions,
                              normalise_status_map, parse_time, what_if)
from handoff_lag.report import to_html, to_markdown, write_all

HERE = os.path.dirname(__file__)
SAMPLE = os.path.join(HERE, "..", "sample_data")

MAP = normalise_status_map({
    "active": ["Analyse", "Build", "Test"],
    "wait": ["Ready for Build", "Ready for Test"],
    "done": ["Done"],
})


def rows(*events):
    return [{"item_id": i, "entered_at": t, "status": s, "team": team} for i, t, s, team in events]


SIMPLE = rows(
    ("A", "2026-01-01T09:00:00", "Analyse", "BA"),
    ("A", "2026-01-02T09:00:00", "Ready for Build", "Dev"),   # waits 4 days
    ("A", "2026-01-06T09:00:00", "Build", "Dev"),
    ("A", "2026-01-08T09:00:00", "Ready for Test", "QA"),     # waits 1 day
    ("A", "2026-01-09T09:00:00", "Test", "QA"),
    ("A", "2026-01-10T09:00:00", "Done", "QA"),
)


class ParsingTests(unittest.TestCase):
    def test_timestamp_formats(self):
        self.assertEqual(parse_time("2026-03-04"), datetime(2026, 3, 4))
        self.assertEqual(parse_time("2026-03-04T10:15:00Z"), datetime(2026, 3, 4, 10, 15))
        self.assertEqual(parse_time("2026-03-04T10:15:00.123+05:30"), datetime(2026, 3, 4, 10, 15))
        self.assertEqual(parse_time("2026-03-04 10:15"), datetime(2026, 3, 4, 10, 15))

    def test_status_map_both_shapes(self):
        flat = normalise_status_map({"Build": "active", "Queue": "wait", "Closed": "done"})
        self.assertEqual(flat["queue"], "wait")
        self.assertEqual(MAP["ready for build"], "wait")
        with self.assertRaises(ValueError):
            normalise_status_map({"Build": "busy"})

    def test_column_aliases(self):
        items = load_rows([{"Key": "X-1", "Changed Date": "2026-01-01", "State": "Build", "Assignment Group": "Dev"}])
        self.assertEqual(items["X-1"].events[0][2], "Dev")

    def test_missing_column(self):
        with self.assertRaises(ValueError):
            load_rows([{"Key": "X-1", "State": "Build"}])


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.items = load_rows(SIMPLE)

    def test_item_lead_active_wait(self):
        f = item_flow(self.items["A"], MAP, datetime(2026, 2, 1))
        self.assertTrue(f.done)
        self.assertAlmostEqual(f.lead_days, 9.0)
        self.assertAlmostEqual(f.wait_days, 5.0)
        self.assertAlmostEqual(f.active_days, 4.0)
        self.assertAlmostEqual(f.flow_efficiency, 4 / 9)

    def test_waits_attributed_to_handoff_between_teams(self):
        a = analyse(self.items, MAP)
        top = a.handoffs[0]
        self.assertEqual((top.from_team, top.to_team, top.total), ("BA", "Dev", 4.0))
        self.assertEqual((a.handoffs[1].from_team, a.handoffs[1].to_team), ("Dev", "QA"))

    def test_in_flight_item_waits_until_as_of(self):
        items = load_rows(rows(("B", "2026-01-01", "Build", "Dev"), ("B", "2026-01-03", "Ready for Test", "QA")))
        a = analyse(items, MAP, datetime(2026, 1, 10))
        self.assertFalse(a.flows[0].done)
        self.assertAlmostEqual(a.handoffs[0].total, 7.0)
        self.assertEqual(a.summary()["done"], 0)

    def test_unknown_status_is_reported_and_treated_as_active(self):
        items = load_rows(rows(("C", "2026-01-01", "Build", "Dev"), ("C", "2026-01-02", "Parked", "Dev"),
                               ("C", "2026-01-05", "Done", "Dev")))
        a = analyse(items, MAP)
        self.assertEqual(a.unknown_statuses, ["Parked"])
        self.assertAlmostEqual(a.flows[0].wait_days, 0.0)

    def test_what_if_only_shrinks_worst_handoffs(self):
        evs = []
        for n in range(5):
            evs += rows((f"I{n}", "2026-01-01", "Analyse", "BA"), (f"I{n}", "2026-01-02", "Ready for Build", "Dev"),
                        (f"I{n}", "2026-01-12", "Build", "Dev"), (f"I{n}", "2026-01-13", "Ready for Test", "QA"),
                        (f"I{n}", "2026-01-14", "Test", "QA"), (f"I{n}", "2026-01-15", "Done", "QA"))
        a = analyse(load_rows(evs), MAP)
        wi = what_if(a, top_n=1)
        self.assertEqual(wi["typical_wait_days"], 1.0)
        self.assertEqual((wi["median_before"], wi["median_after"]), (14.0, 5.0))


class SampleDataTests(unittest.TestCase):
    """Locks in the measured result quoted in the README."""

    def setUp(self):
        self.a = analyse(load_transitions(os.path.join(SAMPLE, "transitions.csv")),
                         load_status_map(os.path.join(SAMPLE, "status_map.json")))

    def test_seeded_bottlenecks_rank_top_three(self):
        with open(os.path.join(SAMPLE, "seeded_bottlenecks.json")) as fh:
            seeded = {(d["from_team"], d["to_team"]) for d in json.load(fh)}
        found = {(h.from_team, h.to_team) for h in self.a.handoffs[:3]}
        self.assertEqual(found, seeded)

    def test_headline_numbers(self):
        s = self.a.summary()
        self.assertEqual(s["wait_share_pct"], 65.0)
        self.assertEqual(s["top3_share_pct"], 87.3)
        wi = what_if(self.a, 3)
        self.assertEqual((wi["median_before"], wi["median_after"]), (34.5, 17.8))

    def test_cli_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["--transitions", os.path.join(SAMPLE, "transitions.csv"),
                          "--status-map", os.path.join(SAMPLE, "status_map.json"), "--out", tmp])
            self.assertIn("from 34.5 to 17.8 days", out.getvalue())
            for name in ("report.md", "handoffs.csv", "items.csv", "report.html"):
                self.assertGreater(os.path.getsize(os.path.join(tmp, name)), 200)
        self.assertIn("Created by Avash Mohanty", to_markdown(self.a))
        self.assertIn("from \\ to", to_html(self.a))


if __name__ == "__main__":
    unittest.main()
