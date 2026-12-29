#!/usr/bin/env python3
"""
视频静默/静态片段检测与剪切工具。

检测视频中同时满足以下条件的片段：
  1. 音频静默（无声）
  2. 画面静止（连续帧几乎无变化）

将这类片段从原视频中剪切掉，输出：
  - 精剪版视频（去除了目标片段）
  - 被剪掉的片段汇总（方便复查）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from fractions import Fraction
from math import isfinite
from pathlib import Path

from hw_detect import (build_encode_args, detect_hardware, find_ffmpeg,
                       print_hardware_info, probe_bitrate, select_profile)


DEFAULT_MIN_DURATION = 120.0


@dataclass
class Segment:
    start: float  # seconds
    end: float    # seconds

    def duration(self) -> float:
        return self.end - self.start


def _meets_min_duration(start: float, end: float, minimum: float) -> bool:
    """按端点和下限各自的十进制表示精确比较，避免浮点差值在边界两侧舍入。"""
    if not (isfinite(start) and isfinite(end) and isfinite(minimum)):
        return end - start >= minimum
    return Fraction(str(end)) - Fraction(str(start)) >= Fraction(str(minimum))


def sec_to_time(sec: float) -> str:
    h = int(sec) // 3600
    m = (int(sec) % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:05.2f}"


def human_size(size_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


def run_cmd(cmd: list[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"命令失败: {' '.join(cmd[:5])}...")
        print(result.stderr[:300])
    return result.stdout


def get_duration(video_path: Path) -> float:
    try:
        out = run_cmd([
            find_ffmpeg("ffprobe") or "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json", str(video_path),
        ])
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return 0.0


def detect_silent_segments(
    video_path: Path, noise_db: float, min_duration: float
) -> list[Segment]:
    """Read silencedetect diagnostics; never bridge an audible interval."""
    detect_window = min(30.0, min_duration)
    if not isfinite(detect_window) or detect_window <= 0:
        raise ValueError("最短时长必须大于零")
    result = subprocess.run([
        find_ffmpeg("ffmpeg") or "ffmpeg", "-i", str(video_path),
        "-af", f"silencedetect=noise={noise_db}dB:d={detect_window}",
        "-f", "null", "-",
    ], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"静音检测失败（退出码 {result.returncode}）：{result.stderr[-500:]}")
    events = re.finditer(r"silence_(start|end):\s*(-?[\d.]+)", result.stderr)
    start = None
    segments = []
    for event in events:
        kind, value = event.group(1), float(event.group(2))
        if kind == "start":
            if start is not None:
                raise RuntimeError("静音检测结果存在未配对的起点")
            start = max(0.0, value)
        else:
            if start is None or value < start:
                raise RuntimeError("静音检测结果存在未配对的终点")
            if _meets_min_duration(start, value, min_duration):
                segments.append(Segment(start, value))
            start = None
    if start is not None:
        raise RuntimeError("静音检测结果缺少终点")
    return segments


def detect_static_segments(
    video_path: Path, threshold: float, min_duration: float
) -> list[Segment]:
    """
    一次性批量采样 + 直方图指纹比较检测画面静止片段。

    策略：用 ffmpeg fps 滤镜按固定间隔采样帧，
    将帧缩放到 4x4 像素后直接输出为裸 RGB 数据，
    在 Python 中计算相邻帧的指纹差异，
    连续多帧差异小 → 静态区间。
    """
    duration = get_duration(video_path)
    if duration <= 0:
        raise RuntimeError("无法获取视频时长，静态检测失败")

    sample_interval = 2.0  # 每隔 N 秒采一帧
    frame_size = 4 * 4 * 3  # 4x4 RGB

    # 用 fps 滤镜一次性下采样到 1/interval fps，输出裸 RGB
    cmd = [
        find_ffmpeg("ffmpeg") or "ffmpeg",
        "-i", str(video_path),
        "-vf", f"fps=1/{int(sample_interval)},scale=4:4",
        "-pix_fmt", "rgb24",
        "-f", "rawvideo",
        "-",
    ]
    result = subprocess.run(cmd, capture_output=True)

    if result.returncode != 0 or not result.stdout:
        raise RuntimeError("帧采样失败，静态检测失败")

    raw = result.stdout
    n_frames = len(raw) // frame_size

    if n_frames < 2:
        raise RuntimeError("采样帧数不足，静态检测失败")

    # 计算每帧的指纹：4 个 2x2 区域的 RGB 平均值（共 12 维）
    def fingerprint(data: bytes) -> tuple:
        r_avg = [0.0] * 4
        g_avg = [0.0] * 4
        b_avg = [0.0] * 4
        for i in range(16):
            idx = i * 3
            region = i // 4
            r_avg[region] += data[idx]
            g_avg[region] += data[idx + 1]
            b_avg[region] += data[idx + 2]
        return tuple(int(v / 4) for v in r_avg + g_avg + b_avg)

    # 提取所有帧指纹
    fingerprints: list[tuple[float, tuple]] = []
    for i in range(n_frames):
        frame_data = raw[i * frame_size:(i + 1) * frame_size]
        if len(frame_data) == frame_size:
            ts = i * sample_interval
            fingerprints.append((ts, fingerprint(frame_data)))

    if len(fingerprints) < 2:
        return []

    # 比较相邻帧：连续相似帧聚合为静态区间
    diff_threshold = int(threshold * 255)  # threshold 0~1 → 像素差阈值
    static_ranges: list[tuple[float, float]] = []

    i = 0
    while i < len(fingerprints) - 1:
        fp1 = fingerprints[i][1]
        j = i + 1
        while j < len(fingerprints):
            fp2 = fingerprints[j][1]
            diff = sum(abs(a - b) for a, b in zip(fp1, fp2))
            if diff <= diff_threshold:
                j += 1
            else:
                break
        # i 到 j-1 是连续的静态区间
        if j > i + 1:  # 至少2帧连续静态
            seg_start = fingerprints[i][0]
            seg_end = fingerprints[j - 1][0] + sample_interval
            static_ranges.append((seg_start, seg_end))
        i = j

    # 合并相邻区间（间距小于 sample_interval 的合并）
    merged: list[tuple[float, float]] = []
    for start, end in sorted(static_ranges):
        if merged and start <= merged[-1][1] + sample_interval:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    # 过滤时长太短的
    return [Segment(start, end) for start, end in merged
            if _meets_min_duration(start, end, min_duration)]


def _within_merge_gap(previous_end: float, next_start: float, gap: float) -> bool:
    """与最短时长一样，按十进制秒数比较间距，避免浮点加法改变合并边界。"""
    if not (isfinite(previous_end) and isfinite(next_start) and isfinite(gap)):
        return next_start <= previous_end + gap
    return Fraction(str(next_start)) - Fraction(str(previous_end)) <= Fraction(str(gap))


def merge_segments(segments: list[Segment], gap: float = 0.5) -> list[Segment]:
    """合并重叠或间距不超过 gap 秒的片段。"""
    if not segments:
        return []
    segments = sorted(segments, key=lambda s: s.start)
    merged = [segments[0]]
    for seg in segments[1:]:
        if _within_merge_gap(merged[-1].end, seg.start, gap):
            merged[-1].end = max(merged[-1].end, seg.end)
        else:
            merged.append(seg)
    return merged


def select_segments(
    silent: list[Segment], static: list[Segment], mode: str,
    min_duration: float = DEFAULT_MIN_DURATION,
) -> list[Segment]:
    """先按模式求候选，再对合并后的每个剪切区间检查最短时长。"""
    if mode == "both":
        candidates = []
        i = j = 0
        silent = sorted(silent, key=lambda s: s.start)
        static = sorted(static, key=lambda s: s.start)
        while i < len(silent) and j < len(static):
            a, b = silent[i], static[j]
            start, end = max(a.start, b.start), min(a.end, b.end)
            if end > start:
                candidates.append(Segment(start, end))
            if a.end < b.end:
                i += 1
            else:
                j += 1
    elif mode == "silence":
        candidates = silent
    elif mode == "static":
        candidates = static
    else:
        raise ValueError(f"未知检测模式: {mode}")
    return [s for s in merge_segments(candidates, gap=0 if mode in ("both", "silence") else 0.5)
            if _meets_min_duration(s.start, s.end, min_duration)]


def cut_segments(
    video_path: Path,
    segments: list[Segment],
    output_path: Path,
    encode_args: list[str],
    detach: bool = False,
) -> tuple[bool, str]:
    """同步剪切到暂存路径；后台任务由 start_background 启动完整流程。"""
    ffmpeg = find_ffmpeg("ffmpeg") or "ffmpeg"
    if detach:
        return False, "后台模式应由入口启动完整工作进程"
    if not segments:
        cmd = [ffmpeg, "-n", "-i", str(video_path)] + encode_args + [str(output_path)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            return False, f"编码失败（退出码 {result.returncode}），日志={_save_failure_log(video_path, result.stderr)}"
        return True, "无片段需剪切，已转码"

    duration = get_duration(video_path)

    # 构建保留区间（取静态片段的反面）
    segments_sorted = sorted(segments, key=lambda s: s.start)
    keep_segments: list[Segment] = []

    last_end = 0.0
    for seg in segments_sorted:
        if seg.start > last_end:
            keep_segments.append(Segment(last_end, seg.start))
        last_end = max(last_end, seg.end)
    if last_end < duration:
        keep_segments.append(Segment(last_end, duration))

    if not keep_segments:
        return False, "所有区间均被判定为待剪，已停止，请人工复核"

    # 用 concat 拼接保留区间
    seg_parts = "".join(
        f"[0:v]trim=start={s.start}:end={s.end},setpts=PTS-STARTPTS[v{i}];"
        f"[0:a]atrim=start={s.start}:end={s.end},asetpts=PTS-STARTPTS[a{i}];"
        for i, s in enumerate(keep_segments)
    )
    n = len(keep_segments)
    filter_complex = seg_parts + f"{''.join(f'[v{i}][a{i}]' for i in range(n))}concat=n={n}:v=1:a=1[outv][outa]"

    cmd = [
        ffmpeg, "-n", "-i", str(video_path),
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
    ] + encode_args + [str(output_path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        log_path = _save_failure_log(video_path, result.stderr)
        return False, f"编码失败（退出码 {result.returncode}），日志={log_path}"
    return True, "成功"


def _write_job_status(job_dir: Path, state: dict) -> None:
    temp = job_dir / "status.tmp"
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, job_dir / "status.json")


def start_background(argv: list[str]) -> dict:
    """Start an independent worker which owns encoding and final reporting."""
    job_dir = Path(tempfile.mkdtemp(prefix="video-trim-job-"))
    log = job_dir / "worker.log"
    _write_job_status(job_dir, {"status": "starting"})
    cmd = [sys.executable, str(Path(__file__).absolute()), *argv, "--_job-dir", str(job_dir)]
    try:
        with log.open("w", encoding="utf-8") as stream:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as exc:
        state = {"status": "start_failed", "exit_code": 1, "error": str(exc), "log": str(log)}
        _write_job_status(job_dir, state)
        return {**state, "job_dir": str(job_dir)}
    return {"status": "started", "pid": proc.pid, "log": str(log), "job_dir": str(job_dir)}


def _save_failure_log(video_path: Path, stderr: str) -> Path:
    """保存完整诊断；独占创建，避免覆盖其他任务日志。"""
    fd, name = tempfile.mkstemp(prefix=f"ffmpeg_{video_path.stem}_", suffix=".log")
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(stderr)
    return Path(name)


def save_removed_clips(
    video_path: Path,
    segments: list[Segment],
    output_dir: Path,
    encode_args: list[str],
) -> list[Path]:
    """把被剪掉的片段单独保存，供复查。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for i, seg in enumerate(segments):
        clip_path = output_dir / f"{video_path.stem}_cut_{i + 1}_{sec_to_time(seg.start).replace(':', '')}.mp4"
        cmd = [
            find_ffmpeg("ffmpeg") or "ffmpeg",
            "-n",
            "-i", str(video_path),
            "-ss", str(seg.start),
            "-t", str(seg.duration()),
        ] + encode_args + [str(clip_path)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not clip_path.is_file() or clip_path.stat().st_size == 0:
            raise RuntimeError(f"复查片段生成失败：{i + 1}，退出码 {result.returncode}")
        saved.append(clip_path)
    return saved


def fmt_segs(segs: list[Segment]) -> str:
    if not segs:
        return "无"
    parts = []
    for s in segs:
        parts.append(f"{sec_to_time(s.start)}～{sec_to_time(s.end)} ({s.duration():.1f}s)")
    return ", ".join(parts)


def main():
    parser = argparse.ArgumentParser(description="视频静默/静态片段检测与剪切")
    parser.add_argument("-i", "--input", help="输入视频文件路径")
    parser.add_argument("--job-status", help="读取后台任务目录中的状态")
    parser.add_argument("--_job-dir", help=argparse.SUPPRESS)
    parser.add_argument("--noise-db", type=float, default=-30.0, help="静默检测分贝阈值 (默认 -30dB)")
    parser.add_argument("--min-duration", type=float, default=DEFAULT_MIN_DURATION,
                        help="合并后的最短剪切时长（秒），默认 %(default)s 秒")
    parser.add_argument("--scene-threshold", type=float, default=0.05,
                        help="画面静止阈值 0~1，越小越严格 (默认 0.05，差异<5%%视为静止)")
    parser.add_argument("--crf", type=int, default=23, help="CRF 质量值 (默认 23)")
    parser.add_argument("--maxrate", default="2500k", help="最大码率限制 (默认 2500k)")
    parser.add_argument("--bufsize", default="2500k", help="VBV 缓冲区大小 (默认 2500k)")
    parser.add_argument("--audio-bitrate", default="96k", help="输出音频比特率 (默认 96k)")
    parser.add_argument("--preset", default="veryfast", help="编码预设 (默认 veryfast)")
    parser.add_argument("--mode", default="both", choices=["both", "silence", "static"],
                        help="检测模式: both=同时满足音静+画面静止, silence=仅静音(不考虑画面), static=仅画面静止(不考虑声音) (默认 both)")
    parser.add_argument("--output-suffix", default="_trimmed", help="输出文件后缀 (默认 _trimmed)")
    parser.add_argument("--cut-dir-name", default="_cuts", help="被剪片段存放目录名 (默认 _cuts)")
    parser.add_argument("--codec", default=None,
                        choices=["hevc_vt", "h264_vt", "x264", "x265", "x264_fast"],
                        help="编码器选择 (默认自动检测最优方案)")
    parser.add_argument("--detach", action="store_true",
                        help="剪切步骤启动 ffmpeg 后立即返回（脱离会话组），"
                             "父进程被杀也不影响编码，适合长视频")
    args = parser.parse_args()

    if args.job_status:
        try:
            state = json.loads((Path(args.job_status) / "status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"无法读取后台状态: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(state, ensure_ascii=False))
        return 1 if state.get("status") in ("failed", "start_failed") else 0
    if not args.input:
        parser.error("必须提供 --input 或 --job-status")
    if not isfinite(args.min_duration) or args.min_duration <= 0:
        parser.error("--min-duration 必须大于零")
    video_path = Path(args.input).resolve()
    if not video_path.exists():
        print(f"文件不存在: {video_path}")
        raise RuntimeError(f"文件不存在: {video_path}")

    if not find_ffmpeg("ffmpeg"):
        print("错误：未找到 ffmpeg，请先安装: brew install ffmpeg")
        raise RuntimeError("未找到 ffmpeg")

    # Detached worker runs the entire pipeline, not just FFmpeg.
    if args.detach and not args._job_dir:
        worker_args = [arg for arg in sys.argv[1:] if arg != "--detach"]
        result = start_background(worker_args)
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result["status"] == "start_failed" else 0

    # 硬件检测与编码配置（探测源码率，录屏/低码率源自动避开硬件路径）
    hw = detect_hardware()
    profile = select_profile(hw, user_codec=args.codec,
                             source_bitrate=probe_bitrate(video_path))
    encode_args = build_encode_args(
        profile,
        crf=args.crf if not profile["is_hardware"] else None,
        maxrate=args.maxrate if not profile["is_hardware"] else None,
        bufsize=args.bufsize if not profile["is_hardware"] else None,
        audio_bitrate=args.audio_bitrate,
        preset=args.preset if not profile["is_hardware"] else None,
    )
    print_hardware_info(hw, profile)
    print()

    print(f"正在分析: {video_path.name}")
    print(f"  静默阈值: {args.noise_db}dB | 画面静止阈值: {args.scene_threshold} | "
          f"最短片段: {args.min_duration}s | 模式: {args.mode}")

    # 1. 检测静音片段
    print("\n[1/3] 检测音频静默片段...")
    silent_segs = detect_silent_segments(video_path, args.noise_db, args.min_duration) if args.mode != "static" else []
    print(f"  找到 {len(silent_segs)} 个静音片段")

    # 2. 检测画面静止片段
    print("\n[2/3] 检测画面静止片段（批量采样中...）...")
    static_segs = detect_static_segments(video_path, args.scene_threshold, args.min_duration) if args.mode != "silence" else []
    print(f"  找到 {len(static_segs)} 个静止片段")

    # 3. 按最终剪切区间复核时长，避免长区间之间的短交集被剪掉。
    target_segs = select_segments(silent_segs, static_segs, args.mode, args.min_duration)
    print(f"\n[3/3] 筛选剪切片段（模式: {args.mode}）")
    total_removed = sum(s.duration() for s in target_segs)
    print(f"  合并后片段数: {len(target_segs)}, 总时长: {total_removed:.1f}s")

    # Refuse paths that could target the source. Choose a new output and stage
    # all encoding in an owned temporary directory before publishing.
    if not args.output_suffix or any(c in args.output_suffix for c in ("/", "\\")):
        raise ValueError("输出后缀不得为空或包含路径分隔符")
    if not args.cut_dir_name or any(c in args.cut_dir_name for c in ("/", "\\")):
        raise ValueError("片段目录后缀不得为空或包含路径分隔符")
    stem = video_path.stem
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        output_path = video_path.parent / f"{stem}{args.output_suffix}{suffix}.mp4"
        cut_dir = video_path.parent / f"{stem}{args.cut_dir_name}{suffix}"
        report_path = (cut_dir / "_report.json" if target_segs else
                       video_path.parent / f"{stem}_no_cuts_report{suffix}.json")
        if output_path == video_path:
            raise ValueError("输出路径与输入相同")
        if not output_path.exists() and not output_path.is_symlink() and not cut_dir.exists() and not cut_dir.is_symlink() and not report_path.exists() and not report_path.is_symlink():
            break
        index += 1

    with tempfile.TemporaryDirectory(prefix=".video-trim-", dir=video_path.parent) as tmp:
        staged = Path(tmp) / "output.mp4"
        ok, msg = cut_segments(video_path, target_segs, staged, encode_args)
        if not ok:
            raise RuntimeError(f"剪切失败: {msg}")
        if not staged.is_file() or staged.stat().st_size == 0:
            raise RuntimeError("编码未生成有效输出文件")
        staged_clips = Path(tmp) / "clips"
        if target_segs:
            saved = save_removed_clips(video_path, target_segs, staged_clips, encode_args)
            if len(saved) != len(target_segs):
                raise RuntimeError("复查片段不完整")
        original_size = video_path.stat().st_size
        trimmed_size = staged.stat().st_size
        report = {
            "original": str(video_path), "trimmed": str(output_path),
            "removed_segments": [{"start": seg.start, "end": seg.end, "duration": seg.duration()} for seg in target_segs],
            "removed_summary": fmt_segs(target_segs), "original_size": original_size,
            "trimmed_size": trimmed_size,
        }
        staged_report = Path(tmp) / "report.json"
        staged_report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        if target_segs:
            cut_dir.mkdir()  # exclusive: no overwrite of an existing review directory
            for clip in saved:
                os.link(clip, cut_dir / clip.name)
        os.link(staged, output_path)  # atomic, fails instead of overwriting
        os.link(staged_report, report_path)

    print(f"精剪完成: {output_path}")
    print(f"报告已保存: {report_path}")
    return {"output": str(output_path), "report": str(report_path),
            "clips_dir": str(cut_dir) if target_segs else None}


def execute_worker(job_dir: Path, worker=main) -> int:
    """Persist final status after the entire pipeline has exited."""
    log = str(job_dir / "worker.log")
    _write_job_status(job_dir, {"status": "running", "pid": os.getpid(), "log": log})
    try:
        result = worker()
        code = result if isinstance(result, int) else 0
        state = {"status": "completed" if code == 0 else "failed", "exit_code": code,
                 "pid": os.getpid(), "log": log}
        if isinstance(result, dict):
            state.update(result)
    except BaseException as exc:
        code = 1
        print(f"处理失败: {exc}", file=sys.stderr)
        state = {"status": "failed", "exit_code": code, "pid": os.getpid(),
                 "error": str(exc), "log": log}
    _write_job_status(job_dir, state)
    return code


if __name__ == "__main__":
    if "--_job-dir" in sys.argv:
        pos = sys.argv.index("--_job-dir")
        sys.exit(execute_worker(Path(sys.argv[pos + 1])))
    try:
        result = main()
        sys.exit(result if isinstance(result, int) else 0)
    except Exception as exc:
        print(f"处理失败: {exc}", file=sys.stderr)
        sys.exit(1)
