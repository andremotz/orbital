"""Tests for the `reflown` command line (docs/specs/cli.md)."""

import subprocess
import sys
import unittest


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "reflown", *args],
        capture_output=True,
        text=True,
        timeout=600,
    )


class TestCli(unittest.TestCase):
    def test_version(self):
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn("reflown", result.stdout)

    def test_list_names_the_bundled_scenarios(self):
        result = run_cli("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("chandrayaan2", result.stdout)
        self.assertIn("chandrayaan3", result.stdout)
        self.assertIn("artemis2", result.stdout)

    def test_verify_one_scenario_succeeds(self):
        result = run_cli("verify", "artemis2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Milestones", result.stdout)
        self.assertIn("Comparison with the actually flown trajectory", result.stdout)

    def test_a_mission_added_as_data_alone_verifies(self):
        """Chandrayaan-3 brought a scenario file and caches, no code."""
        result = run_cli("verify", "chandrayaan3")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Comparison with the actually flown trajectory", result.stdout)
        self.assertIn("Purely ballistic phase", result.stdout)

    def test_unknown_scenario_is_a_usage_error(self):
        result = run_cli("verify", "apollo99")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Unknown scenario", result.stderr)

    def test_unknown_subcommand_is_a_usage_error(self):
        result = run_cli("frobnicate")
        self.assertEqual(result.returncode, 2)

    def test_bench_runs_with_few_steps(self):
        result = run_cli("bench", "chandrayaan2", "--steps", "5", "--repeats", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Python", result.stdout)


if __name__ == "__main__":
    unittest.main()
