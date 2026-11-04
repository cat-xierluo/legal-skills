#!/usr/bin/env python3
"""Download documents from the national court service platform (ZXFW).

The list API can be slow for a newly generated delivery. The defaults follow
the upstream-verified policy: three 30-second attempts with 3s/8s pauses.
Business-error responses are not retried because they are final API answers.
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


API_ENDPOINT = "https://zxfw.court.gov.cn/yzw/yzw-zxfw-sdfw/api/v1/sdfw/getWsListBySdbhNew"
REQUIRED_PARAMS = ("qdbh", "sdbh", "sdsin")
ATTEMPTS = 3
RETRY_DELAYS = (3.0, 8.0)
REQUEST_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 60.0
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class TransientDownloadError(RuntimeError):
    """A transport failure that may succeed after another attempt."""


class PermanentApiError(RuntimeError):
    """A final API answer; retrying the same request will not help."""


def extract_url_params(raw_url: str) -> Dict[str, str]:
    parsed = urllib.parse.urlsplit(raw_url)
    # ZXFW places the query after the SPA route fragment, so urlparse().query
    # is normally empty. Parse both forms to support aliases and copied URLs.
    candidates = [parsed.query]
    if "?" in parsed.fragment:
        candidates.append(parsed.fragment.split("?", 1)[1])
    values: Dict[str, str] = {}
    for candidate in candidates:
        parsed_values = urllib.parse.parse_qs(candidate, keep_blank_values=True)
        for key in REQUIRED_PARAMS:
            found = parsed_values.get(key, [])
            if found:
                values[key] = found[-1]
    if not all(values.get(key) for key in REQUIRED_PARAMS):
        missing = [key for key in REQUIRED_PARAMS if not values.get(key)]
        raise ValueError("missing_url_params:" + ",".join(missing))
    return values


def _error_status(error: urllib.error.HTTPError) -> Optional[int]:
    return error.code if error.code in RETRYABLE_STATUS else None


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Any:
    data = None
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if extra_headers:
        headers.update(extra_headers)
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        status = _error_status(error)
        if status is not None:
            raise TransientDownloadError(f"http_{status}") from error
        raise PermanentApiError(f"http_{error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise TransientDownloadError(type(error).__name__) from error
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise TransientDownloadError("invalid_json") from error


def fetch_documents(
    params: Dict[str, str], *, timeout: float = REQUEST_TIMEOUT, attempts: int = ATTEMPTS,
    sleeper: Callable[[float], None] = time.sleep,
) -> Tuple[List[Dict[str, Any]], int]:
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            response = request_json(
                API_ENDPOINT,
                method="POST",
                payload={key: params[key] for key in REQUIRED_PARAMS},
                timeout=timeout,
                extra_headers={
                    "Origin": "https://zxfw.court.gov.cn",
                    "Referer": "https://zxfw.court.gov.cn/zxfw/",
                },
            )
            if not isinstance(response, dict) or response.get("code") != 200:
                code = response.get("code") if isinstance(response, dict) else type(response).__name__
                message = response.get("msg") if isinstance(response, dict) else None
                detail = f"api_code_{code}"
                if isinstance(message, str) and message:
                    detail += ":" + message[:120]
                # A non-200 business code is a final answer, not a timeout.
                raise PermanentApiError(detail)
            data = response.get("data")
            if not isinstance(data, list):
                raise PermanentApiError("invalid_data_field")
            return data, attempt
        except TransientDownloadError as error:
            last_error = error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
    raise TransientDownloadError(f"attempts_exhausted:{type(last_error).__name__ if last_error else 'unknown'}")


def _safe_extension(value: Optional[str], download_url: str) -> str:
    candidate = (value or "").strip().lstrip(".").lower()
    if re.fullmatch(r"[a-z0-9]{1,10}", candidate or ""):
        return "." + candidate
    path = urllib.parse.unquote(urllib.parse.urlsplit(download_url).path)
    suffix = Path(path).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix or "") else ".pdf"


def _safe_title(value: Any) -> str:
    title = str(value or "未知文书").strip()
    title = unicodedata.normalize("NFKC", title).replace("/", "_").replace(":", "_")
    title = re.sub(r"[\x00-\x1f]", "", title)
    return title[:120] or "未知文书"


def download_file(
    url: str,
    destination: Path,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
    attempts: int = ATTEMPTS,
    sleeper: Callable[[float], None] = time.sleep,
) -> None:
    if urllib.parse.urlsplit(url).scheme not in {"http", "https"}:
        raise PermanentApiError("invalid_download_scheme")
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response, tempfile.NamedTemporaryFile(
                dir=destination.parent, delete=False
            ) as temporary:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    temporary.write(chunk)
                temporary_path = Path(temporary.name)
            temporary_path.replace(destination)
            return
        except urllib.error.HTTPError as error:
            last_error = error
            status = _error_status(error)
            if status is None:
                raise PermanentApiError(f"http_{error.code}") from error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
    raise TransientDownloadError(f"attempts_exhausted:{type(last_error).__name__ if last_error else 'unknown'}")


def _unique_destination(output_dir: Path, title: str, extension: str, used: set) -> Path:
    stem = title[:-len(extension)] if title.lower().endswith(extension) else title
    candidate = output_dir / f"{stem}{extension}"
    serial = 2
    while candidate in used or candidate.exists():
        candidate = output_dir / f"{stem}_{serial}{extension}"
        serial += 1
    used.add(candidate)
    return candidate


def run(
    raw_url: str,
    output_dir: Path,
    *,
    timeout: float = REQUEST_TIMEOUT,
    attempts: int = ATTEMPTS,
    fetcher: Callable[..., Tuple[List[Dict[str, Any]], int]] = fetch_documents,
    downloader: Callable[..., None] = download_file,
) -> Dict[str, Any]:
    if attempts < 1:
        raise ValueError("attempts_must_be_positive")
    params = extract_url_params(raw_url)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {
        "platform": "zxfw",
        "status": "downloading",
        "output_dir": str(output_dir.resolve()),
        "documents": [],
    }
    try:
        documents, attempts_used = fetcher(params, timeout=timeout, attempts=attempts)
        manifest["api_attempts"] = attempts_used
        used_paths: set = set()
        failures = []
        for index, item in enumerate(documents, start=1):
            if not isinstance(item, dict) or not item.get("wjlj") or not item.get("c_wsmc"):
                failures.append({"index": index, "reason": "missing_name_or_download_url"})
                continue
            title = _safe_title(item.get("c_wsmc"))
            extension = _safe_extension(item.get("c_wjgs"), str(item["wjlj"]))
            destination = _unique_destination(output_dir, title, extension, used_paths)
            try:
                downloader(str(item["wjlj"]), destination)
            except Exception as error:
                failures.append({"index": index, "name": title, "reason": type(error).__name__})
                continue
            manifest["documents"].append({
                "name": title,
                "file": str(destination.resolve()),
                "court_name": item.get("c_fymc"),
                "document_id": item.get("c_wsbh"),
                "format": item.get("c_wjgs"),
            })
        manifest["status"] = "confirmed" if documents and not failures else "partial" if documents else "empty"
        manifest["document_count"] = len(documents)
        manifest["failures"] = failures
        return manifest
    except Exception as error:
        manifest["status"] = "error"
        manifest["reason"] = type(error).__name__ if isinstance(error, TransientDownloadError) else str(error)
        return manifest
    finally:
        (output_dir / "download-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="ZXFW delivery URL from the SMS")
    parser.add_argument("--output", required=True, type=Path, help="private staging directory")
    parser.add_argument("--timeout", type=float, default=REQUEST_TIMEOUT, help="per-attempt timeout in seconds")
    parser.add_argument("--attempts", type=int, default=ATTEMPTS, help="transport attempt count")
    args = parser.parse_args()
    try:
        manifest = run(args.url, args.output, timeout=args.timeout, attempts=args.attempts)
    except (ValueError, OSError) as error:
        print(json.dumps({"status": "error", "reason": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest.get("status") == "confirmed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
