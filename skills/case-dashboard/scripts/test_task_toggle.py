"""Exercise the handler without binding a port or running case_store."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

import dashboard_server as server


class ToggleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        settings = patch.multiple(server, ROOT=self.root, CASE_STORE=self.root / "stub.py",
                                  _CASE_CACHE=None, _CACHE_TS=0)
        settings.start()
        self.addCleanup(settings.stop)
        runner = patch.object(server.subprocess, "run", side_effect=self.write_stub)
        self.run_store = runner.start()
        self.addCleanup(runner.stop)
        self.files = {}

    def ledger(self, code, name="合成卷", tasks=("T1", "T2")):
        path = self.root / f"{code} {name}" / "00 - 📅 日程管理" / "case.yaml"
        path.parent.mkdir(parents=True)
        data = {"meta": {"模板版本": "4.0", "案件短码": code},
                "任务": [{"id": i, "名称": i, "状态": "todo", "source": "user"} for i in tasks]}
        path.write_text(json.dumps(data), encoding="utf-8")
        self.files[code] = path
        return path

    def write_stub(self, cmd, **kwargs):
        self.assertEqual(cmd[:5], [server.sys.executable, str(server.CASE_STORE), "--root",
                                   str(self.root), "set-status"])
        self.assertEqual(cmd[8:], ["--actor", "user"])
        code, tid, status = cmd[5:8]
        path = self.files[code]
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        next(t for t in data["任务"] if t["id"] == tid)["状态"] = status
        path.write_text(json.dumps(data), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    def request(self, path, body=None):
        handler = server.Handler.__new__(server.Handler)
        handler.path = path
        handler._send = Mock()
        if body is None:
            handler.do_GET()
        else:
            handler._read_body = lambda: body
            handler.do_POST()
        handler._send.assert_called_once()
        return handler._send.call_args.args

    def toggle(self, task, status="done"):
        return self.request("/api/v1/task/toggle", {
            "case_id": task["case_id"], "source_ref": task["source_ref"], "target_status": status,
        })

    def read_task(self):
        return server.build_overview()["kanban"]["todo"][0]

    def test_full_code_and_detail_select_only_one_task(self):
        other = self.ledger("260101")
        chosen = self.ledger("260101-A")
        before = other.read_text()
        code, case = self.request("/api/v1/case/260101-A")
        self.assertEqual(code, 200)
        task = case["tasks"][1]
        self.assertEqual(self.toggle(task)[0], 200)
        self.assertEqual(other.read_text(), before)
        self.assertEqual([t["状态"] for t in yaml.safe_load(chosen.read_text())["任务"]], ["todo", "done"])
        self.assertEqual(self.toggle(task)[0], 409)
        self.run_store.assert_called_once()

    def test_other_valid_code_cannot_reuse_reference_for_same_task(self):
        self.ledger("260101")
        self.ledger("260102")
        task = self.read_task()
        self.assertEqual(task["case_id"], "260101")
        self.assertEqual(self.toggle(dict(task, case_id="260102"))[0], 409)
        self.run_store.assert_not_called()

    def test_duplicate_added_after_read_even_if_unreadable(self):
        self.ledger("260101")
        task = self.read_task()
        duplicate = self.ledger("260101", "另卷")
        self.assertEqual(self.toggle(task)[0], 409)
        duplicate.write_text("[", encoding="utf-8")
        self.assertEqual(self.toggle(task)[0], 409)
        self.run_store.assert_not_called()

    def test_replacement_same_bytes_and_content_change(self):
        old = self.ledger("260101")
        stale = self.read_task()
        old.parent.parent.rename(self.root / "旧卷")
        new = self.ledger("260101")
        self.assertEqual(self.toggle(stale)[0], 409)
        fresh = self.read_task()
        new.write_text(new.read_text() + "\n")
        self.assertEqual(self.toggle(fresh)[0], 409)
        self.run_store.assert_not_called()

    def test_multiple_ledgers_or_duplicate_task(self):
        path = self.ledger("260101")
        task = self.read_task()
        alt = path.parent.parent / "01 - 📅 日程管理" / "case.yaml"
        alt.parent.mkdir()
        alt.write_text(path.read_text())
        self.assertEqual(self.toggle(task)[0], 409)
        alt.unlink()
        path.write_text(path.read_text().replace("T2", "T1"))
        server.get_all_cases(force=True)
        self.assertEqual(self.toggle(self.read_task())[0], 409)
        self.run_store.assert_not_called()

    def test_missing_stale_or_invalid_reference(self):
        self.ledger("260101")
        task = self.read_task()
        old = dict(task, source_ref={"kind": "case_store", "task_id": "T1"})
        self.assertEqual(self.toggle(old)[0], 409)
        for change in ({"kind": "legacy"}, {"revision": ""}, {"task_id": "T2"}):
            altered = dict(task, source_ref={**task["source_ref"], **change})
            self.assertEqual(self.toggle(altered)[0], 409)
        self.assertEqual(self.toggle(dict(task, case_id="260102"))[0], 409)
        self.assertEqual(self.toggle(task, "invalid")[0], 400)
        self.run_store.assert_not_called()

    def test_mismatched_metadata_is_read_only_even_with_current_revision(self):
        path = self.ledger("260101")
        data = json.loads(path.read_text())
        data["meta"]["案件短码"] = "260102"
        path.write_text(json.dumps(data))
        task = self.read_task()
        self.assertFalse(task["writable"])
        self.assertEqual(self.toggle(task)[0], 409)
        self.run_store.assert_not_called()

    def test_linked_ledger_is_not_a_write_target(self):
        path = self.ledger("260101")
        original = self.root / "备份"
        path.rename(original)
        path.symlink_to(original)
        self.assertEqual(self.toggle(self.read_task())[0], 409)
        self.run_store.assert_not_called()

    def test_writer_failure_is_not_success(self):
        self.ledger("260101")
        self.run_store.side_effect = None
        self.run_store.return_value = subprocess.CompletedProcess([], 2, "", "拒绝")
        code, body = self.toggle(self.read_task())
        self.assertEqual(code, 409)
        self.assertFalse(body["ok"])
        self.run_store.assert_called_once()

    def test_writer_unavailable_is_reported(self):
        self.ledger("260101")
        self.run_store.side_effect = OSError
        code, body = self.toggle(self.read_task())
        self.assertEqual(code, 409)
        self.assertFalse(body["ok"])


if __name__ == "__main__":
    unittest.main()
