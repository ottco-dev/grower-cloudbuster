"""Einstellungen (config.json, nur für den eigenen Benutzer lesbar) und Verlauf (SQLite)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

KEEP_DAYS = 120
EMPTY = {"setup": False, "radio": {"mode": "off", "proxies": []}, "accounts": [], "devices": [], "rules": [], "armed": False, "engine": {}, "code": ""}


def default_folder() -> Path:
    home = Path.home()
    old = home / ".grower-cloudbuster"
    target = home / ".config" / old.name
    if not target.exists() and not target.is_symlink() and old.is_dir():
        target.parent.mkdir(mode=0o700, exist_ok=True)
        old.rename(target)
    return target


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file = folder / "config.json"
        self.config = {**json.loads(json.dumps(EMPTY)), **(json.loads(self.file.read_text("utf-8")) if self.file.exists() else {})}
        self.previous = self.snapshot()
        self.db = sqlite3.connect(folder / "history.sqlite", isolation_level=None)
        self.db.executescript("""PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS readings(t INTEGER, source TEXT, value REAL, PRIMARY KEY(source,t)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS events(t INTEGER, kind TEXT, msg TEXT);""")
        self.prune()

    def snapshot(self):
        return json.dumps({"rules": self.config["rules"], "devices": {
            d["id"]: {"name": d["name"], "names": d["names"]} for d in self.config["devices"]}}, ensure_ascii=False)

    def backups(self):
        return sorted((p.name for p in self.folder.glob("settings-*.json")
                       if len(p.name) == 33 and p.name[9:-5].isdigit() and not p.is_symlink() and p.is_file()), reverse=True)

    def backup(self, content=None):
        path = self.folder / f"settings-{time.time_ns()}.json"
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content or self.snapshot())
        for name in self.backups()[10:]:
            (self.folder / name).unlink()

    def save(self) -> None:
        current = self.snapshot()
        if self.previous != current and self.file.exists():
            self.backup(self.previous)
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.config, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.file)
        self.previous = current

    def prune(self) -> None:
        old = int((time.time() - KEEP_DAYS * 86400) * 1000)
        self.db.execute("DELETE FROM readings WHERE t<?", (old,))
        self.db.execute("DELETE FROM events WHERE t<?", (old,))

    def record(self, values: dict) -> None:
        t = int(time.time() * 1000)
        self.db.executemany("INSERT OR REPLACE INTO readings VALUES(?,?,?)", [(t, k, v) for k, v in values.items()])

    def event(self, kind: str, msg: str) -> None:
        self.db.execute("INSERT INTO events VALUES(?,?,?)", (int(time.time() * 1000), kind, msg[:300]))

    def events(self, n: int = 60) -> list:
        return [{"t": t, "kind": k, "msg": m} for t, k, m in self.db.execute("SELECT t,kind,msg FROM events ORDER BY rowid DESC LIMIT ?", (n,))]

    def history(self, source: str, hours: int) -> list:
        """Höchstens etwa 600 Punkte: [Zeit, Mittel, kleinster, größter]."""
        step = max(60_000, hours * 3_600_000 // 600)
        return [list(r) for r in self.db.execute("SELECT t/?*?, avg(value), min(value), max(value) FROM readings WHERE source=? AND t>=? GROUP BY 1 ORDER BY 1", (step, step, source, int(time.time() * 1000) - hours * 3_600_000))]
