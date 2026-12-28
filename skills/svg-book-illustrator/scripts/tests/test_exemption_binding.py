"""Exercise report and ledger binding with text stand-ins only."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scan_consistency as scan


class BindingTests(unittest.TestCase):
    def scanned(self, *texts, sidecar=None):
        # All file operations and block extraction are replaced by synthetic text.
        blocks = [(0, 0, text) for text in texts]
        parsed = SimpleNamespace(ok=False, has_transform=False)
        with patch.object(Path, 'read_text', side_effect=['chapter', sidecar]), \
                patch.object(Path, 'is_dir', return_value=sidecar is not None), \
                patch.object(Path, 'is_file', return_value=bool(sidecar)), \
                patch.object(scan, 'find_svgs', return_value=blocks), \
                patch.object(scan, 'parse_svg', return_value=parsed):
            return scan.scan_file(Path('book/a.md'), Path('book'), 40, 8, {})

    def ledger(self, *items):
        data = json.dumps({'schema_version': 1, 'items': items})
        return scan.load_exemptions(Mock(read_text=Mock(return_value=data)))

    def test_same_version_rule_and_position_only(self):
        fs = self.scanned('alpha', 'beta')
        version = scan.content_version('alpha')
        table = self.ledger(dict(file='a.md', svg_index=0, rule_id='XML-01', content_sha256=version))
        fs.results[0].add('PADDING-01', 'margin', 'review')
        args = SimpleNamespace(book_root='book', padding=40, arrow_gap=8)
        report = scan.build_report([fs], args)
        self.assertIn('第1张SVG（svg_index=0', report)
        self.assertIn('第2张SVG（svg_index=1', report)
        self.assertIn(f'content_sha256={version}', report)
        self.assertEqual(scan.apply_exemptions([fs], table), {('a.md', 0, 'XML-01')})
        self.assertEqual([f.rule_id for f in fs.results[0].findings], ['PADDING-01'])
        self.assertEqual(len(fs.results[1].findings), 1)
        for changed in (self.scanned('replacement'), self.scanned('inserted', 'alpha')):
            self.assertFalse(scan.apply_exemptions([changed], table))
            self.assertTrue(all(result.findings for result in changed.results))

    def test_legacy_and_conflicting_id_stay_visible(self):
        fs = self.scanned('alpha')
        item = dict(file='a.md', svg_index=0, rule_id='XML-01')
        with redirect_stderr(io.StringIO()) as err:
            table = self.ledger(item)
        self.assertIn('待复核', err.getvalue())
        self.assertFalse(scan.apply_exemptions([fs], table))
        table = self.ledger(dict(item, figure_id='other', content_sha256=scan.content_version('alpha')))
        self.assertFalse(scan.apply_exemptions([fs], table))
        self.assertEqual(len(fs.results[0].findings), 1)

    def test_sidecar_binds_both_versions(self):
        original = self.scanned('alpha', sidecar='cache')
        item = dict(file='a.md', svg_index=0, rule_id='SIDECAR-01',
                    content_sha256=original.sidecar_findings[0].content_sha256)
        table = self.ledger(item)
        self.assertTrue(scan.apply_exemptions([original], table))
        self.assertFalse(original.sidecar_findings)
        for text, cached in [('new', 'cache'), ('alpha', 'changed')]:
            changed = self.scanned(text, sidecar=cached)
            self.assertFalse(scan.apply_exemptions([changed], table))
            self.assertEqual(len(changed.sidecar_findings), 1)

    def test_missing_sidecar_still_binds_canonical_text(self):
        fs = self.scanned('alpha', sidecar='')
        item = dict(file='a.md', svg_index=0, rule_id='SIDECAR-02', content_sha256=scan.content_version('alpha'))
        table = self.ledger(item)
        self.assertTrue(scan.apply_exemptions([fs], table))
        self.assertFalse(scan.apply_exemptions([self.scanned('other', sidecar='')], table))

    def test_fail_on_hard_keeps_drift_visible(self):
        table = self.ledger(dict(file='a.md', svg_index=0, rule_id='XML-01',
                                 content_sha256=scan.content_version('alpha')))
        for content, code in [('alpha', 0), ('replacement', 1)]:
            fs = self.scanned(content)
            with patch.object(Path, 'is_dir', return_value=True), \
                    patch.object(scan, 'discover_canonical', return_value=[Path('book/a.md')]), \
                    patch.object(scan, 'scan_file', return_value=fs), \
                    patch.object(scan, 'load_exemptions', return_value=table), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                actual = scan.main(['--book-root', 'book', '--exemptions', 'ledger', '--fail-on', 'hard'])
            self.assertEqual(actual, code)
            if code:
                self.assertIn('未命中', err.getvalue())
                self.assertIn('第1张SVG（svg_index=0', err.getvalue())

    def test_malformed_or_duplicate_key_is_rejected(self):
        item = dict(file='a.md', svg_index=0, rule_id='XML-01', content_sha256=scan.content_version('alpha'))
        for items in ([item, item], [dict(item, content_sha256='short')], [dict(item, svg_index=-1)],
                      [dict(item, svg_index=True)], [dict(item, svg_index=0.5)], [dict(item, rule_id='BAD')]):
            with self.subTest(items=items), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                self.ledger(*items)
            self.assertEqual(exc.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
