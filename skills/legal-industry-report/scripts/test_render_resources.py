"""离线真实浏览器回归：暂存渲染与最终 HTML 的本地资源基址一致。"""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build_report
import pdf


class RenderResourcesTest(unittest.TestCase):
    def test_relative_image_in_single_and_split_pdf(self):
        try:
            import fitz
            from PIL import Image
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            out = root / 'out dir'
            out.mkdir()
            Image.new('RGB', (88, 65), 'red').save(out / 'chart.png')
            source = root / 'demo.md'
            source.write_text('synthetic', encoding='utf-8')
            profile = root / 'profile.md'
            profile.write_text('- report_kind: report\n- lead_lawyer: demo\n- law_firm: demo\n')
            html = '<html><head><style>@page { size: A4; margin: 0 }</style></head><body><div class="page"><img src="chart.png"></div></body></html>'
            args = ['build', '--input', str(source), '--profile', str(profile), '--kind', 'report', '--output-dir', str(out)]
            def run(command):
                name = Path(command[1]).name
                if name == 'render.py':
                    Path(command[command.index('--output') + 1]).write_text(html)
                elif name == 'pdf.py':
                    staged_html = Path(command[command.index('--input') + 1])
                    staged_pdf = Path(command[command.index('--output') + 1])
                    with sync_playwright() as pw:
                        browser = pdf._launch_browser(pw)
                        page = browser.new_page()
                        page.goto(staged_html.as_uri(), wait_until='load')
                        self.assertEqual(page.eval_on_selector('img', '(e) => [e.complete, e.naturalWidth, e.naturalHeight]'), [True, 88, 65])
                        browser.close()
                    self.assertTrue(pdf._render_playwright_single(staged_html, staged_pdf))
                    self.check_pdf(fitz, staged_pdf)
                    self.assertTrue(pdf.render_playwright(staged_html, staged_pdf))
                    self.check_pdf(fitz, staged_pdf)
                else:
                    self.assertEqual(name, 'validate_report.py')
            with patch.object(sys, 'argv', args), patch.object(build_report, '_run', side_effect=run), patch.object(sys, 'stdout', new_callable=io.StringIO) as output:
                self.assertEqual(build_report.main(), 0)
                self.assertIn('分部分渲染 + 合并', output.getvalue())
            self.assertEqual((out / 'demo.html').read_text(), html)
            self.check_pdf(fitz, out / 'demo.pdf')

    def check_pdf(self, fitz, path):
        with fitz.open(path) as doc:
            sizes = {(img[2], img[3]) for page in doc for img in page.get_images()}
        self.assertIn((88, 65), sizes)


if __name__ == '__main__':
    unittest.main()
