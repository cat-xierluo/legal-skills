#!/usr/bin/env python3
"""Download documents from the national court service platform (ZXFW).

The list API can be slow for a newly generated delivery. The defaults follow
the upstream-verified policy: three 30-second attempts with 3s/8s pauses.
Business-error responses are not retried because they are final API answers.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import http.client
import json
import math
import os
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from lawyer_config import DEFAULT_PATH, ProfileError, load_profiles, select_identity


API_ENDPOINT = "https://zxfw.court.gov.cn/yzw/yzw-zxfw-sdfw/api/v1/sdfw/getWsListBySdbhNew"
RECEIPT_ENDPOINT = API_ENDPOINT.rsplit("/", 1)[0] + "/updateSdxxBySdzt"
IDENTITY_GATE_ENDPOINT = API_ENDPOINT.rsplit("/", 1)[0] + "/getSfhyKg"
IDENTITY_CHECK_ENDPOINT = API_ENDPOINT.rsplit("/", 1)[0] + "/checkSdryxx"
REQUIRED_PARAMS = ("qdbh", "sdbh", "sdsin")
ATTEMPTS = 3
MAX_IDENTITY_ATTEMPTS = 2
RETRY_DELAYS = (3.0, 8.0)
REQUEST_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 60.0
API_HEADERS = {
    "Origin": "https://zxfw.court.gov.cn",
    "Referer": "https://zxfw.court.gov.cn/zxfw/",
}


class TransientDownloadError(RuntimeError):
    """A transport failure that may succeed after another attempt."""


class PermanentApiError(RuntimeError):
    """A final API answer; retrying the same request will not help."""


def extract_url_params(raw_url: str) -> Dict[str, str]:
    parsed = urllib.parse.urlsplit(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("invalid_delivery_url")
    # ZXFW places the query after the SPA route fragment, so urlparse().query
    # is normally empty. Parse both forms to support aliases and copied URLs.
    candidates = [parsed.query]
    if "?" in parsed.fragment:
        candidates.append(parsed.fragment.split("?", 1)[1])
    values: Dict[str, str] = {}
    for candidate in candidates:
        parsed_values = urllib.parse.parse_qs(candidate, keep_blank_values=True)
        for key in (*REQUIRED_PARAMS, "mm"):
            found = parsed_values.get(key, [])
            if found:
                values[key] = found[-1]
    if not all(values.get(key) for key in REQUIRED_PARAMS):
        missing = [key for key in REQUIRED_PARAMS if not values.get(key)]
        raise ValueError("missing_url_params:" + ",".join(missing))
    return values


def _error_status(error: urllib.error.HTTPError) -> Optional[int]:
    return error.code if error.code in {408, 425, 429} or 500 <= error.code < 600 else None


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float,
    extra_headers: Optional[Dict[str, str]] = None,
    opener=None,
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
        open_url = opener.open if opener is not None else urllib.request.urlopen
        with open_url(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        status = _error_status(error)
        if status is not None:
            raise TransientDownloadError(f"http_{status}") from error
        raise PermanentApiError(f"http_{error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        raise TransientDownloadError(type(error).__name__) from error
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise PermanentApiError("invalid_json") from error


def confirm_receipt(params: Dict[str, str], *, timeout: float, requester=None) -> Dict[str, Any]:
    """Call the state-changing receipt API once, only after explicit opt-in."""
    try:
        response = (requester or request_json)(
            RECEIPT_ENDPOINT, method="POST", payload=params,
            timeout=timeout, extra_headers=API_HEADERS,
        )
    except TransientDownloadError:
        # A lost response can follow a successful write. Do not repeat it.
        return {"status": "unknown", "reason": "receipt_response_unknown"}
    except PermanentApiError:
        return {"status": "unknown", "reason": "receipt_response_unknown"}
    if isinstance(response, dict) and response.get("code") == 200:
        return {"status": "confirmed"}
    if isinstance(response, dict) and isinstance(response.get("code"), int):
        return {"status": "unconfirmed", "reason": "receipt_business_error"}
    return {"status": "unknown", "reason": "receipt_response_unknown"}


def identity_gate(params, *, timeout, requester=None):
    try:
        response = (requester or request_json)(
            IDENTITY_GATE_ENDPOINT, method="POST", payload=params,
            timeout=timeout, extra_headers=API_HEADERS,
        )
    except (PermanentApiError, TransientDownloadError):
        return {"status": "unknown", "reason": "identity_gate_unavailable"}
    if isinstance(response, dict) and response.get("code") == 200:
        flag = response.get("data")
        if flag is True or flag == "true":
            return {"status": "required"}
        if flag is False or flag == "false":
            return {"status": "not_required"}
    return {"status": "unknown", "reason": "identity_gate_unconfirmed"}


def verify_identity(params, *, timeout, config_path=DEFAULT_PATH, lawyer_id=None, method="sjhm",
                    requester=None, max_attempts=2):
    try:
        selected, last4 = select_identity(config_path, lawyer_id, method)
    except ProfileError as error:
        return {"status": "needs_config", "reason": str(error)}
    try:
        response = (requester or request_json)(
            IDENTITY_CHECK_ENDPOINT, method="POST",
            payload={**params, "jylx": method, "jyz": last4},
            timeout=timeout, extra_headers=API_HEADERS,
        )
    except (PermanentApiError, TransientDownloadError):
        return {"status": "unknown", "reason": "identity_response_unknown", "lawyer_id": selected}
    if isinstance(response, dict) and response.get("code") == 200:
        return {"status": "verified", "lawyer_id": selected, "method": method}
    return {"status": "rejected", "reason": "identity_check_rejected", "lawyer_id": selected}


def identity_candidates(path=DEFAULT_PATH, lawyer_id=None, method="sjhm"):
    """List the identities a single delivery may legitimately be checked against."""
    profiles = load_profiles(path)["lawyers"]
    if lawyer_id is None:
        # Enumerating configured lawyers would be guessing identities. A single
        # confirmed recipient is the only case that may proceed without an ID.
        recipients = [key for key, value in profiles.items() if value.get("delivery_recipient")]
        if len(recipients) != 1:
            raise ProfileError("lawyer_selection_required")
        lawyer_id = recipients[0]
    if lawyer_id not in profiles:
        raise ProfileError("unknown_lawyer_id")
    selected = [lawyer_id]
    profile = profiles[lawyer_id]
    if method == "sjhm" and not profile.get("mobile"):
        return []
    if method == "zjhm" and not profile.get("id_last4"):
        return []
    candidates = []
    for key in selected:
        profile = profiles[key]
        if profile.get("mobile"):
            candidates.append({"lawyer_id": key, "method": "sjhm"})
        if profile.get("id_last4"):
            candidates.append({"lawyer_id": key, "method": "zjhm"})
    # A requested method is tried first; the other one stays as the fallback.
    candidates.sort(key=lambda candidate: candidate["method"] != method)
    return candidates


def verify_identity_candidates(params, *, timeout, config_path=DEFAULT_PATH, lawyer_id=None,
                               method="sjhm", requester=None, max_attempts=2, sleeper=time.sleep):
    """Try only the identities configured for this delivery, with a bounded budget."""
    max_attempts = min(MAX_IDENTITY_ATTEMPTS, max(1, int(max_attempts)))
    try:
        candidates = identity_candidates(config_path, lawyer_id, method)
    except ProfileError as error:
        return {"status": "needs_config", "reason": str(error)}
    if not candidates:
        return {"status": "needs_config", "reason": f"missing_{method}_credential"}
    if len(candidates) > max_attempts:
        return {"status": "needs_config", "reason": "too_many_identity_candidates", "candidates": len(candidates)}
    attempts = []
    for index, candidate in enumerate(candidates):
        result = verify_identity(
            params, timeout=timeout, config_path=config_path,
            lawyer_id=candidate["lawyer_id"], method=candidate["method"], requester=requester,
        )
        attempts.append({"lawyer_id": candidate["lawyer_id"], "method": candidate["method"], "status": result["status"]})
        if result["status"] == "verified":
            return {"status": "verified", "lawyer_id": candidate["lawyer_id"],
                    "method": candidate["method"], "attempts": attempts}
        if result["status"] == "needs_config":
            return {"status": result["status"], "reason": result.get("reason"), "attempts": attempts}
        if result["status"] == "unknown":
            # The request outcome is undetermined; do not spend another attempt.
            return {"status": "unknown", "reason": result.get("reason"), "attempts": attempts}
        if index + 1 < len(candidates):
            sleeper(1.0)
    return {"status": "rejected", "reason": "identity_check_rejected", "attempts": attempts}


def fetch_documents(
    params: Dict[str, str], *, timeout: float = REQUEST_TIMEOUT, attempts: int = ATTEMPTS,
    sleeper: Callable[[float], None] = time.sleep,
    requester=None,
) -> Tuple[List[Dict[str, Any]], int]:
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            response = (requester or request_json)(
                API_ENDPOINT,
                method="POST",
                payload=params,
                timeout=timeout,
                extra_headers=API_HEADERS,
            )
            if not isinstance(response, dict) or response.get("code") != 200:
                code = response.get("code") if isinstance(response, dict) else None
                safe_code = str(code) if isinstance(code, int) else "unknown"
                raise PermanentApiError(f"api_code_{safe_code}")
            data = response.get("data")
            if not isinstance(data, list):
                raise PermanentApiError("invalid_data_field")
            return data, attempt
        except TransientDownloadError as error:
            last_error = error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
    raise TransientDownloadError("list_attempts_exhausted") from last_error


def _safe_extension(value: Optional[str], download_url: str) -> str:
    candidate = str(value or "").strip().lstrip(".").lower()
    if re.fullmatch(r"[a-z0-9]{1,10}", candidate or ""):
        return "." + candidate
    path = urllib.parse.unquote(urllib.parse.urlsplit(download_url).path)
    suffix = Path(path).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix or "") else ".pdf"


def _safe_title(value: Any) -> str:
    title = unicodedata.normalize("NFC", str(value or "document"))
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(". ")
    return title.encode("utf-8")[:180].decode("utf-8", errors="ignore") or "document"


def validate_file(path: Path, extension: str) -> None:
    """Reject empty/error responses; this is not a full PDF/document parser."""
    if path.stat().st_size == 0:
        raise PermanentApiError("empty_file")
    with path.open("rb") as stream:
        prefix = stream.read(1024)
    clean = (prefix[3:] if prefix.startswith(b"\xef\xbb\xbf") else prefix).lstrip()
    if re.match(br"(?:<!doctype\s+html|<html\b)", clean, re.IGNORECASE):
        raise PermanentApiError("html_instead_of_document")
    if extension == ".pdf":
        valid = b"%PDF-" in prefix
    elif extension in {".docx", ".xlsx", ".pptx", ".ofd", ".zip"}:
        valid = prefix.startswith(b"PK\x03\x04")
    elif extension in {".doc", ".xls", ".ppt"}:
        valid = prefix.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
        valid = valid or (extension == ".doc" and clean.startswith(b"{\\rtf"))
    elif extension in {".jpg", ".jpeg"}:
        valid = prefix.startswith(b"\xff\xd8\xff")
    elif extension == ".png":
        valid = prefix.startswith(b"\x89PNG\r\n\x1a\n")
    elif extension == ".gif":
        valid = prefix.startswith((b"GIF87a", b"GIF89a"))
    elif extension in {".tif", ".tiff"}:
        valid = prefix.startswith((b"II*\x00", b"MM\x00*"))
    elif extension == ".bmp":
        valid = prefix.startswith(b"BM")
    elif extension == ".json":
        raise PermanentApiError("unverified_json_document")
    else:
        raise PermanentApiError("unsupported_file_format")
    if not valid:
        raise PermanentApiError("invalid_document_header")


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
        temporary_path = None
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response, tempfile.NamedTemporaryFile(
                dir=destination.parent, delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
                written = 0
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    temporary.write(chunk)
                    written += len(chunk)
                expected = response.headers.get("Content-Length")
                if expected is not None and written != int(expected):
                    raise TransientDownloadError("truncated_response")
            validate_file(temporary_path, destination.suffix.lower())
            temporary_path.replace(destination)
            return
        except urllib.error.HTTPError as error:
            last_error = error
            status = _error_status(error)
            if status is None:
                raise PermanentApiError(f"http_{error.code}") from error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                http.client.HTTPException, TransientDownloadError) as error:
            last_error = error
            if attempt < attempts:
                sleeper(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    raise TransientDownloadError("file_attempts_exhausted") from last_error


def _unique_destination(output_dir: Path, title: str, extension: str, used: set) -> Path:
    stem = title[:-len(extension)] if title.lower().endswith(extension) else title
    candidate = output_dir / f"{stem}{extension}"
    serial = 2
    while candidate.name.casefold() in {path.name.casefold() for path in used} or candidate.exists():
        candidate = output_dir / f"{stem}_{serial}{extension}"
        serial += 1
    used.add(candidate)
    return candidate


def run(
    raw_url: str,
    output_dir: Path,
    *,
    timeout: float = REQUEST_TIMEOUT,
    download_timeout: float = DOWNLOAD_TIMEOUT,
    attempts: int = ATTEMPTS,
    receipt_authorized: bool = False,
    lawyer_id: Optional[str] = None,
    lawyers_config: Path = DEFAULT_PATH,
    identity_method: str = "sjhm",
    identity_attempts: int = 2,
    identity_only: bool = False,
    fetcher: Optional[Callable] = None,
    downloader: Optional[Callable] = None,
    receipt_sender: Optional[Callable] = None,
    gate_checker: Optional[Callable] = None,
    identity_checker: Optional[Callable] = None,
) -> Dict[str, Any]:
    if not 1 <= attempts <= ATTEMPTS:
        raise ValueError("attempts_must_be_between_1_and_3")
    if not all(math.isfinite(value) and value > 0 for value in (timeout, download_timeout)):
        raise ValueError("timeouts_must_be_positive_and_finite")
    fetcher = fetcher or fetch_documents
    downloader = downloader or download_file
    receipt_sender = receipt_sender or confirm_receipt
    gate_checker = gate_checker or identity_gate
    identity_checker = identity_checker or verify_identity_candidates
    session = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def requester(*args, **kwargs):
        return request_json(*args, **kwargs, opener=session)

    params = extract_url_params(raw_url)
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    output_dir = Path(tempfile.mkdtemp(prefix="zxfw-", dir=output_dir))
    manifest_path = output_dir / "download-manifest.json"
    manifest: Dict[str, Any] = {
        "platform": "zxfw",
        "status": "downloading",
        "output_dir": str(output_dir.resolve()),
        "manifest_path": str(manifest_path.resolve()),
        "receipt": {"status": "not_requested"},
        "identity": {"status": "not_checked"},
        "documents": [],
    }
    try:
        manifest["identity"] = gate_checker(params, timeout=timeout, requester=requester)
        if manifest["identity"]["status"] == "required":
            manifest["identity"] = identity_checker(
                params, timeout=timeout, config_path=lawyers_config,
                lawyer_id=lawyer_id, method=identity_method, requester=requester,
                max_attempts=identity_attempts,
            )
        identity_status = manifest["identity"]["status"]
        if identity_status not in {"not_required", "verified"}:
            manifest["status"] = "needs_config" if identity_status == "needs_config" else "identity_blocked"
            return manifest
        if identity_only:
            manifest["receipt"] = {"status": "not_requested", "reason": "identity_only_mode"}
            manifest["status"] = "identity_checked"
            return manifest
        if receipt_authorized:
            manifest["receipt"] = receipt_sender(params, timeout=timeout, requester=requester)
        documents, attempts_used = fetcher(params, timeout=timeout, attempts=attempts, requester=requester)
        manifest["api_attempts"] = attempts_used
        used_paths: set = {manifest_path}
        failures = []
        for index, item in enumerate(documents, start=1):
            if not isinstance(item, dict) or not item.get("wjlj") or not item.get("c_wsmc"):
                failures.append({"index": index, "reason": "missing_name_or_download_url"})
                continue
            title = _safe_title(item.get("c_wsmc"))
            extension = _safe_extension(item.get("c_wjgs"), str(item["wjlj"]))
            destination = _unique_destination(output_dir, title, extension, used_paths)
            try:
                downloader(str(item["wjlj"]), destination, timeout=download_timeout, attempts=attempts)
                validate_file(destination, extension)
            except Exception as error:
                reason = str(error) if isinstance(error, (PermanentApiError, TransientDownloadError)) else type(error).__name__
                failures.append({"index": index, "name": title, "reason": reason})
                continue
            manifest["documents"].append({
                "name": title,
                "file": str(destination.resolve()),
                "court_name": item.get("c_fymc"),
                "document_id": item.get("c_wsbh"),
                "format": item.get("c_wjgs"),
            })
        manifest["status"] = (
            "empty" if not documents else "downloaded" if not failures
            else "partial" if manifest["documents"] else "error"
        )
        manifest["document_count"] = len(documents)
        manifest["failures"] = failures
        return manifest
    except Exception as error:
        manifest["status"] = "error"
        manifest["reason"] = (
            str(error) if isinstance(error, (PermanentApiError, TransientDownloadError))
            else type(error).__name__
        )
        return manifest
    finally:
        with manifest_path.open("x", encoding="utf-8") as stream:
            os.chmod(manifest_path, 0o600)
            stream.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="ZXFW delivery URL from the SMS")
    parser.add_argument("--output", required=True, type=Path, help="staging base; each run creates a private subdirectory")
    parser.add_argument("--timeout", type=float, default=REQUEST_TIMEOUT, help="list/receipt network timeout in seconds")
    parser.add_argument("--download-timeout", type=float, default=DOWNLOAD_TIMEOUT, help="file network timeout in seconds")
    parser.add_argument("--attempts", type=int, default=ATTEMPTS, help="list/file attempts, 1-3; receipt is sent once")
    parser.add_argument("--confirm-receipt", action="store_true", help="explicitly authorize writing a court receipt before listing")
    parser.add_argument("--lawyer-id", help="profile ID matching the delivery recipient")
    parser.add_argument("--lawyers-config", type=Path, default=DEFAULT_PATH, help="private lawyer configuration")
    parser.add_argument("--identity-method", choices=("sjhm", "zjhm"), default="sjhm", help="phone or document-number last four")
    parser.add_argument("--identity-attempts", type=int, default=2, help="identity attempts per delivery, 1-2")
    parser.add_argument("--identity-only", action="store_true",
                        help="verify identity only; never send receipt or fetch the document list")
    args = parser.parse_args()
    try:
        manifest = run(
            args.url, args.output, timeout=args.timeout, download_timeout=args.download_timeout,
            attempts=args.attempts, receipt_authorized=args.confirm_receipt,
            lawyer_id=args.lawyer_id, lawyers_config=args.lawyers_config, identity_method=args.identity_method,
            identity_attempts=args.identity_attempts,
            identity_only=args.identity_only,
        )
    except (ValueError, OSError) as error:
        print(json.dumps({"status": "error", "reason": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest.get("status") in {"downloaded", "identity_checked"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
