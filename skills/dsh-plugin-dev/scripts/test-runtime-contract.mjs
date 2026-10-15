#!/usr/bin/env node
// Explicit opt-in: imports trusted installed DSH libraries, never starts a Host.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const report = {
  status: 'NOT_VERIFIED', checks: [],
  scope: 'trusted installed libraries; synthetic in-memory projection registration',
  notVerified: ['Host composition', 'Desktop GUI', 'model execution', 'durable replay'],
};
let context;
try {
  const args = process.argv.slice(2);
  const options = {};
  for (let i = 0; i < args.length; i += 2) {
    const key = args[i];
    if (!['--runtime-root', '--expected-version'].includes(key) || !args[i + 1] || args[i + 1].startsWith('--') || options[key]) {
      throw new Error('用法：node test-runtime-contract.mjs --runtime-root <可信已安装 @deepseek-ai 目录> --expected-version <runtime版本>');
    }
    options[key] = args[i + 1];
  }
  if (!options['--runtime-root'] || !options['--expected-version']) throw new Error('必须显式指定可信 runtime-root 与 expected-version；本脚本会导入其中的库。');
  const root = fs.realpathSync(options['--runtime-root']);
  const packages = {};
  for (const name of ['cordis', 'dsh', 'dsh-session-projection']) {
    const dir = path.join(root, name);
    const manifest = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
    assert.equal(manifest.name, `@deepseek-ai/${name}`, `包身份不符：${name}`);
    packages[name] = { dir, version: manifest.version };
  }
  for (const name of ['dsh', 'dsh-session-projection']) assert.equal(packages[name].version, options['--expected-version'], `${name} 版本不匹配，未导入库`);
  report.versions = Object.fromEntries(Object.entries(packages).map(([name, pkg]) => [name, pkg.version]));
  report.nodeVersion = process.version;
  const entry = path.join(packages['dsh-session-projection'].dir, 'lib/index.js');
  report.projectionEntrySha256 = createHash('sha256').update(fs.readFileSync(entry)).digest('hex');
  const { Context } = await import(pathToFileURL(path.join(packages.cordis.dir, 'lib/index.js')).href);
  const { SessionProjectionRegistry } = await import(pathToFileURL(entry).href);
  context = new Context();
  await context.plugin(SessionProjectionRegistry);
  const registry = context.get('sessionProjections');
  assert.ok(registry, '投影服务未注册');
  const key = 'skill_upgrade_probe';
  const definition = {
    key, stateVersion: 0,
    // Identity schema is only a fixture: this probe does not test data validation.
    stateSchema: { parse: value => value },
    init: () => ({}), apply: state => state,
  };
  const check = (name, run) => { run(); report.checks.push({ name, status: 'PASS' }); };
  const disposeFirst = registry.register(definition);
  const disposeSecond = registry.register({ ...definition });
  check('same version shares registration with two references', () => assert.equal(registry.registrations.get(key)?.refs, 2));
  check('different version rejects registration', () => assert.throws(() => registry.register({ ...definition, stateVersion: 1 }), /refusing to share/));
  check('rejected registration preserves reference count', () => assert.equal(registry.registrations.get(key)?.refs, 2));
  disposeFirst();
  check('first disposal preserves shared registration', () => assert.equal(registry.registrations.get(key)?.refs, 1));
  disposeSecond();
  check('final disposal removes registration', () => assert.equal(registry.registrations.has(key), false));
  check('missing stateVersion rejects registration', () => assert.throws(() => registry.register({ ...definition, stateVersion: undefined }), /stateVersion must be a non-negative integer/));
  report.status = 'PASS';
} catch (error) {
  report.status = 'FAIL';
  report.error = String(error.message || error);
  process.exitCode = 1;
} finally {
  try { await context?.fiber.dispose(); } catch (error) {
    report.status = 'FAIL'; report.cleanupError = String(error.message || error); process.exitCode = 1;
  }
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
}
