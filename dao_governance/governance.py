"""Pure governance maths: delegation resolution and vote tallying.

Voting power is token-weighted.  A member may delegate to another member;
delegation is transitive (if A -> B and B -> C, A's power is cast by C) and
cycles are rejected at delegation time.  Each proposal snapshots voting
power at creation, so later transfers or re-delegation cannot change the
weight of votes on an existing proposal — the same reason on-chain governors
snapshot at a block number.
"""
from .errors import ConflictError, ValidationError

CHOICES = ("for", "against", "abstain")

# Parameters a parameter-change proposal may modify, with valid ranges.
PARAMETER_RANGES = {
    "quorum_pct": (1.0, 90.0),
    "approval_threshold_pct": (1.0, 99.0),
    "voting_period_hours": (1.0, 720.0),
    "timelock_hours": (0.0, 720.0),
    "proposal_threshold_tokens": (0.0, 1000000.0),
}


def terminal_delegate(members, member_id):
    """Follow the delegation chain to the member who casts the power."""
    seen = set()
    current = member_id
    while True:
        if current in seen:  # pragma: no cover - cycles rejected on write
            raise ConflictError("delegation cycle detected")
        seen.add(current)
        nxt = members[current].get("delegated_to")
        if not nxt or nxt not in members:
            return current
        current = nxt


def voting_powers(members):
    """Map member_id -> castable voting power (own + delegated, transitive)."""
    powers = {member_id: 0.0 for member_id in members}
    for member_id, member in members.items():
        powers[terminal_delegate(members, member_id)] += \
            float(member["token_balance"])
    return powers


def would_create_cycle(members, member_id, delegate_id):
    """True if delegating member -> delegate closes a delegation loop."""
    current = delegate_id
    seen = set()
    while current:
        if current == member_id:
            return True
        if current in seen:
            return True
        seen.add(current)
        current = members.get(current, {}).get("delegated_to")
    return False


def tally(votes, total_snapshot_power, quorum_pct, approval_threshold_pct):
    """Tally snapshot-weighted votes.

    Quorum counts every cast vote (for + against + abstain) against total
    snapshot power.  Approval is for / (for + against) — abstentions help
    reach quorum without counting for either side — and must strictly
    exceed the threshold.  A proposal passes only if both hold.
    """
    totals = {choice: 0.0 for choice in CHOICES}
    for vote in votes.values():
        if vote["choice"] not in totals:
            raise ValidationError(f"invalid vote choice {vote['choice']!r}")
        totals[vote["choice"]] += float(vote["power"])
    cast = sum(totals.values())
    turnout_pct = (100.0 * cast / total_snapshot_power
                   if total_snapshot_power > 0 else 0.0)
    decisive = totals["for"] + totals["against"]
    approval_pct = 100.0 * totals["for"] / decisive if decisive > 0 else 0.0
    quorum_met = turnout_pct >= quorum_pct
    approved = decisive > 0 and approval_pct > approval_threshold_pct
    return {
        "for": round(totals["for"], 6),
        "against": round(totals["against"], 6),
        "abstain": round(totals["abstain"], 6),
        "cast_power": round(cast, 6),
        "voters": len(votes),
        "turnout_pct": round(turnout_pct, 4),
        "approval_pct": round(approval_pct, 4),
        "quorum_pct": quorum_pct,
        "quorum_met": quorum_met,
        "approval_threshold_pct": approval_threshold_pct,
        "approved": approved,
        "passed": bool(quorum_met and approved),
    }
