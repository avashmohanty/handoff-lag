# Contributing

Thanks for taking a look. Small, focused pull requests are easiest to review.

1. Fork the repo and create a branch.
2. Keep it standard-library Python 3. No new dependencies, please.
3. Add or update a test in `tests/` and run `python -m unittest discover -s tests`.
4. Never commit real project data. Sample data must be synthetic. If you need a new
   scenario, extend `scripts/make_sample_data.py` instead of hand-editing CSVs.
5. Open a pull request that says what problem the change solves.

Bug reports and "this didn't fit my export from tool X" issues are very welcome.
Attach a few anonymised rows and the column headers.

---
Created by Avash Mohanty, 2026
