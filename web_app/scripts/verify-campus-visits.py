"""Verify visit counting and isolation against a temporary campus origin."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
import sqlite3
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Thread
from unittest.mock import patch

server_dir = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(server_dir))

from campus_origin import MOUNT, CampusServer, MinuteLimits
from visit_counts import CAMPUS_TIMEZONE, VisitCounts


MAP_VISIT = "/api/visits?view=map"
WORLD_VISIT = "/api/visits?view=3d"


@contextmanager
def serving(static, state):
    with CampusServer(("127.0.0.1", 0), static, state, []) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def request(server, method, path, *, headers=None, body=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def same_origin(server):
    return {
        "Origin": f"http://127.0.0.1:{server.server_port}",
        "Sec-Fetch-Site": "same-origin",
    }


def check_response_headers(headers):
    assert headers["X-Content-Type-Options"] == "nosniff", headers
    assert headers["X-Frame-Options"] == "DENY", headers
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin", headers
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"], headers


def check_counting(static, state):
    with serving(static, state) as server:
        response = request(server, "HEAD", "/?view=map")
        assert response[0] == 200 and not response[2], response
        check_response_headers(response[1])
        assert request(server, "GET", "/?view=map")[0] == 200
        for method in ("GET", "HEAD"):
            response = request(server, method, MAP_VISIT)
            assert response[0] == 404 and response[1]["Cache-Control"] == "no-store", response
        assert request(server, "POST", MAP_VISIT)[0] == 403
        origin = same_origin(server)
        assert request(server, "POST", MAP_VISIT, headers={"Origin": "https://other.invalid"})[0] == 403
        assert request(server, "POST", MAP_VISIT, headers={**origin, "Sec-Fetch-Site": "cross-site"})[0] == 403
        assert request(server, "POST", MAP_VISIT, headers=origin, body=b"x")[0] == 413
        assert request(server, "POST", "/api/visits?view=unknown", headers=origin)[0] == 400
        assert not VisitCounts(state).path.exists()

        # 16:05 UTC is already the next calendar day at the campus.
        day = datetime(2026, 12, 30, 16, 5, tzinfo=timezone.utc)
        with patch("visit_counts.datetime") as clock:
            clock.now.return_value = day.astimezone(CAMPUS_TIMEZONE)
            with ThreadPoolExecutor(max_workers=4) as workers:
                visits = list(workers.map(
                    lambda path: request(server, "POST", path, headers=origin),
                    [MAP_VISIT] * 12 + [WORLD_VISIT] * 5 + [MOUNT + WORLD_VISIT],
                ))
            for status, headers, body in visits:
                assert status == 204 and not body, (status, headers, body)
                assert headers["Cache-Control"] == "no-store", headers
                assert "Set-Cookie" not in headers, headers
                check_response_headers(headers)

    counts = VisitCounts(state)
    assert counts.daily(1) == [("2026-12-31", 12, 6, 18)]
    with serving(static, state) as server:
        assert request(server, "GET", "/")[0] == 200
        assert VisitCounts(state).daily(1) == [("2026-12-31", 12, 6, 18)]
        assert request(server, "GET", "/" + counts.path.relative_to(state).as_posix())[0] == 404
    report = run(
        [sys.executable, str(server_dir / "visit_counts.py"), "--state", str(state), "--days", "1"],
        capture_output=True, text=True, check=True,
    )
    assert report.stdout.rstrip().endswith("2026-12-31\t12\t6\t18"), report.stdout


def check_capacity(static, state):
    with serving(static, state) as server:
        available = BoundedSemaphore(1)
        server.connections = available
        with available:
            response = request(server, "HEAD", "/")
            assert response[0] == 503 and response[1]["Retry-After"] == "2", response
    with serving(static, state) as server:
        origin = same_origin(server)
        server.visit_limits = MinuteLimits(per_client=2, total=8)
        with patch.object(server.visits, "record", side_effect=sqlite3.OperationalError("offline")):
            response = request(server, "POST", MAP_VISIT, headers=origin)
            assert response[0] == 503 and response[1]["Cache-Control"] == "no-store", response
            assert request(server, "GET", "/")[0] == 200
        assert request(server, "POST", MAP_VISIT, headers=origin)[0] == 204
        response = request(server, "POST", MAP_VISIT, headers=origin)
        assert response[0] == 429 and response[1]["Cache-Control"] == "no-store", response
        assert sum(row[3] for row in VisitCounts(state).daily(10)) == 1
        assert request(server, "GET", "/")[0] == 200


def main():
    with TemporaryDirectory(prefix="campus-visits-check-") as temporary:
        root = Path(temporary)
        static = root / "site"
        static.mkdir()
        (static / "index.html").write_text("<!doctype html><title>校园测试</title>", encoding="utf-8")
        check_counting(static, root / "state")
        check_capacity(static, root / "capacity-state")
    print("访问统计与源站防护验证通过，涵盖北京时间归档、并发计次、重启读数、同源、限频和服务降级。")


if __name__ == "__main__":
    main()
