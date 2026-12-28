#!/usr/bin/env node
/**
 * dsh-plugin-lint 自测：自包含 fixture，证明每条规则抓得住无效样本、放行有效对照。
 * 用法: node test-lint.mjs
 * 退出码 0 = 全部断言通过。
 *
 * 运行时在临时目录合成一个迷你 harness（platform.ts / tsdown.client.ts / ui-theme styles /
 * 官方 bin 门 / workspace 包）与两个插件夹具（valid / invalid），用 --json 与
 * DSH_HARNESS_ROOT 两种 harness 根解析路径跑 lint.mjs 并断言结果。
 */

import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const LINT_SOURCE = fileURLToPath(new URL('./lint.mjs', import.meta.url))
const FAKE_VERSION = '9.8.7-test.1'

let passed = 0
function ok(name, fn) {
  if (fn !== undefined) fn()
  passed += 1
  console.log(`  ✓ ${name}`)
}

function write(file, content) {
  mkdirSync(path.dirname(file), { recursive: true })
  writeFileSync(file, content)
}

// ── 合成迷你 harness ────────────────────────────────────────────────────────
function buildFakeHarness(root) {
  write(path.join(root, 'package.json'), JSON.stringify({ name: '@deepseek-ai/dsh-root', version: FAKE_VERSION }))
  // 官方可执行门替身：忽略参数，输出版本
  write(path.join(root, 'apps', 'cli', 'lib', 'bin.js'), `process.stdout.write(${JSON.stringify(`${FAKE_VERSION}\n`)})\n`)
  write(
    path.join(root, 'packages', 'client', 'web', 'src', 'platform.ts'),
    `export const PLATFORM_MODULES = [\n`
    + `  'react', 'react/jsx-runtime', '@deepseek-ai/cordis', '@deepseek-ai/dsh-client-ui-slots',\n`
    + `] as const\n\n`
    + `export const PRELOADED_CLIENT_EXTERNALS = [\n] as const\n`,
  )
  write(
    path.join(root, 'packages', 'client', 'tsdown.client.ts'),
    `export const INLINE_SAFE = /^@deepseek-ai\\/dsh-file-reference(?:\\/|$)/\n`
    + `const VENDORED_LIBRARY = /^@deepseek-ai\\/(cosmokit|schemastery)(\\/|$)/\n`
    + `const GENERATED_REMOTE = /^@deepseek-ai\\/dsh-[a-z0-9]+(?:-[a-z0-9]+)*\\/remote$/\n`,
  )
  write(
    path.join(root, 'packages', 'client', 'ui-theme', 'src', 'styles', 'design-platform.css'),
    ':root {\n  --dsw-alias-bg-base: rgb(255, 255, 255);\n  --dsw-alias-border-l2: rgb(229, 227, 221);\n}\n',
  )
  // 一个真实声明了 dsh.client 的 workspace 包（合法 inject 目标）
  write(
    path.join(root, 'packages', 'client', 'ui-thing', 'package.json'),
    JSON.stringify({ name: '@deepseek-ai/dsh-client-ui-thing', dsh: { client: { platform: 'web' } } }),
  )
  // 让 git commit 可解析；失败则测试回退为不断言 commit
  try {
    execFileSync('git', ['init', '-q'], { cwd: root })
    execFileSync('git', ['add', '-A'], { cwd: root })
    execFileSync('git', ['-c', 'user.email=t@local', '-c', 'user.name=t', 'commit', '-qm', 'fixture'], { cwd: root })
    return true
  } catch {
    return false
  }
}

// ── 有效插件夹具（对照：0 FAIL / 0 WARN）────────────────────────────────────
const VALID_ARTIFACT = [
  'window.__ModuleLoader__.load({ id: "@test/valid-plugin", factory: (require) => {',
  'var module = { exports: {} }; var exports = module.exports;',
  'const react = require("react");',
  "const slots = require('@deepseek-ai/dsh-client-ui-slots');",
  "exports.render = () => react.createElement('div', null, slots.name);",
  'return module.exports;',
  '} });',
  '//# sourceMappingURL=client.js.map',
].join('\n')

function buildValidPlugin(root) {
  write(path.join(root, 'package.json'), JSON.stringify({
    name: '@test/valid-plugin',
    type: 'module',
    main: 'lib/index.js',
    exports: { '.': './lib/index.js', './client': './lib/client.js' },
    dsh: {
      bundle: { patch: './cordis.patch.yml' },
      client: { platform: 'web', inject: ['@deepseek-ai/dsh-client-ui-thing'] },
    },
    dependencies: { '@deepseek-ai/dsh-tools': FAKE_VERSION },
    devDependencies: { '@deepseek-ai/dsh-client-ui-thing': FAKE_VERSION },
    publishConfig: { access: 'public' },
    scripts: { build: 'tsc', test: 'vitest run' },
  }, null, 2))
  write(path.join(root, 'cordis.patch.yml'), "- insert:\n    - id: valid-plugin\n      name: '@test/valid-plugin'\n")
  write(path.join(root, 'lib', 'index.js'), 'export const apply = () => {}\n')
  write(path.join(root, 'lib', 'client.js'), VALID_ARTIFACT)
  write(
    path.join(root, 'tsdown.client.config.ts'),
    'const EXTERNALS = new Set([\n'
    + "  'react',\n  'react/jsx-runtime',\n  '@deepseek-ai/cordis',\n  '@deepseek-ai/dsh-client-ui-slots',\n"
    + '])\n'
    + 'export default { deps: { neverBundle: s => EXTERNALS.has(s) } }\n',
  )
  write(
    path.join(root, 'src', 'client', 'index.tsx'),
    "import { createElement } from 'react'\n"
    + "import css from './index.module.css'\n"
    + 'export function Panel() {\n'
    + "  return <div className={css.panel} style={{ background: 'var(--dsw-alias-bg-base)' }} />\n"
    + '}\n',
  )
  write(
    path.join(root, 'src', 'client', 'locales.ts'),
    "export const zh = { 'panel.title': '面板' }\nexport const en = { 'panel.title': 'Panel' }\n",
  )
  write(path.join(root, 'README.md'), '# valid-plugin\n\n对照夹具：全部声明与当前 harness 一致。\n')
}

// ── 无效插件夹具（每条规则各埋一处违规）─────────────────────────────────────
const INVALID_ARTIFACT = [
  'window.__ModuleLoader__.load({ id: "@test/invalid-plugin", factory: (require) => {',
  'var module = { exports: {} }; var exports = module.exports;',
  'const react = require("react");',
  "const ghost = require('@deepseek-ai/dsh-client-ghost-bare');",
  "const wire = require('@deepseek-ai/dsh-file-reference');",
  'exports.render = () => ghost.concat(wire, react);',
  'return module.exports;',
  '} });',
].join('\n')

function buildInvalidPlugin(root) {
  write(path.join(root, 'package.json'), JSON.stringify({
    name: '@test/invalid-plugin',
    type: 'module',
    main: 'lib/index.js',
    exports: { '.': './lib/index.js', './client': './lib/client.cjs' },
    dsh: {
      bundle: { patch: './cordis.patch.yml' },
      client: {
        platform: 'web',
        inject: ['@deepseek-ai/dsh-client-ghost'],
        external: ['@deepseek-ai/dsh-client-unused', 'react'],
      },
    },
    scripts: { build: 'tsc' },
  }, null, 2))
  // cordis.patch.yml 故意缺失 → bundle FAIL
  write(path.join(root, 'lib', 'index.js'), 'export const apply = () => {}\n')
  // 后缀 .cjs（banner/footer 本身完整，隔离验证后缀规则）
  write(path.join(root, 'lib', 'client.cjs'), INVALID_ARTIFACT)
  write(
    path.join(root, 'tsdown.client.config.ts'),
    "const CLIENT_EXTERNALS = new Set(['react', '@deepseek-ai/dsh-client-ghost-bare'])\n"
    + 'export default { deps: { neverBundle: s => CLIENT_EXTERNALS.has(s) } }\n',
  )
  write(
    path.join(root, 'src', 'client', 'broken.tsx'),
    'export function Bar() {\n'
    + "  const LABEL = '中文标签'\n"
    + '  return (\n'
    + '    <div>\n'
    + '      <button placeholder="请输入中文" aria-label="打开面板">确认提交</button>\n'
    + "      <span title={LABEL}>{LABEL}</span>\n"
    + '    </div>\n'
    + '  )\n'
    + '}\n',
  )
  write(
    path.join(root, 'src', 'client', 'locales.ts'),
    "export const zh = { 'bar.ok': '确认', 'bar.cancel': '取消' }\nexport const en = { 'bar.ok': 'OK' }\n",
  )
  write(
    path.join(root, 'src', 'client', 'broken.css'),
    '.card {\n  color: var(--dsw-alias-fg-nonexistent);\n  border-color: var(--dsw-alias-border-l2);\n}\n',
  )
  write(path.join(root, 'README.md'), '# invalid-plugin\n\n基于 harness 0.1.0-rc.7 编写，声明已过期。\n')
}

// ── 运行 lint 并解析 --json ─────────────────────────────────────────────────
function runLint(target, harnessRoot, viaEnv = false, options = []) {
  const args = [SCRIPT, target]
  if (!viaEnv && harnessRoot !== undefined) args.push('--harness-root', harnessRoot)
  args.push('--json', ...options)
  const env = { HOME: workspace, PATH: process.env.PATH, DSH_HARNESS_ROOT: viaEnv ? harnessRoot : '' }
  const res = spawnSync(process.execPath, args, { env, encoding: 'utf8' })
  const marker = '__DSH_LINT_JSON__'
  const line = (res.stdout ?? '').split('\n').find(l => l.startsWith(marker))
  assert.ok(line !== undefined, `lint 输出缺少 ${marker} 行；stderr: ${res.stderr}`)
  return { report: JSON.parse(line.slice(marker.length)), exitStatus: res.status, stdout: res.stdout }
}

function findingsOf(report, level) {
  return report.findings.filter(f => f.level === level).map(f => f.message)
}

function assertNoFinding(report, level, substring) {
  const hit = findingsOf(report, level).some(message => message.includes(substring))
  assert.ok(!hit, `不应出现 ${level}: ${substring}`)
}

function assertHasFinding(report, level, substring) {
  const hit = findingsOf(report, level).some(message => message.includes(substring))
  assert.ok(hit, `应出现 ${level}: ${substring}；实际 ${level} 列表: ${JSON.stringify(findingsOf(report, level))}`)
}

// ── 执行 ────────────────────────────────────────────────────────────────────
const workspace = mkdtempSync(path.join(tmpdir(), 'dsh-plugin-lint-test-'))
// 在临时 Skill 下运行同一份源码，配置回退只能看到合成声明。
const SCRIPT = path.join(workspace, 'scripts', 'lint.mjs')
try {
  write(SCRIPT, readFileSync(LINT_SOURCE))
  const harnessRoot = path.join(workspace, 'harness')
  const gitOk = buildFakeHarness(harnessRoot)
  const validDir = path.join(workspace, 'plugin-valid')
  const invalidDir = path.join(workspace, 'plugin-invalid')
  buildValidPlugin(validDir)
  buildInvalidPlugin(invalidDir)

  console.log('有效夹具（--harness-root 参数解析）')
  const valid = runLint(validDir, harnessRoot)
  ok('0 FAIL', () => assert.equal(valid.report.fails, 0, JSON.stringify(findingsOf(valid.report, 'FAIL'))))
  ok('0 WARN', () => assert.equal(valid.report.warns, 0, JSON.stringify(findingsOf(valid.report, 'WARN'))))
  ok('退出码 = FAIL 数 = 0', () => assert.equal(valid.exitStatus, 0))
  ok('harness 版本经官方 bin 门溯源', () => {
    assert.equal(valid.report.harness.dshVersion, FAKE_VERSION)
    assert.equal(valid.report.harness.binVersion, FAKE_VERSION)
  })
  ok('平台模块表从源码解析（4 项基线）', () => {
    assert.ok(findingsOf(valid.report, 'PASS').some(message => message.includes('平台模块表 4 项')))
  })
  if (gitOk) {
    ok('harness git commit 溯源', () => assert.match(valid.report.harness.commit ?? '', /^[0-9a-f]{40}$/))
  }

  console.log('无效夹具（DSH_HARNESS_ROOT 环境变量解析）')
  const invalid = runLint(invalidDir, harnessRoot, true)
  const { report } = invalid
  ok('harness 根经环境变量解析', () => {
    assert.equal(report.harness.source, '环境变量 DSH_HARNESS_ROOT')
    assert.equal(report.harness.dshVersion, FAKE_VERSION)
  })
  ok('退出码 = FAIL 数', () => assert.equal(invalid.exitStatus, report.fails))

  // 规则 1：bundle patch 文件缺失
  assertHasFinding(report, 'FAIL', 'dsh.bundle.patch 指向的文件不存在')
  ok('规则 bundle: patch 缺失被抓')
  // 规则 2：工件后缀 .cjs
  assertHasFinding(report, 'FAIL', '工件后缀是 .cjs')
  ok('规则 工件后缀: .cjs 被抓（banner 完整仍放行 banner 规则）', () => {
    assert.ok(findingsOf(report, 'PASS').some(message => message.includes('banner 契约完整')))
  })
  // 规则 3：模块表无法应答的 bare require
  assertHasFinding(report, 'FAIL', 'bare require("@deepseek-ai/dsh-client-ghost-bare")')
  ok('规则 产物 bare require: 未知说明符被抓')
  // 规则 4：内联安全层被外置
  assertHasFinding(report, 'FAIL', 'bare require("@deepseek-ai/dsh-file-reference")')
  ok('规则 纯度对账: INLINE_SAFE 说明符被外置被抓')
  // 规则 5：构建配置 external 越界
  assertHasFinding(report, 'FAIL', '把 "@deepseek-ai/dsh-client-ghost-bare" 标为 external')
  ok('规则 构建配置 external ↔ 声明对账: 越界被抓')
  // 规则 6：inject 目标无 dsh.client
  assertHasFinding(report, 'FAIL', '@deepseek-ai/dsh-client-ghost 在 harness workspace 与本地 node_modules 均未声明 dsh.client')
  ok('规则 inject 目标存在性: 幽灵包被抓')
  assertHasFinding(report, 'WARN', '不在 dependencies/devDependencies')
  ok('规则 inject ↔ devDep 双保险缺失被抓（WARN）')
  // 规则 7：基线冗余 external + 死行 external
  assertHasFinding(report, 'WARN', '"react" 已在平台基线中')
  assertHasFinding(report, 'WARN', '"@deepseek-ai/dsh-client-unused" 在产物中没有任何对应 require')
  ok('规则 external 声明: 基线冗余与死行都被抓（WARN）')
  // 规则 8：不存在的主题变量（有效对照中的合法变量不报）
  assertHasFinding(report, 'FAIL', '不存在的 DSH 主题变量 --dsw-alias-fg-nonexistent')
  ok('规则 主题变量: 不存在的变量被抓')
  // 规则 9/10：JSX 文本与用户可见属性硬编码
  assertHasFinding(report, 'FAIL', 'JSX 文本位置硬编码文案')
  assertHasFinding(report, 'FAIL', 'placeholder="请输入中文"')
  assertHasFinding(report, 'FAIL', 'aria-label="打开面板"')
  ok('规则 硬编码文案: JSX 文本 / placeholder / aria-label 都被抓')
  // 规则 11：CJK 字面量 WARN（有效夹具同位置不报）
  assertHasFinding(report, 'WARN', "CJK 字符串字面量")
  ok('规则 CJK 字面量: 字符串常量出 WARN（非 FAIL）')
  // 规则 12：zh/en 词典平价
  assertHasFinding(report, 'FAIL', 'zh/en 键集不平价')
  ok('规则 locale 词典平价: en 缺键被抓')
  // 规则 13：文档冻结版本声明
  assertHasFinding(report, 'WARN', '0.1.0-rc')
  ok('规则 文档版本声明: 冻结 rc 版本被抓（WARN）')
  // 规则 14：scripts 卫生
  assertHasFinding(report, 'WARN', '缺 scripts.test')
  ok('规则 卫生: 缺 scripts.test 被抓（WARN）')

  // 有效对照必须不放行无效夹具命中的同类缺陷
  for (const [level, substring] of [
    ['FAIL', 'dsw-alias-fg-nonexistent'],
    ['FAIL', 'JSX 文本位置硬编码'],
    ['FAIL', '键集不平价'],
    ['WARN', '已在平台基线中'],
    ['WARN', '0.1.0-rc'],
  ]) {
    assertNoFinding(valid.report, level, substring)
  }
  ok('有效对照对全部同类检查项保持沉默')

  // ── 审计回归（DPD-AUDIT-001 F01–F06 最小反例，每个修复绑定正反例）──────────
  console.log('审计回归（DPD-AUDIT-001 F01–F06）')
  const cloneValid = (name, mutate) => {
    const root = path.join(workspace, name)
    buildValidPlugin(root)
    if (mutate !== undefined) mutate(root)
    return root
  }
  const mutatePkg = (root, fn) => {
    const pkgFile = path.join(root, 'package.json')
    const p = JSON.parse(readFileSync(pkgFile, 'utf8'))
    fn(p)
    write(pkgFile, JSON.stringify(p, null, 2))
  }

  // F01 事实源缺失降级：无 harness 时同一有效基线不得误报 FAIL（此前 3 FAIL）
  const missing = path.join(workspace, 'missing')
  const degraded = runLint(cloneValid('f01-no-harness'), missing, true)
  ok('F01 无 harness: 0 FAIL（此前误报 3 FAIL）', () => {
    assert.equal(degraded.report.fails, 0, JSON.stringify(findingsOf(degraded.report, 'FAIL')))
  })
  ok('F01 无 harness: inject/产物 require/构建 external 均降级 NOT_VERIFIED', () => {
    assertHasFinding(degraded.report, 'NOT_VERIFIED', 'inject 目标 @deepseek-ai/dsh-client-ui-thing 无法核验')
    assertHasFinding(degraded.report, 'NOT_VERIFIED', 'bare require("react") 无法与基线/声明对账')
    assertHasFinding(degraded.report, 'NOT_VERIFIED', '"react" 无法判定是否基线项')
  })

  // F01 事实无关 FAIL 在降级模式下保留：external 自引用仍抓
  const degradedSelf = runLint(cloneValid('f01-self-external', (root) => {
    mutatePkg(root, (p) => { p.dsh.client.external = ['@test/valid-plugin'] })
  }), missing, true)
  ok('F01 降级不吞事实无关 FAIL: external 自引用仍抓', () => {
    assertHasFinding(degradedSelf.report, 'FAIL', 'dsh.client.external 声明了自身包名')
  })

  // F02 嵌套键路径错位（此前压扁成集合误报平价 PASS）
  const f02a = runLint(cloneValid('f02-nested-swap', (root) => {
    write(path.join(root, 'src', 'client', 'locales.ts'),
      "export const zh = { a: { x: '甲' }, b: { y: '乙' } }\nexport const en = { a: { y: 'A' }, b: { x: 'B' } }\n")
  }), harnessRoot)
  ok('F02 嵌套键路径错位报不平价（此前假 PASS）', () => {
    assertHasFinding(f02a.report, 'FAIL', 'zh/en 键集不平价')
    assertHasFinding(f02a.report, 'FAIL', 'a.x')
  })

  // F02 同文件 const 展开：缺展开键被抓（此前 1 键假 PASS）
  const f02b = runLint(cloneValid('f02-spread-samefile', (root) => {
    write(path.join(root, 'src', 'client', 'locales.ts'),
      "const base = { hidden: '隐含' }\nexport const zh = { ...base, a: '甲' }\nexport const en = { a: 'A' }\n")
  }), harnessRoot)
  ok('F02 同文件展开解析后缺键被抓', () => {
    assertHasFinding(f02b.report, 'FAIL', 'hidden')
  })

  // F02 跨文件展开：键集不完整 → NOT_VERIFIED，不出假 PASS
  const f02c = runLint(cloneValid('f02-spread-import', (root) => {
    write(path.join(root, 'src', 'client', 'locales.ts'),
      "import { base } from './base'\nexport const zh = { ...base, a: '甲' }\nexport const en = { a: 'A' }\n")
  }), harnessRoot)
  ok('F02 跨文件展开 → NOT_VERIFIED 转人工', () => {
    assertHasFinding(f02c.report, 'NOT_VERIFIED', '展开源 base 不在同文件')
    assertNoFinding(f02c.report, 'PASS', '键集平价')
  })

  // F02 字符串值内的花括号/冒号不干扰叶路径解析
  const f02d = runLint(cloneValid('f02-brace-values', (root) => {
    write(path.join(root, 'src', 'client', 'locales.ts'),
      "export const zh = { a: '含有 { 和 : 与 } 的值', b: '}}' }\nexport const en = { a: 'v', b: 'w' }\n")
  }), harnessRoot)
  ok('F02 字符串值内花括号不干扰平价', () => {
    assertHasFinding(f02d.report, 'PASS', '键集平价（2 叶路径')
    assert.equal(f02d.report.fails, 0, JSON.stringify(findingsOf(f02d.report, 'FAIL')))
  })

  // 2026-10-16: 不把未实现的 JS 浅覆盖/嵌套展开语义当作叶路径并集。
  for (const [name, source] of [
    ['nested-spread', "const base={x:'x'}; export const zh={a:{...base}}; export const en={a:'a',x:'x'};"],
    ['spread-overwrite', "const base={a:{x:'x'}}; export const zh={...base,a:'a'}; export const en={a:'a'};"],
    ['overwrite-before-spread', "const base={a:{x:'x'}}; export const zh={a:'a',...base}; export const en={a:{x:'x'}};"],
    ['duplicate-key', "export const zh={a:{x:'x'},a:'a'}; export const en={a:'a'};"],
    ['two-spreads', "const first={a:{x:'x'}}; const second={a:'a'}; export const zh={...first,...second}; export const en={a:'a'};"],
  ]) {
    const result = runLint(cloneValid(name, root => {
      write(path.join(root, 'src', 'client', 'locales.ts'), source)
    }), harnessRoot)
    ok(name + ': NOT_VERIFIED，不能假 PASS 或假 FAIL', () => {
      assertHasFinding(result.report, 'NOT_VERIFIED', '不可静态解析')
      assertNoFinding(result.report, 'PASS', '键集平价')
      assertNoFinding(result.report, 'FAIL', '键集不平价')
    })
  }
  const safeSpread = runLint(cloneValid('disjoint-spread', root => {
    write(path.join(root, 'src', 'client', 'locales.ts'),
      "const base={a:{x:'x',y:'y'}}; export const zh={...base,b:'b'}; export const en={a:{x:'x',y:'y'},b:'b'};")
  }), harnessRoot)
  ok('不相交顶层展开保留可验证平价', () => {
    assertHasFinding(safeSpread.report, 'PASS', '键集平价（3 叶路径')
    assertNoFinding(safeSpread.report, 'NOT_VERIFIED', '不可静态解析')
  })

  // F03 纯注释 patch（此前字符串 includes 假 PASS；宿主实际拒绝）
  const f03a = runLint(cloneValid('f03-comment-only', (root) => {
    write(path.join(root, 'cordis.patch.yml'), '# @test/valid-plugin\n')
  }), harnessRoot)
  ok('F03 纯注释 patch 报无有效声明（不再假 PASS）', () => {
    assertHasFinding(f03a.report, 'FAIL', '无有效声明行')
    assertNoFinding(f03a.report, 'PASS', 'patch row 引用')
  })

  // F03 包名仅在注释、row 声明的是别的包
  const f03b = runLint(cloneValid('f03-name-in-comment', (root) => {
    write(path.join(root, 'cordis.patch.yml'),
      "# 备注提到 @test/valid-plugin\n- insert:\n    - id: other\n      name: '@test/other-plugin'\n")
  }), harnessRoot)
  ok('F03 包名只在注释不算有效引用', () => {
    assertNoFinding(f03b.report, 'PASS', 'patch row 引用了')
    assertHasFinding(f03b.report, 'FAIL', '未找到 @test/valid-plugin 的有效声明行')
  })

  // F03 包名出现在非 id/name 值位置 → 转人工
  const f03c = runLint(cloneValid('f03-name-in-value', (root) => {
    write(path.join(root, 'cordis.patch.yml'),
      "- insert:\n    - id: other\n      name: '@test/other-plugin'\n      homepage: 'https://example.com/@test/valid-plugin'\n")
  }), harnessRoot)
  ok('F03 包名在非 id/name 值 → NOT_VERIFIED 不 PASS', () => {
    assertNoFinding(f03c.report, 'PASS', 'patch row 引用了')
    assertHasFinding(f03c.report, 'NOT_VERIFIED', '非 id/name 声明位置')
  })

  // F03 正例：合法 insert 行仍 PASS（valid 基线）
  ok('F03 合法 insert 行 PASS', () => {
    assertHasFinding(valid.report, 'PASS', 'patch row 引用了 @test/valid-plugin')
  })

  const layeredPatch = runLint(cloneValid('f03-ordered-patches', (root) => {
    mutatePkg(root, (pkg) => { pkg.dsh.bundle.patch = ['./cordis.patch.yml', './web.patch.yml'] })
    write(path.join(root, 'web.patch.yml'), '[]\n')
  }), harnessRoot)
  ok('F03 有序 patch 列表保留人工组合核对', () => {
    assertHasFinding(layeredPatch.report, 'NOT_VERIFIED', '有序文件列表')
    assertNoFinding(layeredPatch.report, 'WARN', '无 dsh.bundle 声明')
    assertNoFinding(layeredPatch.report, 'PASS', 'patch row 引用了')
  })

  // F04 字符串 exports["."]（无 main；Node 实际可 import，此前误报 FAIL）
  const f04a = runLint(cloneValid('f04-string-exports', (root) => {
    mutatePkg(root, (p) => { delete p.main; p.exports['.'] = './lib/index.js' })
  }), harnessRoot)
  ok('F04 字符串 exports["."] 识别为合法入口', () => {
    assertHasFinding(f04a.report, 'PASS', 'node half 入口存在: ./lib/index.js')
    assertNoFinding(f04a.report, 'FAIL', '指向的文件不存在')
  })

  // F04 无法解析的条件导出 → 转人工
  const f04b = runLint(cloneValid('f04-cond-exports', (root) => {
    mutatePkg(root, (p) => { delete p.main; p.exports['.'] = { 'edge-light': './lib/index.js' } })
  }), harnessRoot)
  ok('F04 未知条件导出 → NOT_VERIFIED（不 FAIL 不假 PASS）', () => {
    assertHasFinding(f04b.report, 'NOT_VERIFIED', '条件导出')
    assertNoFinding(f04b.report, 'FAIL', '指向的文件不存在')
  })

  // DPD-02 条件导出的键序即优先级：import 不得被 default 掩盖
  const f04c = runLint(cloneValid('f04-cond-order', (root) => {
    mutatePkg(root, (p) => { delete p.main; p.exports['.'] = { import: './lib/missing.js', default: './lib/index.js' } })
  }), harnessRoot)
  ok('DPD-02 import 先于 default：缺失入口必须 FAIL', () => {
    assertHasFinding(f04c.report, 'FAIL', '指向的文件不存在: ./lib/missing.js')
  })
  const f04d = runLint(cloneValid('f04-cond-order-swapped', (root) => {
    mutatePkg(root, (p) => { delete p.main; p.exports['.'] = { default: './lib/index.js', import: './lib/missing.js' } })
  }), harnessRoot)
  ok('DPD-02 default 先于 import：按声明顺序取 default，不误报', () => {
    assertHasFinding(f04d.report, 'PASS', 'node half 入口存在: ./lib/index.js')
    assertNoFinding(f04d.report, 'FAIL', '指向的文件不存在')
  })
  const f04e = runLint(cloneValid('f04-cond-require-only', (root) => {
    mutatePkg(root, (p) => { delete p.main; p.exports['.'] = { require: './lib/index.cjs' } })
  }), harnessRoot)
  ok('DPD-02 只有 require 条件：ESM 入口转人工', () => {
    assertHasFinding(f04e.report, 'NOT_VERIFIED', '条件导出')
    assertNoFinding(f04e.report, 'FAIL', '指向的文件不存在')
  })

  // DPD-03 机器可读结果：受控失败也输出一条可解析 JSON，NA 与 NOT_VERIFIED 分开
  const rawRun = (args) => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' })
  const jsonLines = (stdout) => (stdout ?? '').split('\n').filter(line => line.startsWith('__DSH_LINT_JSON__'))
  const parseJson = (line) => JSON.parse(line.slice('__DSH_LINT_JSON__'.length))
  const brokenManifest = cloneValid('dpd03-broken-manifest', (root) => {
    write(path.join(root, 'package.json'), '{oops')
  })
  const brokenRun = rawRun([brokenManifest, '--harness-root', harnessRoot, '--json'])
  ok('DPD-03 损坏清单：退出 1 且恰有一条 JSON', () => {
    assert.equal(brokenRun.status, 1)
    assert.equal(jsonLines(brokenRun.stdout).length, 1)
    const report = parseJson(jsonLines(brokenRun.stdout)[0])
    assert.equal(report.error, 'package.json 解析失败')
    assert.ok(report.fails >= 1)
  })
  const badArgRun = rawRun([cloneValid('dpd03-bad-arg'), '--client-source', '--json'])
  ok('DPD-03 参数错误：退出 1 且恰有一条 JSON', () => {
    assert.equal(badArgRun.status, 1)
    assert.equal(jsonLines(badArgRun.stdout).length, 1)
    assert.match(parseJson(jsonLines(badArgRun.stdout)[0]).error, /--client-source/)
  })
  const hostOnly = cloneValid('dpd03-host-only', (root) => {
    mutatePkg(root, (p) => { delete p.dsh.client; delete p.exports['./client'] })
    rmSync(path.join(root, 'lib', 'client.js'))
  })
  const hostOnlyRun = runLint(hostOnly, harnessRoot)
  ok('DPD-03 纯 Host：NA 写入 JSON 的 notApplicable', () => {
    assert.ok(hostOnlyRun.report.notApplicable.some(message => message.includes('无浏览器 half')))
  })
  const noClientSource = cloneValid('dpd03-client-no-source', (root) => {
    rmSync(path.join(root, 'src', 'client'), { recursive: true })
  })
  const noClientSourceRun = runLint(noClientSource, harnessRoot)
  ok('DPD-03 缺源码记 NOT_VERIFIED，不混入 NA', () => {
    assertHasFinding(noClientSourceRun.report, 'NOT_VERIFIED', '未扫描到 client 源文件')
    assert.ok(!noClientSourceRun.report.notApplicable.some(message => message.includes('未扫描到 client 源文件')))
  })

  // DPD-04 补丁文件：列表逐项核实，数字 id 与包名命中分开报
  const patchListOk = cloneValid('dpd04-patch-list-ok', (root) => {
    write(path.join(root, 'a.patch.yml'), "- insert:\n    - id: a\n      name: '@test/valid-plugin'\n")
    write(path.join(root, 'b.patch.yml'), '# second\n')
    mutatePkg(root, (p) => { p.dsh.bundle.patch = ['./a.patch.yml', './b.patch.yml'] })
  })
  const patchListOkRun = runLint(patchListOk, harnessRoot)
  ok('DPD-04 有序 patch 列表：全部存在时逐项通过', () => {
    assertHasFinding(patchListOkRun.report, 'PASS', '有序列表 2 项均存在')
    assertNoFinding(patchListOkRun.report, 'FAIL', '有序列表')
  })
  const patchListMissing = cloneValid('dpd04-patch-list-missing', (root) => {
    mutatePkg(root, (p) => { p.dsh.bundle.patch = ['./cordis.patch.yml', './ghost.patch.yml'] })
  })
  const patchListMissingRun = runLint(patchListMissing, harnessRoot)
  ok('DPD-04 有序 patch 列表：缺失项被点名', () => {
    assertHasFinding(patchListMissingRun.report, 'FAIL', 'ghost.patch.yml')
  })
  const numericIdRun = runLint(cloneValid('dpd04-numeric-id', (root) => {
    write(path.join(root, 'cordis.patch.yml'), "- insert:\n    - id: 123\n      name: '@test/valid-plugin'\n")
  }), harnessRoot)
  ok('DPD-04 数字 id：包名命中照旧，id 类型另报', () => {
    assertHasFinding(numericIdRun.report, 'PASS', 'patch row 引用了 @test/valid-plugin')
    assertHasFinding(numericIdRun.report, 'WARN', 'id 写成数字')
  })

  // F05 .js 源纳入扫描：坏主题变量与 CJK 文案在 .js 里同样被抓（同字节 .tsx 对照=invalid 夹具）
  const f05a = runLint(cloneValid('f05-js-source', (root) => {
    rmSync(path.join(root, 'src', 'client', 'index.tsx'))
    write(path.join(root, 'src', 'client', 'panel.js'),
      "export const title = '确认提交'\nexport const color = 'var(--dsw-alias-fg-nonexistent)'\n")
  }), harnessRoot)
  ok('F05 .js 源纳入扫描：坏主题变量被抓', () => {
    assertHasFinding(f05a.report, 'FAIL', '不存在的 DSH 主题变量 --dsw-alias-fg-nonexistent')
    assertHasFinding(f05a.report, 'WARN', 'panel.js')
  })

  // F05 扫描范围明示：有源 PASS 披露范围；无源 WARN 明示未覆盖（不冒充无违规）
  ok('F05 扫描范围明示（valid 基线）', () => assertHasFinding(valid.report, 'PASS', 'client 源扫描'))
  const f05b = runLint(cloneValid('f05-no-src', (root) => {
    rmSync(path.join(root, 'src', 'client'), { recursive: true, force: true })
  }), harnessRoot)
  ok('F05 无 client 源 → 明示未覆盖，不报没有主题引用', () => {
    assertHasFinding(f05b.report, 'WARN', '未发现 ts/tsx/js/mjs/jsx/css 源')
    assertHasFinding(f05b.report, 'NOT_VERIFIED', '未扫描到 client 源文件')
    assertNoFinding(f05b.report, 'NA', '未使用任何 var')
  })

  const customDir = cloneValid('f05-custom-client-layout', (root) => {
    rmSync(path.join(root, 'src', 'client'), { recursive: true, force: true })
    write(path.join(root, 'lib', 'calendar.mjs'), "export const caption = '案件日历'\\nexport const color = 'var(--dsw-alias-fg-nonexistent)'\\n")
    write(path.join(root, 'ui', 'locales.mjs'), 'export const zh = { heading: "日历" }\\nexport const en = { other: "Calendar" }\\n')
  })
  const customSources = runLint(customDir, harnessRoot, false, ['--client-source', 'lib/calendar.mjs', '--client-source', 'ui'])
  ok('F05 指定文件和目录共同覆盖主题、文案和 locale', () => {
    assertHasFinding(customSources.report, 'PASS', '范围 lib/calendar.mjs, ui')
    assertHasFinding(customSources.report, 'FAIL', '不存在的 DSH 主题变量')
    assertHasFinding(customSources.report, 'WARN', 'lib/calendar.mjs')
    assertHasFinding(customSources.report, 'FAIL', 'locale 词典 zh/en 键集不平价')
  })
  const outsideSources = runLint(customDir, harnessRoot, false, ['--client-source', '../harness'])
  ok('F05 源扫描拒绝插件目录外路径', () => {
    assertHasFinding(outsideSources.report, 'FAIL', 'client 源路径必须在插件目录内')
    assertNoFinding(outsideSources.report, 'PASS', 'client 源扫描')
  })
  const generatedOnly = runLint(customDir, harnessRoot, false, ['--client-source', 'lib/client.js'])
  ok('F05 已生成的 client 工件由工件规则单独验证', () => {
    assertHasFinding(generatedOnly.report, 'WARN', '未发现 ts/tsx/js/mjs/jsx/css 源')
    assertNoFinding(generatedOnly.report, 'PASS', 'client 源扫描')
  })

  const mixedDir = cloneValid('f05-mixed-coverage', (root) => mkdirSync(path.join(root, 'empty')))
  const mixedSources = runLint(mixedDir, harnessRoot, false, ['--client-source', 'src/client', '--client-source', 'empty'])
  ok('F05 对并存的有源目录和空目录分别报告', () => {
    assertHasFinding(mixedSources.report, 'PASS', '范围 src/client）')
    assertHasFinding(mixedSources.report, 'WARN', 'empty 未发现')
  })
  const linkedDir = cloneValid('f05-linked-source', (root) => {
    write(path.join(root, 'shared', 'calendar.mjs'), "export const color = 'var(--dsw-alias-fg-nonexistent)'\\n")
    symlinkSync(path.join(root, 'shared'), path.join(root, 'src', 'client', 'linked'))
    symlinkSync(path.join(root, 'src', 'client'), path.join(root, 'src', 'client', 'cycle'))
    symlinkSync(harnessRoot, path.join(root, 'src', 'client', 'outside'))
  })
  const linkedSource = runLint(linkedDir, harnessRoot)
  ok('F05 默认扫描在插件内跟随链接并报告循环和越界', () => {
    assertHasFinding(linkedSource.report, 'FAIL', 'src/client/linked/calendar.mjs')
    assertHasFinding(linkedSource.report, 'WARN', '目录链接形成循环')
    assertHasFinding(linkedSource.report, 'WARN', '链接指向插件目录外')
  })

  const linkedArtifactDir = cloneValid('f05-linked-generated-artifact', (root) => {
    rmSync(path.join(root, 'src', 'client'), { recursive: true, force: true })
    write(path.join(root, 'client-src', 'panel.mjs'), "export const color = 'var(--dsw-alias-fg-nonexistent)'\n")
    write(path.join(root, 'client-src', 'client.js'), VALID_ARTIFACT)
    mutatePkg(root, (pkg) => { pkg.exports['./client'] = './client-src/client.js' })
    symlinkSync(path.join(root, 'client-src'), path.join(root, 'src', 'client'))
  })
  ok('F05 通过符号链接扫描时只检查客户端源码，工件另验', () => {
    for (const options of [[], ['--client-source', 'src/client']]) {
      const result = runLint(linkedArtifactDir, harnessRoot, false, options)
      assertHasFinding(result.report, 'PASS', 'client 源扫描: 1 文件（范围 src/client）')
      assertHasFinding(result.report, 'PASS', 'client 工件存在: ./client-src/client.js')
      assertHasFinding(result.report, 'FAIL', '使用处: src/client/panel.mjs')
    }
  })

  const singularLocale = runLint(cloneValid('f05-singular-locale', (root) => {
    write(path.join(root, 'src', 'client', 'locale.ts'), 'const zh = { title: "标题" }\nconst en = { title: "Title" }\n')
  }), harnessRoot)
  ok('F05 单数 locale 词典纳入对账且免于文案扫描', () => {
    assertHasFinding(singularLocale.report, 'PASS', 'locale 词典 zh/en 键集平价')
    assertNoFinding(singularLocale.report, 'WARN', 'src/client/locale.ts')
  })
  const complexLocale = runLint(cloneValid('f05-complex-singular-locale', (root) => {
    write(path.join(root, 'src', 'client', 'locale.ts'), 'const zh = makeDictionary()\nconst en = makeDictionary()\n')
  }), harnessRoot)
  ok('F05 单数 locale 无法解析时转人工', () => {
    assertHasFinding(complexLocale.report, 'NOT_VERIFIED', 'locale 词典存在但未找到可解析')
  })
  const compressedArtifact = 'window.__ModuleLoader__.load({id:`@test/valid-plugin`,factory:require=>{var module={exports:{}};var exports=module.exports;return module.exports}});'
  const compressed = runLint(cloneValid('compressed-artifact', (root) => {
    write(path.join(root, 'lib', 'client.js'), compressedArtifact)
  }), harnessRoot)
  ok('压缩工件允许空白和分号省略', () => {
    assertHasFinding(compressed.report, 'PASS', 'banner 契约完整')
    assertHasFinding(compressed.report, 'PASS', 'footer 契约完整')
  })
  for (const [name, artifact, level, finding] of [
    ['const 工厂', compressedArtifact.replace('var module={exports:{}};', 'const module={exports:{}};'), 'PASS', 'banner 契约完整（load + module/exports 构造）'],
    ['工厂形参注入', 'window.__ModuleLoader__.load({id:`@test/valid-plugin`,factory:(module, exports)=>{return module.exports}});', 'PASS', 'banner 契约完整（load + 工厂形参注入 module）'],
    ['注释伪造 return', compressedArtifact.replace('return module.exports', '// return module.exports;\nmodule.exports'), 'FAIL', 'footer 缺 return module.exports'],
    ['字符串伪造构造', compressedArtifact.replace('var module={exports:{}};', "const note = 'var module = { exports: {} }';"), 'FAIL', 'banner 缺 module/exports 构造'],
    ['引用形式工厂', 'window.__ModuleLoader__.load({id:`@test/valid-plugin`,factory:buildFactory});', 'NOT_VERIFIED', '无法静态确认'],
  ]) {
    const result = runLint(cloneValid('artifact-contract-' + name, (root) => {
      write(path.join(root, 'lib', 'client.js'), artifact)
    }), harnessRoot)
    ok('工件契约：' + name, () => assertHasFinding(result.report, level, finding))
  }
  for (const [name, artifact, finding] of [
    ['裸 ESM', 'export const render = () => null', 'banner 缺 __ModuleLoader__.load'],
    ['缺 module', compressedArtifact.replace('var module={exports:{}};', ''), 'banner 缺 module/exports 构造'],
    ['缺 return', compressedArtifact.replace('return module.exports', 'module.exports'), 'footer 缺 return module.exports'],
  ]) {
    const result = runLint(cloneValid('invalid-artifact-' + name, (root) => {
      write(path.join(root, 'lib', 'client.js'), artifact)
    }), harnessRoot)
    ok('工件负例：' + name, () => assertHasFinding(result.report, 'FAIL', finding))
  }

  // F06 deps.alwaysBundle 是强制内联（tsdown 语义），不再当 external 误报
  const f06a = runLint(cloneValid('f06-always-bundle', (root) => {
    write(path.join(root, 'tsdown.client.config.ts'), "export default { deps: { alwaysBundle: ['local-utils'] } }\n")
  }), harnessRoot)
  ok('F06 alwaysBundle 不再误报为 external', () => {
    assertNoFinding(f06a.report, 'FAIL', 'local-utils')
    assertNoFinding(f06a.report, 'FAIL', '标为 external')
  })

  // F06 alwaysBundle × dsh.client.external 方向冲突
  const f06b = runLint(cloneValid('f06-bundle-conflict', (root) => {
    write(path.join(root, 'tsdown.client.config.ts'),
      "export default { deps: { alwaysBundle: ['@deepseek-ai/dsh-client-ui-slots'] } }\n")
    mutatePkg(root, (p) => { p.dsh.client.external = ['@deepseek-ai/dsh-client-ui-slots'] })
  }), harnessRoot)
  ok('F06 alwaysBundle 与 external 同名 → 方向冲突 FAIL', () => {
    assertHasFinding(f06b.report, 'FAIL', '方向冲突')
  })

  // DPD-16 版本基线与源码根分别溯源。另一个检出的声明不能污染参数或环境指定的根。
  const otherRoot = path.join(workspace, 'other')
  write(path.join(otherRoot, 'package.json'), JSON.stringify({ version: '1.0.0' }))
  write(path.join(workspace, 'config', 'harness-path.local.yaml'),
    `harness_root: "${otherRoot}"\nharness_baseline: "1.0.0"\n`)
  const matched = runLint(validDir, harnessRoot, false, ['--harness-baseline', FAKE_VERSION])
  ok('DPD-16 指定版本匹配，终端与 JSON 一致', () => {
    assert.equal(matched.exitStatus, 0)
    assert.equal(matched.report.warns, 0)
    assert.equal(matched.report.harness.baselineSource, '--harness-baseline')
    assert.equal(matched.report.harness.baseline, FAKE_VERSION)
    assert.equal(matched.report.harness.baselineComparison, 'MATCH')
    assert.match(matched.stdout, /\[PASS\].*基线版本.*一致/)
  })
  const mismatch = runLint(validDir, harnessRoot, true, ['--harness-baseline=1.0.0'])
  ok('DPD-16 环境指定根与显式基线不符，仅告警', () => {
    assert.equal(mismatch.exitStatus, 0)
    assert.equal(mismatch.report.harness.baselineComparison, 'MISMATCH')
    assertHasFinding(mismatch.report, 'WARN', '基线版本 1.0.0')
  })
  for (const viaEnv of [false, true]) {
    const absent = runLint(validDir, harnessRoot, viaEnv)
    ok(`DPD-16 ${viaEnv ? '环境' : '参数'}根不继承其他检出的基线`, () => {
      assert.equal(absent.report.harness.baselineSource, null)
      assert.equal(absent.report.harness.baseline, null)
      assert.equal(absent.report.harness.baselineComparison, 'NOT_COMPARED')
      assert.match(absent.stdout, /未比较/)
      assert.equal(absent.report.warns, 0)
    })
  }
  const local = runLint(validDir)
  ok('DPD-16 声明中的根使用配套基线，允许显式覆盖', () => {
    assert.equal(local.report.harness.baselineSource, 'harness_baseline')
    assert.equal(local.report.harness.baselineComparison, 'MATCH')
    const override = runLint(validDir, undefined, false, ['--harness-baseline', FAKE_VERSION])
    assert.equal(override.report.harness.baselineSource, '--harness-baseline')
    assert.equal(override.report.harness.baselineComparison, 'MISMATCH')
  })
  for (const available of [false, true]) {
    if (available) {
      write(path.join(missing, 'package.json'), '{"version":" "}')
      write(path.join(missing, 'apps', 'cli', 'lib', 'bin.js'), 'console.log("")')
    }
    const unknown = runLint(validDir, missing, false, ['--harness-baseline', FAKE_VERSION])
    ok(`DPD-16 ${available ? '版本为空' : '根不存在'}时保留未验证`, () => {
      assert.equal(unknown.report.harness.baselineComparison, 'NOT_VERIFIED')
      assertHasFinding(unknown.report, 'NOT_VERIFIED', '基线版本')
      assertNoFinding(unknown.report, 'WARN', '基线版本')
    })
  }
  write(path.join(harnessRoot, 'package.json'), JSON.stringify({ version: '1.0.0' }))
  const drift = runLint(validDir, harnessRoot, false, ['--harness-baseline', FAKE_VERSION])
  ok('DPD-16 官方门匹配仍独立告警清单漂移', () => {
    assert.equal(drift.report.harness.baselineComparison, 'MATCH')
    assertHasFinding(drift.report, 'WARN', '根 manifest 版本')
  })
  for (const flag of ['--harness-baseline', '--harness-baseline=', '--harness-root']) {
    const bad = rawRun([validDir, flag, '--json'])
    ok(`DPD-16 ${flag} 缺值不吞掉 --json`, () => {
      assert.equal(bad.status, 1)
      assert.equal(jsonLines(bad.stdout).length, 1)
      assert.ok(parseJson(jsonLines(bad.stdout)[0]).error.includes(flag.split('=')[0]))
    })
  }

  console.log(`\n自测通过：${passed} 项断言全部成立（夹具: ${workspace}）`)
} finally {
  rmSync(workspace, { recursive: true, force: true })
}

