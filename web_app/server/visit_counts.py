#!/usr/bin/env python3
"""Keep daily campus page views in a private SQLite file."""

from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo


DATABASE = Path("access") / "visits.sqlite3"
VIEWS = ("map", "3d")
CAMPUS_TIMEZONE = ZoneInfo("Asia/Shanghai")


class VisitCounts:
    def __init__(self, state):
        self.path = state / DATABASE

    def record(self, view):
        if view not in VIEWS:
            raise ValueError("Unknown campus view")
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        day = datetime.now(CAMPUS_TIMEZONE).date().isoformat()
        with closing(sqlite3.connect(self.path, timeout=1)) as database, database:
            database.execute("""
                CREATE TABLE IF NOT EXISTS daily_views (
                    day TEXT NOT NULL,
                    view TEXT NOT NULL CHECK (view IN ('map', '3d')),
                    views INTEGER NOT NULL CHECK (views > 0),
                    PRIMARY KEY (day, view)
                )
            """)
            database.execute("""
                INSERT INTO daily_views VALUES (?, ?, 1)
                ON CONFLICT (day, view) DO UPDATE SET views = views + 1
            """, (day, view))

    def daily(self, days):
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as database:
            return database.execute("""
                SELECT day,
                       SUM(CASE WHEN view = 'map' THEN views ELSE 0 END),
                       SUM(CASE WHEN view = '3d' THEN views ELSE 0 END),
                       SUM(views)
                FROM daily_views
                GROUP BY day
                ORDER BY day DESC
                LIMIT ?
            """, (days,)).fetchall()


def main():
    parser = ArgumentParser(description="在本机查看校园日访问量（北京时间）")
    parser.add_argument("--state", type=Path, default=Path("/var/lib/jizhong-campus-contributions"))
    parser.add_argument("--days", type=int, default=30, help="最多显示多少有访问的日期")
    args = parser.parse_args()
    if not 1 <= args.days <= 3660:
        parser.error("--days 取值为 1–3660")
    counts = VisitCounts(args.state)
    if not counts.path.exists():
        print("暂无访问记录。")
        return
    print("日期（北京时间）\t平面图\t三维\t总访问量")
    for day, map_views, world_views, total in counts.daily(args.days):
        print(f"{day}\t{map_views}\t{world_views}\t{total}")


if __name__ == "__main__":
    main()
