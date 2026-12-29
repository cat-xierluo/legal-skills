#!/usr/bin/env python3
"""Approval regressions. Browser audit is stubbed; this is not visual QA."""
from __future__ import annotations
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

SCRIPTS = Path(os.environ.get('CARD_SCRIPTS_UNDER_TEST', Path(__file__).parent)).resolve()
sys.path.insert(0, str(SCRIPTS))
import card_evidence
import export_card_delivery as exporter
import verify_card_delivery as verifier
from test_card_contract import approved_manifest

MISSING = object()
VALUES = [False, 'false', 'true', 0, 1, None, MISSING, [], [False], {}, {'value': False}]
FIELDS = [('approvals', 'master_approved'), ('render_handoff', 'ready'),
          ('approvals', 'publisher_identity_approved')]

def set_value(manifest, group, key, value):
    if value is MISSING:
        manifest[group].pop(key, None)
    else:
        manifest[group][key] = value


def png_bytes():
    # Genuine synthetic RGB PNG, >10 KB, using only the standard library.
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    row = b'\0' + random.Random(17).randbytes(1080 * 3)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1080, 1440, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(row * 1440)) + chunk(b'IEND', b''))

def make_evidence(manifest, review_dir):
    """Create synthetic local evidence and an explicit upstream digest snapshot."""
    review_dir.mkdir(parents=True, exist_ok=True)
    contents = {
        card_evidence.COPY: 'master_version: v1\n\n合成卡片排版。\n',
        card_evidence.LEDGER: json.dumps({'master_version': 'v1', 'claims': [{'id': 'C-001', 'claim': '合成主张'}]}, ensure_ascii=False),
        card_evidence.REVIEW: 'master_version: v1\nmaster_approved: true\n\n合成复核记录。\n',
    }
    for name, content in contents.items():
        (review_dir / name).write_text(content, encoding='utf-8')
    manifest['master_version'] = 'v1'
    evidence = {'master_version': 'v1', 'files': {
        name: verifier.sha256_file(review_dir / name) for name in card_evidence.REQUIRED_FILES
    }}
    if isinstance(manifest.get('render_handoff'), dict):
        manifest['render_handoff']['evidence'] = evidence
    return evidence


class ApprovalGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (SCRIPTS.parent / 'assets/xhs-card-template.html').read_text(encoding='utf-8')
        cls.source = cls.source.replace('律师姓名', '张明律师').replace('专业标签', '企业合规')
        cls.cards = exporter.parse_cards(cls.source)
        cls.png = png_bytes()
        assert len(cls.png) > 10000

    def export_preflight(self, manifest):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'manifest.json'
            path.write_text(json.dumps(manifest), encoding='utf-8')
            loaded = exporter.load_manifest(path)
            exporter.validate_publisher_profile(loaded, self.cards)
            exporter.validate_handoff(loaded, self.cards)

    def verify_package(self, manifest, mutation=None, details=False):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            html = root / '00-整套卡片预览.html'
            html.write_text(exporter.set_default_ratio(self.source, '3:4'), encoding='utf-8')
            png_dir = root / '01-可直接发布PNG'; png_dir.mkdir()
            records = root / '03-生成记录'; records.mkdir()
            manifest = copy.deepcopy(manifest)
            evidence = make_evidence(manifest, root / '02-卡片文案与审核')
            rendering = {'master_version': 'v1', 'evidence': evidence, 'canvas': {'ratio': '3:4', 'width': 1080, 'height': 1440},
                         'png_scale': 1, 'publisher_profile': manifest.get('publisher_profile'),
                         'html': {'sha256': verifier.sha256_file(html)}, 'cards': []}
            for card in self.cards:
                png = png_dir / f"xhs-{card['index']:02d}-{card['role']}.png"
                png.write_bytes(self.png)
                rendering['cards'].append({**card, 'sha256': verifier.sha256_file(png)})
            manifest['rendering'] = rendering
            if mutation:
                mutation(root, manifest)
            path = records / '卡片_manifest.json'
            path.write_text(json.dumps(manifest), encoding='utf-8')
            audit = {'ok': True, 'ratio': '3:4', 'canvas': rendering['canvas'], 'densityMetrics': []}
            dom = '<script id="vc-audit-result">' + json.dumps(audit) + '</script>'
            with patch.object(sys, 'argv', ['verify', str(root), '--no-open']), \
                 patch.object(verifier, 'find_browser', return_value=Path('/synthetic-browser-boundary')), \
                 patch.object(verifier, 'dump_dom', return_value=dom), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = verifier.main()
            result = json.loads(path.read_text())
            outcome = (code, result['rendering']['status'])
            return (*outcome, result['rendering'].get('verification_errors', [])) if details else outcome

    def test_true_and_existing_publish_state(self):
        for status in ['master_approved', 'publish_approved']:
            with self.subTest(status=status):
                manifest = approved_manifest(); manifest['status'] = status
                self.export_preflight(manifest)
                self.assertEqual(self.verify_package(manifest), (0, 'verified_needs_publish_approval'))

    def test_export_rejects_non_boolean_approval_signals(self):
        for group, key in FIELDS:
            for value in VALUES:
                with self.subTest(field=f'{group}.{key}', value=repr(value)):
                    manifest = approved_manifest(); set_value(manifest, group, key, value)
                    with self.assertRaises(exporter.DeliveryError):
                        self.export_preflight(manifest)

    def test_verifier_rechecks_current_approval_signals(self):
        for group, key in FIELDS:
            for value in VALUES:
                with self.subTest(field=f'{group}.{key}', value=repr(value)):
                    manifest = approved_manifest(); set_value(manifest, group, key, value)
                    self.assertEqual(self.verify_package(manifest), (3, 'verification_failed'))

    def test_object_shapes_and_status(self):
        for field in ['approvals', 'render_handoff', 'status']:
            for value in [None, [], [True], 'false', False, 1, {}]:
                if field != 'status' and value == {}:
                    continue
                with self.subTest(field=field, value=value):
                    manifest = approved_manifest(); manifest[field] = value
                    with self.assertRaises(exporter.DeliveryError):
                        self.export_preflight(manifest)
                    self.assertEqual(self.verify_package(manifest), (3, 'verification_failed'))
        manifest = approved_manifest(); manifest['status'] = 'needs_master_review'
        with self.assertRaises(exporter.DeliveryError):
            self.export_preflight(manifest)
        self.assertEqual(self.verify_package(manifest), (3, 'verification_failed'))

    def test_internal_identity_gate_remains_optional(self):
        manifest = approved_manifest(); manifest['publisher_profile']['share_scope'] = 'internal'
        manifest['approvals'].pop('publisher_identity_approved')
        self.export_preflight(manifest)
        self.assertEqual(self.verify_package(manifest), (0, 'verified_needs_publish_approval'))

    def test_export_top_level_shape(self):
        for manifest in [None, [], 'false', False, 1]:
            with self.subTest(manifest=manifest), self.assertRaises(exporter.DeliveryError):
                self.export_preflight(manifest)

if __name__ == '__main__':
    unittest.main()
