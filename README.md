# DAO Governance Platform

A DAO governance platform in **pure Python (stdlib only, zero dependencies)** implementing the
Governor + Timelock pattern off-chain: **token-weighted voting power with transitive
delegation**, proposals with **voting-power snapshots**, **quorum and approval thresholds**, a
**timelock queue** before execution, a **treasury ledger**, and participation analytics — via a
REST API, a vanilla-JS web UI and a CLI.

> **Educational simulation.** Every member, token, treasury unit and proposal in this repo is
> fictional and labelled as such. Execution is simulated in a local ledger; nothing is sent to
> any blockchain and no real assets move.

## The problem

DAOs let token holders govern a shared treasury, but naive "one wallet, one vote, execute
immediately" designs fail in predictable ways: flash-loaned tokens swing a vote, a passed
proposal drains the treasury before anyone can react, and low turnout lets a tiny minority
decide. Production governors (e.g. OpenZeppelin Governor + TimelockController) answer with
four mechanisms, all implemented here:

1. **Snapshot voting power** — power is frozen when a proposal is created, so later transfers
   or re-delegation cannot change its outcome.
2. **Delegation** — passive holders delegate to active members (transitively, cycle-free).
3. **Quorum + approval threshold** — enough of the supply must vote, and for must beat against.
4. **Timelock** — passed proposals wait in a queue before execution, with an expiry window.

## Features

| Area | What is implemented |
|---|---|
| Members | Fictional governance-token balances, token transfers between members |
| Voting power | Token-weighted, transitive delegation (A→B→C casts at C), cycle and self-delegation rejected, undelegation |
| Proposals | Treasury spend, parameter change (whitelisted parameters with valid ranges), general/signalling; proposal threshold on proposer voting power |
| Snapshot | Voting power + quorum/threshold/timelock frozen per proposal at creation |
| Voting | For / against / abstain, re-voting replaces the previous vote, voting-period enforcement, zero-snapshot-power votes rejected |
| Tally | Quorum counts all cast power (incl. abstain); approval is for/(for+against) and must strictly exceed the threshold |
| Timelock | Passed → queued with ETA → executable after delay, expires after a grace window; proposer can cancel before execution |
| Execution (simulated) | Treasury spend deducts the ledger (credits the recipient if they are a member), parameter change updates DAO parameters for future proposals |
| Treasury | Balance + append-only ledger (deposits, proposal spends), never negative, spend checked at creation and again at execution |
| Analytics | Participation (avg turnout), pass rate, proposals by status/type, delegated-token %, treasury spent, top delegates, current parameters |
| API | REST JSON API on stdlib `http.server` (threaded), typed errors, body-size cap, NaN/infinity JSON rejected, security headers |
| Web demo UI | Proposal cards with vote bars and quorum state, vote form, members/power, treasury, analytics (XSS-escaped) |
| CLI | `demo`, `serve`, `members`, `proposals`, `treasury`, `analytics`, `vote`, `finalize`, `queue`, `execute` |
| Persistence | Thread-safe JSON store with atomic replace; in-memory mode for tests |

## Proposal lifecycle

```
active ──(voting period ends, finalize)──▶ passed ──queue──▶ queued ──(timelock ETA)──▶ executed
   │                                          │                  │
   └──(finalize: quorum/approval missed)──▶ failed            └──(grace window passes)──▶ expired
   └──────────────────── proposer cancels (active/passed/queued) ──▶ cancelled
```

Defaults: 20% quorum, >50% approval, 72h voting period, 48h timelock, 14-day execution
grace window, 100 tokens of voting power to propose. All five governance parameters can be
changed by passed parameter-change proposals; changes apply to future proposals only.

## Architecture

```
dao_governance/
  governance.py pure maths: transitive delegation, voting powers, tally
                (quorum/approval), parameter ranges
  service.py    DaoService — members, delegation, proposals, voting,
                finalize/queue/execute/cancel, treasury, analytics
  validation.py strict numeric/string validation (rejects bool, NaN, infinity)
  store.py      thread-safe atomic JSON persistence
  server.py     REST API + static web UI (stdlib http.server)
  cli.py        argparse CLI
  config.py     env-driven configuration + initial DAO parameters
  demo_data.py  labelled fictional seed: demo DAO, proposals in 4 states
  web/index.html vanilla-JS demo UI (no build step)
tests/          46 unittest tests (governance maths, service, API, QA/security audit)
examples/       runnable demo + sample API payloads
```

Errors are typed (`ValidationError` 422, `NotFoundError` 404, `ConflictError` 409).

## Quickstart

Requires Python 3.10+. No dependencies to install.

```bash
git clone https://github.com/arun23133/dao-governance-platform.git && cd dao-governance-platform

# 1) Seed the labelled fictional demo DAO and print members + proposals
python -m dao_governance --data /tmp/dao-demo.json demo

# 2) Run the API + web demo UI
python -m dao_governance --data /tmp/dao-demo.json serve --seed-demo --port 8772
# open http://127.0.0.1:8772

# 3) Inspect the treasury ledger from the CLI
python -m dao_governance --data /tmp/dao-demo.json treasury

# 4) Run the tests
python -m unittest discover -s tests -v
```

Real output from step 1 (members and proposals; analytics JSON elided):

```
Demo DAO members (fictional):
  member_0001  Demo Member Alice    tokens=500  voting_power=650
  member_0003  Demo Member Carol    tokens=300  voting_power=500
  member_0002  Demo Member Bob      tokens=400  voting_power=400
  member_0004  Demo Member Dave     tokens=200  voting_power=0  delegates->member_0003
  member_0005  Demo Member Erin     tokens=100  voting_power=0  delegates->member_0001
  member_0006  Demo Member Frank    tokens=50  voting_power=0  delegates->member_0001

Demo proposals:
  prop_0008  [executed]  Fund fictional demo documentation sprint  (for=1050 against=500 abstain=0 turnout=100.0%)
  prop_0010  [failed]  Adopt fictional demo mascot as logo  (for=400 against=650 abstain=0 turnout=67.7%)
  prop_0011  [queued]  Fund fictional demo security review  (for=1150 against=0 abstain=400 turnout=100.0%)
  prop_0012  [active]  Raise quorum from 20% to 25%  (for=650 against=400 abstain=0 turnout=67.7%)
```

## API reference

| Method | Path | Description |
|---|---|---|
| GET | `/health`, `/api/analytics` | Analytics summary |
| GET/POST | `/api/members` | List (by voting power) / create member |
| GET | `/api/members/{id}` | One member with voting power |
| POST | `/api/members/{id}/delegate` | Delegate (`delegate_to`, null to undelegate) |
| POST | `/api/members/{id}/transfer` | Transfer fictional tokens |
| GET/POST | `/api/proposals` | List (`?status=`) / create proposal |
| GET | `/api/proposals/{id}` | One proposal with tally and votes |
| POST | `/api/proposals/{id}/vote` | Vote for/against/abstain (snapshot power) |
| POST | `/api/proposals/{id}/finalize` | Close voting after the period ends |
| POST | `/api/proposals/{id}/queue` | Queue a passed proposal in the timelock |
| POST | `/api/proposals/{id}/execute` | Execute after the timelock ETA (simulated) |
| POST | `/api/proposals/{id}/cancel` | Proposer cancels before execution |
| GET | `/api/treasury`, `/api/parameters` | Treasury ledger, current parameters |
| POST | `/api/treasury/deposit` | Add fictional demo treasury funds |

```bash
curl -s -X POST localhost:8772/api/proposals/prop_0012/vote \
  -H 'Content-Type: application/json' -d '{"member_id":"member_0002","choice":"for"}'
```

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `DAO_HOST` / `DAO_PORT` | `127.0.0.1` / `8772` | API bind address |
| `DAO_DATA` | `data/dao.json` | JSON persistence file |

Initial governance parameters (quorum, threshold, voting period, timelock, proposal
threshold) are `Config` fields in `dao_governance/config.py`; after first run they live in
persisted state and change only via parameter-change proposals. Docker (local demo only —
see Limitations): `docker build -t dao-governance . && docker run -p 127.0.0.1:8772:8772 dao-governance`

## Limitations (honest)

- **Simulation only.** No blockchain, wallet signatures or real tokens: member identity is an
  unauthenticated ID, and "execution" updates a local JSON ledger. A production DAO needs
  on-chain Governor/Timelock contracts (audited), signature-based voting (e.g. EIP-712), and
  Sybil/flash-loan resistance beyond snapshots.
- **No authentication, TLS or rate limiting at the HTTP layer.** Anyone who can reach the API
  can vote or propose as any member; bind to localhost (the default). The Docker image binds
  `0.0.0.0` inside the container, so publish it as `-p 127.0.0.1:8772:8772` as above.
- Token-weighted voting concentrates power in large holders by design; no quadratic voting,
  conviction voting, vote escrow or delegation rewards are implemented.
- One treasury asset (fictional DEMO units); no multi-asset treasury, streaming payments or
  sub-DAOs/committees.
- Finalize/queue/execute are explicit calls (no background scheduler), matching the
  permissionless-keeper model but requiring someone to send each transaction.
- JSON-file persistence suits demo/single-instance use, not multi-writer production traffic.
- No Solidity contract is included; this is an off-chain reference implementation of the
  governance logic such a contract would enforce.

## Roadmap

- [ ] EIP-712 signed votes and delegation (gasless, verifiable off-chain)
- [ ] Quadratic / conviction voting modes behind the same tally interface
- [ ] Multi-asset treasury with per-asset ledgers and spend caps
- [ ] Optimistic governance: veto window instead of full vote for routine spends
- [ ] Authenticated members and role-based proposal types (council, guardian)
- [ ] Solidity Governor + Timelock port with Foundry tests (testnet only)

## Author

Built by **Arun Patil** — Web3/blockchain & fintech. MIT licensed; see `LICENSE` and `CONTRIBUTING.md`.
