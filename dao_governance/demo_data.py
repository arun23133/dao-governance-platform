"""Labelled fictional demo seed: a demo DAO with members, delegation, a
treasury, and proposals in executed / queued / failed / active states.

Every member, token and proposal here is fictional and for education only.
Historical proposals are seeded with past timestamps so the full
vote -> finalize -> timelock queue -> execute lifecycle is visible at once.
"""
import time

HOUR = 3600


def seed_demo(svc, now=None):
    if svc.store.data["members"]:
        return {"already_seeded": True, "analytics": svc.analytics(now)}
    now = float(now if now is not None else time.time())
    start = now - 300 * HOUR
    specs = [("Demo Member Alice", 500), ("Demo Member Bob", 400),
             ("Demo Member Carol", 300), ("Demo Member Dave", 200),
             ("Demo Member Erin", 100), ("Demo Member Frank", 50)]
    members = [svc.create_member({"name": name, "token_balance": balance},
                                 now=start)
               for name, balance in specs]
    alice, bob, carol, dave, erin, frank = members
    # Erin and Frank delegate to Alice; Dave delegates to Carol.
    svc.delegate(erin["id"], {"delegate_to": alice["id"]}, now=start)
    svc.delegate(frank["id"], {"delegate_to": alice["id"]}, now=start)
    svc.delegate(dave["id"], {"delegate_to": carol["id"]}, now=start)
    svc.deposit_treasury({"amount": 10000,
                          "note": "fictional demo treasury funding"},
                         now=start)

    def run_proposal(created, payload, votes, finish=True):
        proposal = svc.create_proposal(payload, now=created)
        for member, choice in votes:
            svc.vote(proposal["id"],
                     {"member_id": member["id"], "choice": choice},
                     now=created + HOUR)
        if finish:
            svc.finalize(proposal["id"], now=created + 73 * HOUR)
        return proposal

    # 1) Executed treasury spend (created 300h ago).
    executed = run_proposal(start, {
        "proposer_id": alice["id"], "type": "treasury_spend",
        "title": "Fund fictional demo documentation sprint",
        "description": "Pay the demo docs contributor from the treasury.",
        "amount": 500, "recipient": "demo-docs-contributor"},
        [(alice, "for"), (bob, "for"), (carol, "against")])
    svc.queue(executed["id"], now=start + 74 * HOUR)
    svc.execute(executed["id"], now=start + 74 * HOUR + 49 * HOUR)

    # 2) Failed proposal: quorum met, approval not (created 200h ago).
    failed = run_proposal(now - 200 * HOUR, {
        "proposer_id": bob["id"], "type": "general",
        "title": "Adopt fictional demo mascot as logo",
        "description": "Signalling vote on the demo mascot."},
        [(alice, "against"), (bob, "for")])

    # 3) Passed + queued in timelock, executable in ~28h (created 100h ago).
    queued = run_proposal(now - 100 * HOUR, {
        "proposer_id": carol["id"], "type": "treasury_spend",
        "title": "Fund fictional demo security review",
        "description": "Pay the demo reviewer after the timelock.",
        "amount": 1200, "recipient": "demo-security-reviewer"},
        [(alice, "for"), (carol, "for"), (bob, "abstain")])
    svc.queue(queued["id"], now=now - 20 * HOUR)

    # 4) Active parameter-change proposal with votes so far.
    active = svc.create_proposal({
        "proposer_id": alice["id"], "type": "parameter_change",
        "title": "Raise quorum from 20% to 25%",
        "description": "Demo parameter change: quorum_pct 20 -> 25.",
        "parameter": "quorum_pct", "new_value": 25}, now=now - 5 * HOUR)
    svc.vote(active["id"], {"member_id": alice["id"], "choice": "for"},
             now=now - 4 * HOUR)
    svc.vote(active["id"], {"member_id": bob["id"], "choice": "against"},
             now=now - 3 * HOUR)

    return {
        "already_seeded": False,
        "members": [m["id"] for m in members],
        "proposals": [executed["id"], failed["id"], queued["id"],
                      active["id"]],
        "analytics": svc.analytics(now),
        "note": "All demo members, tokens and proposals are fictional.",
    }
