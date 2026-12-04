"""Capture raw HTTP evidence; acquisition time is never publisher observation time."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.fragment):
        raise ValueError("source URL must be HTTPS without credentials or a fragment")
    return url


def capture(url, output_root, *, provider_id, upstream_group=None,
            timeout=30, max_bytes=8_000_000, opener=urlopen):
    """Publish a complete immutable-name directory, or no completed capture.

    Provider/group labels are caller declarations. HTTP Date/Last-Modified are
    untrusted publisher headers, never substitutes for quote or feature times.
    """
    validate_url(url)
    if not isinstance(provider_id, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", provider_id):
        raise ValueError("provider_id must be a stable simple identifier")
    if upstream_group is not None and (not isinstance(upstream_group, str) or not upstream_group.strip()):
        raise ValueError("upstream_group must be nonempty or null")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")
    if type(timeout) is not int or not 1 <= timeout <= 120:
        raise ValueError("timeout must be an integer from 1 to 120 seconds")
    started = utc_now()
    request = Request(url, headers={"User-Agent": "M99-source-evidence/1.0", "Accept-Encoding": "identity"})
    with opener(request, timeout=timeout) as response:
        status = response.status
        final_url = validate_url(response.geturl())
        if status != 200:
            raise ValueError("only complete HTTP 200 responses can be captured")
        chunks, size = [], 0
        while True:
            chunk = response.read(min(65536, max_bytes + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > max_bytes:
                raise ValueError("response exceeds capture size limit")
        body = b"".join(chunks)
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) != len(body)):
            raise ValueError("response Content-Length does not match captured bytes")
        if not body:
            raise ValueError("empty responses are not evidence")
        # Do not archive cookies, authorization or arbitrary sensitive headers.
        headers = {k: response.headers.get(k) for k in
                   ("Content-Type", "Content-Encoding", "Content-Length", "Date", "Last-Modified", "ETag")
                   if response.headers.get(k) is not None}
    finished = utc_now()
    digest = hashlib.sha256(body).hexdigest()
    receipt = {
        "schema_version": 1, "status": "RAW_CAPTURE_ONLY", "request_url": url,
        "response_url": final_url, "http_status": status, "response_headers": headers,
        "request_started_at_utc": started, "retrieved_at_utc": finished,
        "body_file": "response.bin", "body_sha256": digest, "body_bytes": len(body),
        "provider_id": provider_id, "declared_upstream_group": upstream_group,
        "publisher_observed_at_utc": None, "fixture_identity_verified": False,
        "upstream_independence_verified": False, "trusted_timestamp_verified": False,
        "production_ready": False,
        "interpretation": "Local receipt of raw response bytes only; no field extraction, source authentication, prematch eligibility or freshness attestation.",
    }
    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    staged, destination = root / (".pending-" + token), root / (provider_id + "-" + token)
    staged.mkdir()
    try:
        (staged / "response.bin").write_bytes(body)
        (staged / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.rename(destination)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    return destination, receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--provider-id", required=True)
    parser.add_argument("--upstream-group")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        path, receipt = capture(args.url, args.output_dir, provider_id=args.provider_id,
                                upstream_group=args.upstream_group)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "CAPTURE_FAILED", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"status": receipt["status"], "capture_directory": str(path),
                      "body_sha256": receipt["body_sha256"], "retrieved_at_utc": receipt["retrieved_at_utc"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
