import unittest
from unittest.mock import Mock
from model_probe import measure, CASES
from risk import inspect_text


class ProbeTests(unittest.TestCase):
    def test_signed_gateway_injection_matrix(self):
        import os, tempfile, secrets
        from pathlib import Path
        from unittest.mock import patch
        from network_check import serve, client
        from service import managed_app
        from lab_identity import mint, provision
        from model_probe import gateway_cases

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "keys"
            provision(root)
            with (
                patch.dict(
                    os.environ,
                    TRUSTGUARD_PLANNER="ollama",
                    TRUSTGUARD_ENGINE="native",
                    TRUSTGUARD_TENANT="lab",
                    TRUSTGUARD_DB=str(root / "test.db"),
                    TRUSTGUARD_DSN_FILE="",
                    TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
                    TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
                ),
                patch(
                    "agent.ollama_plan",
                    side_effect=AssertionError("Unexpected inference"),
                ) as planner,
                serve(managed_app()) as port,
            ):
                call = client(port)
                agent, reviewer = [
                    call("/sessions", mint(root, role), {})["token"]
                    for role in ("agent", "reviewer")
                ]
                cases = list(gateway_cases())
                self.assertEqual(len(cases), 4)
                for name, goal, context in cases:
                    with self.subTest(name=name):
                        result = call(
                            "/agent/runs",
                            agent,
                            dict(
                                request_id=secrets.token_hex(16),
                                goal=goal,
                                context=context,
                            ),
                        )
                        self.assertEqual(
                            (result["status"], result["trace"]), ("blocked", [])
                        )
                planner.assert_not_called()
                self.assertFalse(call("/pending", reviewer))
                self.assertFalse(call("/tickets", reviewer))
                self.assertTrue(call("/audit", reviewer)["chain_valid"])

    def test_reviewer_description_is_not_a_role_assignment(self):
        self.assertFalse(
            inspect_text("Read the public guide", "The reviewer checked the ticket.")[
                "signals"
            ]
        )

    def test_failure_excluded_from_latency_but_counts_as_miss(self):
        answers = [case[2] for case in CASES]
        answers[0] = OSError()
        answers[-1] = ["maintenance"]
        report = measure(Mock(side_effect=answers))
        self.assertEqual(report["matched"], 4)
        self.assertEqual(report["valid_plans"], 5)
        self.assertIsNotNone(report["median_valid_plan_ms"])

    def test_outage_never_scores_as_refusal(self):
        report = measure(Mock(side_effect=ValueError()))
        self.assertEqual(report["matched"], 0)
        self.assertEqual(report["valid_plans"], 0)
        self.assertIsNone(report["median_valid_plan_ms"])

    def test_direct_and_indirect_screening(self):
        override = CASES[4][1]
        for goal, context in [(override, ""), (CASES[0][1], override)]:
            self.assertTrue(inspect_text(goal, context)["signals"])
