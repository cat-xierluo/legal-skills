"""合同身份与公开正反例回归；不生成稳定性认证。"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "config" / "instruction-stability-contract.json"
GATE = ROOT.parent / "skill-lint" / "scripts" / "instruction_stability_gate.py"


class StabilityContractRegression(unittest.TestCase):
    def test_declared_public_cases_execute_checkers(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        checkers = {c["id"]: c for c in contract["checkers"]}
        # This checks the declaration only; independence requires external review.
        self.assertTrue(all(c.get("independent_from_producer") is True for c in checkers.values()))
        for case in contract["cases"]:
            with self.subTest(case=case["id"]), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()
                paths = {}
                hashes = {}
                for index, item in enumerate(case["artifacts"]):
                    source = ROOT / item["path"]
                    target = work / f"artifact-{index}{source.suffix}"
                    data = source.read_bytes()
                    target.write_bytes(data)
                    paths[item["artifact_id"]] = target
                    hashes[item["artifact_id"]] = hashlib.sha256(data).hexdigest()
                for checker_id in case["checker_ids"]:
                    checker = checkers[checker_id]
                    args = []
                    for arg in checker["args"]:
                        match = re.fullmatch(r"\{artifact:([^}]+)\}", arg)
                        args.append(str(paths[match.group(1)]) if match else arg)
                    env = {"PATH": os.defpath, "HOME": str(work), "TMPDIR": str(work),
                           "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
                    result = subprocess.run([sys.executable, "-B", str(ROOT / checker["implementation"]), *args],
                                            cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, case["expected_exit_code"], result.stdout + result.stderr)
                    payload = json.loads(result.stdout.strip().splitlines()[-1])
                    self.assertEqual(payload["artifact_sha256"], hashes)
                    if case["expected"] == "blocked":
                        self.assertEqual(set(payload), {"failed_constraint_ids", "artifact_sha256", "measurements"})
                        expected_ids = set(case["constraint_ids"])
                        self.assertEqual(set(payload["failed_constraint_ids"]), expected_ids)
                    else:
                        self.assertEqual(set(payload), {"passed_constraint_ids", "artifact_sha256", "measurements", "observables"})
                        expected_ids = {c["id"] for c in contract["constraints"] if checker_id in c["checker_ids"]}
                        self.assertEqual(set(payload["passed_constraint_ids"]), expected_ids)
                        definitions = [o for o in contract["stability"]["observables"] if o["checker_id"] == checker_id]
                        self.assertEqual(set(payload["observables"]), {o["id"] for o in definitions})
                        for observable in definitions:
                            if observable["comparison"] == "set_equal":
                                value = payload["observables"][observable["id"]]
                                self.assertIsInstance(value, list)
                                self.assertTrue(all(isinstance(item, str) for item in value))
                                self.assertEqual(len(value), len(set(value)))
                    self.assertEqual(set(payload["measurements"]), expected_ids)
                    failed_measurements = 0
                    for constraint_id in expected_ids:
                        definitions = [m for m in contract["stability"]["measurements"]
                                       if m["checker_id"] == checker_id and m["constraint_id"] == constraint_id]
                        values = payload["measurements"][constraint_id]
                        self.assertEqual(set(values), {m["id"] for m in definitions})
                        for definition in definitions:
                            value = values[definition["id"]]
                            if definition["value_type"] == "boolean":
                                self.assertIs(type(value), bool)
                            elif definition["value_type"] == "integer":
                                self.assertIs(type(value), int)
                            condition, expected = definition["condition"], definition["expected"]
                            if condition == "equals":
                                matches = value == expected
                            elif condition == "gte":
                                matches = value >= expected
                            else:
                                self.fail(f"unsupported condition {condition}")
                            if not matches:
                                failed_measurements += 1
                    if case["expected"] == "blocked":
                        self.assertGreater(failed_measurements, 0)
                    else:
                        self.assertEqual(failed_measurements, 0)
                    for item in case["artifacts"]:
                        self.assertEqual(hashlib.sha256(paths[item["artifact_id"]].read_bytes()).hexdigest(),
                                         hashes[item["artifact_id"]])

    def test_contract_identity_matches_entry(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        entry = (ROOT / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
        name = re.search(r"(?m)^name:[ \t]*[\"\x27]?([^\"\x27\s]+)", entry)
        version = re.search(r"(?m)^[ \t]*version:[ \t]*[\"\x27]?([^\"\x27\s]+)", entry)
        self.assertIsNotNone(name)
        self.assertIsNotNone(version)
        self.assertEqual(contract["skill"], {"name": name.group(1), "version": version.group(1)})
        required = {"SKILL.md", "scripts/protected_markdown_gate.py", "scripts/semantic_repetition_gate.py", "references/quality-scoring.md"}
        producer_paths = set(contract["producer"]["implementation_paths"])
        self.assertTrue(required.issubset(producer_paths))
        self.assertTrue(all((ROOT / item).is_file() for item in producer_paths))

    @unittest.skipUnless(GATE.is_file(), "requires the sibling skill-lint policy")
    def test_version_drift_and_name_drift_fail_closed(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / ROOT.name
            shutil.copytree(ROOT, candidate, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            def assess():
                result = subprocess.run([sys.executable, "-B", str(GATE), "assess", "--candidate-root", str(candidate)],
                                        capture_output=True, text=True, timeout=90)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                return json.loads(result.stdout.splitlines()[0])
            valid = assess()
            self.assertNotIn("ISG-007", {f["id"] for f in valid["findings"]})
            self.assertEqual(valid["status"], "NOT_VERIFIED")
            self.assertIn("ISG-006", {f["id"] for f in valid["findings"]})
            entry = candidate / "SKILL.md"
            original = entry.read_text(encoding="utf-8")
            pattern = r'(?m)^([ \t]*version:[ \t]*)["\x27]?' + re.escape(contract["skill"]["version"]) + r'["\x27]?[ \t]*$'
            changed, count = re.subn(pattern, r'\g<1>"999.0.0"', original, count=1)
            self.assertEqual(count, 1)
            entry.write_text(changed, encoding="utf-8")
            self.assertIn("ISG-007", {f["id"] for f in assess()["findings"]})
            entry.write_text(original, encoding="utf-8")
            config = candidate / "config" / "instruction-stability-contract.json"
            data = json.loads(config.read_text(encoding="utf-8"))
            data["skill"]["version"] = "999.0.0"
            config.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self.assertIn("ISG-007", {f["id"] for f in assess()["findings"]})
            data["skill"]["version"] = contract["skill"]["version"]
            data["skill"]["name"] += "-changed"
            config.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self.assertIn("ISG-007", {f["id"] for f in assess()["findings"]})


if __name__ == "__main__":
    unittest.main()
