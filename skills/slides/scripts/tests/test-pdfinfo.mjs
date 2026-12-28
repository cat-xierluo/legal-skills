import test from 'node:test';
import assert from 'node:assert/strict';
import { runFidelityTests } from './test-html2pdf-fidelity.mjs';

const ok = 'Pages: 2\nPage size: 960 x 540 pts\nTagged: yes\n';
const quiet = () => {};
const run = (inspect) => runFidelityTests(async () => {}, inspect, quiet, quiet);

test('valid multi-page output', async () => {
  assert.deepEqual(await run(() => ok), { passed: 7, failed: 0, skipped: 0, exitCode: 0 });
});

test('missing executable leaves assertions unverified', async () => {
  const result = await run(() => { throw Object.assign(new Error('absent'), { code: 'ENOENT' }); });
  assert.deepEqual(result, { passed: 1, failed: 0, skipped: 6, exitCode: 2 });
});

test('read failure is not skipped', async () => {
  const result = await run(() => { throw new Error('unreadable PDF'); });
  assert.deepEqual(result, { passed: 1, failed: 6, skipped: 0, exitCode: 1 });
});

test('missing, invalid or insufficient page count fails', async () => {
  for (const count of ['', '0', '1', '-2', '2foo', '2.5', '9007199254740992']) {
    const result = await run(() => ok.replace('Pages: 2', count ? 'Pages: ' + count : ''));
    assert.equal(result.failed, 6, count);
    assert.equal(result.exitCode, 1);
  }
});

test('bad size and tag remain independent assertion failures', async () => {
  const result = await run(() => ok.replace('540 pts', '540.8 pts').replace('yes', 'no'));
  assert.deepEqual(result, { passed: 5, failed: 2, skipped: 0, exitCode: 1 });
});

test('a conversion failure takes priority over missing pdfinfo', async () => {
  const result = await runFidelityTests(
    async (_, __, options) => { if (options?.tagged) throw new Error('conversion failed'); },
    () => { throw Object.assign(new Error('absent'), { code: 'ENOENT' }); },
    quiet, quiet,
  );
  assert.deepEqual(result, { passed: 1, failed: 1, skipped: 5, exitCode: 1 });
});
