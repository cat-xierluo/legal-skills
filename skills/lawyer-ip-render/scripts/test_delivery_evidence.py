#!/usr/bin/env python3
"""Synthetic evidence and stub-browser regressions; no visual or legal review."""
import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import card_evidence as evidence
import export_card_delivery as exporter
import verify_card_delivery as verifier
from test_approval_gates import ApprovalGates, make_evidence, png_bytes
from test_card_contract import approved_manifest


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ApprovalGates.setUpClass()
        cls.fixture = ApprovalGates()

    def verify(self, mutation=None):
        return self.fixture.verify_package(approved_manifest(), mutation=mutation, details=True)

    def test_draft_handoff_generates_evidence_only(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = make_evidence(approved_manifest(), root)
            cmd = [sys.executable, str(Path(evidence.__file__)), '--folder', tmp, '--master-version', 'v1']
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout), expected)
            self.assertNotIn('合成', result.stdout)
            review = root / evidence.REVIEW
            original = review.read_bytes()
            for bad in ('master_approved: revoked', ' master_version: unknown'):
                review.write_bytes(original + (bad + '\n').encode())
                self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            review.write_bytes(original)
            ledger = root / evidence.LEDGER
            data = json.loads(ledger.read_text(encoding='utf-8'))
            data['claims'] *= 2
            ledger.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '重复'):
                evidence.prepare_evidence(root, 'v1')

    def test_complete_package_still_requires_publish_approval(self):
        code, status, errors = self.verify()
        self.assertEqual((code, status, errors), (0, 'verified_needs_publish_approval', []))

    def test_remove_or_change_each_evidence_file(self):
        for name in evidence.REQUIRED_FILES:
            for operation in ('remove', 'replace'):
                with self.subTest(name=name, operation=operation):
                    def mutate(root, manifest):
                        path = root / '02-卡片文案与审核' / name
                        if operation == 'remove':
                            path.unlink()
                        else:
                            path.write_text('替换后的合成材料', encoding='utf-8')
                    code, status, errors = self.verify(mutate)
                    self.assertEqual((code, status), (3, 'verification_failed'))
                    self.assertTrue(any(name in error for error in errors), errors)
                    for other in set(evidence.REQUIRED_FILES) - {name}:
                        self.assertFalse(any(other in error for error in errors), errors)

    def test_upstream_version_mismatch_even_when_hash_refreshed(self):
        for name in evidence.REQUIRED_FILES:
            with self.subTest(name=name):
                def mutate(root, manifest):
                    path = root / '02-卡片文案与审核' / name
                    path.write_text(path.read_text(encoding='utf-8').replace('v1', 'v2'), encoding='utf-8')
                    digest = verifier.sha256_file(path)
                    manifest['render_handoff']['evidence']['files'][name] = digest
                    manifest['rendering']['evidence']['files'][name] = digest
                code, status, errors = self.verify(mutate)
                self.assertEqual((code, status), (3, 'verification_failed'))
                self.assertTrue(any(name in e and 'master_version' in e for e in errors), errors)

    def test_missing_evidence_metadata_and_review_unapproved(self):
        def remove_record(root, manifest):
            manifest['render_handoff'].pop('evidence')
        code, status, errors = self.verify(remove_record)
        self.assertEqual((code, status), (3, 'verification_failed'))
        self.assertTrue(any('render_handoff.evidence' in error for error in errors))
        def withdraw_review(root, manifest):
            path = root / '02-卡片文案与审核' / evidence.REVIEW
            path.write_text(path.read_text().replace('master_approved: true', 'master_approved: false'))
            digest = verifier.sha256_file(path)
            manifest['render_handoff']['evidence']['files'][evidence.REVIEW] = digest
            manifest['rendering']['evidence']['files'][evidence.REVIEW] = digest
        code, status, errors = self.verify(withdraw_review)
        self.assertEqual((code, status), (3, 'verification_failed'))
        self.assertTrue(any(evidence.REVIEW in error and 'master_approved' in error for error in errors))

    def test_empty_claims_and_metadata_only_record_are_rejected(self):
        samples = {
            evidence.COPY: 'master_version: v1\n',
            evidence.LEDGER: json.dumps({'master_version': 'v1', 'claims': [{}]}),
            evidence.REVIEW: 'master_version: v1\nmaster_approved: true\n',
        }
        for name, content in samples.items():
            with self.subTest(name=name):
                def mutate(root, manifest):
                    path = root / '02-卡片文案与审核' / name
                    path.write_text(content, encoding='utf-8')
                    digest = verifier.sha256_file(path)
                    manifest['render_handoff']['evidence']['files'][name] = digest
                    manifest['rendering']['evidence']['files'][name] = digest
                code, status, errors = self.verify(mutate)
                self.assertEqual((code, status), (3, 'verification_failed'))
                self.assertTrue(any(name in error for error in errors))

    def test_export_rejects_each_missing_or_stale_input_before_browser(self):
        for name in evidence.REQUIRED_FILES:
            for fault in ('missing', 'modified', 'wrong_version'):
                with self.subTest(name=name, fault=fault), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    html = root / 'cards.html'
                    html.write_text(self.fixture.source, encoding='utf-8')
                    manifest = approved_manifest()
                    folder = root / 'review'
                    make_evidence(manifest, folder)
                    path = folder / name
                    if fault == 'missing':
                        path.unlink()
                    else:
                        text = path.read_text(encoding='utf-8')
                        path.write_text(text.replace('v1', 'v2') if fault == 'wrong_version' else text + '\n变更', encoding='utf-8')
                        if fault == 'wrong_version':
                            manifest['render_handoff']['evidence']['files'][name] = verifier.sha256_file(path)
                    mpath = root / 'manifest.json'
                    mpath.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
                    args = ['export', '--html', str(html), '--manifest', str(mpath), '--topic', '合成', '--output-dir', str(root / 'out')]
                    for item in evidence.REQUIRED_FILES:
                        if (folder / item).exists():
                            args.extend(['--supporting', str(folder / item)])
                    with patch.object(sys, 'argv', args), patch.object(exporter, 'find_browser') as find, \
                         contextlib.redirect_stderr(io.StringIO()) as stderr:
                        self.assertEqual(exporter.main(), 3)
                        find.assert_not_called()
                    self.assertIn(name, stderr.getvalue())
                    self.assertFalse((root / 'out').exists())

    def test_render_snapshot_and_master_version_drift(self):
        def evidence_changed(root, manifest):
            manifest['rendering']['evidence'] = copy.deepcopy(manifest['rendering']['evidence'])
            manifest['rendering']['evidence']['master_version'] = 'v2'
        code, status, errors = self.verify(evidence_changed)
        self.assertEqual((code, status), (3, 'verification_failed'))
        self.assertTrue(any('rendering.evidence' in e for e in errors))
        def master_changed(root, manifest):
            manifest['master_version'] = 'v2'
        self.assertEqual(self.verify(master_changed)[:2], (3, 'verification_failed'))

    def test_export_checks_evidence_before_browser_and_builds_verifiable_package(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'inputs'; source.mkdir()
            html = source / 'cards.html'
            html.write_text(self.fixture.source, encoding='utf-8')
            manifest = approved_manifest()
            make_evidence(manifest, source / 'review')
            manifest_path = source / 'manifest.json'
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
            args = ['export', '--html', str(html), '--manifest', str(manifest_path), '--topic', '合成',
                    '--output-dir', str(root / 'out'), '--png-scale', '1']
            browser = Path('/synthetic-browser-boundary')
            with patch.object(sys, 'argv', args), patch.object(exporter, 'find_browser') as find, \
                 contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(exporter.main(), 3)
                find.assert_not_called()
            for name in evidence.REQUIRED_FILES:
                self.assertIn(name, err.getvalue())
            self.assertFalse((root / 'out').exists())
            for name in evidence.REQUIRED_FILES:
                args.extend(['--supporting', str(source / 'review' / name)])
            def screenshot(browser, html, output, index, wait, profile, scale):
                output.write_bytes(png_bytes())
            with patch.object(sys, 'argv', args), patch.object(exporter, 'find_browser', return_value=browser), \
                 patch.object(exporter, 'export_png', side_effect=screenshot), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(exporter.main(), 0)
            package = root / 'out'
            generated = json.loads((package / '03-生成记录' / '卡片_manifest.json').read_text())
            self.assertEqual(generated['rendering']['master_version'], 'v1')
            self.assertEqual(generated['rendering']['evidence'], generated['render_handoff']['evidence'])
            audit = {'ok': True, 'ratio': '3:4', 'canvas': {'width': 1080, 'height': 1440}, 'densityMetrics': []}
            dom = '<script id="vc-audit-result">' + json.dumps(audit) + '</script>'
            with patch.object(sys, 'argv', ['verify', str(package), '--no-open']), \
                 patch.object(verifier, 'find_browser', return_value=browser), \
                 patch.object(verifier, 'dump_dom', return_value=dom), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verifier.main(), 0)
            state = json.loads((package / '03-生成记录' / '卡片_manifest.json').read_text())
            self.assertEqual(state['rendering']['status'], 'verified_needs_publish_approval')
            self.assertFalse(state['approvals']['publish_approved'])


if __name__ == '__main__':
    unittest.main()
