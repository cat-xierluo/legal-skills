#!/usr/bin/env python3
"""generate-release-notes.py 的回归测试:下载链接只指向本次实际构建的产物。"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "generate-release-notes.py"
SPEC = importlib.util.spec_from_file_location("generate_release_notes", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)

REPO = "cat-xierluo/legal-skills"
TAG = "v2026.12.01"
BASE = f"https://github.com/{REPO}/releases/download/{TAG}"

README = """# Demo

<details>
<summary>🆕 最近更新的 Skill</summary>

| 日期 | 类型 | Skill | 版本 | 更新要点 |
| :--- | :--- | :--- | :--- | :--- |
| 2026-11-30 | 新上传 | [Demo Suite](expert-suites/demo-suite/) | v0.1.0 | 新套件。 |
| 2026-11-30 | 更新 | [alpha-skill](skills/alpha-skill/) | v1.2.3（源码） | 当前版本。源码待发布。 |
| 2026-11-30 | 更新 | [alpha-skill](skills/alpha-skill/) | v1.2.2（源码） | 历史版本。 |
| 2026-11-29 | 更新 | [missing-skill](skills/missing-skill/) | v0.1.0 | 本次无产物。 |

</details>
"""


def write_suite(root: Path, suite_id: str, summary: str) -> None:
    suite = root / "expert-suites" / suite_id
    (suite / "skills" / "member").mkdir(parents=True)
    (suite / "CHANGELOG.md").write_text(f"## [0.1.0] - 2026-11-30\n", encoding="utf-8")
    (suite / "README.md").write_text(
        f"# {suite_id}\n\n> 整套源码 v0.1.0 待发布\n\n{summary}\n\n## 包含的 Skills\n",
        encoding="utf-8",
    )


class AssetAwareNotesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        (self.root / "README.md").write_text(README, encoding="utf-8")
        write_suite(self.root, "demo-suite", "面向演示场景的套件定位描述。")
        pack = self.root / "pack-skills"
        pack.mkdir()
        for name in ("suite-demo-suite-0.1.0.zip", "alpha-skill-1.2.3.zip"):
            (pack / name).write_bytes(b"")
        self.pack = pack

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def run_generator(self, pack: Path | None) -> str:
        import os

        output = self.root / "notes.md"
        original = os.environ.get("OUTPUT_DIR")
        original_suites = os.environ.get("EXPERT_SUITES_ROOT")
        os.environ["OUTPUT_DIR"] = str(pack) if pack else str(self.root / "no-pack")
        os.environ["EXPERT_SUITES_ROOT"] = str(self.root / "expert-suites")
        try:
            argv = [
                "generate-release-notes.py", REPO, TAG, "", "5",
                str(self.root / "README.md"), str(output),
            ]
            original_argv = MODULE.sys.argv
            MODULE.sys.argv = argv
            try:
                self.assertEqual(MODULE.main(), 0)
            finally:
                MODULE.sys.argv = original_argv
        finally:
            if original is None:
                os.environ.pop("OUTPUT_DIR", None)
            else:
                os.environ["OUTPUT_DIR"] = original
            if original_suites is None:
                os.environ.pop("EXPERT_SUITES_ROOT", None)
            else:
                os.environ["EXPERT_SUITES_ROOT"] = original_suites
        return output.read_text(encoding="utf-8")

    def test_links_only_point_at_built_assets(self) -> None:
        text = self.run_generator(self.pack)
        # 套件行:名称和版本都可下载,定位列不再显示"待发布"占位
        self.assertIn(
            f"[**demo-suite**]({BASE}/suite-demo-suite-0.1.0.zip)", text
        )
        self.assertIn("面向演示场景的套件定位描述。", text)
        self.assertNotIn("待发布", text.split("## 安装方法")[0])
        # 最近更新:当前版本可下载,历史版本与无产物行保持纯文字
        self.assertIn(f"[**alpha-skill**]({BASE}/alpha-skill-1.2.3.zip)", text)
        self.assertIn("[v1.2.3](", text)
        # 已发布行的"源码待发布"说明在 Release 正文中已过时,应被清掉
        self.assertNotIn("源码待发布", text)
        self.assertNotIn("alpha-skill-1.2.2.zip", text)
        self.assertNotIn("missing-skill-0.1.0.zip", text)
        self.assertIn("**missing-skill**", text)

    def test_without_pack_dir_no_links_are_invented(self) -> None:
        text = self.run_generator(None)
        self.assertIn("**demo-suite**", text)
        self.assertIn("**alpha-skill**", text)
        self.assertNotIn("/releases/download/", text)


if __name__ == "__main__":
    unittest.main()
