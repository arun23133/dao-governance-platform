import tempfile
import unittest
from pathlib import Path

from dao_governance.config import Config
from dao_governance.demo_data import seed_demo
from dao_governance.errors import (ConflictError, NotFoundError,
                                   ValidationError)
from dao_governance.service import DaoService
from dao_governance.store import JsonStore

NOW = 1_800_000_000.0
HOUR = 3600


def make_service(**cfg_kwargs):
    svc = DaoService(config=Config(**cfg_kwargs))
    alice = svc.create_member({"name": "Alice", "token_balance": 500},
                              now=NOW)
    bob = svc.create_member({"name": "Bob", "token_balance": 400}, now=NOW)
    carol = svc.create_member({"name": "Carol", "token_balance": 100},
                              now=NOW)
    svc.deposit_treasury({"amount": 5000, "note": "demo"}, now=NOW)
    return svc, alice, bob, carol


def general_proposal(svc, proposer, now=NOW, **extra):
    return svc.create_proposal({
        "proposer_id": proposer["id"], "type": "general",
        "title": "Fictional demo proposal", **extra}, now=now)


def pass_proposal(svc, proposal, voters, created=NOW):
    for member, choice in voters:
        svc.vote(proposal["id"], {"member_id": member["id"],
                                  "choice": choice}, now=created + HOUR)
    return svc.finalize(proposal["id"], now=created + 73 * HOUR)


class TestMembers(unittest.TestCase):
    def test_create_and_view_member(self):
        svc, alice, _, _ = make_service()
        view = svc.get_member(alice["id"])
        self.assertEqual(view["voting_power"], 500)
        self.assertEqual(view["casts_through"], alice["id"])

    def test_member_validation(self):
        svc = DaoService()
        for payload in ({"name": ""}, {"name": "X", "token_balance": -1},
                        {"name": "X", "token_balance": float("nan")},
                        {"name": "X", "token_balance": True},
                        {"name": "X", "token_balance": float("inf")}):
            with self.assertRaises(ValidationError):
                svc.create_member(payload, now=NOW)

    def test_unknown_member_404(self):
        svc, _, _, _ = make_service()
        with self.assertRaises(NotFoundError):
            svc.get_member("member_nope")

    def test_delegate_and_undelegate(self):
        svc, alice, _, carol = make_service()
        view = svc.delegate(carol["id"], {"delegate_to": alice["id"]},
                            now=NOW)
        self.assertEqual(view["voting_power"], 0)
        self.assertEqual(svc.get_member(alice["id"])["voting_power"], 600)
        svc.delegate(carol["id"], {"delegate_to": None}, now=NOW)
        self.assertEqual(svc.get_member(carol["id"])["voting_power"], 100)

    def test_delegation_guards(self):
        svc, alice, bob, _ = make_service()
        with self.assertRaises(ConflictError):  # self
            svc.delegate(alice["id"], {"delegate_to": alice["id"]}, now=NOW)
        svc.delegate(alice["id"], {"delegate_to": bob["id"]}, now=NOW)
        with self.assertRaises(ConflictError):  # cycle
            svc.delegate(bob["id"], {"delegate_to": alice["id"]}, now=NOW)
        with self.assertRaises(NotFoundError):
            svc.delegate(bob["id"], {"delegate_to": "member_nope"}, now=NOW)

    def test_transfer_tokens(self):
        svc, alice, bob, _ = make_service()
        svc.transfer(alice["id"], {"to_member_id": bob["id"],
                                   "amount": 100}, now=NOW)
        self.assertEqual(svc.get_member(alice["id"])["token_balance"], 400)
        self.assertEqual(svc.get_member(bob["id"])["token_balance"], 500)
        with self.assertRaises(ConflictError):
            svc.transfer(alice["id"], {"to_member_id": bob["id"],
                                       "amount": 10**6}, now=NOW)
        with self.assertRaises(ValidationError):
            svc.transfer(alice["id"], {"to_member_id": bob["id"],
                                       "amount": float("nan")}, now=NOW)


class TestProposalsAndVoting(unittest.TestCase):
    def test_proposal_threshold_enforced(self):
        svc, alice, _, carol = make_service()
        svc.delegate(carol["id"], {"delegate_to": alice["id"]}, now=NOW)
        with self.assertRaises(ConflictError):  # power 0 < threshold 100
            general_proposal(svc, carol)

    def test_treasury_spend_validation(self):
        svc, alice, _, _ = make_service()
        with self.assertRaises(ConflictError):  # exceeds treasury
            svc.create_proposal({
                "proposer_id": alice["id"], "type": "treasury_spend",
                "title": "Too big fictional spend", "amount": 99999,
                "recipient": "demo"}, now=NOW)
        with self.assertRaises(ValidationError):
            svc.create_proposal({
                "proposer_id": alice["id"], "type": "treasury_spend",
                "title": "Bad amount fictional spend",
                "amount": float("inf"), "recipient": "demo"}, now=NOW)

    def test_parameter_change_validation(self):
        svc, alice, _, _ = make_service()
        with self.assertRaises(ValidationError):  # unknown parameter
            svc.create_proposal({
                "proposer_id": alice["id"], "type": "parameter_change",
                "title": "Change fictional parameter",
                "parameter": "owner", "new_value": 1}, now=NOW)
        with self.assertRaises(ValidationError):  # out of range
            svc.create_proposal({
                "proposer_id": alice["id"], "type": "parameter_change",
                "title": "Change fictional parameter",
                "parameter": "quorum_pct", "new_value": 500}, now=NOW)
        with self.assertRaises(ConflictError):  # no-op
            svc.create_proposal({
                "proposer_id": alice["id"], "type": "parameter_change",
                "title": "Change fictional parameter",
                "parameter": "quorum_pct", "new_value": 20}, now=NOW)

    def test_snapshot_ignores_later_transfer_and_delegation(self):
        svc, alice, bob, carol = make_service()
        proposal = general_proposal(svc, alice)
        # Carol delegates to Bob and Alice sends tokens away AFTER snapshot.
        svc.delegate(carol["id"], {"delegate_to": bob["id"]}, now=NOW)
        svc.transfer(alice["id"], {"to_member_id": bob["id"],
                                   "amount": 400}, now=NOW)
        view = svc.vote(proposal["id"], {"member_id": alice["id"],
                                         "choice": "for"}, now=NOW + HOUR)
        self.assertEqual(view["tally"]["for"], 500)  # snapshot power
        with self.assertRaises(ConflictError):
            # Carol still has snapshot power 100, so this succeeds; use a
            # member who joined after the snapshot instead.
            late = svc.create_member({"name": "Late", "token_balance": 999},
                                     now=NOW + HOUR)
            svc.vote(proposal["id"], {"member_id": late["id"],
                                      "choice": "for"}, now=NOW + HOUR)

    def test_vote_change_replaces_previous(self):
        svc, alice, _, _ = make_service()
        proposal = general_proposal(svc, alice)
        svc.vote(proposal["id"], {"member_id": alice["id"],
                                  "choice": "against"}, now=NOW)
        view = svc.vote(proposal["id"], {"member_id": alice["id"],
                                         "choice": "for"}, now=NOW)
        self.assertEqual(view["tally"]["for"], 500)
        self.assertEqual(view["tally"]["against"], 0)
        self.assertEqual(view["tally"]["voters"], 1)

    def test_vote_guards(self):
        svc, alice, _, carol = make_service()
        proposal = general_proposal(svc, alice)
        with self.assertRaises(ValidationError):
            svc.vote(proposal["id"], {"member_id": alice["id"],
                                      "choice": "maybe"}, now=NOW)
        svc.delegate(carol["id"], {"delegate_to": alice["id"]}, now=NOW)
        # Carol's snapshot power is still 100 (snapshot before delegation),
        # so vote succeeds; after the period ends it must fail.
        with self.assertRaises(ConflictError):
            svc.vote(proposal["id"], {"member_id": alice["id"],
                                      "choice": "for"},
                     now=NOW + 100 * HOUR)

    def test_finalize_pass_and_fail(self):
        svc, alice, bob, _ = make_service()
        p1 = general_proposal(svc, alice)
        with self.assertRaises(ConflictError):  # too early
            svc.finalize(p1["id"], now=NOW + HOUR)
        view = pass_proposal(svc, p1, [(alice, "for"), (bob, "against")])
        self.assertEqual(view["status"], "passed")
        p2 = general_proposal(svc, alice)
        view = pass_proposal(svc, p2, [(alice, "against"), (bob, "for")])
        self.assertEqual(view["status"], "failed")

    def test_quorum_failure(self):
        svc, alice, _, carol = make_service()
        proposal = general_proposal(svc, alice)
        # Only Carol (100/1000 = 10% turnout) votes: below 20% quorum.
        view = pass_proposal(svc, proposal, [(carol, "for")])
        self.assertEqual(view["status"], "failed")
        self.assertFalse(view["final_tally"]["quorum_met"])


class TestTimelockAndExecution(unittest.TestCase):
    def spend_proposal(self, svc, alice, amount=500,
                       recipient="demo-recipient"):
        return svc.create_proposal({
            "proposer_id": alice["id"], "type": "treasury_spend",
            "title": "Fictional demo treasury spend", "amount": amount,
            "recipient": recipient}, now=NOW)

    def test_queue_requires_passed(self):
        svc, alice, _, _ = make_service()
        proposal = general_proposal(svc, alice)
        with self.assertRaises(ConflictError):
            svc.queue(proposal["id"], now=NOW)

    def test_timelock_blocks_early_execution(self):
        svc, alice, bob, _ = make_service()
        proposal = self.spend_proposal(svc, alice)
        pass_proposal(svc, proposal, [(alice, "for"), (bob, "for")])
        queued = svc.queue(proposal["id"], now=NOW + 74 * HOUR)
        self.assertEqual(queued["status"], "queued")
        with self.assertRaises(ConflictError):
            svc.execute(proposal["id"], now=NOW + 100 * HOUR)  # ETA +122h

    def test_execute_treasury_spend_and_ledger(self):
        svc, alice, bob, _ = make_service()
        proposal = self.spend_proposal(svc, alice, amount=500)
        pass_proposal(svc, proposal, [(alice, "for"), (bob, "for")])
        svc.queue(proposal["id"], now=NOW + 74 * HOUR)
        view = svc.execute(proposal["id"], now=NOW + 123 * HOUR)
        self.assertEqual(view["status"], "executed")
        self.assertTrue(view["execution"]["simulated"])
        treasury = svc.treasury()
        self.assertEqual(treasury["balance"], 4500)
        kinds = [e["kind"] for e in treasury["ledger"]]
        self.assertIn("proposal_spend", kinds)
        with self.assertRaises(ConflictError):  # cannot execute twice
            svc.execute(proposal["id"], now=NOW + 124 * HOUR)

    def test_execute_spend_to_member_credits_balance(self):
        svc, alice, bob, carol = make_service()
        proposal = self.spend_proposal(svc, alice, amount=200,
                                       recipient=carol["id"])
        pass_proposal(svc, proposal, [(alice, "for"), (bob, "for")])
        svc.queue(proposal["id"], now=NOW + 74 * HOUR)
        view = svc.execute(proposal["id"], now=NOW + 123 * HOUR)
        self.assertEqual(view["execution"]["credited_member_id"],
                         carol["id"])
        self.assertEqual(svc.get_member(carol["id"])["token_balance"], 300)

    def test_execute_parameter_change_updates_parameters(self):
        svc, alice, bob, _ = make_service()
        proposal = svc.create_proposal({
            "proposer_id": alice["id"], "type": "parameter_change",
            "title": "Raise fictional quorum", "parameter": "quorum_pct",
            "new_value": 30}, now=NOW)
        pass_proposal(svc, proposal, [(alice, "for"), (bob, "for")])
        svc.queue(proposal["id"], now=NOW + 74 * HOUR)
        svc.execute(proposal["id"], now=NOW + 123 * HOUR)
        self.assertEqual(svc.parameters["quorum_pct"], 30)
        # New proposals snapshot the new quorum.
        fresh = general_proposal(svc, alice, now=NOW + 200 * HOUR)
        self.assertEqual(fresh["tally"]["quorum_pct"], 30)

    def test_execution_expiry(self):
        svc, alice, bob, _ = make_service()
        proposal = general_proposal(svc, alice)
        pass_proposal(svc, proposal, [(alice, "for"), (bob, "for")])
        svc.queue(proposal["id"], now=NOW + 74 * HOUR)
        late = NOW + 74 * HOUR + 48 * HOUR + 15 * 24 * HOUR
        self.assertEqual(svc.get_proposal(proposal["id"], now=late)
                         ["status"], "expired")
        with self.assertRaises(ConflictError):
            svc.execute(proposal["id"], now=late)

    def test_cancel_rules(self):
        svc, alice, bob, _ = make_service()
        proposal = general_proposal(svc, alice)
        with self.assertRaises(ConflictError):  # not proposer
            svc.cancel(proposal["id"], {"member_id": bob["id"]}, now=NOW)
        view = svc.cancel(proposal["id"], {"member_id": alice["id"]},
                          now=NOW)
        self.assertEqual(view["status"], "cancelled")
        with self.assertRaises(ConflictError):
            svc.vote(proposal["id"], {"member_id": alice["id"],
                                      "choice": "for"}, now=NOW)


class TestAnalyticsDemoPersistence(unittest.TestCase):
    def test_analytics_shape(self):
        svc = DaoService()
        seed_demo(svc, now=NOW)
        a = svc.analytics(now=NOW)
        self.assertEqual(a["members"], 6)
        self.assertEqual(a["proposals"], 4)
        self.assertEqual(a["proposals_by_status"].get("executed"), 1)
        self.assertEqual(a["proposals_by_status"].get("queued"), 1)
        self.assertEqual(a["proposals_by_status"].get("failed"), 1)
        self.assertEqual(a["proposals_by_status"].get("active"), 1)
        self.assertEqual(a["treasury_balance"], 9500)
        self.assertEqual(a["total_treasury_spent"], 500)
        self.assertTrue(a["tokens_are_fictional_demo_only"])

    def test_demo_seed_idempotent_and_labelled(self):
        svc = DaoService()
        first = seed_demo(svc, now=NOW)
        second = seed_demo(svc, now=NOW)
        self.assertFalse(first["already_seeded"])
        self.assertTrue(second["already_seeded"])
        self.assertIn("fictional", first["note"])

    def test_persistence_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "dao.json")
            svc = DaoService(JsonStore(path))
            seed_demo(svc, now=NOW)
            reloaded = DaoService(JsonStore(path))
            self.assertEqual(reloaded.analytics(now=NOW)["proposals"], 4)
            self.assertEqual(reloaded.treasury()["balance"], 9500)

    def test_corrupt_store_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"members": []}')
            with self.assertRaises(ValueError):
                JsonStore(str(path))


if __name__ == "__main__":
    unittest.main()
