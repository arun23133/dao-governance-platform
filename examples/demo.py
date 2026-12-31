"""Run the DAO over labelled DEMO (fictional) members and proposals.
Usage: python examples/demo.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dao_governance import DaoService
from dao_governance.demo_data import seed_demo

svc = DaoService()
out = seed_demo(svc)
for m in svc.list_members():
    print(f"{m['id']}  {m['name']:<20} tokens={m['token_balance']:g}  "
          f"voting_power={m['voting_power']:g}")
for p in reversed(svc.list_proposals()):
    t = p["tally"]
    print(f"{p['id']}  [{p['status']}]  {p['title']}  "
          f"(for={t['for']:g} against={t['against']:g} "
          f"abstain={t['abstain']:g} turnout={t['turnout_pct']:.1f}%)")
print(json.dumps(out["analytics"], indent=2))
