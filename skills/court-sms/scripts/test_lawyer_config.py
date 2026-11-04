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
            self.assertNotIn("0123", getting.stdout)
            revealed = subprocess.run([*base, "get", "--lawyer-id", "demo", "--reveal"], text=True, capture_output=True)
            self.assertEqual(json.loads(revealed.stdout)["last4"], "0123")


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
            self.assertEqual(result["identity"]["reason"], "lawyer_selection_required")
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

    def test_same_lawyer_two_methods_are_tried_within_budget(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE, "id_last4": "00aX"})
            seen = []

            def requester(url, **kwargs):
                seen.append(kwargs["payload"]["jyz"])
                if kwargs["payload"]["jylx"] == "sjhm":
                    return {"code": 403}
                return {"code": 200}

            result = download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, lawyer_id="demo",
                requester=requester, sleeper=lambda delay: None,
            )
            self.assertEqual(result["status"], "verified")
            self.assertEqual(seen, ["0123", "00aX"])
            self.assertEqual(result["method"], "zjhm")

    def test_requested_method_is_tried_first(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE, "id_last4": "00aX"})
            seen = []

            def requester(url, **kwargs):
                seen.append(kwargs["payload"]["jylx"])
                return {"code": 403}

            download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, lawyer_id="demo", method="zjhm",
                requester=requester, sleeper=lambda delay: None,
            )
            self.assertEqual(seen, ["zjhm", "sjhm"])

    def test_missing_credential_for_the_requested_method_is_distinguishable(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE})
            requester = mock.Mock()
            result = download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, lawyer_id="demo", method="zjhm", requester=requester,
            )
            self.assertEqual(result["reason"], "missing_zjhm_credential")
            requester.assert_not_called()

    def test_more_candidates_than_budget_stops_without_requests(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "a", "A", {"mobile": MOBILE, "id_last4": "00aX"})
            config.save_profile(path, "b", "B", {"mobile": MOBILE, "id_last4": "00bX"})
            requester = mock.Mock()
            result = download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, requester=requester, max_attempts=2,
            )
            self.assertEqual(result["status"], "needs_config")
            self.assertEqual(result["reason"], "lawyer_selection_required")
            requester.assert_not_called()

    def test_without_lawyer_id_no_configured_lawyer_is_contacted(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "a", "A", {"mobile": MOBILE})
            config.save_profile(path, "b", "B", {"mobile": MOBILE})
            requester = mock.Mock()
            result = download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, requester=requester,
            )
            self.assertEqual(result["status"], "needs_config")
            self.assertEqual(result["reason"], "lawyer_selection_required")
            requester.assert_not_called()

    def test_rejected_candidate_does_not_fall_through_to_other_lawyers(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "lawyer-a", "A", {"mobile": MOBILE})
            config.save_profile(path, "lawyer-b", "B", {"mobile": MOBILE})
            requester = mock.Mock(return_value={"code": 403})
            result = download.verify_identity_candidates(
                PARAMS, timeout=1, config_path=path, lawyer_id="lawyer-a",
                requester=requester, sleeper=lambda delay: None,
            )
            self.assertEqual(result["status"], "rejected")
            requester.assert_called_once()

    def test_delivery_recipient_flag_is_stored_and_validated(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE, "delivery_recipient": True})
            profile = config.load_profiles(path)["lawyers"]["demo"]
            self.assertTrue(profile["delivery_recipient"])
            with self.assertRaises(config.ProfileError):
                config.save_profile(path, "demo", "Demo", {"delivery_recipient": "yes"})

    def test_identity_only_mode_skips_receipt_and_list(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE})
            receipt, fetcher = mock.Mock(), mock.Mock()
            result = download.run(
                URL, Path(temporary), lawyers_config=path, lawyer_id="demo",
                identity_only=True, receipt_authorized=True,
                receipt_sender=receipt, fetcher=fetcher,
                gate_checker=lambda *a, **k: {"status": "required"},
                identity_checker=lambda *a, **k: {"status": "verified", "lawyer_id": "demo"},
            )
            self.assertEqual(result["status"], "identity_checked")
            receipt.assert_not_called()
            fetcher.assert_not_called()


class CliIdentityTests(unittest.TestCase):
    """End-to-end CLI checks with the HTTP layer replaced by a local stub."""

    def run_cli(self, temporary, extra_args, responses, config=None):
        launcher = Path(temporary) / "cli_stub.py"
        launcher.write_text(
            "import sys, json\n"
            f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
            "import download_zxfw as helper\n"
            "calls = []\n"
            f"responses = {responses!r}\n"
            "def stub(url, **kwargs):\n"
            "    name = url.rsplit('/', 1)[-1]\n"
            "    calls.append(name)\n"
            "    return responses.get(name, {'code': 200, 'data': []})\n"
            "helper.request_json = stub\n"
            "helper.download_file = lambda url, path, **kwargs: path.write_bytes(b'%PDF-1.4 demo')\n"
            "code = helper.main()\n"
            "print('CALLS:' + json.dumps(calls))\n"
            "raise SystemExit(code)\n"
        )
        command = [sys.executable, str(launcher), "--url", URL, "--output", temporary, *extra_args]
        if config:
            command += ["--lawyers-config", str(config)]
        process = subprocess.run(
            command, capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, timeout=20,
        )
        calls = []
        payload_text = []
        for line in process.stdout.splitlines():
            if line.startswith("CALLS:"):
                calls = json.loads(line[len("CALLS:"):])
            elif payload_text or line.startswith("{"):
                payload_text.append(line)
        payload = json.loads("\n".join(payload_text))
        return process.returncode, payload, calls

    def test_identity_only_cli_never_receipts_or_lists(self):
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "lawyers.json"
            config.save_profile(config_path, "demo", "Demo", {"mobile": MOBILE})
            responses = {
                "getSfhyKg": {"code": 200, "data": True},
                "checkSdryxx": {"code": 200},
                "getWsListBySdbhNew": {"code": 200, "data": [
                    {"c_wsmc": "notice", "c_wjgs": "pdf", "wjlj": "https://signed.example/1"}]},
            }
            code, payload, calls = self.run_cli(
                temporary, ["--identity-only", "--confirm-receipt", "--lawyer-id", "demo"], responses, config_path,
            )
            self.assertEqual(code, 0, payload)
            self.assertEqual(payload["status"], "identity_checked")
            self.assertEqual(calls, ["getSfhyKg", "checkSdryxx"])
            self.assertNotIn("updateSdxxBySdzt", calls)
            self.assertNotIn("getWsListBySdbhNew", calls)

    def test_cli_without_lawyer_id_sends_no_identity_request(self):
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "lawyers.json"
            config.save_profile(config_path, "a", "A", {"mobile": MOBILE})
            config.save_profile(config_path, "b", "B", {"mobile": MOBILE})
            responses = {"getSfhyKg": {"code": 200, "data": True}}
            code, payload, calls = self.run_cli(temporary, [], responses, config_path)
            self.assertEqual(code, 2)
            self.assertEqual(payload["status"], "needs_config")
            self.assertNotIn("checkSdryxx", calls)

    def test_single_marked_recipient_may_proceed_without_lawyer_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "lawyers.json"
            config.save_profile(config_path, "client", "Client", {"mobile": MOBILE, "delivery_recipient": True})
            config.save_profile(config_path, "lawyer", "Lawyer", {"mobile": MOBILE})
            responses = {"getSfhyKg": {"code": 200, "data": True}, "checkSdryxx": {"code": 200}}
            code, payload, calls = self.run_cli(temporary, ["--identity-only"], responses, config_path)
            self.assertEqual(code, 0, payload)
            self.assertEqual(payload["identity"]["lawyer_id"], "client")

    def test_identity_attempts_cannot_exceed_the_hard_cap(self):
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "lawyers.json"
            config.save_profile(config_path, "demo", "Demo", {"mobile": MOBILE, "id_last4": "00aX"})
            responses = {"getSfhyKg": {"code": 200, "data": True}, "checkSdryxx": {"code": 403}}
            code, payload, calls = self.run_cli(
                temporary, ["--identity-only", "--lawyer-id", "demo", "--identity-attempts", "99"], responses, config_path,
            )
            self.assertEqual(code, 2)
            self.assertEqual(calls.count("checkSdryxx"), 2)

    def test_rejected_identity_blocks_receipt_and_list(self):
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "lawyers.json"
            config.save_profile(config_path, "demo", "Demo", {"mobile": MOBILE})
            responses = {"getSfhyKg": {"code": 200, "data": True}, "checkSdryxx": {"code": 403}}
            code, payload, calls = self.run_cli(
                temporary, ["--lawyer-id", "demo", "--confirm-receipt"], responses, config_path,
            )
            self.assertEqual(code, 2)
            self.assertEqual(payload["status"], "identity_blocked")
            self.assertNotIn("updateSdxxBySdzt", calls)
            self.assertNotIn("getWsListBySdbhNew", calls)

    def test_get_command_hides_the_last_four_digits_by_default(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            script = Path(__file__).with_name("lawyer_config.py")
            base = [sys.executable, str(script), "--config", str(path)]
            subprocess.run(
                [*base, "set", "--lawyer-id", "demo", "--name", "Demo", "--stdin"],
                input=json.dumps({"mobile": MOBILE}), text=True, capture_output=True, check=True,
            )
            hidden = subprocess.run([*base, "get", "--lawyer-id", "demo"], text=True, capture_output=True)
            self.assertNotIn("0123", hidden.stdout)
            revealed = subprocess.run([*base, "get", "--lawyer-id", "demo", "--reveal"], text=True, capture_output=True)
            self.assertEqual(json.loads(revealed.stdout)["last4"], "0123")

    def test_null_update_does_not_clear_a_stored_mobile(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lawyers.json"
            config.save_profile(path, "demo", "Demo", {"mobile": MOBILE})
            config.save_profile(path, "demo", "Demo", {"mobile": None})
            self.assertEqual(config.load_profiles(path)["lawyers"]["demo"]["mobile"], MOBILE)


if __name__ == "__main__":
    unittest.main()
