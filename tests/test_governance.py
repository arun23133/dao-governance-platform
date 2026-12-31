import unittest

from dao_governance import governance


def members(*specs):
    return {mid: {"token_balance": bal, "delegated_to": deleg}
            for mid, bal, deleg in specs}


class TestDelegationMaths(unittest.TestCase):
    def test_own_balance_is_power_without_delegation(self):
        powers = governance.voting_powers(
            members(("a", 100, None), ("b", 50, None)))
        self.assertEqual(powers, {"a": 100, "b": 50})

    def test_delegation_moves_power(self):
        powers = governance.voting_powers(
            members(("a", 100, "b"), ("b", 50, None)))
        self.assertEqual(powers["a"], 0)
        self.assertEqual(powers["b"], 150)

    def test_delegation_is_transitive(self):
        powers = governance.voting_powers(members(
            ("a", 100, "b"), ("b", 50, "c"), ("c", 10, None)))
        self.assertEqual(powers["c"], 160)
        self.assertEqual(powers["a"], 0)
        self.assertEqual(powers["b"], 0)

    def test_cycle_detection(self):
        m = members(("a", 1, "b"), ("b", 1, None), ("c", 1, None))
        self.assertTrue(governance.would_create_cycle(m, "b", "a"))
        self.assertFalse(governance.would_create_cycle(m, "c", "a"))


class TestTally(unittest.TestCase):
    def vote(self, choice, power):
        return {"choice": choice, "power": power}

    def test_passes_with_quorum_and_majority(self):
        t = governance.tally({"a": self.vote("for", 300),
                              "b": self.vote("against", 100)},
                             1000, quorum_pct=20, approval_threshold_pct=50)
        self.assertTrue(t["quorum_met"])
        self.assertTrue(t["passed"])
        self.assertEqual(t["turnout_pct"], 40.0)

    def test_fails_without_quorum_even_if_unanimous(self):
        t = governance.tally({"a": self.vote("for", 100)},
                             1000, quorum_pct=20, approval_threshold_pct=50)
        self.assertFalse(t["quorum_met"])
        self.assertFalse(t["passed"])

    def test_abstain_counts_for_quorum_not_approval(self):
        t = governance.tally({"a": self.vote("for", 100),
                              "b": self.vote("against", 50),
                              "c": self.vote("abstain", 100)},
                             1000, quorum_pct=20, approval_threshold_pct=50)
        self.assertTrue(t["quorum_met"])       # 250/1000 = 25%
        self.assertAlmostEqual(t["approval_pct"], 66.6667, places=3)
        self.assertTrue(t["passed"])

    def test_tie_does_not_pass_strict_threshold(self):
        t = governance.tally({"a": self.vote("for", 200),
                              "b": self.vote("against", 200)},
                             1000, quorum_pct=20, approval_threshold_pct=50)
        self.assertFalse(t["approved"])
        self.assertFalse(t["passed"])

    def test_no_votes(self):
        t = governance.tally({}, 1000, 20, 50)
        self.assertEqual(t["cast_power"], 0)
        self.assertFalse(t["passed"])


if __name__ == "__main__":
    unittest.main()
