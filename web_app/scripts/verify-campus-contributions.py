from base64 import b64decode
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit

server_dir = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(server_dir))

from campus_origin import CampusServer
from contribution_store import ContributionStore, PHOTO_LIMIT, read_json, write_json

photo = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+Y2AoAAAAASUVORK5CYII=")


@contextmanager
def serving(static, state):
    with CampusServer(("127.0.0.1", 0), static, state, []) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


def request(port, method, path, payload=None, headers=None):
    headers = dict(headers or {})
    if isinstance(payload, dict):
        payload = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    connection = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        body = response.read()
        return response.status, json.loads(body) if response.getheader("Content-Type", "").startswith("application/json") else body
    finally:
        connection.close()


def post(port, extras, *, upload=False):
    status, draft = request(port, "POST", "/api/contributions", {
        "location": "校门牌坊", "details": "模拟投稿", "photoCount": 2 if upload else 0, **extras,
    })
    assert status == 201, (status, draft)
    endpoint = "/api/contributions/" + draft["id"]
    authorization = {"Authorization": "Bearer " + draft["token"]}
    if upload:
        oversize = {**authorization, "Content-Length": str(PHOTO_LIMIT + 1)}
        assert request(port, "PUT", endpoint + "/photos/0", b"", oversize)[0] == 413
        assert request(port, "PUT", endpoint + "/photos/0", photo, authorization)[0] == 200
        assert request(port, "PUT", endpoint + "/photos/0", photo, authorization)[0] == 200
        assert request(port, "PUT", endpoint + "/photos/1", photo, authorization)[0] == 200
    assert request(port, "POST", endpoint + "/complete", b"", authorization) == (200, {"id": draft["id"]})
    assert request(port, "GET", endpoint + "/photos/0", headers=authorization)[0] == 404
    return draft


def cli(state, *args, failure=False):
    command = [sys.executable, str(server_dir / "review_contributions.py"), "--state", str(state), *map(str, args)]
    result = subprocess.run(command, capture_output=True, text=True)
    if failure:
        assert result.returncode, result.stdout
        return result.stderr
    assert not result.returncode, result.stderr
    return json.loads(result.stdout)


with TemporaryDirectory(prefix="campus-contribution-check-") as temporary:
    root = Path(temporary)
    state = root / "state"
    static = root / "site"
    static.mkdir()
    (static / "index.html").write_text("<html>测试</html>")
    pose = {"position": [1, 2, 3], "target": [4, 5.5, 6], "mode": "orbit"}
    with serving(static, state) as port:
        published = post(port, {
            "nickname": "已同意", "creditOnGithub": True,
            "landmarkId": "gate_paifang", "viewpoint": pose, "modelVersion": "campus-v26",
            "allowPhotoDisplay": True,
        }, upload=True)
        private = post(port, {"nickname": "仅内部可见"}, upload=True)
        duplicate = post(port, {"nickname": "合并测试", "creditOnGithub": True})
        assert request(port, "POST", "/api/contributions", {
            "details": "无效位姿", "location": "", "photoCount": 0,
            "viewpoint": {"position": [1, False, 3], "target": [2, 3, 4]},
        })[0] == 400
        assert request(port, "POST", "/api/contributions", {
            "details": "无效授权", "location": "", "photoCount": 0, "allowPhotoDisplay": "yes",
        })[0] == 400
        old_store = ContributionStore(state)
        legacy = old_store.create({"location": "", "details": "启动中的旧版稿", "photoCount": 0})
        old_path = state / "pending" / legacy["id"] / "draft.json"
        older = read_json(old_path)
        older.pop("allowPhotoDisplay")
        write_json(old_path, older)
        old_store.complete(legacy["id"], legacy["token"])
        old_store.create({"location": "尚未提交", "details": "草稿", "photoCount": 0})
    print("投稿接口测试通过，双图、上传重试、15 MiB 限制、独立授权、机位字段、旧稿完成和原图隐私已核验。")

    photo_id, private_id, duplicate_id, legacy_id = [draft["id"] for draft in (published, private, duplicate, legacy)]
    assert len(cli(state, "list", "--status", "new")) == 4
    inspection = cli(state, "show", photo_id)
    assert inspection["viewpoint"] == pose
    assert inspection["allowPhotoDisplay"]
    view = parse_qs(urlsplit(inspection["viewUrl"]).query)
    assert view == {
        "place": ["gate_paifang"], "mode": ["orbit"], "rev": ["campus-v26"],
        "camera": ["1.000,2.000,3.000,4.000,5.500,6.000"],
    }
    assert not cli(state, "show", private_id)["allowPhotoDisplay"]
    assert not cli(state, "show", legacy_id)["allowPhotoDisplay"]
    cli(state, "review", photo_id, "checking", "--note", "已核图")
    cli(state, "review", photo_id, "adopted", failure=True)
    cli(state, "review", photo_id, "adopted", "--version", "v26")
    cli(state, "review", photo_id, "adopted", "--version", "v26")
    cli(state, "review", private_id, "adopted", "--version", "v26")
    cli(state, "review", duplicate_id, "duplicate", "--same-as", photo_id)
    cli(state, "review", photo_id, "duplicate", "--same-as", private_id, failure=True)
    cli(state, "review", legacy_id, "duplicate", "--same-as", duplicate_id, failure=True)
    assert cli(state, "list", "--status", "duplicate")[0]["duplicateOf"] == photo_id
    assert cli(state, "contributors", "--version", "v26") == ["已同意"]
    assert cli(state, "contributors", "--version", "v25") == []
    assert len(cli(state, "show", photo_id)["reviewHistory"]) == 2
    print("审阅状态、重复关联、幂等历史、仅导出已采用且同意的昵称测试通过。")

    backup = root / "backup"
    restored = root / "restored"
    assert cli(state, "backup", backup)["caseCount"] == 4
    assert cli(state, "verify", backup)["caseCount"] == 4
    assert cli(state, "restore", backup, restored)["caseCount"] == 4
    assert cli(state, "list") == cli(restored, "list")
    assert cli(restored, "contributors", "--version", "v26") == ["已同意"]
    assert not list((restored / "pending").iterdir())
    assert stat.S_IMODE(restored.stat().st_mode) == 0o700
    assert stat.S_IMODE((restored / "reviews" / f"{photo_id}.json").stat().st_mode) == 0o600
    assert ContributionStore(restored).complete(photo_id, published["token"]) == {"id": photo_id}
    assert (restored / "submissions" / photo_id / "photos" / "0" / "original.png").read_bytes() == photo
    cli(state, "restore", backup, restored, failure=True)
    (backup / "submissions" / photo_id / "photos" / "0" / "original.png").write_bytes(b"broken")
    cli(state, "verify", backup, failure=True)
    cli(state, "restore", backup, root / "refused", failure=True)
    assert not (root / "refused").exists()
    print("私有快照、原图和审阅全量恢复、权限、重复恢复拒绝和破坏检测通过。")
