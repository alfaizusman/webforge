#!/usr/bin/env python3
"""WebForge upload step.

Uploads the built IPA to the host(s) chosen in the workflow (WF_UPLOAD_HOST:
gofile / dropdrive / both) and writes download links to $GITHUB_STEP_SUMMARY.

Tokens come from environment secrets only (GOFILE_TOKEN / DROPDRIVE_TOKEN)
and are never printed. Without tokens both hosts upload anonymously.

DropDrive flow follows https://dropdrive.rip/api-docs:
config -> (anonymous: proof-of-work) -> init -> s3 parts or node chunks ->
complete. A browser User-Agent is sent to dropdrive.rip because its CDN
blocks plain script clients (Cloudflare error 1010, seen in NXForge runs);
if the config call is still blocked, documented defaults are used instead.
"""

import hashlib
import json
import math
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15"
)

DROPDRIVE_BASE = "https://dropdrive.rip"


def write_summary(lines):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    text = "\n".join(lines) + "\n"
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(text)
    print(text)


def http_json(request):
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def upload_gofile(ipa_path):
    """Upload to GoFile (guest, or account if GOFILE_TOKEN is set).

    Returns the download page URL.
    """
    headers = {"User-Agent": BROWSER_USER_AGENT}

    servers_request = urllib.request.Request(
        "https://api.gofile.io/servers", headers=headers
    )
    servers = http_json(servers_request)
    server_list = (servers.get("data") or {}).get("servers") or []
    if not server_list:
        raise RuntimeError(f"GoFile returned no upload servers: {servers}")
    server = server_list[0]["name"]

    boundary = uuid.uuid4().hex
    token = os.environ.get("GOFILE_TOKEN", "").strip()
    body = bytearray()
    if token:
        body += f"--{boundary}\r\n".encode()
        body += b'Content-Disposition: form-data; name="token"\r\n\r\n'
        body += token.encode() + b"\r\n"
    body += f"--{boundary}\r\n".encode()
    body += (
        f'Content-Disposition: form-data; name="file"; '
        f'filename="{ipa_path.name}"\r\n'
    ).encode()
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    body += ipa_path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()

    upload_headers = dict(headers)
    upload_headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    if token:
        upload_headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(
        f"https://{server}.gofile.io/contents/uploadfile",
        data=bytes(body),
        headers=upload_headers,
        method="POST",
    )
    result = http_json(request)
    download_page = (result.get("data") or {}).get("downloadPage")
    if not download_page:
        raise RuntimeError(f"GoFile upload failed: {result}")
    return download_page


def dropdrive_request(path, token, payload=None):
    headers = {"User-Agent": BROWSER_USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
        method = "POST"
    request = urllib.request.Request(
        DROPDRIVE_BASE + path, data=data, headers=headers, method=method
    )
    return http_json(request)


def solve_pow(challenge, difficulty):
    """Find a nonce so sha256(challenge + nonce) has >= difficulty
    leading zero bits (anonymous DropDrive uploads)."""
    nonce = 0
    while True:
        digest = hashlib.sha256(f"{challenge}{nonce}".encode()).digest()
        leading_zero_bits = 0
        for byte in digest:
            if byte == 0:
                leading_zero_bits += 8
            else:
                leading_zero_bits += 8 - byte.bit_length()
                break
        if leading_zero_bits >= difficulty:
            return str(nonce)
        nonce += 1


def upload_dropdrive(ipa_path):
    """Upload to DropDrive (anonymous, or account if DROPDRIVE_TOKEN set).

    Returns the download page URL.
    """
    token = os.environ.get("DROPDRIVE_TOKEN", "").strip()
    file_size = ipa_path.stat().st_size
    data = ipa_path.read_bytes()

    # Limits; fall back to documented defaults if the CDN blocks config.
    chunk_size = 100_000_000
    try:
        config = dropdrive_request("/api/config", token)
        chunk_size = int(config.get("chunkSizeBytes") or chunk_size)
    except (urllib.error.URLError, OSError, ValueError):
        print("warning: DropDrive config unreachable, using defaults")

    init_payload = {
        "fileName": ipa_path.name,
        "fileSize": file_size,
        "totalChunks": max(1, math.ceil(file_size / chunk_size)),
    }

    if not token:
        pow_result = dropdrive_request("/api/upload/pow-challenge", token)
        if not pow_result.get("skipPow"):
            challenge = pow_result["challenge"]
            difficulty = int(pow_result.get("difficulty") or 20)
            init_payload["powChallenge"] = challenge
            init_payload["powNonce"] = solve_pow(challenge, difficulty)

    init = dropdrive_request("/api/upload/init", token, init_payload)
    if not init.get("success"):
        raise RuntimeError(f"DropDrive init failed: {init}")
    session_id = init["sessionId"]
    upload_token = init.get("uploadToken")

    if init.get("uploadBackend") == "s3":
        part_size = int(init.get("partSize") or chunk_size)
        parts = []
        if init.get("uploadMode") == "single" and init.get("uploadUrl"):
            etag = put_bytes(init["uploadUrl"], data)
            parts.append({"PartNumber": 1, "ETag": etag})
        else:
            part_count = int(init.get("partCount") or math.ceil(file_size / part_size))
            for part_number in range(1, part_count + 1):
                signed = dropdrive_request(
                    "/api/upload/s3-part",
                    token,
                    {
                        "sessionId": session_id,
                        "uploadToken": upload_token,
                        "partNumber": part_number,
                    },
                )
                chunk = data[(part_number - 1) * part_size : part_number * part_size]
                etag = put_bytes(signed["url"], chunk)
                parts.append({"PartNumber": part_number, "ETag": etag})
        assembled = dropdrive_request(
            "/api/upload/s3-complete",
            token,
            {"sessionId": session_id, "uploadToken": upload_token, "parts": parts},
        )
        if not assembled.get("success"):
            raise RuntimeError(f"DropDrive s3-complete failed: {assembled}")
    else:
        storage_url = init["storageServerUrl"].rstrip("/")
        node_chunk = int(init.get("chunkSize") or chunk_size)
        total_chunks = max(1, math.ceil(file_size / node_chunk))
        for index in range(total_chunks):
            chunk = data[index * node_chunk : (index + 1) * node_chunk]
            suffix = "?last=1" if index == total_chunks - 1 else ""
            request = urllib.request.Request(
                f"{storage_url}/files/{session_id}/{index}{suffix}",
                data=chunk,
                headers={
                    "User-Agent": BROWSER_USER_AGENT,
                    "Content-Type": "application/octet-stream",
                },
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=300) as response:
                response.read()

    complete_payload = {"sessionId": session_id}
    if upload_token:
        complete_payload["uploadToken"] = upload_token
    complete = dropdrive_request("/api/upload/complete", token, complete_payload)
    if not complete.get("success"):
        raise RuntimeError(f"DropDrive complete failed: {complete}")
    download_url = complete.get("downloadUrl") or f"/d/{complete.get('shortCode', '')}"
    if download_url.startswith("/"):
        download_url = DROPDRIVE_BASE + download_url
    return download_url


def put_bytes(url, data):
    """PUT raw bytes to a presigned URL; return the ETag header verbatim."""
    request = urllib.request.Request(url, data=data, method="PUT")
    with urllib.request.urlopen(request, timeout=300) as response:
        response.read()
        etag = response.headers.get("ETag")
    if not etag:
        raise RuntimeError("presigned PUT returned no ETag")
    return etag


def main():
    host = (os.environ.get("WF_UPLOAD_HOST") or "gofile").strip().lower()
    ipa_path = Path(os.environ.get("WF_IPA_PATH", "")).expanduser()
    if not ipa_path.is_file():
        sys.exit(f"error: IPA not found at {ipa_path}")

    app_name = os.environ.get("WF_APP_NAME", "WebForge app")
    bundle_id = os.environ.get("WF_BUNDLE_ID", "")

    lines = [f"## {app_name}", ""]
    if bundle_id:
        lines.append(f"- Bundle ID: `{bundle_id}`")
    lines.append("- The IPA is also saved as a workflow artifact (7 days).")
    lines.append("")

    failures = []

    if host in ("gofile", "both"):
        try:
            link = upload_gofile(ipa_path)
            lines.append(f"- **GoFile download:** {link}")
            print(f"GoFile: {link}")
        except (urllib.error.URLError, OSError, RuntimeError, ValueError) as exc:
            failures.append(f"GoFile upload failed: {exc}")
            lines.append(f"- GoFile upload failed: {exc}")

    if host in ("dropdrive", "both"):
        try:
            link = upload_dropdrive(ipa_path)
            lines.append(f"- **DropDrive download:** {link}")
            print(f"DropDrive: {link}")
        except (urllib.error.URLError, OSError, RuntimeError, ValueError, KeyError) as exc:
            failures.append(f"DropDrive upload failed: {exc}")
            lines.append(f"- DropDrive upload failed: {exc}")

    if host not in ("gofile", "dropdrive", "both"):
        failures.append(f"unknown upload host: {host}")
        lines.append(f"- Unknown upload host: {host}")

    write_summary(lines)

    if failures:
        sys.exit("; ".join(failures))


if __name__ == "__main__":
    main()
