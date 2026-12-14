import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("check_image", Path(__file__).resolve().parents[1] / "scripts/check-image.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class EvaluationTest(unittest.TestCase):
    def run_groups(self, codes):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            results = [subprocess.CompletedProcess([], code, "Policy status " + ("SUCCESS" if code == 0 else "FAILED"), "")
                       for code in codes]
            def execute(command, **kwargs):
                result = results.pop(0)
                group = command[command.index("--result-file") + 1]
                names = {"latest-alpine-platform"} if "--policy-file" in command else module.STANDARD
                if "--policy-config" not in command:
                    names = names | {"no-stale-base-images"}
                Path(group).write_text(json.dumps({name: {"pass": result.returncode == 0} for name in names}))
                return result
            with patch.object(module.subprocess, "run", side_effect=execute) as run:
                passed = module.evaluate(["scout"], "registry://image@sha256:immutable", "linux/arm64", output, output / "policy.json")
                commands = [call.args[0] for call in run.call_args_list]
            return passed, commands, json.loads((output / "results.json").read_text())

    def test_default_failure_is_recorded_but_does_not_replace_project_gates(self):
        passed, commands, results = self.run_groups([2, 0, 0])
        self.assertTrue(passed)
        self.assertEqual(results["defaults"]["exit_code"], 2)
        self.assertNotIn("--policy-config", commands[0])
        self.assertIn("--policy-config", commands[1])
        self.assertNotIn("--policy-file", commands[1])
        self.assertIn("--policy-file", commands[2])
        for command in commands:
            self.assertIn("registry://image@sha256:immutable", command)
            self.assertIn("linux/arm64", command)

    def test_either_project_failure_blocks(self):
        for codes in ([0, 2, 0], [0, 0, 2]):
            with self.subTest(codes=codes):
                self.assertFalse(self.run_groups(codes)[0])

    def test_tool_error_is_not_accepted_as_diagnostic_policy_failure(self):
        with self.assertRaisesRegex(RuntimeError, "execution failed"):
            self.run_groups([1])

    def test_missing_structured_results_stop_and_preserve_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "Policy status SUCCESS", "")) as run:
                with self.assertRaisesRegex(RuntimeError, "invalid structured"):
                    module.evaluate(["scout"], "image", "linux/arm64", output, output / "config.json")
                self.assertEqual(run.call_count, 1)
            result = json.loads((output / "results.json").read_text())["defaults"]
            self.assertEqual(result["exit_code"], 0)
            self.assertIn("error", result)

    def test_missing_required_policy_cannot_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            def execute(command, **kwargs):
                Path(command[command.index("--result-file") + 1]).write_text('{"copyleft-license":{"pass":true}}')
                return subprocess.CompletedProcess([], 0, "Policy status SUCCESS", "")
            with patch.object(module.subprocess, "run", side_effect=execute) as run:
                with self.assertRaisesRegex(RuntimeError, "Required policy IDs missing"):
                    module.evaluate(["scout"], "image", "linux/arm64", output, output / "config.json")
                self.assertEqual(run.call_count, 1)
