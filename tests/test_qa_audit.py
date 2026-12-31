"""QA-audit tests: config validation, CLI, XSS surface, honest labelling."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from dao_governance.cli import main
from dao_governance.config import Config


class TestQaAudit(unittest.TestCase):
    def test_config_rejects_bad_values(self):
        for kwargs in ({"port": 70000}, {"port": True},
                       {"quorum_pct": 0}, {"quorum_pct": float("nan")},
                       {"voting_period_hours": -1}, {"host": ""},
                       {"timelock_hours": float("inf")}):
            with self.assertRaises(ValueError):
                Config(**kwargs)

    def test_cli_demo_then_analytics(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = str(Path(tmp) / "dao.json")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["--data", data, "demo"]), 0)
            self.assertIn("Demo proposals", out.getvalue())
            self.assertIn("fictional", out.getvalue())
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["--data", data, "analytics"]), 0)
            self.assertEqual(json.loads(out.getvalue())["proposals"], 4)

    def test_cli_bad_json_returns_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = str(Path(tmp) / "dao.json")
            with redirect_stdout(io.StringIO()):
                main(["--data", data, "demo"])
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["--data", data, "vote", "prop_0001",
                             "not-json"])
            self.assertEqual(code, 2)

    def test_ui_escapes_all_interpolated_fields(self):
        html = (Path(__file__).resolve().parents[1] / "dao_governance"
                / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("const esc=", html)
        for raw in ("${p.title}", "${p.id}", "${m.name}", "${m.id}"):
            self.assertNotIn(raw, html)

    def test_readme_labels_demo_and_simulation(self):
        readme = (Path(__file__).resolve().parents[1]
                  / "README.md").read_text(encoding="utf-8").lower()
        self.assertIn("fictional", readme)
        self.assertIn("simulat", readme)


if __name__ == "__main__":
    unittest.main()
