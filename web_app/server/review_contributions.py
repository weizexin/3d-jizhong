#!/usr/bin/env python3
"""在服务器本地审阅校园投稿，管理已完成投稿的私有备份。"""

from argparse import ArgumentParser
from contextlib import contextmanager
import fcntl
from getpass import getuser
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlencode

from contribution_store import (
    CONTEXT_IDENTIFIER, SUBMISSION_ID, read_json, sync_directory, timestamp, write_json,
)


DEFAULT_STATE = Path("/var/lib/jizhong-campus-contributions")
SITE_URL = "https://campus.bi1wjd.tech/"
STATUSES = ("new", "checking", "adopted", "deferred", "duplicate")


@contextmanager
def review_lock(root, *, write=False):
    descriptor = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield
    finally:
        os.close(descriptor)


def submissions(root):
    completed = root / "submissions"
    if completed.is_symlink() or (root / "reviews").is_symlink():
        raise ValueError("投稿和审阅目录应直接存放在私有数据目录下。")
    return sorted(
        folder.name for folder in completed.iterdir()
        if SUBMISSION_ID.fullmatch(folder.name) and folder.is_dir()
    )


def load_case(root, case_id):
    if not SUBMISSION_ID.fullmatch(case_id):
        raise ValueError("投稿编号应为 32 位小写十六进制字符。")
    source = root / "submissions" / case_id / "submission.json"
    if source.is_symlink() or source.parent.is_symlink() or not source.is_file():
        raise ValueError(f"找不到已完成的投稿 {case_id}。")
    return read_json(source)


def review_history(root, case_id):
    record = root / "reviews" / (case_id + ".json")
    return read_json(record)["history"] if record.is_file() else []


def current_review(root, case_id):
    history = review_history(root, case_id)
    return history[-1] if history else {"status": "new"}


def list_cases(root, status):
    result = []
    for case_id in submissions(root):
        current = current_review(root, case_id)
        if status and current["status"] != status:
            continue
        case = load_case(root, case_id)
        row = {
            key: case[key] for key in
            ("id", "submittedAt", "location", "photoCount", "landmarkId", "modelVersion") if key in case
        }
        for key in ("status", "adoptedVersion", "duplicateOf"):
            if key in current:
                row[key] = current[key]
        result.append(row)
    return sorted(result, key=lambda case: (case["submittedAt"], case["id"]), reverse=True)


def record_review(root, args):
    case_id = args.case_id
    load_case(root, case_id)
    if args.status == "adopted":
        if not args.version or not CONTEXT_IDENTIFIER.fullmatch(args.version):
            raise ValueError("标为采用时，请用 --version 填写发布版本。")
    elif args.version:
        raise ValueError("--version 仅用于标记采用。")

    if args.status == "duplicate":
        if not args.same_as or args.same_as == case_id:
            raise ValueError("合并重复投稿时，请用 --same-as 提供另一条投稿编号。")
        load_case(root, args.same_as)
        if current_review(root, args.same_as)["status"] == "duplicate":
            raise ValueError("请关联到原始投稿编号。")
        for existing in list_cases(root, "duplicate"):
            if existing["duplicateOf"] == case_id:
                raise ValueError("该投稿已有其他重复项。请先重新关联这些重复项。")
    elif args.same_as:
        raise ValueError("--same-as 仅用于合并重复投稿。")

    event = {
        "status": args.status,
        "reviewedAt": timestamp(),
        "reviewedBy": args.by,
        "note": args.note,
    }
    if args.version:
        event["adoptedVersion"] = args.version
    if args.same_as:
        event["duplicateOf"] = args.same_as

    reviews = root / "reviews"
    reviews.mkdir(mode=0o700, exist_ok=True)
    history = review_history(root, case_id)
    if history and all(history[-1].get(key) == value for key, value in event.items() if key != "reviewedAt"):
        return {"id": case_id, **history[-1]}
    history.append(event)
    write_json(reviews / (case_id + ".json"), {"id": case_id, "history": history})
    sync_directory(reviews)
    sync_directory(root)
    return {"id": case_id, **event}


def contributor_names(root, version):
    names = set()
    for row in list_cases(root, "adopted"):
        if version and row["adoptedVersion"] != version:
            continue
        case = load_case(root, row["id"])
        if case.get("creditOnGithub") is True and case.get("nickname"):
            names.add(case["nickname"])
    return sorted(names, key=lambda name: (name.casefold(), name))


def viewpoint_link(case):
    """Use the campus link format to open a privately archived viewpoint."""
    parameters = {}
    if case.get("landmarkId"):
        parameters["place"] = case["landmarkId"]
    if pose := case.get("viewpoint"):
        points = (*pose["position"], *pose["target"])
        parameters["camera"] = ",".join(f"{coordinate:.3f}" for coordinate in points)
        if pose.get("mode"):
            parameters["mode"] = pose["mode"]
    if not parameters:
        return None
    if case.get("modelVersion"):
        parameters["rev"] = case["modelVersion"]
    return SITE_URL + "?" + urlencode(parameters)


def payload_files(root, case_ids):
    for case_id in case_ids:
        folder = root / "submissions" / case_id
        if folder.is_symlink():
            raise ValueError(f"投稿 {case_id} 的目录不能使用符号链接。")
        load_case(root, case_id)
        for path in sorted(folder.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"投稿 {case_id} 含有符号链接。")
            if path.is_file() and not path.name.startswith(".json-"):
                yield path.relative_to(root)

        review = root / "reviews" / (case_id + ".json")
        if review.is_symlink():
            raise ValueError(f"投稿 {case_id} 的审阅记录不能使用符号链接。")
        if review.is_file():
            yield review.relative_to(root)


def checksum(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def copy_payload(source, destination, paths):
    files = {}
    for path in paths:
        target = destination / path
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (source / path).open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
            writer.flush()
            os.fsync(writer.fileno())
        files[path.as_posix()] = checksum(target)
    return files


def verify_photos(root, case_ids, files):
    for case_id in case_ids:
        case = load_case(root, case_id)
        if case.get("id") != case_id or len(case["photos"]) != case["photoCount"]:
            raise ValueError(f"投稿 {case_id} 的照片数量或编号与归档摘要不一致。")
        for photo in case["photos"]:
            path = f"submissions/{case_id}/{photo['path']}"
            if files.get(path) != photo["sha256"]:
                raise ValueError(f"投稿 {case_id} 的原图与上传记录不一致（第 {photo['index'] + 1} 张）。")


@contextmanager
def new_private_directory(path):
    path.mkdir(mode=0o700)
    try:
        yield
        for directory, _, _ in os.walk(path, topdown=False):
            sync_directory(directory)
        sync_directory(path.parent)
    except BaseException:
        shutil.rmtree(path)
        raise


def separate_destination(source, destination):
    if destination.resolve().is_relative_to(source.resolve()):
        raise ValueError("目标目录应位于源目录以外。")


def create_backup(root, destination):
    separate_destination(root, destination)
    case_ids = submissions(root)
    with new_private_directory(destination):
        (destination / "submissions").mkdir(mode=0o700)
        files = copy_payload(root, destination, payload_files(root, case_ids))
        verify_photos(destination, case_ids, files)
        manifest = {"format": 1, "createdAt": timestamp(), "caseCount": len(case_ids), "files": files}
        write_json(destination / "snapshot.json", manifest)
    return {"backup": str(destination), "caseCount": len(case_ids), "fileCount": len(files)}


def verify_backup(snapshot):
    manifest = read_json(snapshot / "snapshot.json")
    if not isinstance(manifest, dict) or manifest.get("format") != 1 or not isinstance(manifest.get("files"), dict):
        raise ValueError("这不是有效的投稿快照。")
    case_ids = submissions(snapshot)
    paths = list(payload_files(snapshot, case_ids))
    files = manifest["files"]
    if len(case_ids) != manifest.get("caseCount") or set(files) != {path.as_posix() for path in paths}:
        raise ValueError("快照的文件清单和实际文件不一致。")
    for path in paths:
        if checksum(snapshot / path) != files[path.as_posix()]:
            raise ValueError(f"快照校验失败（{path} 内容不同）。")
    verify_photos(snapshot, case_ids, files)
    return manifest, paths


def restore_backup(snapshot, destination):
    separate_destination(snapshot, destination)
    manifest, paths = verify_backup(snapshot)
    with new_private_directory(destination):
        for name in ("submissions", "pending", "incoming"):
            (destination / name).mkdir(mode=0o700)
        if copy_payload(snapshot, destination, paths) != manifest["files"]:
            raise ValueError("恢复过程中快照内容发生变化。")
    return {"restored": str(destination), "caseCount": manifest["caseCount"], "fileCount": len(paths)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE, help="私有投稿存放目录")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="列出已完成的投稿")
    listing.add_argument("--status", choices=STATUSES)
    show = commands.add_parser("show", help="查看一条投稿和审阅记录")
    show.add_argument("case_id")
    review = commands.add_parser("review", help="记录审阅决定")
    review.add_argument("case_id")
    review.add_argument("status", choices=STATUSES)
    review.add_argument("--version")
    review.add_argument("--same-as")
    review.add_argument("--note", default="")
    review.add_argument("--by", default=getuser())
    contributors = commands.add_parser("contributors", help="仅列出已采用及已同意公开的昵称")
    contributors.add_argument("--version")
    backup = commands.add_parser("backup", help="备份已完成的投稿、原图和审阅记录")
    backup.add_argument("destination", type=Path)
    verify = commands.add_parser("verify", help="校验快照")
    verify.add_argument("snapshot", type=Path)
    restore = commands.add_parser("restore", help="将快照恢复到新的私有目录")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "verify":
            manifest, paths = verify_backup(args.snapshot)
            result = {"verified": str(args.snapshot), "caseCount": manifest["caseCount"], "fileCount": len(paths)}
        elif args.command == "restore":
            result = restore_backup(args.snapshot, args.destination)
        else:
            with review_lock(args.state, write=args.command == "review"):
                if args.command == "list":
                    result = list_cases(args.state, args.status)
                elif args.command == "show":
                    result = load_case(args.state, args.case_id)
                    result["reviewHistory"] = review_history(args.state, args.case_id)
                    result["directory"] = str((args.state / "submissions" / args.case_id).resolve())
                    if view_url := viewpoint_link(result):
                        result["viewUrl"] = view_url
                elif args.command == "review":
                    result = record_review(args.state, args)
                elif args.command == "contributors":
                    result = contributor_names(args.state, args.version)
                else:
                    result = create_backup(args.state, args.destination)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
