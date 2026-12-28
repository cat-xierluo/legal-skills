#!/usr/bin/env python3
"""sync.py 回归测试（纯合成环境，不触碰真实服务与真实用户目录）。

覆盖"逐字稿没拿到却仍被标记为已同步、重跑丢条目"的缺陷及其修复：
- 逐字稿获取失败 / 为空 / 翻页不完整 → 不写入 synced_uuids，last_sync 不推进
- 残缺文件或部分写入 → 不得判为成功
- 重跑可补齐缺失条目，第三次运行不重复落盘、不重复登记
- 同批次中正常条目照常登记保留
- 已有人工归档目录不被覆盖

全部数据为合成文本：假 dws CLI（桩程序）+ 假 HOME + 临时存档目录；
不访问真实钉钉服务、不读取真实用户目录、不下载音频。

用法:
    python3 scripts/test_sync.py [--tmp-root DIR]
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SYNC_PATH = Path(__file__).resolve().parent / "sync.py"


def _parse_tmp_root(argv):
    """取出 --tmp-root（测试根目录），并从 argv 中移除，避免被 unittest 误解析。"""
    root = None
    while "--tmp-root" in argv:
        pos = argv.index("--tmp-root")
        root = argv[pos + 1] if pos + 1 < len(argv) else None
        del argv[pos : pos + 2]
    return root or tempfile.gettempdir()


TMP_ROOT = _parse_tmp_root(sys.argv)

FAKE_DWS = '''#!/usr/bin/env python3
"""假 dws CLI：只按场景 JSON 应答，绝不访问真实钉钉服务。"""
import json
import os
import sys


def dump(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


args = sys.argv[1:]
with open(os.environ["FAKE_DWS_SCENARIO"], encoding="utf-8") as fh:
    scenario = json.load(fh)

if args[:2] == ["minutes", "list"]:
    items = scenario.get("list", [])
    if "--start" in args:
        start = args[args.index("--start") + 1]
        items = [it for it in items if it.get("startTimeISO", "") >= start]
    dump({"result": {"itemList": items, "hasMore": False, "nextToken": None}})
    sys.exit(0)

if args[:2] == ["minutes", "get"]:
    sub = args[2]
    uuid = args[args.index("--id") + 1]
    resp = scenario.get("get", {}).get(sub, {}).get(uuid)
    if resp is None:
        sys.stderr.write("fake dws: 场景未覆盖 %s %s\\n" % (sub, uuid))
        sys.exit(1)
    if resp.get("mode") == "fail":
        sys.stderr.write(resp.get("message", "fake dws failure"))
        sys.exit(1)
    if "payload_by_cursor" in resp:
        cursor = args[args.index("--next-token") + 1] if "--next-token" in args else ""
        payload = resp["payload_by_cursor"].get(cursor)
        if payload is None:
            sys.stderr.write("fake dws: 场景未覆盖游标 %s\\n" % cursor)
            sys.exit(1)
        dump(payload)
        sys.exit(0)
    dump(resp.get("payload", {}))
    sys.exit(0)

sys.stderr.write("fake dws: 不支持的调用 %s\\n" % " ".join(args))
sys.exit(1)
'''


def minutes_item(uuid: str, title: str, start_iso: str) -> dict:
    return {
        "uuid": uuid,
        "title": title,
        "startTimeISO": start_iso,
        "endTimeISO": start_iso,
        "durationMicros": 60000000,
        "shareUrl": "https://example.invalid/%s" % uuid,
        "flashUserInfo": {"name": "合成用户"},
    }


def transcription_ok(paragraphs, next_token=None, has_next=False) -> dict:
    return {
        "mode": "ok",
        "payload": {
            "result": {
                "paragraphList": [
                    {"nickName": "发言人甲", "paragraph": text} for text in paragraphs
                ],
                "nextToken": next_token,
                "hasNext": has_next,
            }
        },
    }


def transcription_raw(paragraph_list, next_token=None, has_next=False) -> dict:
    """直接给定 paragraphList 原始结构（含畸形行/空正文等边界）。"""
    return {
        "mode": "ok",
        "payload": {
            "result": {
                "paragraphList": paragraph_list,
                "nextToken": next_token,
                "hasNext": has_next,
            }
        },
    }


def transcription_fail(message="fake dws: 逐字稿拉取失败") -> dict:
    return {"mode": "fail", "message": message}


def simple_ok(sub_result: dict) -> dict:
    return {"mode": "ok", "payload": {"result": sub_result}}


class SyncRegressionTest(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp(prefix="dingtalk-minutes-sync-", dir=TMP_ROOT))
        self.base = base
        self.bin_dir = base / "bin"
        self.bin_dir.mkdir()
        self.home = base / "home"
        self.home.mkdir()
        self.archive = base / "archive"
        self.scenario_path = base / "scenario.json"
        fake_dws = self.bin_dir / "dws"
        fake_dws.write_text(FAKE_DWS, encoding="utf-8")
        fake_dws.chmod(0o755)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    # ---- 辅助 ----

    def write_scenario(self, items, get_map) -> None:
        self.scenario_path.write_text(
            json.dumps({"list": items, "get": get_map}, ensure_ascii=False),
            encoding="utf-8",
        )

    def env(self) -> dict:
        return {
            "PATH": f"{self.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": str(self.home),
            "FAKE_DWS_SCENARIO": str(self.scenario_path),
            "PYTHONIOENCODING": "utf-8",
        }

    def run_sync(self, *extra_args, archive_dir=None):
        target = archive_dir or self.archive
        return subprocess.run(
            [
                sys.executable,
                str(SYNC_PATH),
                "--archive-dir",
                str(target),
                "--no-mirror",
                *extra_args,
            ],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=120,
        )

    def run_sync_inprocess(self, monkeypatch=None) -> int:
        """同进程运行 sync.py，便于注入写入异常。"""
        spec = importlib.util.spec_from_file_location("sync_under_test", SYNC_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        saved = {
            "PATH": os.environ.get("PATH"),
            "HOME": os.environ.get("HOME"),
            "FAKE_DWS_SCENARIO": os.environ.get("FAKE_DWS_SCENARIO"),
            "argv": list(sys.argv),
        }
        os.environ["PATH"] = self.env()["PATH"]
        os.environ["HOME"] = str(self.home)
        os.environ["FAKE_DWS_SCENARIO"] = str(self.scenario_path)
        sys.argv = ["sync.py", "--archive-dir", str(self.archive), "--no-mirror"]
        try:
            if monkeypatch:
                monkeypatch()
            return module.main()
        finally:
            sys.argv = saved["argv"]
            for key, value in saved.items():
                if key == "argv":
                    continue
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def read_index(self, archive_dir=None) -> dict:
        target = archive_dir or self.archive
        return json.loads((target / "index.json").read_text(encoding="utf-8"))

    def record_dirs(self, archive_dir=None):
        target = archive_dir or self.archive
        if not target.exists():
            return []
        return sorted(
            p.name for p in target.iterdir() if p.is_dir() and p.name != "index.json"
        )

    def transcript_of(self, uuid: str, archive_dir=None):
        mapping = self.read_index(archive_dir).get("uuid_to_dir", {})
        name = mapping.get(uuid)
        if not name:
            return None
        path = (archive_dir or self.archive) / name / "transcript.md"
        return path.read_text(encoding="utf-8") if path.exists() else None

    # ---- 用例 ----

    def test_unidentifiable_items_preserve_watermark_and_retry(self):
        old = "2026-12-01T09:00:00+08:00"
        bad = {"title": "缺少标识", "startTimeISO": "2026-12-01T10:00:00+08:00"}
        good = minutes_item("uuid-good", "正常听记", "2026-12-01T11:00:00+08:00")
        responses = {kind: {"uuid-good": response} for kind, response in {
            "transcription": transcription_ok(["合成正文"]),
            "summary": simple_ok({}), "todos": simple_ok({}),
            "keywords": simple_ok({}), "audio": simple_ok({}),
        }.items()}
        for mixed in (False, True):
            with self.subTest(mixed=mixed):
                archive = self.base / ("mixed" if mixed else "invalid")
                archive.mkdir()
                (archive / "index.json").write_text(json.dumps({"last_sync": old, "synced_uuids": [], "uuid_to_dir": {}}))
                self.write_scenario([bad, good] if mixed else [bad], responses)
                result = self.run_sync(archive_dir=archive)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("uuid", result.stderr)
                index = self.read_index(archive)
                self.assertEqual(index["last_sync"], old)
                self.assertEqual(index["synced_uuids"], ["uuid-good"] if mixed else [])
                if mixed:
                    self.assertIn("合成正文", (archive / index["uuid_to_dir"]["uuid-good"] / "transcript.md").read_text())
                repaired = dict(bad, uuid="uuid-repaired")
                responses["transcription"]["uuid-repaired"] = transcription_ok(["修复后正文"])
                for kind in ("summary", "todos", "keywords", "audio"):
                    responses[kind]["uuid-repaired"] = simple_ok({})
                self.write_scenario([repaired, good] if mixed else [repaired], responses)
                retry = self.run_sync(archive_dir=archive)
                self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
                self.assertIn("uuid-repaired", self.read_index(archive)["synced_uuids"])

    def test_transcription_failure_is_not_registered_and_sibling_is_kept(self):
        item_a = minutes_item("uuid-aaaa", "合成听记甲", "2026-12-01T09:00:00+08:00")
        item_b = minutes_item("uuid-bbbb", "合成听记乙", "2026-12-01T10:00:00+08:00")
        self.write_scenario(
            [item_a, item_b],
            {
                "transcription": {
                    "uuid-aaaa": transcription_ok(["甲的逐字稿内容。"]),
                    "uuid-bbbb": transcription_fail(),
                },
                "summary": {"uuid-aaaa": simple_ok({"fullSummary": "合成摘要"}),
                             "uuid-bbbb": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-aaaa": simple_ok({"actions": []}),
                          "uuid-bbbb": simple_ok({"actions": []})},
                "keywords": {"uuid-aaaa": simple_ok({"keywords": ["合成关键词"]}),
                             "uuid-bbbb": simple_ok({"keywords": ["合成关键词"]})},
                "audio": {"uuid-aaaa": simple_ok({"audioUrl": "https://example.invalid/a.mp3"}),
                          "uuid-bbbb": simple_ok({"audioUrl": "https://example.invalid/b.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], ["uuid-aaaa"])
        self.assertIn("uuid-bbbb", result.stderr)
        # 失败条目不推进 last_sync（否则下次重跑再也列不到它）
        self.assertIsNone(index.get("last_sync"))
        # 批次中正常条目照常保留
        self.assertIn("甲的逐字稿内容。", self.transcript_of("uuid-aaaa"))
        # 失败条目不落半成品目录
        self.assertIsNone(self.transcript_of("uuid-bbbb"))
        self.assertNotIn("uuid-bbbb", self.read_index().get("uuid_to_dir", {}))

    def test_retry_completes_missing_item_and_third_run_is_idempotent(self):
        item_a = minutes_item("uuid-aaaa", "合成听记甲", "2026-12-01T09:00:00+08:00")
        item_b = minutes_item("uuid-bbbb", "合成听记乙", "2026-12-01T10:00:00+08:00")
        get_ok = {
            "transcription": {
                "uuid-aaaa": transcription_ok(["甲的逐字稿内容。"]),
                "uuid-bbbb": transcription_fail(),
            },
            "summary": {"uuid-aaaa": simple_ok({"fullSummary": "合成摘要"}),
                         "uuid-bbbb": simple_ok({"fullSummary": "合成摘要"})},
            "todos": {"uuid-aaaa": simple_ok({"actions": []}),
                      "uuid-bbbb": simple_ok({"actions": []})},
            "keywords": {"uuid-aaaa": simple_ok({"keywords": ["合成关键词"]}),
                         "uuid-bbbb": simple_ok({"keywords": ["合成关键词"]})},
            "audio": {"uuid-aaaa": simple_ok({"audioUrl": "https://example.invalid/a.mp3"}),
                      "uuid-bbbb": simple_ok({"audioUrl": "https://example.invalid/b.mp3"})},
        }
        self.write_scenario([item_a, item_b], get_ok)
        first = self.run_sync()
        self.assertEqual(first.returncode, 1, first.stdout + first.stderr)

        # 服务恢复后重跑：补齐缺失条目
        get_ok["transcription"]["uuid-bbbb"] = transcription_ok(["乙的逐字稿内容。"])
        self.write_scenario([item_a, item_b], get_ok)
        second = self.run_sync()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], ["uuid-aaaa", "uuid-bbbb"])
        self.assertIn("乙的逐字稿内容。", self.transcript_of("uuid-bbbb"))
        self.assertEqual(len(self.record_dirs()), 2)
        last_sync_after_second = index.get("last_sync")

        # 第三次运行：不重复落盘、不重复登记
        before = {p.name: p.read_bytes() for p in self.archive.rglob("*.md")}
        third = self.run_sync()
        self.assertEqual(third.returncode, 0, third.stdout + third.stderr)
        self.assertIn("没有新增听记", third.stdout)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], ["uuid-aaaa", "uuid-bbbb"])
        self.assertEqual(len(self.record_dirs()), 2)
        after = {p.name: p.read_bytes() for p in self.archive.rglob("*.md")}
        self.assertEqual(before, after)
        self.assertEqual(index.get("last_sync"), last_sync_after_second)

    def test_empty_transcription_is_not_registered(self):
        item = minutes_item("uuid-cccc", "空逐字稿听记", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"uuid-cccc": transcription_ok([])},
                "summary": {"uuid-cccc": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-cccc": simple_ok({"actions": []})},
                "keywords": {"uuid-cccc": simple_ok({"keywords": []})},
                "audio": {"uuid-cccc": simple_ok({"audioUrl": "https://example.invalid/c.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])
        self.assertIsNone(index.get("last_sync"))
        self.assertEqual(self.record_dirs(), [])

    def test_partial_write_is_not_treated_as_success(self):
        item = minutes_item("uuid-dddd", "部分写入听记", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"uuid-dddd": transcription_ok(["逐字稿第一段。", "逐字稿第二段。"])},
                "summary": {"uuid-dddd": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-dddd": simple_ok({"actions": []})},
                "keywords": {"uuid-dddd": simple_ok({"keywords": []})},
                "audio": {"uuid-dddd": simple_ok({"audioUrl": "https://example.invalid/d.mp3"})},
            },
        )
        from pathlib import Path as _Path

        original_write_text = _Path.write_text

        def truncating_write_text(self, data, *args, **kwargs):
            if self.name == "transcript.md":
                data = data[: max(1, len(data) // 2)]
            return original_write_text(self, data, *args, **kwargs)

        def patch():
            _Path.write_text = truncating_write_text

        try:
            code = self.run_sync_inprocess(monkeypatch=patch)
        finally:
            _Path.write_text = original_write_text
        self.assertEqual(code, 1)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])
        self.assertIsNone(index.get("last_sync"))

    def test_pagination_failure_stores_no_partial_result(self):
        item = minutes_item("uuid-eeee", "翻页失败听记", "2026-12-01T09:00:00+08:00")
        first_page = {
            "result": {
                "paragraphList": [{"nickName": "发言人甲", "paragraph": "第一页内容。"}],
                "nextToken": "cursor-1",
                "hasNext": True,
            }
        }
        self.write_scenario(
            [item],
            {
                "transcription": {
                    "uuid-eeee": {
                        "mode": "ok",
                        "payload_by_cursor": {
                            "": first_page,
                            "cursor-1": None,  # 第二页失败 → 桩程序以非零退出
                        },
                    }
                },
                "summary": {"uuid-eeee": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-eeee": simple_ok({"actions": []})},
                "keywords": {"uuid-eeee": simple_ok({"keywords": []})},
                "audio": {"uuid-eeee": simple_ok({"audioUrl": "https://example.invalid/e.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])
        self.assertEqual(self.record_dirs(), [])

    def test_pagination_without_cursor_stops_instead_of_hanging(self):
        item = minutes_item("uuid-ffff", "缺游标听记", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {
                    "uuid-ffff": transcription_ok(["第一页内容。"], next_token=None, has_next=True)
                },
                "summary": {"uuid-ffff": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-ffff": simple_ok({"actions": []})},
                "keywords": {"uuid-ffff": simple_ok({"keywords": []})},
                "audio": {"uuid-ffff": simple_ok({"audioUrl": "https://example.invalid/f.mp3"})},
            },
        )
        result = self.run_sync()  # 超时即判失败（避免挂起）
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])

    def test_repeated_cursor_stops_instead_of_hanging(self):
        item = minutes_item("uuid-gggg", "游标重复听记", "2026-12-01T09:00:00+08:00")
        page = {
            "result": {
                "paragraphList": [{"nickName": "发言人甲", "paragraph": "重复游标内容。"}],
                "nextToken": "cursor-x",
                "hasNext": True,
            }
        }
        self.write_scenario(
            [item],
            {
                "transcription": {
                    "uuid-gggg": {
                        "mode": "ok",
                        "payload_by_cursor": {"": page, "cursor-x": page},
                    }
                },
                "summary": {"uuid-gggg": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-gggg": simple_ok({"actions": []})},
                "keywords": {"uuid-gggg": simple_ok({"keywords": []})},
                "audio": {"uuid-gggg": simple_ok({"audioUrl": "https://example.invalid/g.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])

    def test_existing_manual_archive_is_not_overwritten(self):
        manual = self.archive / "261201_人工归档"
        manual.mkdir(parents=True)
        (manual / "notes.md").write_text("人工整理内容，不应被同步覆盖。\n", encoding="utf-8")
        item = minutes_item("uuid-hhhh", "人工归档", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"uuid-hhhh": transcription_ok(["新听记逐字稿。"])},
                "summary": {"uuid-hhhh": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-hhhh": simple_ok({"actions": []})},
                "keywords": {"uuid-hhhh": simple_ok({"keywords": []})},
                "audio": {"uuid-hhhh": simple_ok({"audioUrl": "https://example.invalid/h.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            (manual / "notes.md").read_text(encoding="utf-8"),
            "人工整理内容，不应被同步覆盖。\n",
        )
        self.assertFalse((manual / "transcript.md").exists())
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], ["uuid-hhhh"])
        # 目录名冲突时另起目录，不覆盖人工归档
        self.assertNotEqual(index["uuid_to_dir"]["uuid-hhhh"], "261201_人工归档")

    def test_incomplete_transcript_shapes_are_not_registered(self):
        """只有说话人前缀 / 空白正文 / 畸形行 / 后页缺 paragraphList 都不算完整。"""
        cases = {
            "仅说话人前缀": [{"nickName": "发言人甲", "paragraph": ""}],
            "正文空白": [{"nickName": "发言人甲", "paragraph": "   "}],
            "畸形行": ["不是对象的段落行"],
        }
        for label, paragraph_list in cases.items():
            with self.subTest(case=label):
                self._assert_transcript_shape_rejected(
                    paragraph_list, self.base / ("archive-" + label)
                )

    def _assert_transcript_shape_rejected(self, paragraph_list, archive) -> None:
        item = minutes_item("uuid-shape", "形态异常听记", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"uuid-shape": transcription_raw(paragraph_list)},
                "summary": {"uuid-shape": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-shape": simple_ok({"actions": []})},
                "keywords": {"uuid-shape": simple_ok({"keywords": []})},
                "audio": {"uuid-shape": simple_ok({"audioUrl": "https://example.invalid/s.mp3"})},
            },
        )
        result = self.run_sync(archive_dir=archive)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index(archive)
        self.assertEqual(index["synced_uuids"], [])
        self.assertIsNone(index.get("last_sync"))
        self.assertEqual(self.record_dirs(archive), [])

    def test_later_page_missing_paragraph_list_is_not_registered(self):
        item = minutes_item("uuid-page2", "后页缺字段听记", "2026-12-01T09:00:00+08:00")
        first_page = {
            "result": {
                "paragraphList": [{"nickName": "发言人甲", "paragraph": "第一页内容。"}],
                "nextToken": "cursor-2",
                "hasNext": True,
            }
        }
        second_page = {"result": {"nextToken": None, "hasNext": False}}
        self.write_scenario(
            [item],
            {
                "transcription": {
                    "uuid-page2": {
                        "mode": "ok",
                        "payload_by_cursor": {"": first_page, "cursor-2": second_page},
                    }
                },
                "summary": {"uuid-page2": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-page2": simple_ok({"actions": []})},
                "keywords": {"uuid-page2": simple_ok({"keywords": []})},
                "audio": {"uuid-page2": simple_ok({"audioUrl": "https://example.invalid/p.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], [])
        self.assertIsNone(index.get("last_sync"))
        self.assertEqual(self.record_dirs(), [])

    def test_duplicate_uuid_in_one_batch_is_written_once(self):
        item = minutes_item("uuid-dup", "重复条目听记", "2026-12-01T09:00:00+08:00")
        duplicated = [item, dict(item)]
        self.write_scenario(
            duplicated,
            {
                "transcription": {"uuid-dup": transcription_ok(["逐字稿内容。"])},
                "summary": {"uuid-dup": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-dup": simple_ok({"actions": []})},
                "keywords": {"uuid-dup": simple_ok({"keywords": []})},
                "audio": {"uuid-dup": simple_ok({"audioUrl": "https://example.invalid/dup.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        index = self.read_index()
        self.assertEqual(index["synced_uuids"], ["uuid-dup"])
        self.assertEqual(len(self.record_dirs()), 1)

    def test_unregistered_existing_directory_is_not_overwritten(self):
        """未登记（同名前次残稿）目录不得被重跑覆盖，另分配排他目录。"""
        stale = self.archive / "261201_合成听记甲"
        stale.mkdir(parents=True)
        (stale / "transcript.md").write_text("前次残稿内容，不应被覆盖。\n", encoding="utf-8")
        item = minutes_item("uuid-aaaa", "合成听记甲", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"uuid-aaaa": transcription_ok(["新的逐字稿内容。"])},
                "summary": {"uuid-aaaa": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"uuid-aaaa": simple_ok({"actions": []})},
                "keywords": {"uuid-aaaa": simple_ok({"keywords": []})},
                "audio": {"uuid-aaaa": simple_ok({"audioUrl": "https://example.invalid/a.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            (stale / "transcript.md").read_text(encoding="utf-8"),
            "前次残稿内容，不应被覆盖。\n",
        )
        index = self.read_index()
        self.assertEqual(index["uuid_to_dir"]["uuid-aaaa"], "261201_合成听记甲_uuida")
        self.assertIn("新的逐字稿内容。", self.transcript_of("uuid-aaaa"))

    def test_uuid_with_path_separator_stays_inside_archive(self):
        """uuid 含路径分隔符时，后缀必须净化，不得写到 archive 之外。"""
        item = minutes_item("bad/uuid", "分隔符听记", "2026-12-01T09:00:00+08:00")
        self.write_scenario(
            [item],
            {
                "transcription": {"bad/uuid": transcription_ok(["逐字稿内容。"])},
                "summary": {"bad/uuid": simple_ok({"fullSummary": "合成摘要"})},
                "todos": {"bad/uuid": simple_ok({"actions": []})},
                "keywords": {"bad/uuid": simple_ok({"keywords": []})},
                "audio": {"bad/uuid": simple_ok({"audioUrl": "https://example.invalid/s.mp3"})},
            },
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        index = self.read_index()
        dir_name = index["uuid_to_dir"]["bad/uuid"]
        self.assertNotIn("/", dir_name)
        self.assertTrue((self.archive / dir_name / "transcript.md").exists())
        self.assertEqual(self.record_dirs(), [dir_name])


if __name__ == "__main__":
    unittest.main(verbosity=2)
