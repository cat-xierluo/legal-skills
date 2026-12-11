#!/usr/bin/env python3
"""PDF 处理流水线状态：记录阶段事实，供 OCR 配置和验收报告复用。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StageResult:
    """一个流水线阶段的可序列化结果。"""

    name: str
    status: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "details": dict(self.details)}


@dataclass
class PipelineState:
    """一次 PDF 处理的可变状态。

    `working_input` 是当前阶段要处理的文件；`already_deskew` 表示前面已经
    做过内容流纠偏，OCR 阶段不应重复纠偏。
    """

    input_path: Path
    working_input: Path
    output_path: Path
    layer_profile: dict[str, Any] = field(default_factory=dict)
    preprocessed: bool = False
    stream_deskew_result: dict[str, Any] | None = None
    already_deskew: bool = False
    decrypted: bool = False
    stages: list[StageResult] = field(default_factory=list)

    @property
    def skip_ocr_deskew(self) -> bool:
        return self.preprocessed or self.already_deskew

    def record(self, name: str, status: str = "done", **details: Any) -> StageResult:
        result = StageResult(name=name, status=status, details=details)
        self.stages.append(result)
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_path": str(self.input_path),
            "working_input": str(self.working_input),
            "output_path": str(self.output_path),
            "layer_profile": dict(self.layer_profile),
            "preprocessed": self.preprocessed,
            "already_deskew": self.already_deskew,
            "decrypted": self.decrypted,
            "stages": [stage.to_dict() for stage in self.stages],
        }
