# Contributing

Stdlib-only Python project — please keep runtime dependencies at zero.

1. Fork, branch, add your feature **with tests** (tally/delegation maths is pure functions in `dao_governance/governance.py`).
2. Run `python -m unittest discover -s tests -v` — all tests must pass.
3. Preserve the governance invariants: snapshot power per proposal, quorum + strict approval threshold, timelock before execution, treasury never negative.
4. Never add real token/chain handling without a security review; demo data must stay labelled fictional.
