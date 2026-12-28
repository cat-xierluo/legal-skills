/**
 * Tests for html2pdf fidelity options (v1.5.11+).
 * Run from slides/scripts/:
 *   node tests/test-html2pdf-fidelity.mjs
 *
 * Six deck cases require a valid multi-page count. Exact size and Tagged
 * have extra assertions. The compact single-page case only checks conversion.
 * Exit 2 means pdfinfo checks were skipped. Any failure takes priority (1).
 */
import path from 'node:path';
import fs from 'node:fs';
import os from 'node:os';
import { execFileSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const FIXTURE = path.join(here, 'fixtures', 'dynamic-background.html');

function tmpPdf(name) {
  return path.join(os.tmpdir(), `slides-fi-${Date.now()}-${name}.pdf`);
}

function checkPdf(out, options, inspect) {
  let text;
  try {
    text = inspect('pdfinfo', [out], { encoding: 'utf8' });
  } catch (error) {
    if (error.code === 'ENOENT') return 'skipped';
    throw new Error(`pdfinfo read failed: ${error.message}`);
  }
  const pages = text.match(/^Pages:[ \t]*(.*)$/m)?.[1].trim();
  if (!/^\d+$/.test(pages) || !Number.isSafeInteger(Number(pages)) || Number(pages) < 2) {
    throw new Error(`expected ≥2 pages, got ${pages || 'missing'}`);
  }
  if (options?.preferExactSize) {
    const size = text.match(/^Page size:[ \t]*(.*)$/m)?.[1].trim();
    if (!/^[1-9]\d*\s+x\s+[1-9]\d*\s+pts(?:\s+\(.+\))?$/.test(size)) {
      throw new Error(`unexpected page size: ${size || 'missing'}`);
    }
  }
  if (options?.tagged && !/^Tagged:[ \t]*yes[ \t]*$/im.test(text)) {
    throw new Error('expected Tagged: yes');
  }
  return 'passed';
}

async function compactSmoke(html2pdf) {
  const singlePath = path.join(os.tmpdir(), `slides-fi-single-${Date.now()}.html`);
  const html = `<!DOCTYPE html><html><head><style>body{margin:0;width:1280px;height:720px}</style></head><body><div class="content">hello</div></body></html>`;
  fs.writeFileSync(singlePath, html);
  try {
    const out = tmpPdf('compact');
    await html2pdf(singlePath, out, { marginMode: 'compact' });
  } finally {
    try { fs.unlinkSync(singlePath); } catch (_) {}
  }
}

const cases = [
  ['default path (v1.5.10 compatibility)', 'default'],
  ['preferExactSize → integer dimensions', 'exact', { preferExactSize: true }],
  ['tagged → Tagged PDF', 'tagged', { tagged: true }],
  ['textRendering: geometricPrecision', 'geoprec', { textRendering: 'geometricPrecision' }],
  ['backgroundStrategy: hide', 'bghide', { backgroundStrategy: 'hide' }],
  ['backgroundStrategy: freeze', 'bgfreeze', { backgroundStrategy: 'freeze' }],
  ['marginMode: compact on single page (smoke)', 'compact'],
];

export async function runFidelityTests(html2pdf, inspect = execFileSync, log = console.log, logError = console.error) {
  const counts = { passed: 0, failed: 0, skipped: 0 };
  for (const [name, key, options] of cases) {
    try {
      if (key === 'compact') {
        await compactSmoke(html2pdf);
      } else {
        const out = tmpPdf(key);
        await html2pdf(FIXTURE, out, options);
        if (checkPdf(out, options, inspect) === 'skipped') {
          counts.skipped++;
          log(`- ${name}: skipped (pdfinfo unavailable)`);
          continue;
        }
      }
      counts.passed++;
      log(`✓ ${name}`);
    } catch (error) {
      counts.failed++;
      logError(`✗ ${name}: ${error.message}`);
    }
  }
  return { ...counts, exitCode: counts.failed ? 1 : counts.skipped ? 2 : 0 };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  if (!fs.existsSync(FIXTURE)) {
    console.error(`fixture missing: ${FIXTURE}`);
    process.exit(1);
  }
  const html2pdf = (await import('../html2pdf.js')).default;
  const { passed, failed, skipped, exitCode } = await runFidelityTests(html2pdf);
  console.log(`\n${passed} passed, ${failed} failed, ${skipped} skipped (of ${cases.length})`);
  process.exitCode = exitCode;
}
