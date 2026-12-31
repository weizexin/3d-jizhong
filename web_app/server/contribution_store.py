"""Private storage for original photos and the field notes that accompany them."""

from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
import json
import os
from pathlib import Path
import secrets
import shutil
from tempfile import NamedTemporaryFile
from threading import Lock
import time


PHOTO_LIMIT = 15 * 1024 * 1024
DRAFT_LIFETIME = 24 * 60 * 60
SAFE_INTEGER = (1 << 53) - 1


class SubmissionError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json(path, data):
    with NamedTemporaryFile(
        mode="w", dir=path.parent, prefix=".json-", encoding="utf-8", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def image_format(header):
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n") and header[12:16] == b"IHDR":
        return "png", "image/png"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "image/gif"
    if header.startswith(b"RIFF") and header[8:16] in (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X"):
        return "webp", "image/webp"
    if len(header) >= 16 and header[4:8] == b"ftyp":
        last = int.from_bytes(header[:4], "big")
        brands = {header[8:12], *(header[i:i+4] for i in range(16, min(last, len(header)) - 3, 4))}
        if brands & {b"avif", b"avis"}:
            return "avif", "image/avif"
        if brands & {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs"}:
            return "heic", "image/heic"
        if brands & {b"mif1", b"msf1"}:
            return "heif", "image/heif"
    raise SubmissionError(415, "请选择 JPEG、PNG、WebP、GIF、AVIF 或 HEIC/HEIF 照片。")


class ContributionStore:
    def __init__(self, root):
        self.pending = root / "pending"
        self.submissions = root / "submissions"
        self.incoming = root / "incoming"
        for directory in (root, self.pending, self.submissions, self.incoming):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.locks = tuple(Lock() for _ in range(64))
        self.maintenance = Lock()
        self.next_cleanup = 0

    def lock(self, submission_id):
        return self.locks[int(submission_id[:2], 16) % len(self.locks)]

    def clean_stale(self):
        with self.maintenance:
            now = time.time()
            if now < self.next_cleanup:
                return
            self.next_cleanup = now + 900
            for directory in self.pending.iterdir():
                if len(directory.name) != 32 or any(c not in "0123456789abcdef" for c in directory.name):
                    continue
                with self.lock(directory.name):
                    if directory.is_dir() and now - directory.stat().st_mtime > DRAFT_LIFETIME:
                        shutil.rmtree(directory)
            for directory in self.incoming.iterdir():
                try:
                    if now - directory.stat().st_mtime > DRAFT_LIFETIME:
                        shutil.rmtree(directory)
                except FileNotFoundError:
                    continue

    def create(self, data):
        if not isinstance(data, dict):
            raise SubmissionError(400, "提交内容格式有误。")
        location, details, count = data.get("location"), data.get("details"), data.get("photoCount")
        if not isinstance(location, str) or not isinstance(details, str):
            raise SubmissionError(400, "请填写有效的地点和说明。")
        nickname, credit = data.get("nickname", ""), data.get("creditOnGithub", False)
        if not isinstance(nickname, str) or type(credit) is not bool:
            raise SubmissionError(400, "昵称或署名选择的格式有误。")
        location, details, nickname = location.strip(), details.strip(), nickname.strip()
        try:
            location_length = len(location.encode("utf-16-le")) // 2
            details_length = len(details.encode("utf-16-le")) // 2
            nickname_length = len(nickname.encode("utf-16-le")) // 2
        except UnicodeError as error:
            raise SubmissionError(400, "说明文字编码有误。") from error
        if location_length > 160 or details_length > 6000:
            raise SubmissionError(400, "地点最多 160 字，说明最多 6000 字。")
        if nickname_length > 40:
            raise SubmissionError(400, "昵称最多 40 字。")
        if type(count) is not int or not 0 <= count <= SAFE_INTEGER:
            raise SubmissionError(400, "照片数量有误。")
        if not details and not count:
            raise SubmissionError(400, "请填写说明或选择至少一张照片。")
        self.clean_stale()
        submission_id, token = secrets.token_hex(16), secrets.token_urlsafe(32)
        folder = self.pending / submission_id
        folder.mkdir(mode=0o700)
        try:
            (folder / "photos").mkdir(mode=0o700)
            write_json(folder / "draft.json", {
                "id": submission_id, "createdAt": timestamp(), "location": location,
                "details": details, "photoCount": count, "tokenDigest": digest(token),
                "nickname": nickname, "creditOnGithub": bool(nickname and credit),
            })
            sync_directory(folder)
            sync_directory(self.pending)
        except BaseException:
            shutil.rmtree(folder)
            raise
        return {"id": submission_id, "token": token}

    def locate(self, submission_id, token):
        for root in (self.pending, self.submissions):
            folder = root / submission_id
            if folder.is_dir():
                draft = read_json(folder / "draft.json")
                if compare_digest(draft["tokenDigest"], digest(token)):
                    if root == self.pending and time.time() - folder.stat().st_mtime > DRAFT_LIFETIME:
                        break
                    return folder, draft
        raise SubmissionError(404, "找不到这次提交。请重新填写并提交。")

    def check_upload(self, submission_id, token, index):
        with self.lock(submission_id):
            _, draft = self.locate(submission_id, token)
            if index >= draft["photoCount"]:
                raise SubmissionError(400, "照片序号有误。")

    def attach(self, submission_id, token, index, temporary, photo):
        with self.lock(submission_id):
            folder, draft = self.locate(submission_id, token)
            if index >= draft["photoCount"]:
                raise SubmissionError(400, "照片序号有误。")
            target = folder / "photos" / str(index)
            if target.is_dir():
                existing = read_json(target / "record.json")
                if existing["sha256"] == photo["sha256"]:
                    return
                raise SubmissionError(409, "这一张照片已上传。修改照片后请重新发起提交。")
            if folder.parent == self.submissions:
                raise SubmissionError(409, "这次提交已完成。")
            temporary.rename(target)
            os.utime(folder)
            sync_directory(target.parent)

    def complete(self, submission_id, token):
        with self.lock(submission_id):
            folder, draft = self.locate(submission_id, token)
            if folder.parent == self.submissions:
                return {"id": submission_id}
            photos = [read_json(slot / "record.json") for slot in (folder / "photos").iterdir()]
            if len(photos) != draft["photoCount"]:
                raise SubmissionError(409, "还有照片没有上传完成。请重试。")
            summary = {
                key: draft[key] for key in ("id", "createdAt", "location", "details", "photoCount")
            }
            summary["nickname"] = draft.get("nickname", "")
            summary["creditOnGithub"] = bool(summary["nickname"] and draft.get("creditOnGithub") is True)
            summary["submittedAt"] = timestamp()
            summary["photos"] = sorted(photos, key=lambda photo: photo["index"])
            write_json(folder / "submission.json", summary)
            sync_directory(folder)
            folder.rename(self.submissions / submission_id)
            sync_directory(self.pending)
            sync_directory(self.submissions)
            return {"id": submission_id}

    def cancel(self, submission_id, token):
        with self.lock(submission_id):
            folder, _ = self.locate(submission_id, token)
            if folder.parent == self.submissions:
                raise SubmissionError(409, "这次提交已完成。")
            shutil.rmtree(folder)
            sync_directory(self.pending)
