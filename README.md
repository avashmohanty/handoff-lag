# handoff-lag

![handoff-lag: find where work waits between teams](docs/handoff-lag-thumbnail.png)

**Find where work waits between teams.**

Ask any team how long their part takes and you'll hear a sensible number: two days to design, five to build, a day to test. Add them up and the work should be done in a couple of weeks. It takes six. The missing time isn't inside any team. It's in the gaps between them, where a finished piece of work sits in a queue waiting for the next team to pick it up.

`handoff-lag` reads the status history your tracker already keeps and shows you exactly which handoffs eat the calendar.

## Problem

Every program has handoffs: analysis to build, build to security review, test to release, vendor to client. And almost every program measures teams, not handoffs. Each team's dashboard looks fine because a team only counts the days it actively works an item. The days the item spent in "Ready for Build" or "Awaiting Approval" belong to nobody.

So the waiting goes unmeasured. Status reports say each workstream is on track, the end date still slips, and the root cause gets argued about in a steering meeting instead of looked at in data. When people do try to fix it, they speed up the work that's already fast, because that's the part they can see.

This shows up in every field, because handoffs show up in every field.

## Approach

1. **Input:** one row per status change (`item_id`, `entered_at`, `status`, `team`). Jira changelogs, Azure DevOps revision history, ServiceNow audit tables and Smartsheet cell history can all produce this.
2. **Status map:** a small JSON file says which statuses are real work (`active`), which are queues (`wait`) and which mean finished (`done`). You write it once per workflow.
3. **Attribution:** every stretch of waiting is charged to the handoff it sat in: the last team that worked the item, and the team that picked it up next. Rework loops (Test back to Build) show up as their own handoff.
4. **Ranking:** handoffs are ranked by total waiting days, with median and 85th-percentile waits so you can tell "always slow" from "slow now and then".
5. **What-if:** if the worst three handoffs waited only as long as a typical handoff, what would median lead time become? That gives you a number to take into a conversation about capacity, approval rules or release windows.

Statuses missing from your map are listed in the report and treated as active work, so a typo never inflates the waiting time.

Output: a Markdown report, a team-to-team heatmap in a single HTML page, and two CSVs (handoffs and items) you can pivot in a spreadsheet.

## Measured result

The sample data covers 120 change requests at a fictional organisation, 1 Jul to 4 Dec 2026, flowing through Intake, Design, Build, Risk & Compliance, Test and Release. Three handoffs were deliberately seeded to be slow: Design to Build (no build capacity planned ahead), Build to Risk & Compliance (one reviewer), and Test to Release (a fortnightly release window).

> **The tool ranked all 3 seeded bottlenecks as the top 3 handoffs. Waiting was 65% of lead time, and those 3 handoffs held 87.3% of all waiting days. If they waited a typical 1.1 days, median lead time would fall from 34.5 to 17.8 days, 48% faster.**

Reproduce it:

```bash
python -m handoff_lag --transitions sample_data/transitions.csv --status-map sample_data/status_map.json
```

```
99 finished items: median lead time 34.5 days, 65.0% of it spent waiting.
Top 3 handoffs hold 87.3% of all waiting days:
  1. Design -> Build: 902 days over 120 handoffs (median 6.9)
  2. Build -> Risk & Compliance: 724 days over 64 handoffs (median 11.7)
  3. Test -> Release: 687 days over 106 handoffs (median 6.2)
If the top 3 waited a typical 1.1 days, median lead time would drop from 34.5 to 17.8 days (48.3% faster).
```

The data comes from `scripts/make_sample_data.py` with a fixed seed. A unit test checks that the seeded bottlenecks come out on top and that the headline numbers don't drift.

## Quick start

Needs Python 3.9 or newer. Nothing to install.

```bash
git clone https://github.com/avashmohanty/handoff-lag.git
cd handoff-lag

python -m handoff_lag --transitions sample_data/transitions.csv \
    --status-map sample_data/status_map.json --out out
# -> out/report.md, out/report.html, out/handoffs.csv, out/items.csv

# run the tests
python -m unittest discover -s tests
```

**Transitions CSV.** Column names from common tools are recognised (`Key`, `Changed Date`, `State`, `Assignment Group`, ...).

```csv
item_id,entered_at,status,team
HL-2001,2026-08-17T01:09:29,Design,Design
HL-2001,2026-08-21T10:08:43,Ready for Build,Build
HL-2001,2026-08-24T22:22:33,Build,Build
```

**Status map.** Either shape works:

```json
{"active": ["Design", "Build", "Test"], "wait": ["Ready for Build", "Awaiting Approval"], "done": ["Done", "Closed"]}
```

```json
{"Design": "active", "Ready for Build": "wait", "Closed": "done"}
```

If your tool has no team column, assign teams per status in a spreadsheet before export. Use `--as-of` to set the cut-off for items still in flight and `--top` to change how many handoffs the what-if trims.

## Who it's for

Delivery managers, PMO and portfolio leads, service owners, and anyone running work through more than two teams. A few scenarios:

- **Health.** Clinical content changes move from informatics to build to a clinical safety officer. The safety review queue holds items for ten days because one officer covers three hospitals. The heatmap makes the case for a second reviewer or a pre-approved change class.
- **Consumer Products.** Promotional artwork passes from brand to agency to legal to print. Legal is quick once it starts, but items wait a week to get on its list. A fixed weekly review slot is the obvious test, and the what-if tells you what it is worth.
- **Automotive & Transport.** Engineering change requests wait between design release and supplier quoting. The waiting shows up as one bright cell, which is easier to escalate than a general complaint about "slow suppliers".
- **Freight Operations.** New customer onboarding runs through sales, credit check, rate setup and EDI testing. Credit check isn't slow; the queue in front of it is. That's a staffing fix, not a process redesign.
- **Banking.** Product changes queue for model risk validation and then for the change advisory board. The what-if tells you how much a standard-change pathway would actually save before you spend political capital on it.

## Project layout

```
handoff_lag/        core logic, report writers, CLI
tests/              unit tests (unittest, also run under pytest)
sample_data/        synthetic transitions, status map, seeded bottlenecks
scripts/            sample data generator
docs/               README thumbnail (1200x627, also used for social preview)
push_to_github.sh   publish script (bash); push_to_github.ps1 for Windows
```

## License

MIT. See [LICENSE](LICENSE).

---

Created by Avash Mohanty, 2026
