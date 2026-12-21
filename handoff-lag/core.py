"""Core logic for handoff-lag: measure how long work waits between teams.

Input is a status-history export (one row each time an item entered a
status), which Jira, Azure DevOps, ServiceNow, Smartsheet and most
trackers can produce. A small JSON file says which statuses are real
work ("active"), which are queues ("wait") and which mean finished
("done"). Python standard library only.
"""
from __future__ import annotations

import csv
import json
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

ALIASES = {
    "item_id": ["item_id", "id", "key", "issue key", "work item id", "ticket", "number"],
    "entered_at": ["entered_at", "changed_at", "timestamp", "date", "created", "transition date", "changed date"],
    "status": ["status", "to_status", "to status", "state", "new value"],
    "team": ["team", "owner_team", "assignment group", "group", "queue", "area"],
}

TIME_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M",
                "%Y-%m-%d", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%d/%m/%Y", "%m/%d/%Y")

CATEGORIES = ("active", "wait", "done")


def parse_time(value: str) -> datetime:
    value = (value or "").strip().replace("Z", "")
    if "+" in value[10:]:
        value = value[: 10 + value[10:].index("+")]
    if "." in value[19:20]:
        value = value[:19]
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"unrecognised timestamp: {value!r}")


def _resolve(header: Iterable[str]) -> Dict[str, str]:
    lowered = {h.strip().lower(): h for h in header}
    out = {}
    for canonical, opts in ALIASES.items():
        for o in opts:
            if o in lowered:
                out[canonical] = lowered[o]
                break
    missing = [c for c in ("item_id", "entered_at", "status") if c not in out]
    if missing:
        raise ValueError(f"CSV is missing required column(s): {', '.join(missing)}")
    return out


def load_status_map(path: str) -> Dict[str, str]:
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    return normalise_status_map(raw)


def normalise_status_map(raw: dict) -> Dict[str, str]:
    """Accept {"Build": "active", ...} or {"active": [...], "wait": [...], "done": [...]}."""
    if all(k in CATEGORIES for k in raw) and all(isinstance(v, list) for v in raw.values()):
        flat = {s: cat for cat, names in raw.items() for s in names}
    else:
        flat = dict(raw)
    bad = {s: c for s, c in flat.items() if c not in CATEGORIES}
    if bad:
        raise ValueError(f"status map categories must be one of {CATEGORIES}: {bad}")
    return {s.strip().lower(): c for s, c in flat.items()}


@dataclass
class Segment:
    status: str
    team: str
    category: str
    start: datetime
    end: datetime

    @property
    def days(self) -> float:
        return (self.end - self.start).total_seconds() / 86400.0


@dataclass
class Item:
    item_id: str
    events: List[Tuple[datetime, str, str]] = field(default_factory=list)  # (when, status, team)


def load_transitions(path: str) -> Dict[str, Item]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = _resolve(reader.fieldnames or [])
        return load_rows(reader, cols)


def load_rows(rows: Iterable[dict], cols: Optional[Dict[str, str]] = None) -> Dict[str, Item]:
    items: Dict[str, Item] = {}
    for row in rows:
        if cols is None:
            cols = _resolve(row.keys())
        iid = (row.get(cols["item_id"]) or "").strip()
        if not iid:
            continue
        team = (row.get(cols["team"]) or "").strip() if "team" in cols else ""
        items.setdefault(iid, Item(iid)).events.append(
            (parse_time(row[cols["entered_at"]]), row[cols["status"]].strip(), team or "(unassigned)"))
    for it in items.values():
        it.events.sort(key=lambda e: e[0])
    return items


def categorise(status: str, status_map: Dict[str, str], unknown: Optional[set] = None) -> str:
    cat = status_map.get(status.strip().lower())
    if cat is None:
        if unknown is not None:
            unknown.add(status)
        return "active"  # conservative: never inflate waiting time with a guess
    return cat


def segments(item: Item, status_map: Dict[str, str], as_of: datetime, unknown: Optional[set] = None) -> List[Segment]:
    segs = []
    for i, (when, status, team) in enumerate(item.events):
        cat = categorise(status, status_map, unknown)
        if cat == "done":
            break
        end = item.events[i + 1][0] if i + 1 < len(item.events) else as_of
        if end > when:
            segs.append(Segment(status, team, cat, when, end))
    return segs


def is_done(item: Item, status_map: Dict[str, str]) -> bool:
    return bool(item.events) and categorise(item.events[-1][1], status_map) == "done"


@dataclass
class Wait:
    item_id: str
    from_team: str
    to_team: str
    status: str
    days: float


@dataclass
class ItemFlow:
    item_id: str
    done: bool
    lead_days: float
    active_days: float
    wait_days: float
    waits: List[Wait]

    @property
    def flow_efficiency(self) -> float:
        return self.active_days / self.lead_days if self.lead_days else 0.0


def item_flow(item: Item, status_map: Dict[str, str], as_of: datetime, unknown: Optional[set] = None) -> ItemFlow:
    segs = segments(item, status_map, as_of, unknown)
    waits: List[Wait] = []
    prev_active_team = "(start)"
    pending: List[Segment] = []
    for s in segs:
        if s.category == "wait":
            pending.append(s)
            continue
        for w in pending:  # the queue sat between the last team that worked it and this one
            waits.append(Wait(item.item_id, prev_active_team, s.team, w.status, w.days))
        pending = []
        prev_active_team = s.team
    for w in pending:  # still waiting, or waited right before done
        waits.append(Wait(item.item_id, prev_active_team, w.team, w.status, w.days))
    active = sum(s.days for s in segs if s.category == "active")
    wait = sum(s.days for s in segs if s.category == "wait")
    return ItemFlow(item.item_id, is_done(item, status_map), active + wait, active, wait, waits)


@dataclass
class Handoff:
    from_team: str
    to_team: str
    waits: List[float]

    @property
    def count(self) -> int:
        return len(self.waits)

    @property
    def total(self) -> float:
        return sum(self.waits)

    @property
    def median(self) -> float:
        return statistics.median(self.waits) if self.waits else 0.0

    @property
    def p85(self) -> float:
        if not self.waits:
            return 0.0
        ordered = sorted(self.waits)
        return ordered[min(len(ordered) - 1, int(round(0.85 * (len(ordered) - 1))))]


@dataclass
class Analysis:
    as_of: datetime
    flows: List[ItemFlow]
    handoffs: List[Handoff]
    unknown_statuses: List[str]

    @property
    def done(self) -> List[ItemFlow]:
        return [f for f in self.flows if f.done]

    def summary(self) -> dict:
        done = self.done
        lead = sum(f.lead_days for f in done)
        wait = sum(f.wait_days for f in done)
        total_wait = sum(h.total for h in self.handoffs)
        top3 = sum(h.total for h in self.handoffs[:3])
        return {
            "items": len(self.flows),
            "done": len(done),
            "in_flight": len(self.flows) - len(done),
            "median_lead_days": round(statistics.median([f.lead_days for f in done]), 1) if done else 0.0,
            "wait_share_pct": round(100 * wait / lead, 1) if lead else 0.0,
            "flow_efficiency_pct": round(100 * (lead - wait) / lead, 1) if lead else 0.0,
            "handoffs": len(self.handoffs),
            "top3_share_pct": round(100 * top3 / total_wait, 1) if total_wait else 0.0,
        }


def analyse(items: Dict[str, Item], status_map: Dict[str, str], as_of: Optional[datetime] = None) -> Analysis:
    as_of = as_of or max(e[0] for it in items.values() for e in it.events)
    unknown: set = set()
    flows = [item_flow(it, status_map, as_of, unknown) for it in items.values()]
    edges: Dict[Tuple[str, str], Handoff] = {}
    for f in flows:
        for w in f.waits:
            edges.setdefault((w.from_team, w.to_team), Handoff(w.from_team, w.to_team, [])).waits.append(w.days)
    handoffs = sorted(edges.values(), key=lambda h: (-h.total, h.from_team, h.to_team))
    return Analysis(as_of, flows, handoffs, sorted(unknown))


def what_if(analysis: Analysis, top_n: int = 3) -> dict:
    """If the worst N handoffs waited only as long as a typical handoff,
    what would median lead time for finished items become?"""
    worst = {(h.from_team, h.to_team) for h in analysis.handoffs[:top_n]}
    others = [d for h in analysis.handoffs[top_n:] for d in h.waits]
    typical = statistics.median(others) if others else 0.0
    before, after = [], []
    for f in analysis.done:
        saved = sum(max(0.0, w.days - typical) for w in f.waits if (w.from_team, w.to_team) in worst)
        before.append(f.lead_days)
        after.append(f.lead_days - saved)
    if not before:
        return {"top_n": top_n, "typical_wait_days": typical, "median_before": 0.0, "median_after": 0.0, "cut_pct": 0.0}
    mb, ma = statistics.median(before), statistics.median(after)
    return {
        "top_n": top_n,
        "typical_wait_days": round(typical, 1),
        "median_before": round(mb, 1),
        "median_after": round(ma, 1),
        "cut_pct": round(100 * (mb - ma) / mb, 1) if mb else 0.0,
    }
