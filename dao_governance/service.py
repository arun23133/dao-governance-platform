"""DAO governance service: members, delegation, proposals, voting,
timelock queue, execution simulation, treasury ledger and analytics.

This is an off-chain educational simulation of the Governor + Timelock
pattern (as in OpenZeppelin Governor): token-weighted voting power with
transitive delegation, a voting-power snapshot per proposal, quorum and
approval thresholds, a timelock delay between passing and execution, and a
treasury that only moves when a queued proposal executes.  Tokens and the
treasury are fictional demo units; execution is simulated in the ledger,
not sent to any blockchain.
"""
import time
from datetime import datetime, timezone

from . import governance
from .config import Config
from .errors import ConflictError, NotFoundError, ValidationError
from .store import JsonStore
from .validation import require_choice, require_number, require_string

PROPOSAL_TYPES = ("treasury_spend", "parameter_change", "general")
MAX_MEMBER_TOKENS = 1000000.0


def _round(value):
    return round(float(value), 6)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


class DaoService:
    def __init__(self, store=None, config=None, clock=None):
        self.store = store or JsonStore()
        self.config = config or Config()
        self.clock = clock or time.time
        if not self.store.data["parameters"]:
            self.store.data["parameters"] = \
                self.config.initial_parameters()

    # -- internals ---------------------------------------------------------
    def _now(self, now):
        if now is None:
            return float(self.clock())
        return require_number(now, "now", minimum=0)

    def _next_id(self, prefix):
        self.store.data["counter"] += 1
        return f"{prefix}_{self.store.data['counter']:04d}"

    def _member(self, member_id):
        member_id = require_string(member_id, "member_id", max_len=100)
        member = self.store.data["members"].get(member_id)
        if member is None:
            raise NotFoundError(f"member {member_id!r} not found")
        return member

    def _proposal(self, proposal_id):
        proposal_id = require_string(proposal_id, "proposal_id", max_len=100)
        proposal = self.store.data["proposals"].get(proposal_id)
        if proposal is None:
            raise NotFoundError(f"proposal {proposal_id!r} not found")
        return proposal

    @property
    def parameters(self):
        return dict(self.store.data["parameters"])

    def _save(self):
        self.store.save()

    # -- members -----------------------------------------------------------
    def create_member(self, payload, now=None):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        name = require_string(payload.get("name"), "name", max_len=80)
        balance = require_number(payload.get("token_balance", 0),
                                 "token_balance", minimum=0,
                                 maximum=MAX_MEMBER_TOKENS)
        with self.store.lock:
            member_id = self._next_id("member")
            self.store.data["members"][member_id] = {
                "id": member_id, "name": name,
                "token_balance": _round(balance), "delegated_to": None,
                "joined_at": _iso(self._now(now)),
            }
            self._save()
            return self._member_view(member_id)

    def _member_view(self, member_id):
        members = self.store.data["members"]
        member = members[member_id]
        powers = governance.voting_powers(members)
        terminal = governance.terminal_delegate(members, member_id)
        return {
            "id": member_id, "name": member["name"],
            "token_balance": _round(member["token_balance"]),
            "delegated_to": member["delegated_to"],
            "casts_through": terminal,
            "voting_power": _round(powers[member_id]),
            "joined_at": member["joined_at"],
        }

    def list_members(self):
        with self.store.lock:
            views = [self._member_view(m)
                     for m in self.store.data["members"]]
            views.sort(key=lambda v: (-v["voting_power"], v["id"]))
            return views

    def get_member(self, member_id):
        with self.store.lock:
            self._member(member_id)
            return self._member_view(member_id)

    def delegate(self, member_id, payload, now=None):
        """Delegate voting power to another member (null = undelegate)."""
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        with self.store.lock:
            member = self._member(member_id)
            delegate_id = payload.get("delegate_to")
            if delegate_id is None:
                member["delegated_to"] = None
                self._save()
                return self._member_view(member_id)
            delegate_id = require_string(delegate_id, "delegate_to",
                                         max_len=100)
            self._member(delegate_id)
            if delegate_id == member_id:
                raise ConflictError("a member cannot delegate to themselves")
            if governance.would_create_cycle(
                    self.store.data["members"], member_id, delegate_id):
                raise ConflictError(
                    "delegation would create a cycle")
            member["delegated_to"] = delegate_id
            self._save()
            return self._member_view(member_id)

    def transfer(self, member_id, payload, now=None):
        """Transfer fictional governance tokens between members."""
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        amount = require_number(payload.get("amount"), "amount", minimum=0,
                                exclusive_minimum=True)
        with self.store.lock:
            sender = self._member(member_id)
            recipient = self._member(payload.get("to_member_id"))
            if sender["id"] == recipient["id"]:
                raise ConflictError("cannot transfer to yourself")
            if sender["token_balance"] < amount:
                raise ConflictError(
                    f"insufficient token balance: need {amount:g}, "
                    f"have {sender['token_balance']:g}")
            sender["token_balance"] = _round(sender["token_balance"]
                                             - amount)
            recipient["token_balance"] = _round(
                recipient["token_balance"] + amount)
            self._save()
            return self._member_view(member_id)

    # -- treasury ----------------------------------------------------------
    def treasury(self):
        with self.store.lock:
            treasury = self.store.data["treasury"]
            return {"balance": _round(treasury["balance"]),
                    "asset": "DEMO (fictional)",
                    "ledger": list(reversed(treasury["ledger"]))}

    def deposit_treasury(self, payload, now=None):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        amount = require_number(payload.get("amount"), "amount", minimum=0,
                                maximum=self.config.max_treasury_deposit,
                                exclusive_minimum=True)
        note = require_string(payload.get("note", "demo deposit"), "note",
                              max_len=200)
        now = self._now(now)
        with self.store.lock:
            treasury = self.store.data["treasury"]
            treasury["balance"] = _round(treasury["balance"] + amount)
            treasury["ledger"].append({
                "id": self._next_id("ledger"), "kind": "deposit",
                "amount": _round(amount), "note": note,
                "balance_after": treasury["balance"],
                "created_at": _iso(now)})
            self._save()
            return self.treasury()

    # -- proposals ---------------------------------------------------------
    def create_proposal(self, payload, now=None):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        title = require_string(payload.get("title"), "title",
                               min_len=5, max_len=200)
        description = require_string(payload.get("description", ""),
                                     "description", min_len=0, max_len=2000)
        ptype = require_choice(payload.get("type", "general"), "type",
                               PROPOSAL_TYPES)
        now = self._now(now)
        with self.store.lock:
            proposer = self._member(payload.get("proposer_id"))
            params = self.parameters
            powers = governance.voting_powers(self.store.data["members"])
            if powers[proposer["id"]] < params["proposal_threshold_tokens"]:
                raise ConflictError(
                    f"proposer voting power {powers[proposer['id']]:g} is "
                    f"below the proposal threshold "
                    f"{params['proposal_threshold_tokens']:g}")
            details = {}
            if ptype == "treasury_spend":
                amount = require_number(payload.get("amount"), "amount",
                                        minimum=0, exclusive_minimum=True)
                recipient = require_string(payload.get("recipient"),
                                           "recipient", max_len=120)
                if amount > self.store.data["treasury"]["balance"]:
                    raise ConflictError(
                        "treasury spend exceeds treasury balance "
                        f"{self.store.data['treasury']['balance']:g}")
                details = {"amount": _round(amount),
                           "recipient": recipient}
            elif ptype == "parameter_change":
                parameter = require_choice(
                    payload.get("parameter"), "parameter",
                    tuple(governance.PARAMETER_RANGES))
                low, high = governance.PARAMETER_RANGES[parameter]
                value = require_number(payload.get("new_value"), "new_value",
                                       minimum=low, maximum=high)
                if value == params[parameter]:
                    raise ConflictError(
                        f"{parameter} is already {value:g}")
                details = {"parameter": parameter,
                           "old_value": params[parameter],
                           "new_value": _round(value)}
            proposal_id = self._next_id("prop")
            voting_hours = params["voting_period_hours"]
            proposal = {
                "id": proposal_id, "title": title,
                "description": description, "type": ptype,
                "proposer_id": proposer["id"], "details": details,
                "status": "active", "votes": {},
                # Snapshot: later transfers/delegation do not affect this.
                "snapshot_powers": {k: _round(v) for k, v in powers.items()},
                "total_snapshot_power": _round(sum(powers.values())),
                "quorum_pct": params["quorum_pct"],
                "approval_threshold_pct": params["approval_threshold_pct"],
                "timelock_hours": params["timelock_hours"],
                "created_at": _iso(now), "created_epoch": now,
                "voting_ends_at": _iso(now + voting_hours * 3600),
                "voting_ends_epoch": now + voting_hours * 3600,
                "queued_at": None, "eta_epoch": None, "eta": None,
                "executed_at": None, "execution": None,
                "final_tally": None,
            }
            self.store.data["proposals"][proposal_id] = proposal
            self._save()
            return self._proposal_view(proposal, now)

    def _derived_status(self, proposal, now):
        status = proposal["status"]
        if status == "active" and now > proposal["voting_ends_epoch"]:
            return "voting_ended"
        if status == "queued" and proposal["eta_epoch"] is not None \
                and now > proposal["eta_epoch"] \
                + self.config.execution_grace_hours * 3600:
            return "expired"
        return status

    def _proposal_view(self, proposal, now=None):
        now = self._now(now)
        tally = governance.tally(
            proposal["votes"], proposal["total_snapshot_power"],
            proposal["quorum_pct"], proposal["approval_threshold_pct"])
        return {
            "id": proposal["id"], "title": proposal["title"],
            "description": proposal["description"],
            "type": proposal["type"], "proposer_id": proposal["proposer_id"],
            "details": proposal["details"],
            "status": self._derived_status(proposal, now),
            "total_snapshot_power": proposal["total_snapshot_power"],
            "tally": tally,
            "votes": [{"member_id": k, "choice": v["choice"],
                       "power": v["power"], "voted_at": v["voted_at"]}
                      for k, v in sorted(proposal["votes"].items())],
            "created_at": proposal["created_at"],
            "voting_ends_at": proposal["voting_ends_at"],
            "timelock_hours": proposal["timelock_hours"],
            "queued_at": proposal["queued_at"], "eta": proposal["eta"],
            "executed_at": proposal["executed_at"],
            "execution": proposal["execution"],
            "final_tally": proposal["final_tally"],
        }

    def list_proposals(self, status=None, now=None):
        now = self._now(now)
        with self.store.lock:
            views = [self._proposal_view(p, now)
                     for p in self.store.data["proposals"].values()]
            if status is not None:
                require_choice(status, "status",
                               ("active", "voting_ended", "passed",
                                "failed", "queued", "executed",
                                "cancelled", "expired"))
                views = [v for v in views if v["status"] == status]
            views.sort(key=lambda v: v["id"], reverse=True)
            return views

    def get_proposal(self, proposal_id, now=None):
        with self.store.lock:
            return self._proposal_view(self._proposal(proposal_id), now)

    def vote(self, proposal_id, payload, now=None):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        choice = require_choice(payload.get("choice"), "choice",
                                governance.CHOICES)
        now = self._now(now)
        with self.store.lock:
            proposal = self._proposal(proposal_id)
            member = self._member(payload.get("member_id"))
            if proposal["status"] != "active":
                raise ConflictError(
                    f"proposal is {proposal['status']}; voting is closed")
            if now > proposal["voting_ends_epoch"]:
                raise ConflictError("voting period has ended")
            power = proposal["snapshot_powers"].get(member["id"], 0.0)
            if power <= 0:
                raise ConflictError(
                    "member has no voting power in this proposal's "
                    "snapshot (zero balance, delegated away, or joined "
                    "after the snapshot)")
            # Re-voting replaces the previous vote while voting is open.
            proposal["votes"][member["id"]] = {
                "choice": choice, "power": _round(power),
                "voted_at": _iso(now)}
            self._save()
            return self._proposal_view(proposal, now)

    def finalize(self, proposal_id, now=None):
        """Close voting after the period ends; mark passed or failed."""
        now = self._now(now)
        with self.store.lock:
            proposal = self._proposal(proposal_id)
            if proposal["status"] != "active":
                raise ConflictError(
                    f"proposal is {proposal['status']}; cannot finalize")
            if now <= proposal["voting_ends_epoch"]:
                raise ConflictError("voting period has not ended yet")
            tally = governance.tally(
                proposal["votes"], proposal["total_snapshot_power"],
                proposal["quorum_pct"], proposal["approval_threshold_pct"])
            proposal["final_tally"] = tally
            proposal["status"] = "passed" if tally["passed"] else "failed"
            self._save()
            return self._proposal_view(proposal, now)

    def queue(self, proposal_id, now=None):
        """Queue a passed proposal in the timelock."""
        now = self._now(now)
        with self.store.lock:
            proposal = self._proposal(proposal_id)
            if proposal["status"] != "passed":
                raise ConflictError(
                    f"only a passed proposal can be queued "
                    f"(status is {proposal['status']})")
            proposal["status"] = "queued"
            proposal["queued_at"] = _iso(now)
            proposal["eta_epoch"] = now + proposal["timelock_hours"] * 3600
            proposal["eta"] = _iso(proposal["eta_epoch"])
            self._save()
            return self._proposal_view(proposal, now)

    def execute(self, proposal_id, now=None):
        """Execute a queued proposal after its timelock ETA (simulation)."""
        now = self._now(now)
        with self.store.lock:
            proposal = self._proposal(proposal_id)
            if proposal["status"] != "queued":
                raise ConflictError(
                    f"only a queued proposal can execute "
                    f"(status is {proposal['status']})")
            if now < proposal["eta_epoch"]:
                raise ConflictError(
                    f"timelock has not expired; executable at "
                    f"{proposal['eta']}")
            if now > proposal["eta_epoch"] \
                    + self.config.execution_grace_hours * 3600:
                proposal["status"] = "expired"
                self._save()
                raise ConflictError(
                    "execution window expired; proposal marked expired")
            execution = {"simulated": True}
            if proposal["type"] == "treasury_spend":
                amount = proposal["details"]["amount"]
                recipient = proposal["details"]["recipient"]
                treasury = self.store.data["treasury"]
                if amount > treasury["balance"]:
                    raise ConflictError(
                        "treasury balance no longer covers this spend; "
                        "proposal stays queued")
                treasury["balance"] = _round(treasury["balance"] - amount)
                credited_member = None
                if recipient in self.store.data["members"]:
                    member = self.store.data["members"][recipient]
                    member["token_balance"] = _round(
                        member["token_balance"] + amount)
                    credited_member = recipient
                treasury["ledger"].append({
                    "id": self._next_id("ledger"),
                    "kind": "proposal_spend", "amount": _round(-amount),
                    "proposal_id": proposal["id"], "recipient": recipient,
                    "balance_after": treasury["balance"],
                    "created_at": _iso(now)})
                execution.update({"treasury_spent": _round(amount),
                                  "recipient": recipient,
                                  "credited_member_id": credited_member,
                                  "treasury_balance_after":
                                      treasury["balance"]})
            elif proposal["type"] == "parameter_change":
                parameter = proposal["details"]["parameter"]
                old = self.store.data["parameters"][parameter]
                self.store.data["parameters"][parameter] = \
                    proposal["details"]["new_value"]
                execution.update({"parameter": parameter, "old_value": old,
                                  "new_value":
                                      proposal["details"]["new_value"]})
            else:
                execution.update({"note": "general/signalling proposal; "
                                          "no state change"})
            proposal["status"] = "executed"
            proposal["executed_at"] = _iso(now)
            proposal["execution"] = execution
            self._save()
            return self._proposal_view(proposal, now)

    def cancel(self, proposal_id, payload, now=None):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        now = self._now(now)
        with self.store.lock:
            proposal = self._proposal(proposal_id)
            member = self._member(payload.get("member_id"))
            if member["id"] != proposal["proposer_id"]:
                raise ConflictError("only the proposer can cancel")
            if proposal["status"] not in ("active", "passed", "queued"):
                raise ConflictError(
                    f"proposal is {proposal['status']}; cannot cancel")
            proposal["status"] = "cancelled"
            self._save()
            return self._proposal_view(proposal, now)

    # -- analytics ---------------------------------------------------------
    def analytics(self, now=None):
        now = self._now(now)
        with self.store.lock:
            members = self.store.data["members"]
            powers = governance.voting_powers(members)
            total_tokens = sum(m["token_balance"] for m in members.values())
            delegated_tokens = sum(
                m["token_balance"] for mid, m in members.items()
                if governance.terminal_delegate(members, mid) != mid)
            proposals = [self._proposal_view(p, now)
                         for p in self.store.data["proposals"].values()]
            by_status, by_type = {}, {}
            for p in proposals:
                by_status[p["status"]] = by_status.get(p["status"], 0) + 1
                by_type[p["type"]] = by_type.get(p["type"], 0) + 1
            voted = [p for p in proposals if p["tally"]["voters"] > 0]
            decided = [p for p in proposals if p["status"] in
                       ("passed", "failed", "queued", "executed", "expired")]
            passed = [p for p in decided if p["status"] != "failed"]
            ledger = self.store.data["treasury"]["ledger"]
            return {
                "members": len(members),
                "total_member_tokens": _round(total_tokens),
                "treasury_balance": _round(
                    self.store.data["treasury"]["balance"]),
                "total_treasury_spent": _round(sum(
                    -e["amount"] for e in ledger
                    if e["kind"] == "proposal_spend")),
                "delegated_tokens_pct": _round(
                    100.0 * delegated_tokens / total_tokens)
                if total_tokens else 0.0,
                "proposals": len(proposals),
                "proposals_by_status": by_status,
                "proposals_by_type": by_type,
                "avg_participation_pct": _round(
                    sum(p["tally"]["turnout_pct"] for p in voted)
                    / len(voted)) if voted else None,
                "pass_rate_pct": _round(100.0 * len(passed) / len(decided))
                if decided else None,
                "parameters": self.parameters,
                "top_delegates": [
                    {"member_id": mid, "name": members[mid]["name"],
                     "voting_power": _round(power)}
                    for mid, power in sorted(
                        powers.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
                    if power > 0],
                "tokens_are_fictional_demo_only": True,
            }
