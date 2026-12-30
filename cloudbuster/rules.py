"""Regeln über alle Hersteller hinweg. Reine Logik: rein kommen Zeit und Werte, raus kommen Schaltwünsche.

Ziele heißen "gerät/ausgang", Messwerte "gerät/messwert". Mehrere Regeln für ein Ziel: Die oberste erfüllte gewinnt.
"""
from __future__ import annotations

import re
import secrets
import time
from datetime import datetime

from .drivers.base import METRICS, number

RAMP_STEP = 60          # höchstens ein Dimmschritt pro Minute
RETRY = 15
REST = 30               # so lange nach dem Ausschalten nicht wieder einschalten
PER_HOUR = 30           # mehr Schaltungen pro Stunde und Ziel deuten auf eine flatternde Regel


def in_window(c: dict, now: datetime) -> bool:
    a, b = (int(x[:2]) * 60 + int(x[3:]) for x in (c["from"], c["to"]))
    m, today, days = now.hour * 60 + now.minute, now.weekday(), c["days"]
    if a == b:
        return today in days
    if a < b:
        return today in days and a <= m < b
    return (today in days and m >= a) or ((today - 1) % 7 in days and m < b)     # über Mitternacht, Tag des Beginns zählt


# ── Prüfung ────────────────────────────────────────────────────
def _int(v, lo: int, hi: int, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"{name}: {lo} bis {hi} erlaubt")
    return v


def _pick(v, allowed, name: str):
    if v not in allowed:
        raise ValueError(f"{name} ungültig")
    return v


def parse_rule(r: dict, outputs: dict, sensors: set) -> dict:
    """Prüft eine Regel aus dem Browser. outputs: Ziel -> Ausgang, sensors: bekannte Messwerte. Unbekanntes fällt weg."""
    name = str(r.get("name") or "").strip()
    if not name or len(name) > 40:
        raise ValueError("Name fehlt oder ist zu lang")
    when = r.get("when")
    if not isinstance(when, list) or not 1 <= len(when) <= 6:
        raise ValueError("Eine bis sechs Bedingungen nötig")
    do = r.get("do") or {}
    if do.get("type") == "alarm":
        action = {"type": "alarm"}
    else:
        o = outputs.get(do.get("target"))
        if not o:
            raise ValueError("Bitte einen Ausgang wählen")
        if o["kind"] == "switch":
            action = {"type": "switch", "target": do["target"], "on": do.get("on") is not False}
        else:
            action = {"type": "dimmer", "target": do["target"], "level": _int(do.get("level"), 0, o["max"], "Stufe"), "back": _int(do.get("back", 0), 0, o["max"], "Stufe danach"), "fade": _int(do.get("fade", 0), 0, 180, "Rampe in Minuten")}
    out = []
    for c in when:
        kind = c.get("type")
        if kind == "time":
            for k in ("from", "to"):
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(c.get(k))):
                    raise ValueError("Uhrzeit ungültig")
            days = sorted({d for d in c.get("days") or [] if isinstance(d, int) and 0 <= d <= 6})
            if not days:
                raise ValueError("Mindestens einen Wochentag wählen")
            out.append({"type": "time", "from": c["from"], "to": c["to"], "days": days})
        elif kind == "sensor":
            v = number(c.get("value"))
            if c.get("source") not in sensors or v is None or abs(v) > 20000:
                raise ValueError("Messwert oder Grenze ungültig")
            out.append({"type": "sensor", "source": c["source"], "op": _pick(c.get("op"), ("<", ">"), "Vergleich"), "value": v})
        elif kind == "cycle":
            out.append({"type": "cycle", "on": _int(c.get("on"), 1, 720, "Minuten an"), "off": _int(c.get("off"), 1, 1440, "Minuten aus")})
        elif kind == "output":
            if c.get("target") not in outputs or c["target"] == action.get("target"):
                raise ValueError("Ein Ausgang kann nicht von sich selbst abhängen")
            out.append({"type": "output", "target": c["target"], "on": c.get("on") is True})
        else:
            raise ValueError("Bedingung ungültig")
    return {"id": str(r.get("id") or secrets.token_hex(5)), "name": name, "enabled": r.get("enabled") is not False, "match": _pick(r.get("match", "all"), ("all", "any"), "Verknüpfung"), "when": out, "do": action,
            "else": _pick(r.get("else", "reverse"), ("reverse", "keep"), "Danach"), "delay": _int(r.get("delay", 0), 0, 3600, "Verzögerung"), "maxOn": _int(r.get("maxOn", 0), 0, 1440, "Höchstlaufzeit"), "pause": _int(r.get("pause", 0), 0, 1440, "Pause"),
            "fail": _pick(r.get("fail", "off"), ("off", "on", "keep"), "Verhalten ohne Messwert"), "saved": int(time.time() * 1000)}


class Engine:
    def __init__(self, memory: dict | None = None, label=lambda key: key) -> None:
        memory = memory or {}
        self.run: dict = memory.get("run", {})            # je Regel: active, since, lock, spent, hold, latch
        self.applied: dict = memory.get("applied", {})    # je Ziel: zuletzt durch eine Regel gesetzter Stand
        self.hold: dict = memory.get("hold", {})          # Handbetrieb bis zum nächsten Regelwechsel
        self.label, self.armed, self.rules = label, False, []
        self.off_at, self.count, self.retry, self.fails, self.dry = {}, {}, {}, {}, {}
        self.status: dict = {"rules": {}, "targets": {}}
        self.pending_off: list = []
        self.least: dict = {}                             # manche Lichter gehen erst ab einer Mindeststufe an

    def memory(self) -> dict:
        return {"run": self.run, "applied": self.applied, "hold": self.hold}

    def configure(self, rules: list, armed: bool, ts: float) -> None:
        def core(r):
            return {k: v for k, v in r.items() if k not in ("name", "enabled", "saved")}
        for r in rules:
            old = next((x for x in self.rules if x["id"] == r["id"]), None)
            if old and core(old) != core(r):
                self.run.pop(r["id"], None)
            self.run.setdefault(r["id"], {"active": False, "since": ts, "lock": 0, "spent": False, "hold": None, "latch": {}})
        self.run = {k: v for k, v in self.run.items() if k in {r["id"] for r in rules}}
        if self.armed and not armed:                      # Pumpen und Ähnliches mit Höchstlaufzeit nicht anlassen
            self.pending_off = [k for k, a in self.applied.items() if a.get("limited") and a["val"] and k not in self.hold]
            self.applied, self.hold = {}, {}
        if armed and not self.armed:
            self.dry = {}
        self.rules, self.armed = rules, armed

    def manual(self, target: str) -> None:
        self.hold[target] = self.status["targets"].get(target, {}).get("want")
        self.applied.pop(target, None)

    # ── Bedingungen: True, False oder None (Wert fehlt) ───────
    @staticmethod
    def check(c: dict, key: str, latch: dict, now: datetime, values: dict, state: dict):
        kind = c["type"]
        if kind == "time":
            return in_window(c, now)
        if kind == "cycle":
            return (now.hour * 60 + now.minute) % (c["on"] + c["off"]) < c["on"]
        if kind == "output":
            v = state.get(c["target"])
            return None if v is None else bool(v) == c["on"]
        v = values.get(c["source"])
        if v is None:
            return None
        h, was = METRICS.get(c["source"].split("/")[-1], ("", "", 0, 0))[3], latch.get(key, False)
        if c["op"] == ">":
            latch[key] = v > c["value"] - (h if was else 0)
        else:
            latch[key] = v < c["value"] + (h if was else 0)
        return latch[key]

    def evaluate(self, r: dict, ts: float, now: datetime, values: dict, state: dict) -> tuple[bool, str]:
        rt = self.run[r["id"]]
        res = [self.check(c, str(i), rt["latch"], now, values, state) for i, c in enumerate(r["when"])]
        if r["match"] == "any":
            raw = True if True in res else None if None in res else False
        else:
            raw = False if False in res else None if None in res else True
        why = "erfüllt" if raw else "nicht erfüllt"
        if raw is None:
            why = "Messwert fehlt"
            raw = {"off": False, "on": True}.get(r["fail"], rt["active"])
        if not raw:
            rt["hold"], rt["spent"] = None, False
            return False, why
        if ts < rt["lock"]:
            return False, "Pause"
        if rt["spent"]:
            return False, "Höchstlaufzeit erreicht"
        if not rt["active"] and r["delay"]:
            rt["hold"] = rt["hold"] or ts
            if ts - rt["hold"] < r["delay"]:
                return False, "wartet auf Verzögerung"
        if rt["active"] and r["maxOn"] and ts - rt["since"] >= r["maxOn"] * 60:
            if r["pause"]:
                rt["lock"] = ts + r["pause"] * 60
                return False, "Pause"
            rt["spent"] = True
            return False, "Höchstlaufzeit erreicht"
        return True, why

    def step(self, now: datetime, ts: float, values: dict, state: dict, modes: dict) -> tuple[list, list]:
        """(Schaltwünsche, Ereignisse). Ein Wunsch gilt erst nach done() als erledigt."""
        events, writes, targets = [], [], {}
        self.status = {"rules": {}, "targets": {}}
        for r in self.rules:
            rt = self.run[r["id"]]
            if not r["enabled"]:
                rt.update(active=False, hold=None)
                continue
            active, why = self.evaluate(r, ts, now, values, state)
            if active != rt["active"]:
                rt.update(active=active, since=ts)
                events.append(("alarm" if active and r["do"]["type"] == "alarm" else "rule", f"Regel „{r['name']}“ {'aktiv' if active else 'beendet'}" + ("" if active or why == "nicht erfüllt" else f": {why}")))
            self.status["rules"][r["id"]] = {"active": active, "why": why, "since": int(rt["since"] * 1000)}
            if r["do"]["type"] != "alarm":
                targets.setdefault(r["do"]["target"], []).append((r, active))
        for key, rules in targets.items():
            win = next((r for r, active in rules if active), None)
            by = win or next((r for r, _ in rules if r["else"] == "reverse"), None)
            if not by:
                continue
            do = by["do"]
            if do["type"] == "switch":
                goal = int(do["on"] if win else not do["on"])
            else:
                goal = do["level"] if win else do["back"]
            self.want(key, goal, by, bool(win), ts, state, modes, writes, events)
        for key in [k for k in self.applied if k not in targets]:     # Ziel ohne Regel: einmal zurückstellen
            a = self.applied[key]
            if self.armed and a["undo"] is not None and key not in self.hold and state.get(key) == a["val"] != a["undo"]:
                if ts >= self.retry.get(key, 0):
                    writes.append({"target": key, "value": a["undo"], "why": "Regel entfernt oder aus", "drop": True})
            elif state.get(key) is not None or not self.armed:
                del self.applied[key]
        self.hold = {k: v for k, v in self.hold.items() if k in targets}
        self.pending_off = [k for k in self.pending_off if state.get(k) != 0]
        writes += [{"target": k, "value": 0, "why": "Regeln gestoppt, Höchstlaufzeit", "drop": True} for k in self.pending_off if state.get(k) and ts >= self.retry.get(k, 0)]
        return writes, events

    def want(self, key, goal, rule, active, ts, state, modes, writes, events) -> None:
        info = {"want": goal, "rule": rule["name"], "note": None}
        self.status["targets"][key] = info
        real, do, switch = state.get(key), rule["do"], rule["do"]["type"] == "switch"
        if not self.armed:
            info["note"] = "Probelauf"
            if self.dry.get(key) != goal and real is not None:
                self.dry[key] = goal
                if real != goal:
                    events.append(("dry", f"Probelauf: würde {self.say(key, goal, switch)} (Regel „{rule['name']}“)"))
            return
        if real is None:
            info["note"] = "Zustand unbekannt"
            return
        if modes.get(key):
            info["note"] = "Automatik des Geräts aktiv"
            return
        if key in self.hold:
            if self.hold[key] == goal:
                info["note"] = "Handbetrieb bis zum nächsten Regelwechsel"
                return
            del self.hold[key]
        a = self.applied.get(key)
        same = bool(a and a["goal"] == goal)
        if same and a["val"] != real and ts - a["at"] > 20:
            self.hold[key] = goal
            info["note"] = "Handbetrieb bis zum nächsten Regelwechsel"
            events.append(("rule", f"{self.label(key)} von Hand geändert, Regel „{rule['name']}“ wartet"))
            return
        start, at = (a["start"], a["t0"]) if same else (real, ts)
        value = goal
        if not switch and do["fade"]:
            value = round(start + (goal - start) * min(1.0, (ts - at) / (do["fade"] * 60)))
        def lift(v: int) -> int:
            return max(v, self.least.get(key, 0)) if v else 0
        value = value if switch else lift(value)
        undo = None if rule["else"] != "reverse" or not active else int(not do["on"]) if switch else lift(do["back"])
        record = {"goal": goal, "val": value, "start": start, "t0": at, "at": ts, "undo": undo, "limited": bool(active and rule["maxOn"])}
        if value == real:
            if not same:
                self.applied[key] = record
            return
        if same and (a["val"] == value or (value != goal and ts - a["at"] < RAMP_STEP)):
            return
        if ts < self.retry.get(key, 0):
            info["note"] = "wartet auf neuen Versuch"
            return
        if switch and value and ts - self.off_at.get(key, 0) < REST:
            return
        if switch and value and len([t for t in self.count.get(key, []) if ts - t < 3600]) >= PER_HOUR:
            info["note"] = "Zu viele Schaltungen, Regel prüfen"
            return
        writes.append({"target": key, "value": value, "why": rule["name"], "record": record})

    def done(self, w: dict, ok: bool, ts: float) -> None:
        key = w["target"]
        if not ok:
            self.fails[key] = self.fails.get(key, 0) + 1
            self.retry[key] = ts + min(RETRY * 2 ** (self.fails[key] - 1), 600)
            return
        self.retry.pop(key, None)
        self.fails.pop(key, None)
        self.count[key] = [t for t in self.count.get(key, []) if ts - t < 3600] + [ts]
        if w["value"] == 0:
            self.off_at[key] = ts
        if w.get("drop"):
            self.applied.pop(key, None)
            self.pending_off = [k for k in self.pending_off if k != key]
        else:
            self.applied[key] = {**w["record"], "at": ts}

    def say(self, key: str, value: int, switch: bool) -> str:
        return f"{self.label(key)} {'einschalten' if value else 'ausschalten'}" if switch else f"{self.label(key)} auf {value} stellen"
