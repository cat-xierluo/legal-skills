"""Private-profile and identity-gate tests with synthetic data only."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import download_zxfw as download
import lawyer_config as config


MOBILE = "1" + "38000" + "00123"
PARAMS = {"qdbh": "Q", "sdbh": "S", "sdsin": "T", "mm": "DEMO_MM"}
URL = "https://zxfw.court.gov.cn/zxfw/#/index?qdbh=Q&sdbh=S&sdsin=T&mm=DEMO_MM"


class ProfileTests(unittest.TestCase):
    def test_save_update_preserves_other_lawyers_and_leading_zero_tail(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "lawyer-a", "Lawyer A", {"mobile": MOBILE})
            config.save_profile(path, "lawyer-b", "Lawyer B", {"mobile": "1" + "39000" + "00456"})
            config.save_profile(path, "lawyer-a", "Lawyer A", {"id_last4": "00aX"})
            self.assertEqual(config.select_identity(path, "lawyer-a"), ("lawyer-a", "0123"))
            self.assertEqual(config.select_identity(path, "lawyer-a", "zjhm"), ("lawyer-a", "00aX"))
            self.assertEqual(len(config.load_profiles(path)["lawyers"]), 2)
            with self.assertRaisesRegex(config.ProfileError, "lawyer_selection_required"):
                config.select_identity(path)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(path.with_name("lawyers.json.lock").exists())

    def test_invalid_updates_do_not_change_existing_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "lawyer-a", "Lawyer A", {"mobile": MOBILE})
            old = path.read_bytes()
            for data in ({"mobile": "1234"}, {"id_last4": "FULL_ID_NOT_ACCEPTED"}, {"unknown": "value"}):
                with self.subTest(data=data), self.assertRaises(config.ProfileError):
                    config.save_profile(path, "lawyer-a", "Lawyer A", data)
                self.assertEqual(path.read_bytes(), old)

    def test_single_profile_still_requires_confirmed_recipient_selection(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "other-lawyer", "Other Lawyer", {"mobile": MOBILE})
            with self.assertRaisesRegex(config.ProfileError, "lawyer_selection_required"):
                config.select_identity(path)
            requester = mock.Mock()
            result = download.verify_identity(PARAMS, timeout=1, config_path=path, requester=requester)
            self.assertEqual(result["status"], "needs_config")
            requester.assert_not_called()

    def test_cli_reads_secret_from_stdin_and_list_does_not_echo_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            script = Path(__file__).with_name("lawyer_config.py")
            base = [sys.executable, str(script), "--config", str(path)]
            process = subprocess.run(
                [*base, "set", "--lawyer-id", "demo", "--name", "Demo", "--stdin"],
                input=json.dumps({"mobile": MOBILE}), text=True, capture_output=True,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertNotIn(MOBILE, process.stdout + process.stderr)
            listing = subprocess.run([*base, "list"], text=True, capture_output=True)
            self.assertEqual(listing.returncode, 0)
            self.assertNotIn(MOBILE, listing.stdout)
            getting = subprocess.run([*base, "get", "--lawyer-id", "demo"], text=True, capture_output=True)
            self.assertEqual(json.loads(getting.stdout)["last4"], "0123")


class IdentityTests(unittest.TestCase):
    def test_gate_boolean_and_string_values(self):
        for value, expected in ((True, "required"), ("true", "required"), (False, "not_required"), ("false", "not_required")):
            with self.subTest(value=value):
                result = download.identity_gate(
                    PARAMS, timeout=1, requester=lambda *a, **k: {"code": 200, "data": value},
                )
                self.assertEqual(result["status"], expected)

    def test_required_gate_missing_profile_stops_before_receipt_or_list(self):
        with tempfile.TemporaryDirectory() as temporary:
            receipt, fetcher = mock.Mock(), mock.Mock()
            result = download.run(
                URL, Path(temporary) / "staging", lawyers_config=Path(temporary) / "absent.json",
                receipt_authorized=True, receipt_sender=receipt, fetcher=fetcher,
                gate_checker=lambda *a, **k: {"status": "required"},
            )
            self.assertEqual(result["status"], "needs_config")
            self.assertEqual(result["identity"]["reason"], "missing_lawyer_profile")
            receipt.assert_not_called()
            fetcher.assert_not_called()

    def test_unknown_gate_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            fetcher = mock.Mock()
            result = download.run(
                URL, Path(temporary), fetcher=fetcher,
                gate_checker=lambda *a, **k: {"status": "unknown"},
            )
            self.assertEqual(result["status"], "identity_blocked")
            fetcher.assert_not_called()

    def test_exact_identity_payload_and_no_retry_after_rejection(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE})
            requester = mock.Mock(return_value={"code": 403, "msg": "incorrect"})
            result = download.verify_identity(
                PARAMS, timeout=1, config_path=path, lawyer_id="demo", requester=requester,
            )
            self.assertEqual(result["status"], "rejected")
            requester.assert_called_once()
            payload = requester.call_args.kwargs["payload"]
            self.assertEqual(payload, {**PARAMS, "jylx": "sjhm", "jyz": "0123"})
            self.assertNotIn(MOBILE, json.dumps(result))
            self.assertNotIn("0123", json.dumps(result))

    def test_optional_mm_parameter_is_preserved(self):
        self.assertEqual(download.extract_url_params(URL), PARAMS)


if __name__ == "__main__":
    unittest.main()
