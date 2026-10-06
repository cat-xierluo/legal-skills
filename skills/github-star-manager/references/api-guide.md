# GitHub API 使用指南

本文档说明 github-star-manager 中使用的 GitHub API 端点。

## 基础信息

### API 基础 URL
```
https://api.github.com/
```

### 认证方式
```
Authorization: token GITHUB_PAT
```

## 使用的 API 端点

### 1. 获取用户 Star 的仓库
```
GET /users/{username}/starred
参数：per_page（默认 100，最大 100）
```

### 2. 获取仓库 README
```
GET /repos/{owner}/{repo}/readme
返回：JSON 包含 download_url
```

### 3. 获取最新 Release
```
GET /repos/{owner}/{repo}/releases/latest
返回：完整的 Release 信息
```

### 4. 获取仓库详情
```
GET /repos/{owner}/{repo}
返回：stargazers_count, forks_count, open_issues_count, language, topics 等
```

### 5. 获取 Commits
```
GET /repos/{owner}/{repo}/commits
参数：per_page, sha（分支）
```

## 使用限制

| 限制 | 无 Token | 有 Token |
|------|------------|------------|
| 请求频率 | 60 次/小时 | 5000 次/小时 |
| 单页结果数 | 最大 100 | 最大 100 |

## 搜索限定符

Search API 的 `q` 参数支持丰富的限定符，是「用户记不清完整路径，只给了关键词+日期附近+用户名片段」这类模糊回忆场景的强信号。常用限定符：

| 限定符 | 用法 | 场景 |
|---|---|---|
| `created:` | `created:YYYY-MM-DD..YYYY-MM-DD` | 时间窗收窄——最关键，新发布小项目唯一救命稻草 |
| `pushed:` | `pushed:YYYY-MM-DD..YYYY-MM-DD` | 最近活跃时间窗 |
| `language:` | `language:python` | 已知技术栈 |
| `stars:` | `stars:>100`<br>`stars:10..50` | 排除冷门或过滤高星 |
| `user:` / `org:` | `user:foo` `org:bar` | 锁定所有者 |
| `topic:` | `topic:machine-learning` | 按标签 |
| `in:` | `in:name,description,readme` | 限定搜索字段 |

**调用模式**：把限定符直接拼进 `q`，空格分隔，特殊字符 URL-encode。

```bash
# 模糊回忆「8 月 24 日左右发布的、含 skent 的 ASCII 模拟器」
gh api "search/repositories?q=ascii+simulation+art+console+created:2026-08-23..2026-08-25&sort=updated&order=desc&per_page=30"
```

**关键决策**：当用户给出的日期精度到日，且关键词已在站内（如 `author:SkentSun + ascii`），稳定优先。
**Pitfall**：`web_extract` 无法访问 `github.com`（会报错 `Blocked: URL targets a private or internal network address`），需要 README/页面内容时只能走 API（`/repos/{owner}/{repo}/readme` 返回 base64）或浏览器。

## 最佳实践

1. **缓存策略**：优先使用本地快照，减少 API 调用
2. **错误处理**：遇到 403/429 等待后重试
3. **增量更新**：只请求有变化的数据
