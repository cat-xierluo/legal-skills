#!/usr/bin/env python3
"""
Google Patents 平台模块

使用 patent-downloader SDK 从 Google Patents 下载中国专利 PDF。
优势：免费、免登录、无验证码、有现成 SDK。

专利号格式说明：
- 公告号（推荐）：CN223081266U、CN118198150A、CN118198150B
- 申请号（自动转换）：202421964517.8 → 通过 PatentGuru 查公告号

申请号结构（2003年后13位数字）：
  第1-4位 = 申请年份
  第5位 = 专利类型（1=发明, 2=实用新型, 3=外观设计, 8=PCT发明, 9=PCT实用新型）
  第6-12位 = 序列号
  第13位（小数点后）= 校验位

依赖：
  pip install patent-downloader
"""

import os
import re
import sys
from tempfile import TemporaryDirectory
from typing import Optional, List, Tuple


# ── 申请号 → 公告号转换 ──────────────────────────────────────────

def parse_application_number(patent_number: str) -> Optional[dict]:
    """
    解析中国专利申请号。

    格式：YYYYTXXXXXXX.C （2003年后）
      YYYY = 年份
      T = 类型（1=发明, 2=实用新型, 3=外观设计）
      XXXXXXX = 序列号
      C = 校验位

    返回解析结果字典，或 None（如果不是申请号格式）。
    """
    cleaned = patent_number.replace(".", "").replace("-", "").strip()
    if not cleaned.isdigit():
        return None
    if len(cleaned) not in (12, 13):
        return None

    year_str = cleaned[:4]
    type_str = cleaned[4]
    serial_str = cleaned[5:12]
    check_digit = cleaned[12] if len(cleaned) == 13 else "?"

    type_map = {"1": "发明", "2": "实用新型", "3": "外观设计",
                "8": "PCT发明", "9": "PCT实用新型"}

    return {
        "year": year_str,
        "type_code": type_str,
        "type_name": type_map.get(type_str, "未知"),
        "serial": serial_str,
        "check_digit": check_digit,
    }


def is_application_number(patent_number: str) -> bool:
    """判断是否为申请号格式（13位数字或带校验位）"""
    return parse_application_number(patent_number) is not None


APP_LOOKUP_TIPS = """
📋 申请号 → 公告号 查询方法：
   方法1: 浏览器打开 https://www.patentguru.com/cn/search?q={num}
   方法2: 用度衍专利 (uyanip) 或其他平台查公告号
   方法3: 确认专利类型后，公告号格式为 CNXXXXXXXU/A/B/S（7-9位数字+字母）

   示例：申请号 202421964517.8 → 公告号 CN223081266U
"""


def to_publication_format(patent_number: str) -> str:
    """
    标准化专利号格式供 Google Patents 使用。

    - 公告号 CN223081266U → 保持原样
    - 纯公告号 223081266U → 加 CN 前缀
    - 申请号 202421964517.8 → 保持原样，后续自动查公告号
    """
    cleaned = patent_number.strip()

    # 如果已经是 CN 开头
    if cleaned.upper().startswith("CN"):
        return cleaned

    # 申请号格式 → 保持原样（后续自动查公告号）
    if is_application_number(cleaned):
        return cleaned

    # 其他 → 加 CN 前缀
    return f"CN{cleaned}"


# ── 专利信息下载（带自动公告号查询）─────────────────────────────

def _get_downloader():
    """获取 patent-downloader 实例"""
    try:
        from patent_downloader import PatentDownloader
        return PatentDownloader()
    except ImportError:
        print("❌ Google Patents 查询和下载需要 patent-downloader。", file=sys.stderr)
        print("   请在当前 Python 环境执行: python3 -m pip install patent-downloader", file=sys.stderr)
        return None


def _try_fetch(patent_number: str, downloader) -> Tuple[bool, Optional[str]]:
    """
    尝试用公告号获取专利信息。

    返回: (是否成功, 修正后的公告号)
    """
    # 直接尝试
    try:
        info = downloader.get_patent_info(patent_number)
        if info:
            return True, patent_number
    except Exception:
        pass

    # 如果是申请号，直接提示查公告号
    if is_application_number(patent_number):
        parsed = parse_application_number(patent_number)
        print(f"ℹ️  输入的是申请号（{parsed['year']}年{parsed['type_name']}），")
        print(f"   Google Patents 需要用公告号检索，申请号无法直接查询。")

    return False, None


# ── 友好的失败提示 ────────────────────────────────────────

# 公告号 → 类型代码后缀
# A = 发明专利, B = 发明授权, U = 实用新型, S = 外观设计
_TYPE_HINT_BY_SUFFIX = {
    "A": "发明专利",
    "B": "发明授权（实质审查后的发明）",
    "U": "实用新型",
    "S": "外观设计",
}

_DESIGN_COVERAGE_NOTE = """
⚠️  Google Patents 对外观设计专利覆盖率较低（海外平台对中国外观设计收录不全）。
   如果该专利确实很重要，建议：
     1. 度衍专利账号：python cli.py uyanip {num} -m browser（需 PATENT_UYANIP_USERNAME/PASSWORD）
     2. 或浏览器直接访问 http://epub.cnipa.gov.cn/ 检索下载 PDF（无需账号）"""


def _type_hint_from_pub(publication_number: str) -> Optional[str]:
    """从公告号后缀字母推断类型，用于未收录时的针对性提示。"""
    upper = publication_number.upper().strip()
    if not upper.startswith("CN"):
        return None
    last = upper[-1]
    return _TYPE_HINT_BY_SUFFIX.get(last)


def _invention_coverage_note(patent_number: str) -> str:
    """对发明/实用新型公告号未收录时的兜底提示。"""
    return (
        "\nℹ️  Google Patents 理论上覆盖中国发明/实用新型专利，但仍有少数未收录的特例。"
        "\n   可能原因：公告号拼写错误、专利处于保密期、或该专利实际已撤回。"
        "\n   建议核对公告号后重试，或尝试度衍账号通道。"
    )


def _print_not_found_hint(patent_number: str) -> None:
    """公告号未收录时的差异化提示：根据输入是申请号/公告号、专利类型给出不同的下步建议。"""
    parsed_app = parse_application_number(patent_number)

    # 情况 A：用户给的是申请号，告知先查公告号
    if parsed_app is not None:
        print(APP_LOOKUP_TIPS.format(num=patent_number))
        print(f"❌ 未找到该专利（输入是申请号，未自动转换为公告号）")
        print(f"   解析：{parsed_app['year']}年 {parsed_app['type_name']} 专利")
        print(f"   💡 下一步：")
        print(f"     1. 用 PATENTGURU/度衍等查公告号（参考上方 APP_LOOKUP_TIPS）")
        print(f"     2. 再用 python cli.py google <公告号> 下载")
        return

    # 情况 B：用户给的是公告号未收录 → 根据类型给出针对性提示
    type_hint = _type_hint_from_pub(patent_number)
    print(f"❌ 未找到专利：{patent_number}")
    if type_hint == "外观设计":
        print(_DESIGN_COVERAGE_NOTE.format(num=patent_number).rstrip())
    elif type_hint in ("发明专利", "发明授权（实质审查后的发明）", "实用新型"):
        print(_invention_coverage_note(patent_number).rstrip())
    else:
        # 未知类型（如缺后缀字母或已删除原公告号）给通用兜底
        print(f"   ℹ️  请核对公告号拼写（正确格式：CN + 7-9 位数字 + 字母后缀，如 CN223081266U）")


def download_patent(
    patent_number: str,
    output_dir: str = ".",
) -> Optional[str]:
    """
    从 Google Patents 下载专利 PDF。

    自动处理：
    - 公告号 → 直接下载
    - 申请号 → 先查公告号再下载

    Args:
        patent_number: 专利号（公告号或申请号）
        output_dir: 输出目录
        
    Returns:
        成功返回 PDF 文件路径，失败返回 None
    """
    downloader = _get_downloader()
    if not downloader:
        return None

    formatted = to_publication_format(patent_number)

    # 尝试获取信息（公告号直接查，申请号自动转）
    success, actual_pub = _try_fetch(formatted, downloader)

    if not success:
        _print_not_found_hint(patent_number)
        return None

    # 用公告号下载。SDK 0.4.3 将传入的号用作 <patent_number>.pdf。
    # 每件使用独立的临时目录，防止旧件或并发任务被误当成本次产物。
    try:
        if not actual_pub or os.path.basename(actual_pub) != actual_pub or "\\" in actual_pub:
            print("❌ 公告号不能作为本次输出文件名，请重新核对。")
            return None
        output_dir = os.path.expanduser(output_dir)
        os.makedirs(output_dir, exist_ok=True)
        filename = f"{actual_pub}.pdf"
        target = os.path.join(output_dir, filename)

        with TemporaryDirectory(prefix=".patent-download-", dir=output_dir) as staging:
            success_dl = downloader.download_patent(actual_pub, staging)
            if not success_dl:
                print("❌ 下载失败")
                return None

            downloaded = os.path.join(staging, filename)
            if os.path.islink(downloaded) or not os.path.isfile(downloaded):
                print(f"❌ SDK 未在本次目录写入预期文件：{filename}。请核对 SDK 输出，不以其他 PDF 充当本件。")
                return None
            with open(downloaded, "rb") as pdf:
                if pdf.read(5) != b"%PDF-":
                    print(f"❌ 本次预期文件缺少 PDF 文件头：{filename}")
                    return None
                size_kb = os.fstat(pdf.fileno()).st_size / 1024
            # 仅在本次产物通过检查后，原子替换同名目标；失败保留已有文件。
            os.replace(downloaded, target)

        print(f"✅ 下载成功: {target}")
        print(f"   📏 大小: {size_kb:.1f} KB")
        print(f"   🔗 公告号: {actual_pub}（原始输入: {patent_number}）")
        print("   ℹ️  已核本次文件路径与 PDF 文件头；原文公告号、版本及完整性仍须复核。")
        return target
    except Exception as e:
        print(f"❌ 下载出错: {e}")
        return None


def get_info(patent_number: str) -> bool:
    """查询并打印基本信息。缺少依赖、没有结果或查询异常均返回 False。"""
    try:
        downloader = _get_downloader()
        if downloader is None:
            return False
        info = downloader.get_patent_info(to_publication_format(patent_number))
        if not info:
            _print_not_found_hint(patent_number)
            return False

        print(f"专利号: {patent_number}")
        print(f"标题: {info.title or 'N/A'}")
        print(f"申请人: {info.assignee or 'N/A'}")
        print(f"公开日: {info.publication_date or 'N/A'}")
        abstract = (info.abstract or 'N/A')[:300]
        print(f"摘要: {abstract}...")
        return True
    except Exception as exc:
        print(f"❌ 查询失败: {patent_number}（{type(exc).__name__}），请稍后重试。", file=sys.stderr)
        return False


# ── 命令行入口 ──────────────────────────────────────────────────

def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(
        description="Google Patents 专利下载",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
专利号格式说明:
  公告号（推荐）: CN223081266U, CN118198150A
  申请号（自动转换）: 202421964517.8 → 自动查公告号

示例:
  python google_patents.py CN223081266U
  python google_patents.py 202421964517.8 -o ~/Downloads
  python google_patents.py CN223081266U --info
        """
    )

    parser.add_argument("patent", help="专利号（公告号或申请号）")
    parser.add_argument("-o", "--output", default=".", help="输出目录")
    parser.add_argument("--info", action="store_true", help="仅查询信息，不下载")

    args = parser.parse_args()

    print("=" * 60)
    print(f"📥 Google Patents 专利下载")
    print(f"   专利: {args.patent}")
    print("=" * 60)
    print()

    result = get_info(args.patent) if args.info else download_patent(args.patent, args.output)
    return 0 if result else 1


if __name__ == "__main__":
    raise SystemExit(main())
