"""Real synthetic CLI regressions for the review checkpoint and exact sale row."""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lxml import etree
from e2e_review_contract import FIXTURES, REVIEW_FIXTURES, W, reviewed_fixture, sale_price_answer_ok
from test_checkbox_run_preservation import SKILL, run_layout, text


def row(root, label):
    normal = lambda s: re.sub(r"\s+", "", s)
    matches = [r for r in root.iter(W+"tr") if len(r.findall(W+"tc")) == 2
               and normal(text(r.findall(W+"tc")[0])) == normal(label)]
    if len(matches) != 1:
        raise AssertionError(f"原题行应唯一：{label}")
    return matches[0]


def answer(root, label):
    return text(row(root,label).findall(W+"tc")[1])


class E2eReviewContract(unittest.TestCase):
    def extract(self, directory):
        source = FIXTURES/"05-divorce-complaint.md"
        raw = directory/"05-e2e-raw-elements.json"
        result = subprocess.run([sys.executable, "-B", str(SKILL/"scripts/extract_from_markdown.py"),
                                 "--case-type","05-divorce","--input",str(source),"--output",str(raw)],
                                 capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        log = result.stdout+result.stderr
        (directory/"05-extract.log").write_text(log,encoding="utf-8")
        delta = json.loads((REVIEW_FIXTURES/"05-divorce-reviewed-delta.json").read_text(encoding="utf-8"))
        return json.loads(raw.read_text(encoding="utf-8")),log,source.read_bytes(),delta

    def test_raw_unresolved_preview_stays_blank_and_reviewed_candidate_has_exact_source_details(self):
        with tempfile.TemporaryDirectory(prefix="ecg-fixture-review-") as temp:
            directory=Path(temp)
            raw,log,source,delta=self.extract(directory)
            before=copy.deepcopy(raw)
            # A temporary, explicitly UNREVIEWED test-only preview proves omissions
            # remain unselected; the E2E harness never publishes it as the complete candidate.
            unreviewed=run_layout("05-divorce",raw,directory,"unreviewed-test-preview")
            self.assertIn("房屋明细：归属：原告□ / 被告□",answer(unreviewed,"2. 夫妻共同财产"))
            for label in ("4. 子女直接抚养","5. 子女抚养费","6. 探望权"):
                self.assertNotIn("☑",answer(unreviewed,label))
            self.assertNotIn("☑",answer(unreviewed,"3. 夫妻共同债务"))
            self.assertNotIn("☑",answer(unreviewed,"8. 是否主张诉讼费用"))
            mediation_rows = (
                "是否了解调解作为非诉讼纠纷解决方式，能及时、高效、低成本、不伤和气地解决纠纷",
                "是否了解先行调解解决纠纷的好处",
                "是否考虑先行调解",
            )
            for label in mediation_rows:
                self.assertNotIn("☑",answer(unreviewed,label))
            # Invoke the actual fixture-review command used by E2E, not a generic reviewer.
            result=subprocess.run([sys.executable,"-B",str(SKILL/"tests/e2e_review_contract.py"),
                                   "--evidence-dir",str(directory)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("4 个字段待核警告，4 个无警告覆盖缺口",result.stdout)
            reviewed=json.loads((directory/"05-e2e-reviewed-elements.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((directory/"05-e2e-raw-elements.json").read_text(encoding="utf-8")),before)
            self.assertEqual(reviewed,reviewed_fixture(raw,log,source,delta))
            q=reviewed["elements"]["诉讼请求"]
            self.assertEqual(q["子女抚养费"]["金额及明细"],"每月 2000 元至王小一年满十八周岁止")
            self.assertNotIn("支付方式",q["子女抚养费"])
            self.assertEqual(q["探望权"]["行使方式"],"每月探望王小一两次")
            self.assertNotIn("离婚损害赔偿",q)
            self.assertEqual(reviewed["elements"]["对纠纷解决方式的意愿"],
                             {"是否了解调解":"了解","是否考虑先行调解":"是"})
            root=run_layout("05-divorce",reviewed,directory,"reviewed-only")
            for label,needles in (
                    ("2. 夫妻共同财产",("房屋明细：归属：原告☑","汽车明细：归属：原告□ / 被告☑","存款明细：归属：原告☑")),
                    ("3. 夫妻共同债务",("无债务☑",)),
                    ("4. 子女直接抚养",("王小一","归属：原告☑ / 被告□")),
                    ("5. 子女抚养费",("抚养费承担主体：原告□ / 被告☑","每月 2000 元至王小一年满十八周岁止")),
                    ("6. 探望权",("探望权行使主体：原告□ / 被告☑","每月探望王小一两次")),
                    ("8. 是否主张诉讼费用",("是☑ 否□",))):
                for needle in needles:self.assertIn(needle,answer(root,label))
            self.assertEqual(re.sub(r"\s+"," ",answer(root,mediation_rows[0])),"了解☑ 不了解□")
            benefit=answer(root,mediation_rows[1])
            self.assertEqual(benefit.count("了解□    不了解□"),5)
            self.assertNotIn("☑",benefit)
            self.assertEqual(re.sub(r"\s+"," ",answer(root,mediation_rows[2])),
                             "是☑ 否□暂不确定，想要了解更多内容□")

    def test_review_refuses_changed_source_missing_warning_overlapping_raw_value_and_bad_quote(self):
        with tempfile.TemporaryDirectory(prefix="ecg-fixture-refusal-") as temp:
            directory=Path(temp)
            raw,log,source,delta=self.extract(directory)
            with self.assertRaisesRegex(ValueError,"源稿已改变"):
                reviewed_fixture(raw,log,source+b"\n",delta)
            with self.assertRaisesRegex(ValueError,"待核提示"):
                reviewed_fixture(raw,log.replace("子女抚养费 存在", "子女抚养费 缺失"),source,delta)
            changed=copy.deepcopy(raw)
            changed["elements"]["诉讼请求"]["子女直接抚养"]={"勾选":"无此问题"}
            with self.assertRaisesRegex(ValueError,"原始抽取发生变化"):
                reviewed_fixture(changed,log,source,delta)
            invalid=copy.deepcopy(delta)
            invalid["reviewed_fields"][0]["source_quote"]="并非源稿中的合成句"
            with self.assertRaisesRegex(ValueError,"复核缺少原句"):
                reviewed_fixture(raw,log,source,invalid)

    def test_sale_price_real_unique_same_row_and_wrong_digits_or_wrong_row_rejected(self):
        with tempfile.TemporaryDirectory(prefix="ecg-sale-anchor-") as temp:
            directory=Path(temp)
            fixture=json.loads((FIXTURES/"06-sale-sample.json").read_text(encoding="utf-8"))
            root=run_layout("06-sale",fixture,directory,"sale")
            self.assertTrue(sale_price_answer_ok(root))
            for mode in ("digits","wrong-row","duplicate"):
                broken=copy.deepcopy(root);target=row(broken,"1. 给付价款（元）")
                if mode=="duplicate":
                    target.addnext(copy.deepcopy(target))
                else:
                    cells=target.findall(W+"tc")
                    if mode=="wrong-row":
                        for node in cells[0].iter(W+"t"):
                            node.text="其他题"
                        # Amount remains in XML but no longer its exact row.
                    else:
                        for node in cells[1].iter(W+"t"):
                            if "500000" in (node.text or ""):
                                node.text=node.text.replace("500000","5000000")
                                break
                        else:self.fail("原金额占位未找到")
                self.assertFalse(sale_price_answer_ok(broken),mode)


if __name__=="__main__":
    unittest.main()
