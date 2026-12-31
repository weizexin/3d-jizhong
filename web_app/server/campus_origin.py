#!/usr/bin/env python3
"""Serve the campus build and store visitor contributions on the same origin."""

from argparse import ArgumentParser
from collections import OrderedDict, deque
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
import time
from urllib.parse import unquote, urlsplit

from contribution_store import (
    ContributionStore, PHOTO_LIMIT, SubmissionError, image_format, sync_directory, write_json,
)

from visit_counts import VIEWS, VisitCounts


MOUNT = "/project/3d-jizhong"
API_ROOTS = ("/api/contributions", MOUNT + "/api/contributions", "/contributions")
VISIT_PATHS = ("/api/visits", MOUNT + "/api/visits")
BUSY_RESPONSE = (b"HTTP/1.0 503 Service Unavailable\r\nConnection: close\r\n"
                 b"Cache-Control: no-store\r\nRetry-After: 2\r\nContent-Length: 0\r\n\r\n")
PUBLIC_ORIGINS = (
    "https://campus.bi1wjd.tech",
    "https://bi1wjd-imini-series.tail467cc3.ts.net:10000",
)
MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".wasm": "application/wasm",
    ".glb": "model/gltf-binary",
    ".gz": "application/gzip",
    ".webp": "image/webp",
}
REQUEST = re.compile(
    r"/(?P<id>[0-9a-f]{32})(?:/photos/(?P<index>0|[1-9][0-9]{0,15})|(?P<complete>/complete))?"
)
TOKEN = re.compile(r"Bearer ([a-zA-Z0-9_-]{43})")
RANGE = re.compile(r"bytes=([0-9]{0,20})-([0-9]{0,20})")
CHUNK_SIZE = 64 * 1024


class MinuteLimits:
    def __init__(self, per_client, total):
        self.per_client = per_client
        self.total = total
        self.lock = Lock()
        self.clients = OrderedDict()
        self.recent = deque()

    @staticmethod
    def expire(bucket, now):
        while bucket and now - bucket[0] >= 60:
            bucket.popleft()

    def check(self, client):
        with self.lock:
            now = time.monotonic()
            self.expire(self.recent, now)
            if len(self.recent) >= self.total:
                raise SubmissionError(429, "操作次数过多，请稍后重试。")
            personal = self.clients.setdefault(client, deque())
            self.expire(personal, now)
            if len(personal) >= self.per_client:
                raise SubmissionError(429, "操作次数过多，请稍后重试。")
            personal.append(now)
            self.recent.append(now)
            self.clients.move_to_end(client)
            if len(self.clients) > 2048:
                self.clients.popitem(last=False)


class CampusServer(ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, address, root, state, origins):
        self.root = root
        self.store = ContributionStore(state)
        self.visits = VisitCounts(state)
        self.origins = set(origins)
        self.connections = BoundedSemaphore(128)
        self.concurrent_writes = BoundedSemaphore(12)
        self.concurrent_visits = BoundedSemaphore(8)
        self.creation_limits = MinuteLimits(per_client=12, total=180)
        self.visit_limits = MinuteLimits(per_client=120, total=3600)
        super().__init__(address, CampusHandler)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            try:
                request.settimeout(.15)
                request.sendall(BUSY_RESPONSE)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()


class CampusHandler(BaseHTTPRequestHandler):
    server_version = "CampusOrigin"
    sys_version = ""

    def setup(self):
        self.request.settimeout(30)
        super().setup()

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'")
        super().end_headers()

    def log_request(self, code="-", size="-"):
        if getattr(self, "path", "").partition("?")[0] in VISIT_PATHS:
            return
        super().log_request(code, size)

    def do_GET(self):
        self.handle_read(send_body=True)

    def do_HEAD(self):
        self.handle_read(send_body=False)

    def do_POST(self):
        self.handle_write()

    def do_PUT(self):
        self.handle_write()

    def do_DELETE(self):
        self.handle_write()

    def pathname(self):
        try:
            parsed = urlsplit(self.path)
        except ValueError as error:
            raise SubmissionError(400, "请求地址格式有误。") from error
        if parsed.scheme or parsed.netloc or not parsed.path.startswith("/"):
            raise SubmissionError(400, "请求地址格式有误。")
        return parsed.path

    @staticmethod
    def api_suffix(path):
        for prefix in API_ROOTS:
            if path == prefix or path.startswith(prefix + "/"):
                return path[len(prefix):]
        return None

    def send_json(self, status, payload):
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def validate_origin(self, *, required=False):
        origins = self.headers.get_all("Origin", [])
        if len(origins) > 1 or self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            raise SubmissionError(403, "请从校园网页发起操作。")
        if not origins:
            if required:
                raise SubmissionError(403, "请从校园网页发起操作。")
            return
        origin = origins[0]
        if origin in self.server.origins:
            return
        try:
            parsed = urlsplit(origin)
        except ValueError as error:
            raise SubmissionError(403, "请从校园网页提交资料。") from error
        if (parsed.scheme not in ("http", "https") or parsed.netloc != self.headers.get("Host")
                or parsed.path or parsed.query or parsed.fragment):
            raise SubmissionError(403, "请从校园网页提交资料。")

    def client_ip(self):
        remote = self.client_address[0]
        forwarded = self.headers.get("CF-Connecting-IP")
        if forwarded and ipaddress.ip_address(remote).is_loopback:
            try:
                return str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
        return remote

    def content_length(self, limit, *, optional=False, message="请求内容超过大小限制。"):
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding"):
            raise SubmissionError(411, "无法确定文件大小。请重新上传。")
        if not lengths and optional:
            return 0
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            raise SubmissionError(411, "无法确定请求大小。请重试。")
        value = lengths[0].lstrip("0") or "0"
        if len(value) > len(str(limit)) or int(value) > limit:
            raise SubmissionError(413, message)
        return int(value)

    def body_chunks(self, length):
        deadline = time.monotonic() + 300
        while length:
            if time.monotonic() > deadline:
                raise SubmissionError(408, "上传超时。请重试。")
            chunk = self.rfile.read1(min(length, CHUNK_SIZE))
            if not chunk:
                raise SubmissionError(400, "上传中断。请重试。")
            length -= len(chunk)
            yield chunk

    def bearer_token(self):
        match = TOKEN.fullmatch(self.headers.get("Authorization", ""))
        if not match:
            raise SubmissionError(401, "这次提交缺少上传凭证。请重新提交。")
        return match[1]

    def json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise SubmissionError(415, "请以网页表单提交资料。")
        try:
            return json.loads(b"".join(self.body_chunks(self.content_length(64 * 1024))).decode("utf-8"))
        except (ValueError, RecursionError) as error:
            raise SubmissionError(400, "提交内容格式有误。") from error

    def handle_write(self):
        try:
            path = self.pathname()
            if path in VISIT_PATHS:
                self.handle_visit()
                return
            suffix = self.api_suffix(path)
            if suffix is None:
                raise SubmissionError(404, "找不到这个提交入口。")
            self.validate_origin()
            if not self.server.concurrent_writes.acquire(blocking=False):
                raise SubmissionError(503, "提交人数较多，请稍后重试。")
            try:
                status, response = self.dispatch_write(suffix)
            finally:
                self.server.concurrent_writes.release()
        except SubmissionError as error:
            status, response = error.status, {"error": str(error)}
        except TimeoutError:
            status, response = 408, {"error": "上传超时。请重试。"}
        except (BrokenPipeError, ConnectionResetError):
            return
        except OSError:
            self.log_error("Could not persist campus contribution")
            status, response = 500, {"error": "服务器暂时无法保存。请重试。"}
        try:
            self.send_json(status, response)
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            return

    def handle_visit(self):
        if self.command != "POST":
            raise SubmissionError(405, "这个入口仅接收页面访问计数。")
        self.validate_origin(required=True)
        self.content_length(0, optional=True, message="访问计数无需请求正文。")
        query = urlsplit(self.path).query
        view = query.removeprefix("view=")
        if view not in VIEWS or query != f"view={view}":
            raise SubmissionError(400, "页面类型有误。")
        self.server.visit_limits.check(self.client_ip())
        if not self.server.concurrent_visits.acquire(blocking=False):
            raise SubmissionError(503, "访问计数暂时繁忙。")
        try:
            self.server.visits.record(view)
        except (sqlite3.Error, OSError):
            self.log_error("Could not persist campus visit count")
            raise SubmissionError(503, "访问计数暂时不可用。") from None
        finally:
            self.server.concurrent_visits.release()
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def dispatch_write(self, suffix):
        store = self.server.store
        if suffix in ("", "/") and self.command == "POST":
            self.server.creation_limits.check(self.client_ip())
            return 201, store.create(self.json_body())
        match = REQUEST.fullmatch(suffix)
        if not match:
            raise SubmissionError(404, "找不到这个提交入口。")
        submission_id = match["id"]
        token = self.bearer_token()
        if match["index"] is not None and self.command == "PUT":
            return 200, self.save_photo(submission_id, token, int(match["index"]))
        if match["complete"] and self.command == "POST":
            length = self.content_length(16, optional=True)
            if length and b"".join(self.body_chunks(length)).strip() != b"{}":
                raise SubmissionError(400, "确认提交的内容格式有误。")
            return 200, store.complete(submission_id, token)
        if not match["complete"] and match["index"] is None and self.command == "DELETE":
            store.cancel(submission_id, token)
            return 200, {"id": submission_id}
        raise SubmissionError(405, "这个提交入口不支持该操作。")

    def save_photo(self, submission_id, token, index):
        store = self.server.store
        length = self.content_length(PHOTO_LIMIT, message="单张照片不能超过 15 MB。")
        if not length:
            raise SubmissionError(400, "照片文件为空。")
        store.check_upload(submission_id, token, index)
        if shutil.disk_usage(store.incoming).free < 256 * 1024 * 1024 + length:
            raise SubmissionError(507, "后台暂时没有足够的存储空间，请稍后重试。")
        encoded_name = self.headers.get("X-Photo-Name", "")
        if len(encoded_name) > 3600:
            raise SubmissionError(400, "照片文件名过长。")
        try:
            name = unquote(encoded_name, errors="strict").replace("\\", "/").rsplit("/", 1)[-1]
        except UnicodeError as error:
            raise SubmissionError(400, "照片文件名编码有误。") from error
        name = "".join(c for c in name if c.isprintable()).strip()[:180] or "照片"
        with TemporaryDirectory(prefix="photo-", dir=store.incoming) as temporary_path:
            temporary = Path(temporary_path)
            checksum = sha256()
            chunks = iter(self.body_chunks(length))
            first = bytearray()
            while len(first) < min(length, 64):
                first.extend(next(chunks))
            extension, mime_type = image_format(first)
            storage_name = f"original.{extension}"
            with (temporary / storage_name).open("xb") as handle:
                handle.write(first)
                checksum.update(first)
                for chunk in chunks:
                    handle.write(chunk)
                    checksum.update(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            photo = {
                "index": index, "name": name, "contentType": mime_type,
                "size": length, "sha256": checksum.hexdigest(),
                "path": f"photos/{index}/{storage_name}",
            }
            write_json(temporary / "record.json", photo)
            sync_directory(temporary)
            store.attach(submission_id, token, index, temporary, photo)
        return {"size": length, "index": index}

    def static_path(self, path):
        try:
            path = unquote(path, errors="strict")
        except UnicodeError as error:
            raise SubmissionError(404, "找不到这个文件。") from error
        if "\0" in path or "\\" in path:
            raise SubmissionError(404, "找不到这个文件。")
        if path.startswith(MOUNT + "/"):
            path = path[len(MOUNT):]
        parts = path.strip("/").split("/") if path.strip("/") else ["index.html"]
        if any(part.startswith(".") for part in parts):
            raise SubmissionError(404, "找不到这个文件。")
        root = self.server.root.resolve(strict=True)
        file_path = root.joinpath(*parts).resolve(strict=True)
        if not file_path.is_relative_to(root) or not file_path.is_file():
            raise SubmissionError(404, "找不到这个文件。")
        return file_path

    def handle_read(self, *, send_body):
        try:
            path = self.pathname()
            if self.api_suffix(path) is not None or path in VISIT_PATHS:
                self.send_json(404, {"error": "找不到这个页面。"})
                return
            if path == MOUNT:
                self.send_response(301)
                self.send_header("Location", MOUNT + "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            file_path = self.static_path(path)
            handle = file_path.open("rb")
        except (OSError, RuntimeError, SubmissionError):
            self.send_error(404, "Not found")
            return
        try:
            with handle:
                self.send_static(handle, file_path, send_body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return

    def send_static(self, handle, file_path, send_body):
        metadata = os.fstat(handle.fileno())
        size = metadata.st_size
        last_modified = formatdate(metadata.st_mtime, usegmt=True)
        etag = f'"{metadata.st_mtime_ns:x}-{size:x}"'
        cached = self.headers.get("If-None-Match")
        if cached is None:
            since = self.headers.get("If-Modified-Since")
            try:
                cached = etag if since and int(metadata.st_mtime) <= int(parsedate_to_datetime(since).timestamp()) else ""
            except (TypeError, ValueError, OverflowError):
                cached = ""
        tags = [tag.strip().removeprefix("W/") for tag in cached.split(",")]
        if etag in tags or "*" in tags:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", last_modified)
            self.end_headers()
            return

        start, end, status = 0, size - 1, 200
        requested = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        if requested is not None and if_range in (None, etag, last_modified):
            match = RANGE.fullmatch(requested)
            if not match or not (match[1] or match[2]):
                start = size
            elif match[1]:
                start = int(match[1])
                if match[2]:
                    end = min(end, int(match[2]))
            elif int(match[2]):
                start = max(0, size - int(match[2]))
            else:
                start = size
            if start > end:
                self.send_response(416)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206

        extension = file_path.suffix.lower()
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", MIME_OVERRIDES.get(extension)
                         or mimetypes.guess_type(file_path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", last_modified)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if send_body:
            handle.seek(start)
            remaining = length
            while remaining:
                chunk = handle.read(min(remaining, CHUNK_SIZE))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--public-origin", action="append", default=[])
    args = parser.parse_args()
    root = args.root.absolute()
    resolved_root, state = root.resolve(strict=True), args.state.resolve()
    if state.is_relative_to(resolved_root) or resolved_root.is_relative_to(state):
        parser.error("Static files and contribution storage must use separate directory trees.")
    if not resolved_root.is_dir():
        parser.error("The static root must be a directory.")
    os.umask(0o077)
    with CampusServer((args.bind, args.port), root, state, PUBLIC_ORIGINS + tuple(args.public_origin)) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
