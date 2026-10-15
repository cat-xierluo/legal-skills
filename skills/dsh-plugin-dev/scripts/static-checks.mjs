/** Bounded, non-executing parsers. Unsupported syntax is evidence missing, never a guessed PASS. */

/** Node ESM conditions are active together; object key insertion order chooses the first match. */
export function resolveEsmExport(spec, depth = 0) {
  if (depth > 32) return { kind: 'unknown' }
  if (spec === null) return { kind: 'blocked' }
  if (typeof spec === 'string') {
    // PACKAGE_TARGET_RESOLVE only accepts package-local targets for package exports.
    const pathname = spec.split(/[?#]/)[0]
    let decoded
    try { decoded = decodeURIComponent(pathname) } catch { return { kind: 'invalid' } }
    if (!spec.startsWith('./') || /%2f|%5c/i.test(pathname)
      || decoded.split(/[\\/]/).slice(1).some(part => part === '..' || part.toLowerCase() === 'node_modules')) {
      return { kind: 'invalid' }
    }
    return { kind: 'path', path: spec }
  }
  if (Array.isArray(spec)) {
    if (spec.length === 0) return { kind: 'blocked' }
    let last = { kind: 'blocked' }
    for (const item of spec) {
      const value = resolveEsmExport(item, depth + 1)
      if (value.kind === 'path' || value.kind === 'unknown') return value
      if (value.kind !== 'unmatched') last = value
    }
    return last
  }
  if (spec !== null && typeof spec === 'object') {
    if (Object.keys(spec).some(key => /^(?:0|[1-9]\d*)$/.test(key) || key.startsWith('.'))) return { kind: 'invalid' }
    for (const [condition, target] of Object.entries(spec)) {
      // Activation depends on Node version/flags; never silently choose a later default.
      if (['node-addons', 'module-sync'].includes(condition)) return { kind: 'unknown' }
      if (!['node', 'import', 'default'].includes(condition)) continue
      const value = resolveEsmExport(target, depth + 1)
      if (value.kind !== 'unmatched') return value
    }
    return { kind: 'unmatched' }
  }
  return { kind: 'invalid' }
}

/** Tokenize enough JS to recognize literal const objects, without importing or evaluating a dictionary. */
function tokenizeLocale(source) {
  const tokens = []
  const unsupported = []
  for (let i = 0; i < source.length;) {
    const char = source[i]
    if (/\s/.test(char)) { i += 1; continue }
    if (source.startsWith('//', i)) {
      const end = source.indexOf('\n', i + 2)
      i = end < 0 ? source.length : end + 1
      continue
    }
    if (source.startsWith('/*', i)) {
      const end = source.indexOf('*/', i + 2)
      if (end < 0) unsupported.push('未闭合注释')
      i = end < 0 ? source.length : end + 2
      continue
    }
    if (char === '"' || char === "'") {
      const quote = char
      let value = ''
      let closed = false
      i += 1
      while (i < source.length) {
        const c = source[i++]
        if (c === quote) { closed = true; break }
        if (c === '\n' || c === '\r') { unsupported.push('字符串换行'); break }
        if (c !== '\\') { value += c; continue }
        const escaped = source[i++]
        const simple = { n: '\n', r: '\r', t: '\t', b: '\b', f: '\f', v: '\v', '0': '\0' }
        if (escaped === 'u' || escaped === 'x') {
          const length = escaped === 'u' ? 4 : 2
          const hex = source.slice(i, i + length)
          if (new RegExp(`^[0-9a-fA-F]{${length}}$`).test(hex)) {
            value += String.fromCharCode(parseInt(hex, 16)); i += length
          } else unsupported.push('不支持的字符串转义')
        } else if (escaped in simple) {
          value += simple[escaped]
          if (escaped === '0' && /\d/.test(source[i] ?? '')) unsupported.push('旧式八进制转义')
        } else if (/[1-9]/.test(escaped ?? '') || escaped === undefined) unsupported.push('不支持的字符串转义')
        else value += escaped
      }
      if (!closed) unsupported.push('未闭合字符串')
      tokens.push({ type: 'string', value })
      continue
    }
    if (char === '`') {
      // Templates with interpolation need expression parsing; conservatively decline the whole file.
      unsupported.push('模板字符串需人工核对')
      i += 1
      while (i < source.length) {
        if (source[i] === '\\') { i += 2; continue }
        if (source[i++] === '`') break
      }
      tokens.push({ type: 'unknown', value: '`' })
      continue
    }
    if (char === '/') unsupported.push('正则或除法表达式需人工核对')
    const identifier = /^[A-Za-z_$][\w$]*/.exec(source.slice(i))
    if (identifier !== null) {
      tokens.push({ type: 'id', value: identifier[0] }); i += identifier[0].length; continue
    }
    const number = /^\d+(?:\.\d+)?/.exec(source.slice(i))
    if (number !== null) {
      tokens.push({ type: 'number', value: number[0] }); i += number[0].length; continue
    }
    const value = source.startsWith('...', i) ? '...' : char
    tokens.push({ type: 'punct', value }); i += value.length
  }
  return { tokens, unsupported }
}

/** Resolve same-file literal const objects in source order, then collect complete leaf paths. */
export function parseDictPaths(source, constName) {
  const { tokens, unsupported } = tokenizeLocale(source)
  const declarations = new Map()
  const declarationNames = new Set()
  const literalRanges = []
  let depth = 0
  for (let i = 0; i < tokens.length - 2; i += 1) {
    const token = tokens[i]
    if (['{', '[', '('].includes(token.value) && token.type === 'punct') { depth += 1; continue }
    if (['}', ']', ')'].includes(token.value) && token.type === 'punct') { depth -= 1; continue }
    if (depth !== 0) continue
    if (tokens[i].type !== 'id' || tokens[i].value !== 'const' || tokens[i + 1].type !== 'id') continue
    const name = tokens[i + 1].value
    let next = i + 2
    if (tokens[next]?.value === ':') {
      while (next < tokens.length && !['=', ';'].includes(tokens[next].value)) next += 1
    }
    if (tokens[next]?.value !== '=') continue
    if (declarations.has(name)) unsupported.push(`同名 const ${name} 的作用域无法静态确定`)
    declarations.set(name, next + 1)
    declarationNames.add(i + 1)
  }
  if (!declarations.has(constName)) return undefined
  const resolved = new Map()
  const resolving = new Set()
  const leaf = Symbol('leaf')
  const resolve = (name) => {
    if (resolved.has(name)) return resolved.get(name)
    if (resolving.has(name)) throw new Error(`展开源 ${name} 循环引用`)
    if (!declarations.has(name)) throw new Error(`展开源 ${name} 不在同文件（import/运行时构造），键集不完整`)
    resolving.add(name)
    let cursor = declarations.get(name)
    const take = (value) => {
      if (tokens[cursor]?.value !== value) throw new Error(`词典 ${name} 存在不支持的表达式，期望 ${value}`)
      cursor += 1
    }
    const object = (depth = 0) => {
      if (depth > 64) throw new Error('词典嵌套过深')
      take('{')
      const result = new Map()
      while (tokens[cursor]?.value !== '}') {
        if (tokens[cursor] === undefined) throw new Error('对象未闭合')
        if (tokens[cursor].value === '...') {
          cursor += 1
          const spread = tokens[cursor++]
          if (spread?.type !== 'id') throw new Error('展开目标不可解析')
          if (![',', '}'].includes(tokens[cursor]?.value)) throw new Error('展开源为表达式，不可静态解析')
          // Spread copies properties at this level. Later properties replace earlier values entirely.
          for (const [key, value] of resolve(spread.value)) result.set(key, value)
        } else {
          const key = tokens[cursor++]
          if (!['id', 'string', 'number'].includes(key?.type)) throw new Error('计算键或不支持的键形态')
          if (key.value === '__proto__') throw new Error('__proto__ 对象原型语义需人工核对')
          take(':')
          let value
          if (tokens[cursor]?.value === '{') value = object(depth + 1)
          else {
            if (tokens[cursor]?.value === '-') cursor += 1
            const scalar = tokens[cursor++]
            if (!['string', 'number'].includes(scalar?.type)
              && !(scalar?.type === 'id' && ['true', 'false', 'null', 'undefined'].includes(scalar.value))) {
              throw new Error(`键 ${key.value} 的值不是静态对象或字面量`)
            }
            value = leaf
          }
          result.set(key.value, value)
        }
        if (tokens[cursor]?.value === ',') { cursor += 1; continue }
        if (tokens[cursor]?.value !== '}') throw new Error('属性值包含不可静态解析的表达式')
      }
      take('}')
      return result
    }
    const value = object()
    literalRanges.push([declarations.get(name), cursor])
    if (tokens[cursor]?.value === 'as' && tokens[cursor + 1]?.value === 'const') cursor += 2
    if (tokens[cursor] !== undefined && ![';', ',', 'export', 'const', 'let', 'function', 'type', 'interface', 'declare', 'import'].includes(tokens[cursor].value)) {
      throw new Error(`词典 ${name} 不是独立对象字面量（类型断言/后续表达式转人工）`)
    }
    resolving.delete(name)
    resolved.set(name, value)
    return value
  }
  const paths = new Set()
  try {
    const walk = (value, prefix = []) => {
      for (const [key, child] of value) {
        const segments = [...prefix, key]
        if (child instanceof Map && child.size > 0) walk(child, segments)
        else paths.add(JSON.stringify(segments))
      }
    }
    walk(resolve(constName))
    // const freezes the binding, not the object. Alias, mutation and runtime calls
    // outside the resolved literals require dataflow analysis, so decline them.
    for (let i = 0; i < tokens.length; i += 1) {
      if (tokens[i].type !== 'id' || !resolved.has(tokens[i].value) || declarationNames.has(i)) continue
      if (literalRanges.some(([start, end]) => i >= start && i < end)) continue
      unsupported.push(`词典或展开源 ${tokens[i].value} 在字面量之外被引用（可能修改/别名/运行时消费），需人工核对`)
      break
    }
  } catch (error) { unsupported.push(error.message) }
  return { paths, unsupported }
}

/** Show a path without conflating a literal dotted key with nested segments. */
export function displayDictPath(encoded) {
  return JSON.parse(encoded).map((segment, index) => /^[A-Za-z_$][\w$]*$/.test(segment)
    ? `${index > 0 ? '.' : ''}${segment}`
    : `[${JSON.stringify(segment)}]`).join('')
}

/** Parse only ordinary block YAML mappings/sequences/scalars. Flow, tags and aliases require review. */
export function parseSimplePatch(text) {
  const unsupported = []
  const invalid = []
  const names = new Set()
  const decline = (message) => { throw new Error(message) }
  const stripComment = (line) => {
    let quote
    for (let i = 0; i < line.length; i += 1) {
      const c = line[i]
      if (quote === '"' && c === '\\') { i += 1; continue }
      if (quote === "'" && c === "'" && line[i + 1] === "'") { i += 1; continue }
      if (c === quote) { quote = undefined; continue }
      if (quote === undefined && (c === '"' || c === "'")) quote = c
      if (quote === undefined && c === '#' && (i === 0 || /\s/.test(line[i - 1]))) return line.slice(0, i).trimEnd()
    }
    if (quote !== undefined) decline('多行或未闭合 YAML 字符串')
    return line.trimEnd()
  }
  const scalar = (value) => {
    if (value === '[]') return []
    if (value === '{}') return new Map()
    if (/^[\[\]{}&*!|>%@`]/.test(value) || value.includes(': ')) decline('flow/锚点/tag/块字符串或复杂 YAML 标量')
    if (value.startsWith('"')) {
      try { return JSON.parse(value) } catch { decline('不支持的 YAML 双引号转义') }
    }
    if (value.startsWith("'")) {
      if (!/^'(?:[^']|'')*'$/.test(value)) decline('不支持的 YAML 单引号字符串')
      return value.slice(1, -1).replace(/''/g, "'")
    }
    if (['null', 'Null', 'NULL', '~'].includes(value)) return null
    if (/^(?:true|false)$/i.test(value)) return value.toLowerCase() === 'true'
    if (/^-?\d+(?:\.\d+)?$/.test(value)) return Number(value)
    return value
  }
  try {
    const rows = []
    for (const raw of text.split(/\r?\n/)) {
      const line = stripComment(raw)
      if (!line.trim()) continue
      if (/^\s*\t/.test(line)) decline('制表符缩进不在简单 YAML 范围')
      const indent = /^ */.exec(line)[0].length
      const content = line.slice(indent)
      if (['---', '...'].includes(content)) decline('YAML 文档标记需人工核对')
      const inlineMap = /^-\s+([A-Za-z_][\w-]*:\s*.*)$/.exec(content)
      if (inlineMap !== null) {
        rows.push({ indent, text: '-' }, { indent: indent + 2, text: inlineMap[1] })
      } else rows.push({ indent, text: content })
    }
    if (rows.length === 0) return { names, unsupported, invalid: ['无有效声明行（仅注释/空行）'] }
    if (rows.length === 1 && rows[0].text === '[]') return { names, unsupported, invalid }
    if (!/^-($|\s)/.test(rows[0].text)) {
      if (/^[A-Za-z_][\w-]*:/.test(rows[0].text)) invalid.push('patch 必须是顶层 YAML 数组')
      else unsupported.push('顶层 YAML 形态不在简单解析范围')
      return { names, unsupported, invalid }
    }
    let cursor = 0
    const block = (indent, depth = 0) => {
      if (depth > 64) decline('YAML 嵌套过深')
      const sequence = /^-($|\s)/.test(rows[cursor].text)
      const result = sequence ? [] : new Map()
      while (cursor < rows.length && rows[cursor].indent === indent) {
        const row = rows[cursor++]
        let key
        let raw
        if (sequence) {
          if (!/^-($|\s)/.test(row.text)) decline('序列和映射混用')
          raw = row.text.slice(1).trim()
        } else {
          const pair = /^([A-Za-z_][\w-]*):(?:\s+(.*)|\s*)$/.exec(row.text)
          if (pair === null) decline('非简单 YAML 映射键')
          key = pair[1]; raw = pair[2] ?? ''
          if (result.has(key)) decline('重复 YAML 映射键')
        }
        const child = rows[cursor]
        let value
        if (raw !== '') value = scalar(raw)
        else if (child !== undefined && child.indent > indent) value = block(child.indent, depth + 1)
        else if (child !== undefined && child.indent === indent && !sequence && /^-($|\s)/.test(child.text)) {
          decline('无缩进序列值需人工核对')
        } else value = null
        if (sequence) result.push(value)
        else result.set(key, value)
        if (rows[cursor]?.indent > indent) decline('非简单缩进或标量后存在子块')
      }
      return result
    }
    const patches = block(rows[0].indent)
    if (cursor !== rows.length) decline('无法确定 YAML 层级')
    const collect = (rows) => {
      for (const row of rows) {
        if (!(row instanceof Map)) { invalid.push('insert 条目必须是 mapping'); continue }
        if (typeof row.get('id') !== 'string' || row.get('id').length === 0) {
          invalid.push('insert row id 必须是非空字符串'); continue
        }
        if (row.get('group') === true) {
          if (Array.isArray(row.get('config'))) collect(row.get('config'))
          else unsupported.push('group config 不是简单数组，需人工核对')
        } else if (typeof row.get('name') !== 'string' || row.get('name').length === 0) {
          invalid.push('insert row name 必须是非空字符串')
        } else names.add(row.get('name'))
      }
    }
    for (const patch of patches) {
      if (!(patch instanceof Map)) { invalid.push('patch 条目必须是 mapping'); continue }
      if (!patch.has('insert')) continue
      const insert = patch.get('insert')
      if (!Array.isArray(insert)) invalid.push('insert 必须是数组')
      else if (patch.has('id')) unsupported.push('按 id 定位的 insert 依赖外部 group，是否插入需人工核对')
      else collect(insert)
    }
  } catch (error) { unsupported.push(error.message) }
  return { names, unsupported, invalid }
}
