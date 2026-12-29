# 法律材料与证据处理专家套件

> [已发布 v0.2.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/suite-legal-material-evidence-0.2.1.zip)

把单个文件、法院文书、扫描件、PDF、图片、录音、视频和会议记录整理成可归档、可检索、可继续分析的数字化材料。

## 适用场景

- 收案后整理客户提交的单个文件、混合目录、压缩包或聊天导出件；
- 对扫描 PDF、图片证据、录音录像、法院短信和会议记录做结构化处理；
- 在进入案件分析或文书起草前，建立可追溯的材料底座。

## 不适用场景

- 不替代证据真实性、合法性、关联性判断；
- 不自动形成诉讼策略或法律结论；
- 不保证第三方 OCR、听写或法院链接服务始终可用。

## 包含的 Skills

| Skill | 在本套件中的作用 | 单独下载 |
| :--- | :--- | :--- |
| [legal-material-organizer](../../skills/legal-material-organizer/) | 作为所有新材料的第一入口，下载、清点、预处理、归类并回写路径映射；源码 v0.17.2 待发布 | [已发布 v0.17.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/legal-material-organizer-0.17.0.zip) |
| [legal-ocr](../../skills/legal-ocr/) | 统一路由 PDF、图片、Office 和网页内容识别；源码 v1.6.2 待发布 | [已发布 v1.6.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/legal-ocr-1.6.0.zip) |
| [pdf-processor](../../skills/pdf-processor/) | 拍照件规整、预处理、OCR 双层化、合并、页码和压缩 PDF；源码 v2.18.17 待发布 | [已发布 v2.18.8](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/pdf-processor-2.18.8.zip) |
| [pdf-organizer](../../skills/pdf-organizer/) | 建立页面索引并按内容拆分、合并和规范命名；源码 v0.6.2 待发布 | [已发布 v0.6.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/pdf-organizer-0.6.1.zip) |
| [video-screenshot](../../skills/video-screenshot/) | 从录屏或视频中筛选关键帧和证据线索；源码 v1.2.2 待发布 | [已发布 v1.2.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/video-screenshot-1.2.0.zip) |
| [local-asr](../../skills/local-asr/) | 本地语音识别转写音视频，保留时间戳与说话人；源码 v2.3.6 待发布 | [已发布 v2.3.5](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/local-asr-2.3.5.zip) |
| [transcription-corrector](../../skills/transcription-corrector/) | 纠正同音字、专有名词和 ASR 漂移；源码 v1.0.11 待发布 | [已发布 v1.0.9](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/transcription-corrector-1.0.9.zip) |
| [tingwu-asr](../../skills/tingwu-asr/) | 使用通义听悟完成云端长音视频转录；源码 v0.4.10 待发布 | [已发布 v0.4.8](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/tingwu-asr-0.4.8.zip) |
| [court-sms](../../skills/court-sms/) | 解析法院短信、下载文书并归档到案件目录；源码 v1.7.2 待发布 | [已发布 v1.6.2](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/court-sms-1.6.2.zip) |
| [dingtalk-minutes](../../skills/dingtalk-minutes/) | 读取钉钉 AI 听记摘要、逐字稿和待办；源码 v1.1.2 待发布 | [已发布 v1.1.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/dingtalk-minutes-1.1.1.zip) |

## 建议使用方式

1. 收到单个可读文件、混合目录、压缩包或聊天导出件时，先用 `legal-material-organizer` 接收、清点、编号并生成 manifest；已有案件目录结构优先；
2. 按它的处理任务获取或识别材料：`court-sms`、`dingtalk-minutes` 或转录 Skill 取得原始内容，`legal-ocr` 路由文档识别，必要时交给 `pdf-processor` 做双层化和预处理；
3. 用 `pdf-organizer` 建立页级索引、拆分和命名；
4. 视频类材料用 `video-screenshot` 提取关键帧，转录稿再用 `transcription-corrector` 纠错；
5. 处理结果回写 manifest 后，人工核对页码、时间戳、原件对应关系和识别错误，再交给分析类 Skill。

## 安装方法

1. 下载并解压完整套件 ZIP；
2. 阅读各成员 `SKILL.md` 的依赖和凭证说明；
3. 把解压目录中的 `skills/*` 复制到所用 Agent 的 Skills 根目录；
4. 重新加载 Agent，让各 Skill 按自己的 `description` 正常触发。

也可以只下载上表中的单个 Skill。仓库里的 `skills/` 是符号链接集合，Release ZIP 中会展开为真实目录。

## 人工复核与使用边界

OCR 和语音识别结果必须与原件抽样核对。涉及证据提交、期限、案号、当事人身份或保密材料时，应由承办律师确认；下载或转录外部材料前，应确保具有合法权限并遵循最小必要原则。

## 版本与许可证

当前套件版本为 `0.2.1`。套件本身不设独立许可证；各成员 Skill 按其目录内 `LICENSE.txt` 分别授权，下载或使用套件不改变成员原有许可条件。
