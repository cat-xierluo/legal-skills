from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import convert
import router


class LocalRouteTests(unittest.TestCase):
    def run_fixture(self, backend, *, rapid_fails):
        stderr = io.StringIO()
        called = []
        warnings_at_cloud_entry = []

        def fake_convert_once(*, backend_name, **kwargs):
            called.append(backend_name)
            if backend_name == "rapid" and rapid_fails:
                raise RuntimeError("synthetic local failure")
            if backend_name == "mineru":
                warnings_at_cloud_entry.append(stderr.getvalue())
            return object(), Path("unused-assets")

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "synthetic.png"
            source.write_bytes(b"synthetic-no-network")
            with (
                patch.object(convert, "load_env", return_value={}),
                patch.object(router, "resolve_mineru_token", return_value=""),
                patch.object(router, "is_rapid_available", return_value=True),
                patch.object(convert, "convert_once", side_effect=fake_convert_once),
                patch.object(convert, "finalize_conversion", return_value=0) as finalize,
                contextlib.redirect_stderr(stderr),
            ):
                result = convert.main([str(source), "--backend", backend, "--no-archive"])
        route = finalize.call_args.kwargs["route"] if finalize.called else None
        return result, called, stderr.getvalue(), warnings_at_cloud_entry, route

    def test_script_executable_entry_help(self):
        script = Path(convert.__file__)
        with tempfile.TemporaryDirectory() as tmp:
            uv = Path(tmp) / "uv"
            uv.write_text("#!/bin/sh\n[ \"$1\" = run ] && [ \"$2\" = --script ] || exit 90\nshift 2\nexec \"$PYTHON_FOR_TEST\" -sB \"$@\"\n")
            uv.chmod(0o755)
            env = {**os.environ, "PATH": tmp + os.pathsep + os.environ.get("PATH", ""), "PYTHON_FOR_TEST": sys.executable, "PYTHONNOUSERSITE": "1"}
            result = subprocess.run([str(script), "--help"], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--backend", result.stdout)

    def test_auto_local_success_does_not_warn_or_enter_cloud(self):
        result, called, stderr, _, route = self.run_fixture("auto", rapid_fails=False)
        self.assertEqual((result, called), (0, ["rapid"]))
        self.assertNotIn("即将", stderr)
        self.assertNotIn("材料不出本机", route.reason)
        self.assertIn("可能回退", route.reason)

    def test_auto_warns_before_existing_cloud_fallback(self):
        result, called, _, before_cloud, _ = self.run_fixture("auto", rapid_fails=True)
        self.assertEqual((result, called), (0, ["rapid", "mineru"]))
        self.assertEqual(len(before_cloud), 1)
        self.assertIn("即将尝试云端后端 MinerU", before_cloud[0])
        self.assertIn("--backend rapid", before_cloud[0])

    def test_explicit_local_success_stays_local(self):
        result, called, stderr, _, route = self.run_fixture("rapid", rapid_fails=False)
        self.assertEqual((result, called), (0, ["rapid"]))
        self.assertFalse(route.fallback_allowed)
        self.assertNotIn("即将", stderr)

    def test_explicit_local_failure_stays_local(self):
        result, called, stderr, _, _ = self.run_fixture("rapid", rapid_fails=True)
        self.assertEqual((result, called), (1, ["rapid"]))
        self.assertNotIn("即将", stderr)


if __name__ == "__main__":
    unittest.main()
