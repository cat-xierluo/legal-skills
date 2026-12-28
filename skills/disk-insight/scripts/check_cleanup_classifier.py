#!/usr/bin/env python3
"""Independent CLI checks for cleanup_classifier against synthetic scan reports."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("cleanup_classifier.py")
GIB = 1024 ** 3


class CleanupClassifierChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="disk-insight-cleanup-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()

    def _snapshot(self, name, rows):
        path = self.base / f"{name}.json"
        path.write_text(json.dumps({
            "schema": "disk_probe/scan/1",
            "results": [{"root": rows[0]["path"], "status": "complete", "rows": rows,
                         "large_files": []}],
        }), encoding="utf-8")
        return path

    def _snapshot_multi(self, name, groups):
        """groups: [(root, status, rows)]"""
        path = self.base / f"{name}.json"
        path.write_text(json.dumps({
            "schema": "disk_probe/scan/1",
            "results": [{"root": root, "status": status, "rows": rows, "large_files": []}
                        for root, status, rows in groups],
        }), encoding="utf-8")
        return path

    def _report(self, snapshots, comparisons):
        return {
            "capacity_after": {"available_bytes": 15 * GIB},
            "capacity_delta_from_previous_bytes": -5 * GIB,
            "measurements": [{"id": name, "status": "complete", "snapshot": str(path)}
                             for name, path in snapshots.items()],
            "comparisons": comparisons,
        }

    def _run(self, report, error=None):
        report_path = self.base / "report.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        out = self.base / f"out-{len(list(self.base.glob('out-*.json')))}.json"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--report", str(report_path), "--out", str(out)],
            capture_output=True, text=True, timeout=20)
        if error:
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("证据不足", proc.stderr)
            self.assertIn(error, proc.stderr)
            self.assertFalse(out.exists())
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(out.read_text())

    def test_strict_report_and_snapshot_validation(self):
        self._run({"kind": "scan-diff", "rows": []}, "scan-diff")
        self._run({"comparisons": []}, "measurements")
        self._run({"measurements": [], "comparisons": []}, "measurements")
        self._run({"measurements": [{}]}, "comparisons")
        self._run({"measurements": [{}], "comparisons": []}, "snapshot")
        path = self.base / "missing.json"
        report = self._report({"app": path}, [])
        self._run(report, "snapshot")
        for content in ("{", "{}", '{"results":[{"status":"complete"}]}',
                        '{"results":[{"status":"complete","rows":[{"path":"/x"}]}]}'):
            path.write_text(content, encoding="utf-8")
            self._run(report, "snapshot")
        snapshot = self._snapshot("valid", [{"path": "/app", "allocated_bytes": GIB}])
        for diff in ({}, {"status": "COMPARABLE"}, {"status": "COMPARABLE", "top_growth": [{}]},
                     {"status": "COMPARABLE", "top_growth": [{"path": "/x", "delta_bytes": True}]}):
            self._run(self._report({"app": snapshot}, [diff]), "status" if not diff else "top_growth")

    def test_growth_evidence_and_empty_measurements(self):
        snapshot = self._snapshot("valid", [{"path": "/app", "allocated_bytes": GIB}])
        for comparisons in ([], [{"status": "INCOMPARABLE"}]):
            result = self._run(self._report({"app": snapshot}, comparisons))
            self.assertEqual(result["growth_status"], "INSUFFICIENT_EVIDENCE")
            self.assertTrue(any("增长证据不足" in note for note in result["notes"]))
            self.assertEqual(result["occupancy_status"], "MEASURED")
        result = self._run(self._report({"app": snapshot}, [{"status": "COMPARABLE", "top_growth": []}]))
        self.assertEqual(result["growth_status"], "COMPARABLE")
        self.assertEqual(result["growth_ranking"], [])
        snapshot.write_text(json.dumps({"results": [{"status": "complete", "rows": []}]}))
        result = self._run(self._report({"app": snapshot}, []))
        self.assertEqual(result["occupancy_status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(result["keep_occupancy_gib"])
        self.assertEqual(result["skipped"][0]["reason"], "empty_rows")
        snapshot.write_text(json.dumps({"results": [{"status": "complete", "rows": [
            {"path": "/app", "allocated_bytes": 0}]}]}))
        result = self._run(self._report({"app": snapshot}, []))
        self.assertEqual(result["occupancy_status"], "MEASURED")
        self.assertEqual(result["keep_occupancy_gib"], 0)

    def test_all_conflicting_leaves_do_not_become_zero(self):
        parent = "/demo/.cache/pip"
        child = parent + "/http"
        a = self._snapshot("conflict-a", [{"path": parent, "allocated_bytes": 4 * GIB},
                                           {"path": child, "allocated_bytes": GIB}])
        b = self._snapshot("conflict-b", [{"path": child, "allocated_bytes": 2 * GIB}])
        result = self._run(self._report({"a": a, "b": b}, []))
        self.assertEqual(result["occupancy_status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(result["reclaimable_occupancy_gib"])
        self.assertEqual({item["reason"] for item in result["skipped"]},
                         {"inconsistent_size", "no_consistent_leaf"})

    def test_occupancy_and_growth_are_reported_separately(self):
        snapshots = {
            "app": self._snapshot_multi("app", [
                ("/sandbox/app/Library/Caches", "complete", [
                    {"path": "/sandbox/app/Library/Caches", "allocated_bytes": 3 * GIB},
                    {"path": "/sandbox/app/Library/Caches/pip", "allocated_bytes": 2 * GIB},
                ]),
                ("/sandbox/app/Library/Application Support/app", "complete", [
                    {"path": "/sandbox/app/Library/Application Support/app", "allocated_bytes": 5 * GIB},
                ]),
            ]),
        }
        comparisons = [{"id": "app", "status": "COMPARABLE", "top_growth": [
            {"path": "/sandbox/app/Library/Caches", "delta_bytes": 2 * GIB,
             "before_bytes": 1 * GIB, "after_bytes": 3 * GIB},
        ]}]
        result = self._run(self._report(snapshots, comparisons))
        classes = {b["class"]: b for b in result["occupancy_ranking"]}
        self.assertIn("download-cache", classes)
        self.assertIn("unclassified", classes)
        # 父子路径不叠加：缓存根 3GiB 与其子目录 2GiB 只计最深的一层 2GiB。
        self.assertEqual(classes["download-cache"]["total_bytes"], 2 * GIB)
        self.assertEqual(result["growth_ranking"][0]["delta_bytes"], 2 * GIB)
        self.assertEqual(result["growth_ranking"][0]["decision"], "review")
        self.assertEqual(result["reclaimable_occupancy_gib"], 2.0)

    def test_kept_categories_are_not_reclaimable(self):
        snapshots = {
            "chat": self._snapshot("chat", [
                {"path": "/sandbox/app/Library/Containers/com.tencent.xinWeChat",
                 "allocated_bytes": 200 * GIB},
            ]),
            "swap": self._snapshot("swap", [
                {"path": "/System/Volumes/VM", "allocated_bytes": 5 * GIB},
            ]),
        }
        result = self._run(self._report(snapshots, []))
        classes = {b["class"]: b for b in result["occupancy_ranking"]}
        self.assertFalse(classes["messaging-data"]["reclaimable"])
        self.assertFalse(classes["system-swap"]["reclaimable"])
        self.assertEqual(result["reclaimable_occupancy_gib"], 0.0)
        self.assertEqual(result["keep_occupancy_gib"], 205.0)

    def test_partial_targets_are_not_counted(self):
        snapshots = {
            "app": self._snapshot("app", [
                {"path": "/sandbox/app/Library/Caches", "allocated_bytes": 4 * GIB},
            ]),
        }
        report = self._report(snapshots, [])
        path = snapshots["app"]
        data = json.loads(path.read_text())
        data["results"][0]["status"] = "partial"
        path.write_text(json.dumps(data), encoding="utf-8")
        result = self._run(report)
        self.assertIsNone(result["reclaimable_occupancy_gib"])
        self.assertEqual(result["occupancy_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result["skipped"][0]["reason"], "incomplete_or_excluded")

    def test_mixed_windows_and_native_builds_are_not_automatic_candidates(self):
        cases = {
            "/demo/old/target/project-check/src": "review",
            "/demo/old/target/project-check/build/debug/incremental": "review",
            "/demo/active/target/x86_64-pc-windows-gnullvm/debug/deps": "review",
            "/demo/active/target/release/bundle": "keep",
            "/demo/.codex/visualizations/old/dist": "review",
            "/demo/app/target/debug/test.sqlite-wal": "keep",
            "/demo/交付/build/node_modules": "keep",
            "/demo/.hermes/memories/__pycache__": "keep",
            "/demo/.codex/sessions": "keep",
            "/demo/.dsh-backups/full/.cache/pip": "review",
            "/demo/.dsh-backups/restore/user.db": "keep",
            "/demo/Library/pnpm/store/v3": "review",
            "/demo/Library/pnpm/store/v12": "review",
            "/demo/Library/Caches/app-updater/pending/update.zip": "review",
            "/demo/.tool/logs/runs": "review",
            "/demo/Library/Caches/sub": "review",
            "/demo/.npm/_cacache": "candidate",
            "/demo/.platformio/.cache/downloads": "candidate",
        }
        rows = [{"path": path, "allocated_bytes": GIB} for path in cases]
        snapshot = self._snapshot("cases", rows)
        before = snapshot.read_bytes()
        report = self._report({"demo": snapshot}, [])
        result = self._run(report)
        self.assertEqual(before, snapshot.read_bytes())
        actual = {p["path"]: b["decision"] for b in result["occupancy_ranking"] for p in b["paths"]}
        self.assertEqual(actual, cases)
        self.assertEqual(result["reclaimable_occupancy_gib"], 2)
        self.assertEqual(result["keep_occupancy_gib"], len(cases) - 2)
        self.assertEqual(result["review_occupancy_gib"], list(cases.values()).count("review"))
        self.assertEqual(result["capacity_delta_gib"], -5)

    def test_repeated_overlapping_and_inconsistent_measurements(self):
        parent = "/demo/.cache/pip"
        child = {"path": parent + "/http", "allocated_bytes": GIB}
        other = "/demo/.npm/_cacache"
        conflict = other + "/index"
        a = self._snapshot("a", [{"path": parent, "allocated_bytes": 8 * GIB},
                                  {"path": other, "allocated_bytes": 8 * GIB}])
        b = self._snapshot("b", [child, {"path": parent + "/wheels", "allocated_bytes": 3 * GIB},
                                 {"path": conflict, "allocated_bytes": GIB}])
        c = self._snapshot("c", [child, {"path": parent + "/wheels", "allocated_bytes": 4 * GIB},
                                 {"path": conflict, "allocated_bytes": 2 * GIB}])
        result = self._run(self._report({"a": a, "b": b, "c": c}, []))
        self.assertEqual(result["reclaimable_occupancy_gib"], 1)
        self.assertEqual({r["reason"] for r in result["skipped"]},
                         {"inconsistent_size", "no_consistent_leaf"})
        missing = [r for r in result["skipped"] if r["reason"] == "no_consistent_leaf"]
        self.assertEqual([(r["path"], r["allocated_bytes"]) for r in missing], [(other, 8 * GIB)])

    def test_standalone_scan_coverage_and_no_unmeasured_growth(self):
        raw = json.loads(self._snapshot("scan", [
            {"path": f"/demo/.cache/pip/{i}", "allocated_bytes": GIB}
            for i in range(18)]).read_text())
        raw.update(schema="disk-insight/1", kind="scan")
        raw["results"].append({"root": "/else", "status": "complete", "excluded_mounts": 1,
                               "rows": [{"path": "/else/.cache/pip", "allocated_bytes": GIB}]})
        result = self._run(raw)
        self.assertEqual(result["growth_ranking"], [])
        self.assertEqual(result["growth_status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(result["capacity_delta_gib"])
        self.assertEqual(result["reclaimable_occupancy_gib"], 18)
        self.assertEqual(result["occupancy_ranking"][0]["path_count"], 18)
        self.assertEqual(len(result["occupancy_ranking"][0]["paths"]), 15)
        self.assertEqual(result["skipped"][0]["root"], "/else")

    def test_real_scan_to_private_output_and_overwrite_refusal(self):
        root = self.base / "fixture"
        root.mkdir()
        (root / "target").mkdir()
        scan = self.base / "scan.json"
        scan_cmd = [sys.executable, str(SCRIPT.with_name("disk_probe.py")), "scan",
                    "--root", str(root), "--output", str(scan)]
        subprocess.run(scan_cmd, check=True, text=True, capture_output=True, timeout=20)
        before = scan.read_bytes()
        output = self.base / "classified.json"
        cmd = [sys.executable, str(SCRIPT), "--report", str(scan), "--output", str(output)]
        subprocess.run(cmd, check=True, text=True, capture_output=True, timeout=20)
        self.assertEqual(json.loads(output.read_bytes())["skipped"], [])
        self.assertEqual(output.stat().st_mode & 0o077, 0)
        output.write_text("protected")
        for dest in (output, scan):
            proc = subprocess.run(cmd[:-1] + [str(dest)], capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 2)
        self.assertEqual(output.read_text(), "protected")
        self.assertEqual(scan.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
