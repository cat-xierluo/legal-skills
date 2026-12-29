---
name: video-compressor
description: 视频压缩与静默片段剪切工具。使用 FFmpeg CRF 模式压缩视频，适配屏幕录制/课件场景；支持检测并去除静默静止片段。自动检测硬件与源码率并选择最优编码方案（高码率源走 VideoToolbox 硬件加速，低码率录屏自动改用 x264 CRF 自适应编码）。本技能应在用户需要压缩视频、减小视频大小、去除视频空档时使用。不要用于：视频剪辑、音频提取、格式转换。
author: 杨卫薪律师（微信ywxlaw）
homepage: https://github.com/cat-xierluo/legal-skills
version: "1.5.6"
license: MIT
---

# video-compressor — 视频压缩工具

使用 FFmpeg 将视频文件压缩为低比特率 MP4，减小文件体积的同时保留清晰的音频。自动检测硬件并选择最优编码方案（高码率源在 Apple Silicon 走 VideoToolbox 硬件加速，低码率录屏自动走 x264 CRF 自适应编码）。

## 适用场景

- 视频文件过大，只需保留音频信息，视频画面作为辅助参考
- 批量压缩目录下多个视频文件
- 降低视频比特率以节省存储空间
- 去除视频中间的静默静止片段（如休息时间、黑屏、无声空档），同时保留被剪片段供复查

## 功能模式

本技能支持两种工作模式：

### 模式一：压缩（默认）

将视频压缩为低比特率 MP4，减小文件体积。

### 模式二：静默/静止片段剪切

检测并去除视频中**同时满足**以下条件的片段：
1. **音频静默**（无声）
2. **画面静止**（连续帧几乎无变化，如休息时无操作、黑屏）

适用于：课程录制中途休息、会议室无人时的静默等待等无效内容。

## 默认工作流（压缩模式）

### 1. 确认输入

确认用户提供的文件路径或目录路径。支持以下视频格式：

`.mp4` `.mov` `.avi` `.mkv` `.webm` `.flv` `.wmv` `.ts`

### 2. 确认参数

默认配置（大多数场景无需调整）：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| CRF 质量值 | 23 | 自适应质量，越小质量越高（仅软件编码） |
| 最大码率 | 2500k | VBV 码率上限 |
| 音频比特率 | 96k | AAC 语音音质 |
| 编码预设 | veryfast | 速度与压缩比平衡（仅软件编码） |
| 编码器 | 自动检测 | 高码率源在 Apple Silicon 走 HEVC VT，低码率录屏自动走 x264 CRF |
| VT 质量值 | 65 | VideoToolbox `-q:v`（0-100，越大越清晰/越大；仅硬件编码，用 `--vt-quality` 调整） |
| 并发线程 | 自动 | VideoToolbox 默认 1（共享硬件编码器，多并发反而慢），软件编码默认 ≤8 |
| 输出命名 | `_compressed` 后缀 | 后缀，或 `--name-pattern '{date} {stem}'` 模板 |

详细配置说明见 `references/config.md`。

### 3. 执行压缩

```bash
# 单个文件
python3 scripts/compress.py -i <文件路径>

# 多个文件（并发压缩）
python3 scripts/compress.py -i <文件1> <文件2> <文件3>

# 整个目录
python3 scripts/compress.py -i <目录路径>

# 混合：文件 + 目录
python3 scripts/compress.py -i <文件1> <目录路径> <文件2>
```

指定自定义参数：

```bash
python3 scripts/compress.py -i <文件1> <文件2> --crf 28 -a 64k --preset medium -j 2
```

### 4. 输出报告

压缩完成后输出每个文件的结果：

```text
文件名                    原始大小    压缩后大小   压缩比
video1.mp4                120.5 MB    28.3 MB     76.5%
─────────────────────────────────────────────────
合计                       205.7 MB    47.4 MB     77.0%
```

## 静默/静止片段剪切工作流

### 何时使用

当用户提到以下场景时使用此模式：
- 视频中间有休息时间，需要剪掉
- 视频有长时间静止/无声的片段
- 去除录制中的空档、静默、黑屏

### 1. 执行剪切

```bash
python3 scripts/trim_silences.py -i <视频文件路径>
```

默认使用 `both` 模式，先取静音和静止区间的交集。含静音条件的模式只合并重叠或相接的区间，保留任何可检测到的有声间隙；仅画面静止模式可合并间距不超过 0.5 秒的候选区间。最终按最短时长筛选（默认 120 秒）。两段各 130 秒但仅重叠 5 秒时，默认保留该重叠段。

指定自定义参数：

```bash
# 仅检测静音片段（不考虑画面是否静止）
python3 scripts/trim_silences.py -i <路径> --mode silence

# 仅检测画面静止片段（不考虑是否有声音）
python3 scripts/trim_silences.py -i <路径> --mode static

# 提高静音判定要求，同时将最短剪切时长缩短到 5 秒
python3 scripts/trim_silences.py -i <路径> --noise-db -40 --min-duration 5
```

### 模式选择建议

| 视频类型 | 推荐模式 | 说明 |
|----------|---------|------|
| 课程录制休息时 | `both` | 取静音与静止的共同区间，合并后按最短时长筛选 |
| 会议无人时段 | `both` 或 `static` | 若全程有空调白噪声用 `both` |
| 比赛/电影解说（全程有声音） | `static` | 仅剪画面静止部分 |
| 监控录像（画面固定） | `static` | 几乎不需要音频 |

### 2. 理解输出

剪切完成后，输出：

| 文件 | 说明 |
|------|------|
| `原文件名_trimmed.mp4` | 精剪版（去除了目标片段） |
| `原文件名_cuts/` | 存放被剪片段的目录 |
| `原文件名_cuts/_report.json` | 被剪片段的时间戳报告 |

被剪片段目录中，每个片段保存为一个独立的 MP4 文件，方便复查。已有输出不会被覆盖，重名时自动编号。静音或静态检测失败会停止处理并返回非零。

### 3. 参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--noise-db` | -30 | 静默检测分贝阈值，越小越严格 |
| `--scene-threshold` | 0.05 | 画面静止阈值 0~1，越小越严格（轻微页面变化可接受） |
| `--min-duration` | 120 | 最短时长（秒）。三种模式在检测阶段和最终合并后都按十进制秒数比较，时长大于或等于下限的区间才入选 |
| `--mode` | both | 检测模式：both=同时静音+静止，silence=仅静音，static=仅画面静止 |
| `--crf` | 23 | CRF 质量值 |
| `--maxrate` | 2500k | 最大码率限制 |
| `--bufsize` | 2500k | VBV 缓冲区大小 |
| `--audio-bitrate` | 96k | 输出音频比特率 |
| `--preset` | veryfast | 编码预设 |
| `--codec` | 自动检测 | 编码器选择（hevc_vt / h264_vt / x264 / x265 / x264_fast） |

## 硬件加速

本工具自动检测系统硬件并选择最优编码方案：

| 平台 | 编码器 | 速度提升（实测） | 输出格式 | 说明 |
|------|--------|------------------|----------|------|
| Apple Silicon (M1/M2/M3/M4) | hevc_videotoolbox | 因机型散热条件差异极大，**须以实际探测为准**（见下方实测备注） | HEVC/H.265 | 自动使用硬件编码 |
| Apple Silicon (备用) | h264_videotoolbox | 同上 | H.264 | HEVC 不可用时的回退 |
| 其他平台 | libx264 | 1x 实时 | H.264 | 标准软件编码 |

> **实测参考（本机 Apple M1 Max，10 核 / 64 GB，ffmpeg 9.0.2，2026-11 复测）：**
> - x264 veryfast CRF23 软编：速度**与画面动态强相关**——静态录屏段可达 **~19× 实时**，运动较多的整片约 **3× 实时**（56 分钟成片实测 18 分钟编完）。测速请用 60 秒采样实拍，不要套用固定倍数。
> - `preset` 升降档（ultrafast ↔ veryfast）对 x264 速度影响小，但 ultrafast 体积约大 2.5 倍，不值得为提速降 preset。
> - `-hwaccel videotoolbox` **硬件解码在本机可用但更慢**（30s 段 9.7s vs 软解 6.7s），H.264 软解已足够快，不要加硬解。
> - `-threads 15` 与默认无差别（x264 默认已开满帧级线程），瓶颈在解码与单线程段，加线程无效。
> - VideoToolbox 的 `-q:v` 一旦与 `-b:v`/`-maxrate`/`-bufsize` 同时出现，会被拖入 ABR、质量档失效（实测 q40 与 q65 输出完全相同）；v1.5.3 起脚本**只给 `-q:v`**。

> 速度提示：上述数值为实际测试参考范围，实际速度受分辨率、帧率、画质参数、系统负载影响。**并发吞吐测试必须校验每个子进程的 rc**（return code）；进程秒退会留下"高速"的假象，必须在运行时检查实际输出文件大小和编码耗时。录屏/课件源码率特征为 ≤3Mbps，压缩前先 `ffprobe -v error -show_entries format=bit_rate -of csv=p=0 <file>` 确认。

> 录屏/课件源码率陷阱（v1.5.0 自动化，v1.5.3 修正硬件参数）：压缩前先 `ffprobe` 查源文件 `bit_rate`。源总码率 ≤3 Mbps（录屏/课件特征）时脚本自动选用 x264 CRF 自适应编码并打印提示；高码率源在 Apple Silicon 走硬件路径。硬件路径**不再写死 `-b:v 2000k`**——v1.5.3 起只用 `-q:v`（`--vt-quality` 0-100），对低码率源强制 `--codec hevc_vt` 也能真正压缩。实测同一录屏：x264 CRF23 压到 83%（12.7 MB/18s），硬件 q30 仅压到 65%（27.7 MB/57s），故低码率录屏仍应以 x264 为主。手动估算可用 60 秒采样：`ffmpeg -ss <中段> -t 60 -i 输入 -c:v libx264 -crf 23 ...` 看采样大小推算全片。

启动时自动打印检测结果，如：
```
硬件检测: Apple Silicon (10 核 / 64 GB)
编码器: HEVC VideoToolbox (硬件加速) — 实际 1080p60 约 2-5x 实时
FFmpeg: 9.0 (VideoToolbox 支持: H.264 + HEVC)
```

手动指定编码器：
```bash
python3 scripts/compress.py -i <路径> --codec hevc_vt   # 强制 HEVC 硬件编码（质量默认 65）
python3 scripts/compress.py -i <路径> --codec hevc_vt --vt-quality 40   # 硬件编码压更狠（文件更小）
python3 scripts/compress.py -i <路径> --codec h264_vt   # 强制 H.264 硬件编码
python3 scripts/compress.py -i <路径> --codec x264      # 强制软件编码
python3 scripts/compress.py -i <路径> --codec x265      # 软件 HEVC 编码（高压缩）
```

可选编码器：`hevc_vt` `h264_vt` `x264` `x265` `x264_fast`

输出命名：默认 `原名_compressed.mp4`；`--name-pattern '{date} {stem}'` 可产出 `YYMMDD 原名.mp4`（`{date}`=当天 YYMMDD），已存在同名输出仍自动序号递增。

### 剪切任务的后台状态

`trim_silences.py -i <视频> --detach` 启动完整后台工作进程，返回任务目录、PID 与日志。用 `python3 scripts/trim_silences.py --job-status <任务目录>` 查询；`starting`、`running` 表示未完成，`completed` 包含输出与报告路径，`failed` 或 `start_failed` 返回非零并记录错误。编码和复查片段均成功后才会报告完成；进程意外中断时状态可能停留在 `running`，需结合 PID 与日志核查，不自动重试。

## 长视频与 detach 模式

对超过 30 分钟的视频，建议加 `--detach` 启动：

```bash
python3 scripts/compress.py -i <长视频.mp4> --codec hevc_vt --detach
```

`--detach` 行为：
- 脚本启动 ffmpeg 后立即返回 PID，不等待完成
- ffmpeg 进程脱离脚本会话组（`start_new_session`），脚本被杀不影响编码
- 日志写入 `/tmp/ffmpeg_<视频名>_<时间戳>.log`，可用 `tail -f` 跟踪

## 故障排查

### ffmpeg 二进制启动崩溃（dyld Library not loaded）

**症状**：脚本启动后立即报"dyld Symbol not found"或"Library not loaded"。

**原因**：典型场景是 `brew upgrade` 升级某个依赖库（如 x265）后，ffmpeg 未重新链接；ffmpeg 二进制仍在引用旧版本符号。

**修复**：
```bash
brew upgrade ffmpeg        # 让 ffmpeg 重新链接到新依赖
# 或
brew reinstall ffmpeg      # 完全重装
```

新版脚本会在启动时主动检测 ffmpeg 健全性，崩溃时立即输出诊断和修复命令，不再静默 fallback。

### 完整 stderr 日志

失败时完整 ffmpeg 日志保存在 `/tmp/ffmpeg_<视频名>_<时间戳>.log`，不再被截断丢失关键诊断信息。

## 硬约束

- **不覆盖原文件**：输出文件始终添加后缀
- **不静默覆盖旧输出**：输出文件已存在时自动改用 `_compressed_2` 等序号递增，`--overwrite` 才允许覆盖
- **输出到同目录**：精剪版和被剪片段目录都与原文件在同一目录
- **保留音频质量**：音频使用 AAC 编码，默认 96k
- **固定 MP4 输出**：所有输出文件均为 MP4 格式（硬件编码 HEVC/H.264 + AAC，软件编码 x264 + AAC）
- **长视频一律 `--detach`**：预期超过几分钟的编码必须加 `--detach`。压缩和剪切分别使用各自的后台流程；剪切须查询任务状态，不能把启动当完成。

## 依赖

| 依赖 | 版本要求 | 安装方式 |
|------|----------|----------|
| `ffmpeg` | ≥ 5.0（推荐 ≥ 7.0 for VideoToolbox `-q:v`） | `brew install ffmpeg` |
| `Python` | ≥ 3.9（脚本已兼容系统自带 python3） | 系统自带或 `brew install python` |

## 与其他技能配合

- 可与 `universal-media-downloader` 配合：下载视频后压缩节省空间
- 可与 `local-asr` / `tingwu-asr` 配合：压缩后再转录，减少文件传输时间
