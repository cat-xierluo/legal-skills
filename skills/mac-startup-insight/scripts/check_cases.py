"""Offline smoke tests. Synthetic data only, no macOS service changes."""
import plistlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import inspect_mac as probe


DOMAIN = """
\tservices = {
        21  -  sample.job
        0   0  sample.idle
\t}
\tdisabled services = {
        "sample.job" => disabled
\t}
"""
PS = """21 1 0.1 40 00:50 0:01.23 Sun Jan 11 11:11:11 2026 Sample App
22 21 75.4 90 00:45 0:35.00 Sun Jan 11 11:11:16 2026 worker: example@host
"""


class Cases(unittest.TestCase):
    def test_disabled_but_running_and_idle(self):
        jobs = [dict(domain="gui", label="sample." + k) for k in ("job", "idle", "other")]
        jobs.append(dict(domain="system", label="sample.job"))
        links = probe.correlate(jobs, {"gui": probe.parse_domain(DOMAIN)})
        self.assertEqual([j["state"] for j in jobs], ["running", "loaded_idle", "unseen", "unknown"])
        self.assertEqual(jobs[0]["override"], "disabled")
        rows = probe.parse_ps(PS)
        self.assertEqual(rows[21]["name"], "Sample App")
        self.assertEqual(rows[22]["name"], "worker")
        self.assertEqual(probe.owner(22, rows, links), ["gui", "sample.job"])
        links[21].add(("system", "sample.job"))
        self.assertIsNone(probe.owner(22, rows, links))
        rows[21]["ppid"] = 22
        self.assertIsNone(probe.owner(22, rows, {}))

    def test_plist_fields(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "job.plist"
            path.write_bytes(plistlib.dumps({"Label": "demo", "KeepAlive": {"SuccessfulExit": False},
                                             "ProgramArguments": ["example", "private-argument"]}))
            self.assertEqual(probe.read_job(path), dict(label="demo", triggers=["KeepAlive"],
                                                        conditional_keepalive=True))
            path.write_bytes(plistlib.dumps({}))
            self.assertEqual(probe.read_job(path), {"empty": True})
            link = path.with_name("link.plist")
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                probe.read_job(link)

    def test_registration_scope(self):
        record = """Records for UID 501 :
        Name: Helper
        Type: login item (0x4)
        Disposition: [enabled, disallowed, notified] (0x9)
        Identifier: 4.example
        """
        rows = probe.parse_btm(record + record.replace("501", "502"), 501)
        self.assertEqual(len(rows), 1)
        self.assertIn("disallowed", rows[0]["flags"])
        self.assertNotIn("allowed", rows[0]["flags"])
        with self.assertRaises(ValueError):
            probe.parse_btm("new format", 501)

    def test_failed_domain_clears_prior_pid(self):
        jobs = [dict(domain=f"gui/{probe.os.getuid()}", label="sample.job")]
        with patch.object(probe, "inventory", return_value=jobs), patch.object(
            probe, "query", side_effect=[DOMAIN, DOMAIN, PS, ValueError("timeout"), DOMAIN, PS]
        ):
            result = probe.collect(2, 0, False, False)
        self.assertEqual(result["jobs"][0]["state"], "unknown")
        self.assertIsNone(result["jobs"][0]["pid"])
        self.assertTrue(any("timeout" in issue for issue in result["issues"]))

    def test_missing_background_name_is_reported(self):
        raw = f"Records for UID {probe.os.getuid()} :\nType: agent (0x1)\nDisposition: [enabled]\n"
        with patch.object(probe, "inventory", return_value=[]), patch.object(
            probe, "query", side_effect=[raw, DOMAIN, DOMAIN, PS, DOMAIN, DOMAIN, PS]
        ):
            result = probe.collect(2, 0, True, False)
        self.assertIsNone(result["btm"])
        self.assertIn("btm: missing background record Name", result["issues"])
        self.assertEqual(len(result["samples"]), 2)

    def test_partial_and_pid_reuse(self):
        with patch.object(probe, "inventory", return_value=[]), patch.object(
            probe, "query", side_effect=[ValueError("timeout"), DOMAIN, DOMAIN, PS,
                                         DOMAIN, DOMAIN, PS.replace("11:11:16", "11:12:16")]):
            result = probe.collect(2, 0, True, False)
        self.assertEqual(result["issues"], ["btm: timeout"])
        self.assertIsNone(result["btm"])
        self.assertEqual(sorted(len(p["cpu_pct"]) for p in result["processes"]), [1, 1, 2])
        with self.assertRaises(ValueError):
            probe.parse_domain("permission denied")


if __name__ == "__main__":
    unittest.main()
