#!/usr/bin/env python3
"""Bounded diagnostics and targeted repairs for macOS printing."""

import argparse
import ctypes
import gzip
import json
import os
import platform
import pwd
import re
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


CUPS_SOCKET = "/private/var/run/cupsd"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
IPP_QUERY = Path(__file__).resolve().with_name("query-printer.test")
TEST_PAGE = "/usr/share/cups/ipptool/onepage-a4.pdf"
SERVICE_TYPES = ("_ipp._tcp", "_ipps._tcp", "_printer._tcp", "_pdl-datastream._tcp")
QUEUE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,126}")
JOB_ID = re.compile(r"([^\s-][^\s]*)-[0-9]+")
PPD_DIRECTORY = Path("/etc/cups/ppd")
IPP_ATTRIBUTE = re.compile(r"^\s*([\w-]+) \([^)]+\) = (.*)$")
IPP_FIELDS = {
    "printer-name", "printer-uuid", "printer-make-and-model", "printer-state",
    "printer-state-reasons", "printer-is-accepting-jobs", "queued-job-count",
    "document-format-supported", "color-supported", "sides-supported",
    "media-supported", "marker-names", "marker-levels", "marker-types",
    "color-mode-default", "color-mode-supported",
    "print-color-mode-default", "print-color-mode-supported",
    "pages-per-minute-color", "marker-colors",
}


class PrinterError(Exception):
    pass


def run(command, *arguments, timeout=10):
    account = pwd.getpwuid(os.getuid())
    environment = {"PATH": SYSTEM_PATH, "CUPS_SERVER": CUPS_SOCKET, "LC_ALL": "C",
                   "HOME": account.pw_dir, "USER": account.pw_name}
    try:
        result = subprocess.run(
            [command, *arguments], env=environment, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=timeout, stdin=subprocess.DEVNULL,
        )
        return {"code": result.returncode, "output": result.stdout.decode("utf-8", "replace").strip()}
    except subprocess.TimeoutExpired as error:
        output = (error.stdout or b"").decode("utf-8", "replace").strip()
        return {"code": 124, "output": output, "timed_out": True}
    except OSError as error:
        return {"code": 126, "output": str(error)}


def require_success(result, label):
    if result["code"] != 0:
        detail = result["output"] or f"退出码 {result['code']}"
        if result.get("timed_out"):
            detail = f"超时，先核对当前状态再重试。{detail}"
        raise PrinterError(f"{label}失败。{detail}")
    return result["output"]


def redact_uri(text):
    return re.sub(r"(://)[^\s/?#@]+@", r"\1[redacted]@", text)


def local_queues():
    cups = ctypes.CDLL("/usr/lib/libcups.2.dylib")
    pointer = ctypes.c_void_p
    string = ctypes.c_char_p
    integer = ctypes.c_int
    signatures = {
        "cupsSetServer": (None, string),
        "cupsUser": (string,),
        "cupsDoRequest": (pointer, pointer, pointer, string),
        "ippNewRequest": (pointer, integer),
        "ippAddString": (pointer, pointer, integer, integer, string, string, string),
        "ippAddStrings": (pointer, pointer, integer, integer, string, integer, string,
                          ctypes.POINTER(string)),
        "ippGetStatusCode": (integer, pointer),
        "ippFirstAttribute": (pointer, pointer),
        "ippNextAttribute": (pointer, pointer),
        "ippGetName": (string, pointer),
        "ippGetGroupTag": (integer, pointer),
        "ippGetString": (string, pointer, integer, ctypes.POINTER(string)),
        "ippDelete": (None, pointer),
    }
    for name, (result_type, *argument_types) in signatures.items():
        function = getattr(cups, name)
        function.restype = result_type
        function.argtypes = argument_types

    cups.cupsSetServer(os.fsencode(CUPS_SOCKET))
    cups_get_printers = 0x4002
    operation_group, printer_group = 0x01, 0x04
    keyword_tag, name_tag = 0x44, 0x42
    request = cups.ippNewRequest(cups_get_printers)
    if not request:
        raise PrinterError("无法构造 CUPS-Get-Printers 请求。")
    keys = (string * 3)(b"printer-name", b"printer-uri-supported", b"device-uri")
    cups.ippAddString(request, operation_group, name_tag, b"requesting-user-name", None, cups.cupsUser())
    cups.ippAddStrings(request, operation_group, keyword_tag, b"requested-attributes", len(keys), None, keys)
    response = cups.cupsDoRequest(None, request, b"/")
    if not response:
        raise PrinterError("本机 CUPS 未返回队列清单。请核对服务、socket 权限和打印中心。")

    try:
        status_code = cups.ippGetStatusCode(response)
        ipp_not_found = 0x0406
        if status_code == ipp_not_found:
            return {}
        if status_code > 0x00FF:
            raise PrinterError(f"CUPS 拒绝读取队列清单（IPP 0x{status_code:04x}）。")
        printers = [{}]
        attribute = cups.ippFirstAttribute(response)
        while attribute:
            if cups.ippGetGroupTag(attribute) == printer_group:
                key = cups.ippGetName(attribute)
                if key in keys:
                    value = cups.ippGetString(attribute, 0, None)
                    if value is not None:
                        printers[-1][key] = value.decode("utf-8")
            elif printers[-1]:
                printers.append({})
            attribute = cups.ippNextAttribute(response)
        return {entry[b"printer-name"]: entry.get(b"device-uri") or entry.get(b"printer-uri-supported")
                for entry in printers if b"printer-name" in entry}
    finally:
        cups.ippDelete(response)


def local_queue_result():
    return run(sys.executable, "-B", str(Path(__file__).resolve()), "_local-queues")


def queue_inventory():
    output = require_success(local_queue_result(), "读取本机 CUPS 队列")
    return json.loads(output)


def status(args):
    scheduler = run("lpstat", "-r")
    devices = run("lpstat", "-v")
    inventory = local_queue_result()
    detail = run("lpstat", "-l", "-p", *([args.queue] if args.queue else []))
    jobs = run("lpstat", "-o", *([args.queue] if args.queue else []))
    launchd = run("launchctl", "print", "system/org.cups.cupsd")
    if launchd["code"] == 0:
        launchd["output"] = "\n".join(
            line.strip() for line in launchd["output"].splitlines()
            if re.match(r"\s*(?:state|pid) = ", line)
        )
    result = {
        "scheduler": scheduler,
        "launchd": launchd,
        "queues": devices,
        "queue_state": detail,
        "accepting": run("lpstat", "-a", *([args.queue] if args.queue else [])),
        "default": run("lpstat", "-d"),
        "jobs": {"code": jobs["code"], "ids": [
            line.split()[0] for line in jobs["output"].splitlines()
            if line.split() and JOB_ID.fullmatch(line.split()[0])
        ]} if jobs["code"] == 0 else jobs,
    }
    for observation in result.values():
        if "output" in observation:
            observation["output"] = redact_uri(observation["output"])
    if inventory["code"] == 0:
        result["local_queues"] = {name: redact_uri(uri) if uri else None
                                  for name, uri in json.loads(inventory["output"]).items()}
    else:
        result["local_queue_error"] = redact_uri(inventory["output"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(inventory["code"] != 0
               or (args.queue is not None and detail["code"] != 0))


def ipp_uri(value):
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as error:
        raise PrinterError(f"IPP 地址格式无效。{error}") from error
    if (
        parts.scheme not in {"ipp", "ipps"} or not parts.hostname
        or parts.username is not None or parts.fragment or parts.query
        or not parts.path.startswith("/") or re.search(r"[\s\x00-\x1f\x7f\\]", value)
        or port == 0
    ):
        raise PrinterError("请提供带资源路径的 ipp:// 或 ipps:// 地址，地址中不要放凭证。")
    return value


def probe_uri(uri):
    result = run("ipptool", "-tv", ipp_uri(uri), str(IPP_QUERY), timeout=12)
    attributes = {}
    for match in map(IPP_ATTRIBUTE.match, result["output"].splitlines()):
        if match and match[1] in IPP_FIELDS:
            attributes[match[1]] = match[2]
    if "marker-names" in attributes:
        attributes["marker-names"] = re.sub(r";SN[^,]+", "", attributes["marker-names"], flags=re.I)
    result["attributes"] = attributes
    result["color"] = {
        "supported": attributes.get("color-supported"),
        "color_modes": [
            item.strip() for item in attributes.get("color-mode-supported", "").split(",") if item.strip()
        ],
        "print_color_modes": [
            item.strip()
            for item in attributes.get("print-color-mode-supported", "").split(",")
            if item.strip()
        ],
        "default_color_mode": attributes.get("color-mode-default"),
        "default_print_color_mode": attributes.get("print-color-mode-default"),
        "ppm_color": attributes.get("pages-per-minute-color"),
    }
    result["ipp_ok"] = result["code"] == 0 and "printer-state" in attributes
    result["output"] = redact_uri("\n".join(result["output"].splitlines()[:8]))
    return result


def probe(args):
    result = probe_uri(args.uri)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result["ipp_ok"])


def queue_options(args):
    devices = queue_inventory()
    if args.queue not in devices:
        raise PrinterError(f"找不到本机队列 {args.queue}。")
    options = run("lpoptions", "-p", args.queue, "-l")
    ppd_path = PPD_DIRECTORY / f"{args.queue}.ppd"
    ppd = {}
    ppd_error = None
    try:
        text = ppd_path.read_text(errors="replace")
    except FileNotFoundError:
        ppd_error = "没有本机 PPD。可继续检查应用打印窗口和设备 IPP 属性。"
    except OSError as error:
        ppd_error = f"无法读取本机 PPD。{error}"
    else:
        for key in ("ColorDevice", "DefaultColorSpace", "DefaultColorModel"):
            match = re.search(rf"^\*{key}:\s*(.+)$", text, re.MULTILINE)
            if match:
                ppd[key] = match.group(1).strip()
        ppd["ColorModel"] = re.findall(r"^\*ColorModel[ \t]+([^/\s:]+)", text, re.MULTILINE)
    result = {
        "queue": args.queue,
        "uri": redact_uri(devices[args.queue]) if devices[args.queue] else None,
        "ppd_path": str(ppd_path) if ppd else None,
        "ppd": ppd,
        "ppd_error": ppd_error,
        "options": options["output"] if options["code"] == 0 else "",
        "options_error": redact_uri(options["output"]) if options["code"] else None,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def option_choices(queue, name):
    output = require_success(run("lpoptions", "-p", queue, "-l"), "读取队列选项")
    for line in output.splitlines():
        match = re.fullmatch(r"([^/:\s]+)(?:/.*?)?[:：]\s*(.*)", line)
        if match and match[1].casefold() == name.casefold():
            return match[1], match[2].split()
    raise PrinterError(f"队列 {queue} 未列出选项 {name}。请核对 options 输出。")


def browse(service, seconds):
    observation = run("dns-sd", "-B", service, "local.", timeout=seconds)
    devices = {}
    for line in observation["output"].splitlines():
        match = re.match(r"^\S+\s+(Add|Rmv)\s+\d+\s+(\d+)\s+(\S+)\s+\S+\s+(.+)$", line)
        if match:
            key = (match[2], match[3], match[4])
            if match[1] == "Add":
                devices[key] = {"service": service, "interface": match[2],
                                "domain": match[3], "instance": match[4]}
            else:
                devices.pop(key, None)
    error = None
    if observation["code"] != 0 and not observation.get("timed_out"):
        error = observation["output"] or f"退出码 {observation['code']}"
    elif not observation["output"]:
        error = "未取得浏览命令输出，设备发现结果未知。"
    return {"devices": list(devices.values()), "error": error}


def discover(args):
    with ThreadPoolExecutor(max_workers=5) as executor:
        browsers = {service: executor.submit(browse, service, args.seconds) for service in SERVICE_TYPES}
        backends = executor.submit(run, "lpinfo", "-v", timeout=args.backend_timeout)
    results = {service: future.result() for service, future in browsers.items()}
    cups = backends.result()
    cups["output"] = redact_uri(cups["output"])
    print(json.dumps({"bonjour": results, "cups_backends": cups}, ensure_ascii=False, indent=2))
    return int(cups["code"] != 0 and all(result["error"] is not None for result in results.values()))


def resolve(args):
    if args.instance.startswith("-") or any(ord(char) < 32 for char in args.instance):
        raise PrinterError("Bonjour 实例名称无效。")
    observation = run("dns-sd", "-L", args.instance, args.service, "local.", timeout=args.seconds)
    records = []
    for match in re.finditer(r"can be reached at ([^:\s]+):(\d+) \(interface (\d+)\)([^\n]*(?:\n[ \t][^\n]*)?)",
                             observation["output"]):
        host, port, interface, txt = match.groups()
        fields = {key.lower(): value for key, value in re.findall(r"(?i)(?:^|\s)(rp|uuid)=([^\s]+)", txt)}
        resource = fields.get("rp", "")
        if not resource:
            continue
        scheme = "ipps" if args.service == "_ipps._tcp" else "ipp"
        uri = urlunsplit((scheme, f"{host.rstrip('.')}:{port}", "/" + resource.lstrip("/"), "", ""))
        records.append({"uri": ipp_uri(uri), "interface": interface, "uuid": fields.get("uuid")})
    print(json.dumps({"records": records, "error": None if records else observation["output"][:600]},
                     ensure_ascii=False, indent=2))
    return int(not records)


def drivers(args):
    result = run("lpinfo", "-m", timeout=20)
    output = require_success(result, "读取已安装型号及驱动")
    if args.match:
        output = "\n".join(line for line in output.splitlines() if args.match.casefold() in line.casefold())
    print(output)
    return 0


LOG_CATEGORIES = (
    ("缺纸或需要装纸", r"media-(?:empty|needed)|out of paper|paper out|缺纸"),
    ("卡纸", r"media-jam|paper jam|卡纸"),
    ("过滤器失败", r"filter failed|过滤器失败"),
    ("队列暂停", r"printer-paused|paused|暂停"),
    ("连接异常", r"unable to connect|connection (?:refused|failed)|timed out|offline|离线"),
    ("权限不足", r"permission denied|not authorized|forbidden|权限不足"),
)


def logs(args):
    # 只输出固定类别和计数。tail 的标准错误也可能携带完整的作业信息。
    try:
        result = run("tail", "-n", str(args.lines), "/var/log/cups/error_log", timeout=5)
    except (PrinterError, OSError, ValueError, KeyError):
        raise PrinterError("读取 CUPS 错误日志失败，请核对本机权限。") from None
    if result["code"] != 0:
        if result.get("timed_out"):
            raise PrinterError("读取 CUPS 错误日志超时，请核对状态后重试。")
        raise PrinterError("读取 CUPS 错误日志失败，请核对日志是否存在及读取权限。")
    lines = result["output"].splitlines()
    print(f"CUPS 最近日志摘要（{len(lines)} 行，按类别统计命中行数）")
    matched = False
    for label, pattern in LOG_CATEGORIES:
        count = sum(bool(re.search(pattern, line, re.I)) for line in lines)
        if count:
            print(f"{label}：{count}")
            matched = True
    if not matched:
        print("未识别已知错误类别，请结合队列状态核实。")
    return 0


def validate_device(value, driver):
    if driver == "everywhere":
        return ipp_uri(value)
    allowed = ("ipp://", "ipps://", "usb://", "socket://", "lpd://", "dnssd://")
    if not value.startswith(allowed) or any(char.isspace() or ord(char) < 32 for char in value):
        raise PrinterError("请选择 CUPS 已发现的设备 URI，或提供受支持的打印协议地址。")
    if redact_uri(value) != value:
        raise PrinterError("设备 URI 中不要放凭证。")
    if value.startswith(("ipp://", "ipps://")):
        return ipp_uri(value)
    if not urlsplit(value).netloc:
        raise PrinterError("设备 URI 缺少目标。")
    return value


def add(args, devices):
    candidate = f"{args.queue[:114]}-{uuid.uuid4().hex[:12]}"
    if any(candidate.casefold() == queue.casefold() for queue in devices):
        raise PrinterError(f"候选名 {candidate} 已存在。请重新执行并核对队列。")
    driver = args.model or "everywhere"
    uri = validate_device(args.uri, "ppd" if args.ppd else driver)
    command = ["lpadmin", "-p", candidate, "-E", "-v", uri, "-o", "printer-is-shared=false",
               "-D", args.description or f"{args.queue} (candidate)"]
    if args.ppd:
        path = Path(args.ppd).expanduser().resolve(strict=True)
        if not path.is_file() or path.suffix.lower() != ".ppd":
            raise PrinterError("请选择可信来源的本地 .ppd 文件。")
        check = run("cupstestppd", "-r", "-W", "translations", str(path), timeout=12)
        require_success(check, "验证候选 PPD")
        command.extend(("-i", str(path)))
    elif driver == "everywhere":
        if not probe_uri(uri)["ipp_ok"]:
            raise PrinterError("目标尚未通过该 URI 的 IPP 属性查询。先检查网络、协议和资源路径。")
        command.extend(("-m", driver))
    else:
        models = require_success(run("lpinfo", "-m", timeout=20), "读取已安装驱动")
        identifiers = {line.split()[0] for line in models.splitlines() if line.split()}
        if driver not in identifiers or driver.startswith("-") or driver == "raw":
            raise PrinterError("驱动型号必须是 drivers 列出的可用型号标识。")
        command.extend(("-m", driver))
    if queue_inventory() != devices:
        raise PrinterError("本机队列在准备期间发生变化，请重新核对。")
    require_success(run(*command, timeout=25), f"创建候选队列 {candidate}")
    current_uri = queue_inventory().get(candidate)
    if current_uri != uri:
        raise PrinterError(f"候选队列 {candidate} 的设备 URI 回读不一致。请检查当前队列。")
    print(f"已创建 {candidate}。请用此队列名核对驱动与选项，再提交测试页。")


def test_page():
    with open(TEST_PAGE, "rb") as source:
        if source.read(2) == b"\x1f\x8b":
            source.seek(0)
            with gzip.GzipFile(fileobj=source) as compressed:
                data = compressed.read(2_000_001)
        else:
            source.seek(0)
            data = source.read(2_000_001)
    if not data.startswith(b"%PDF-") or len(data) > 2_000_000:
        raise PrinterError("本机自带的测试页无法识别为有效的 PDF。")
    return data


def mutate(args):
    if not args.yes:
        raise PrinterError("需要 --yes 才能执行。先核对操作和目标。")
    devices = queue_inventory()
    if args.command == "add":
        add(args, devices)
        return 0
    if args.command == "cancel":
        match = JOB_ID.fullmatch(args.job_id)
        if not match or match[1] not in devices:
            raise PrinterError("请提供 status 显示的完整本机作业 ID。")
        queue = match[1]
        pending = require_success(run("lpstat", "-o", queue), "查询活动作业")
        if not any(line.split() and line.split()[0] == args.job_id for line in pending.splitlines()):
            raise PrinterError("这个作业已经不在活动队列中。")
        print(require_success(run("cancel", args.job_id), "取消指定作业") or f"已请求取消 {args.job_id}")
        return 0
    if args.queue not in devices:
        raise PrinterError(f"找不到本机队列 {args.queue}。")
    if args.command == "set-default":
        if not args.system and os.getuid() == 0:
            raise PrinterError("请用实际登录用户运行用户级默认打印机设置。")
        command = ["lpadmin" if args.system else "lpoptions", "-d", args.queue]
        require_success(run(*command), "设置默认队列")
        if args.system:
            output = require_success(run("lpstat", "-d"), "回读默认队列")
            if not re.search(r"[:：]\s*" + re.escape(args.queue) + r"\s*$", output):
                raise PrinterError(f"系统级设置命令已返回，当前有效默认队列仍显示为 {output}，请核对用户级覆盖。")
        else:
            settings = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".cups" / "lpoptions"
            if not any(line.split()[:2] == ["Default", args.queue] for line in settings.read_text().splitlines()):
                raise PrinterError("设置命令已返回，但用户级默认队列回读不一致。")
        print(f"已设置{'系统' if args.system else '当前用户的'}默认队列 {args.queue}")
    elif args.command == "set-option":
        if os.getuid() == 0:
            raise PrinterError("请用实际登录用户运行用户级打印选项设置。")
        if "=" not in args.option:
            raise PrinterError("选项格式应为 Name=Value，例如 ColorModel=RGB。")
        name, value = args.option.split("=", 1)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", name) or not re.fullmatch(
            r"[A-Za-z0-9._-]+", value
        ):
            raise PrinterError("选项名或值包含不支持的字符。")
        key, choices = option_choices(args.queue, name)
        if value not in {choice.lstrip("*") for choice in choices}:
            raise PrinterError(f"队列 {args.queue} 的选项 {key} 不支持 {value}。")
        require_success(run("lpoptions", "-p", args.queue, "-o", f"{key}={value}"), "设置队列选项")
        _, current = option_choices(args.queue, key)
        if f"*{value}" not in current:
            raise PrinterError(f"设置命令已返回，但回读中未看到默认值 *{value}。")
        print(f"已设置 {args.queue} 的默认 {key}={value}")
    elif args.command == "resume":
        require_success(run("cupsenable", args.queue), "恢复队列")
        if args.accept:
            require_success(run("cupsaccept", args.queue), "恢复后接收新作业")
        print(require_success(run("lpstat", "-p", args.queue), "回读队列状态"))
    else:
        with tempfile.TemporaryDirectory(prefix="print-manager-") as directory:
            page = Path(directory) / "print-manager-test.pdf"
            page.write_bytes(test_page())
            output = require_success(run("lp", "-d", args.queue, "-n", "1", "-o", "job-sheets=none,none",
                                         "-o", "sides=one-sided", "--", str(page), timeout=20), "提交测试页")
        print(output)
        print("已请求打印一张测试页。请在打印中心跟踪作业，并核对实际出纸。")
    return 0


def queue_name(value):
    if not QUEUE_NAME.fullmatch(value):
        raise argparse.ArgumentTypeError("队列名须以字母、数字或下划线开头，使用字母、数字、点、下划线或连字符。")
    return value


def bounded(minimum, maximum):
    def parse(value):
        number = int(value)
        if not minimum <= number <= maximum:
            raise argparse.ArgumentTypeError(f"请输入 {minimum}–{maximum} 之间的整数。")
        return number
    return parse


def main():
    if sys.argv[1:] == ["_local-queues"] and platform.system() == "Darwin":
        try:
            print(json.dumps(local_queues(), ensure_ascii=False))
            return 0
        except (PrinterError, OSError, AttributeError) as error:
            print(str(error), file=sys.stderr)
            return 2
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="本机队列、作业、警报和调度器").add_argument("--queue", type=queue_name)
    discovery = commands.add_parser("discover", help="发现 Bonjour 和 CUPS 后端设备")
    discovery.add_argument("--seconds", type=bounded(2, 20), default=5)
    discovery.add_argument("--backend-timeout", type=bounded(5, 45), default=30)
    resolution = commands.add_parser("resolve", help="解析 Bonjour 的 IPP/IPPS 实例")
    resolution.add_argument("instance")
    resolution.add_argument("--service", choices=SERVICE_TYPES[:2], default=SERVICE_TYPES[0])
    resolution.add_argument("--seconds", type=bounded(2, 20), default=5)
    commands.add_parser("probe", help="查询指定 IPP/IPPS 端点的状态与耗材").add_argument("uri")
    commands.add_parser("options", help="查看队列 PPD 的彩色、双面和纸张选项").add_argument(
        "queue", type=queue_name)
    commands.add_parser("drivers", help="查看 CUPS 已安装驱动").add_argument("--match")
    commands.add_parser("logs", help="按类别汇总 CUPS 近期错误，不输出日志原文").add_argument(
        "--lines", type=bounded(1, 100), default=25)
    readers = {"status": status, "discover": discover, "resolve": resolve,
               "probe": probe, "options": queue_options, "drivers": drivers, "logs": logs}
    for name, description in {
        "add": "以指定名称为前缀添加独立候选队列", "set-default": "设置默认队列",
        "set-option": "设置队列默认选项（如 ColorModel=RGB）",
        "resume": "恢复暂停的队列", "cancel": "取消指定作业", "test": "提交一张测试页",
    }.items():
        command = commands.add_parser(name, help=description)
        if name == "cancel":
            command.add_argument("job_id")
        else:
            command.add_argument("queue", type=queue_name)
        command.add_argument("--yes", action="store_true")
        if name == "add":
            command.add_argument("uri")
            driver = command.add_mutually_exclusive_group()
            driver.add_argument("--model")
            driver.add_argument("--ppd")
            command.add_argument("--description")
        if name == "set-default":
            command.add_argument("--system", action="store_true")
        if name == "set-option":
            command.add_argument("option", help="Name=Value，例如 ColorModel=RGB")
        if name == "resume":
            command.add_argument("--accept", action="store_true")
    args = parser.parse_args()
    if platform.system() != "Darwin":
        parser.error("此工具面向 macOS。")
    try:
        return readers.get(args.command, mutate)(args)
    except (PrinterError, OSError, ValueError) as error:
        print(redact_uri(str(error)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
