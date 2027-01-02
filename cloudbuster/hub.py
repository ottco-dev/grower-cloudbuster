"""Hält Geräte, Regeln und Verlauf zusammen. Jeder Schaltbefehl kommt hier vorbei, auch der einer Regel."""
from __future__ import annotations

import asyncio
import logging
import json
import secrets
import time
from datetime import datetime

from . import __version__, services
from .drivers import ACCOUNTS, DRIVERS, METRICS, recognize
from .drivers.ggs import load_keys
from .drivers.network import local_ip
from .radio import Radio, esp_search, esp_test
from .rules import Engine, parse_rule
from .store import Store

log = logging.getLogger("cloudbuster")


def text(v, name: str, limit: int = 40) -> str:
    v = str(v or "").strip()
    if not v or len(v) > limit or not v.isprintable():
        raise ValueError(f"{name}: 1 bis {limit} Zeichen")
    return v


class Hub:
    def __init__(self, store: Store) -> None:
        self.store, self.c, self.radio = store, store.config, Radio()
        self.devices: dict = {}
        self.accounts: dict = {}
        self.engine = Engine(self.c["engine"], self.label)
        self.engine.configure(self.c["rules"], self.c["armed"], time.time())
        self.listeners: set = set()
        self.tasks: list = []
        self.working: dict = {}
        self.setup = asyncio.Lock()
        self.alerts = asyncio.Queue(maxsize=30)
        self.alert_generation = 0

    async def start(self) -> None:
        load_keys(self.store.folder / "keys.json")
        for a in self.c["accounts"]:
            self.open_account(a)
        for d in self.c["devices"]:
            self.boot(d)
        self.tasks = [asyncio.create_task(services.deliver(self)), asyncio.create_task(self.tune_in()), *(asyncio.create_task(self.forever(f, s)) for f, s in ((self.automate, 2), (self.record, 60), (self.tick, 5)))]

    async def tune_in(self) -> None:
        """Im Hintergrund: Ohne Bluetooth-Dienst hängt die Suche bis zu 25 Sekunden, die Seite soll trotzdem sofort da sein."""
        async with self.setup:
            await self.radio.start(self.c["radio"]["mode"], self.c["radio"]["proxies"])
        self.changed()

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, *(d.stop() for d in self.devices.values()), *(a.stop() for a in self.accounts.values()), return_exceptions=True)
        await self.radio.stop()
        self.store.save()

    def boot(self, conf: dict) -> None:
        d = DRIVERS[conf["driver"]](self.radio, conf, self.changed, self.event)
        if conf["driver"] == "ggs":
            d.persist = self.store.save
        if conf.get("account"):
            d.account = self.accounts.get(conf["account"])
        self.devices[conf["id"]] = d
        d.start()

    def open_account(self, conf: dict) -> None:
        self.accounts[conf["id"]] = a = ACCOUNTS[conf.get("brand", "acinfinity")](conf, self.changed)
        if conf.get("brand") == "vivosun":
            a.client.bind(conf, self.store)
        a.start()

    async def forever(self, job, pause: float) -> None:
        while True:
            await asyncio.sleep(pause)
            try:
                await job()
            except Exception:  # noqa: BLE001 - ein Fehler darf Regeln und Verlauf nicht beenden
                log.exception("%s fehlgeschlagen", job.__name__)

    def changed(self) -> None:
        for f in list(self.listeners):
            f()

    async def tick(self) -> None:
        self.changed()

    def event(self, kind: str, msg: str) -> None:
        log.info(msg)
        self.store.event(kind, msg)
        if kind == "alarm" and self.c.get("discord"):
            if self.alerts.full():
                self.store.event("error", "Discord-Warteschlange voll. Alarm nur lokal gespeichert.")
            else:
                self.alerts.put_nowait((self.alert_generation, msg))
        self.changed()

    # ── Sicht ──────────────────────────────────────────────────
    def label(self, key: str) -> str:
        dev, _, out = key.partition("/")
        conf = next((d for d in self.c["devices"] if d["id"] == dev), None)
        if not conf:
            return key
        o = self.devices[dev].outputs.get(out) if dev in self.devices else None
        return f"{conf['name']}: {conf['names'].get(out) or (o or {}).get('name') or METRICS.get(out, (out,))[0]}"

    def values(self) -> dict:
        return {f"{i}/{k}": v for i, d in self.devices.items() for k, v in d.view()["sensors"].items()}

    def outputs(self) -> dict:
        return {f"{i}/{k}": o for i, d in self.devices.items() for k, o in d.view()["outputs"].items()}

    def nearby(self) -> list:
        out, now = [], time.monotonic()
        have = {(d["driver"], d.get("hw") or d["address"]) for d in self.c["devices"]}
        for address, (device, adv, t) in self.radio.seen.items():
            if now - t > 60:
                continue
            found = recognize(adv.local_name or device.name or "", adv.manufacturer_data)
            if found:
                out.append({**found, "address": address, "rssi": adv.rssi, "added": (found["driver"], found["hw"] or address) in have})
        return sorted(out, key=lambda x: (x["blocked"] is not None, -x["rssi"]))

    def account_views(self) -> list:
        have = {(d.get("account"), d.get("hw")) for d in self.c["devices"]}
        views = [a.view() for a in self.accounts.values()]
        for v in views:
            for c in v["controllers"]:
                c["added"] = (v["id"], c["id"]) in have
        return views

    def state(self) -> dict:
        devices = []
        for conf in self.c["devices"]:
            v = self.devices[conf["id"]].view()
            for k, o in v["outputs"].items():
                o["name"], o["busy"] = conf["names"].get(k) or o["name"], f"{conf['id']}/{k}" in self.working
            devices.append({**v, **{k: conf[k] for k in ("id", "name", "model", "driver", "writes")}})
        return {"version": __version__, "discord": bool(self.c.get("discord")), "backups": self.store.backups(), "setup": self.c["setup"], "radio": self.radio.status(), "accounts": self.account_views(), "devices": devices, "nearby": self.nearby() if self.radio.mode != "off" else [],
                "rules": self.c["rules"], "armed": self.c["armed"], "engine": self.engine.status, "events": self.store.events(), "metrics": METRICS, "now": int(time.time() * 1000)}

    # ── Dauerläufer ────────────────────────────────────────────
    async def record(self) -> None:
        if values := self.values():
            self.store.record({**values, **{k: o["value"] for k, o in self.outputs().items() if o["value"] is not None}})

    async def automate(self) -> None:
        outs = self.outputs()
        self.engine.least = {k: o["min"] for k, o in outs.items() if o.get("min")}
        writes, events = self.engine.step(datetime.now(), time.time(), self.values(), {k: o["value"] for k, o in outs.items()}, {k: o["mode"] for k, o in outs.items()})
        for kind, msg in events:
            self.event(kind, msg)
        for w in sorted(writes, key=lambda w: w["value"])[:1]:        # Ausschalten geht vor
            try:
                await self.switch(w["target"], w["value"], f"Regel „{w['why']}“")
                self.engine.done(w, True, time.time())
            except (ConnectionError, PermissionError, ValueError, OSError, TimeoutError) as e:
                self.engine.done(w, False, time.time())
                self.event("error", f"{self.label(w['target'])} nicht geschaltet: {e}")
        if self.engine.memory() != self.c["engine"]:
            import copy
            self.c["engine"] = copy.deepcopy(self.engine.memory())
            self.store.save()

    # ── Schalten ───────────────────────────────────────────────
    async def switch(self, target: str, value: int, src: str, force: bool = False) -> None:
        dev, _, key = target.partition("/")
        d = self.devices.get(dev)
        if not d:
            raise ValueError("Dieses Gerät gibt es nicht")
        if not d.conf["writes"]:
            raise PermissionError("Schalten ist für dieses Gerät nicht freigegeben")
        o = d.outputs.get(key)
        if not d.alive or not o:
            raise ConnectionError("Das Gerät ist gerade nicht verbunden")
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= o["max"]:
            raise ValueError(f"Erlaubt ist 0 bis {o['max']}")
        self.working[target] = value
        self.changed()
        try:
            await d.set(key, value, force)
        except (ConnectionError, PermissionError, ValueError):
            raise
        except Exception as e:  # noqa: BLE001 - Fehler der Bibliotheken einheitlich melden
            raise ConnectionError(str(e) or type(e).__name__) from e
        finally:
            self.working.pop(target, None)
            self.changed()
        self.event("switch", f"{self.engine.say(target, value, o['kind'] == 'switch')} · {src}")

    # ── Befehle aus dem Browser ────────────────────────────────
    async def command(self, m: dict):
        f = getattr(self, "do_" + str(m.get("kind")).replace(".", "_"), None)
        if not f:
            raise ValueError("Unbekannter Befehl")
        out = await f(m)
        self.changed()
        return out

    def conf(self, m: dict) -> dict:
        c = next((d for d in self.c["devices"] if d["id"] == m.get("id")), None)
        if not c:
            raise ValueError("Dieses Gerät gibt es nicht")
        return c

    async def do_backup(self, m):
        self.store.backup()

    async def do_restore(self, m):
        if self.c["armed"]:
            raise ValueError("Vor dem Wiederherstellen bitte die Regeln auf Probelauf stellen.")
        name = m.get("file")
        if name not in self.store.backups():
            raise ValueError("Sicherung fehlt")
        try:
            data = json.loads((self.store.folder / name).read_text("utf-8"))
            if set(data["devices"]) != set(self.devices):
                raise ValueError("Die Sicherung gehört zu einer anderen Geräteauswahl.")
            outputs = {f"{i}/{k}": o for i, d in self.devices.items() for k, o in d.outputs.items()}
            sensors = {f"{i}/{k}" for i, d in self.devices.items() for k in d.sensors}
            rules = [parse_rule(r, outputs, sensors) for r in data["rules"]]
            names = {i: (text(d["name"], "Name"), {k: text(v, "Name") for k, v in d["names"].items()})
                     for i, d in data["devices"].items()}
        except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
            raise ValueError("Sicherung ist nicht lesbar.") from None
        for d in self.c["devices"]:
            d["name"], d["names"] = names[d["id"]]
        self.c["rules"] = rules
        self.rules_changed()
        self.event("setup", "Regeln und Namen wiederhergestellt. Probelauf bleibt aktiv.")

    async def do_discord(self, m):
        url = str(m.get("url", "")).strip()
        if url:
            if not services.HOOK.fullmatch(url):
                raise ValueError("Bitte eine gültige Discord-Webhook-URL eingeben")
            self.c["discord"] = url
        elif m.get("remove") is True:
            self.c.pop("discord", None)
        else:
            raise ValueError("Webhook fehlt")
        self.alert_generation += 1
        self.store.save()

    async def do_update(self, m):
        return await services.update()

    async def do_takeover(self, m):
        target = str(m.get("target"))
        dev, _, key = target.partition("/")
        d = self.devices.get(dev)
        if not d or d.id != "ggs" or key not in d.outputs:
            raise ValueError("Unbekannter Leistenausgang")
        if not d.conf["writes"]:
            raise PermissionError("Schalten ist nicht freigegeben")
        if target in self.working or d.busy.locked():
            raise ValueError("Leiste beschäftigt, bitte kurz warten")
        back = m.get("back") is True
        self.working[target] = True
        self.changed()
        try:
            await d.takeover(key, back)
            self.engine.manual(target)
            self.event("switch", self.label(target) + (" an Leiste zurückgegeben" if back else " übernommen"))
        finally:
            self.working.pop(target, None)
            self.changed()

    async def do_set(self, m):
        await self.switch(str(m.get("target")), m.get("value"), "von Hand", m.get("force") is True)
        self.engine.manual(str(m["target"]))

    async def do_radio(self, m):
        mode = m.get("mode")
        if mode not in ("off", "pc", "esp"):
            raise ValueError("Verbindungsart ungültig")
        proxies = self.c["radio"]["proxies"]
        if mode == "esp" and m.get("address"):
            address, key = text(m["address"], "Adresse", 100), str(m.get("key") or "").strip()
            info = await esp_test(address, key)
            proxies = [p for p in proxies if p["address"] != address] + [{"address": address, "key": key, "name": info["name"][:40]}]
        if mode == "esp" and not proxies:
            raise ValueError("Es ist noch kein ESP32 eingetragen")
        async with self.setup:
            await asyncio.gather(*(d.stop() for d in self.devices.values()))
            self.c["radio"] = {"mode": mode, "proxies": proxies}
            self.store.save()
            await self.radio.start(mode, proxies)
            for d in self.devices.values():
                d.start()

    async def do_radio_forget(self, m):
        self.c["radio"]["proxies"] = [p for p in self.c["radio"]["proxies"] if p["address"] != m.get("address")]
        await self.do_radio({"mode": self.c["radio"]["mode"] if self.c["radio"]["proxies"] else "off"})

    async def do_esp_search(self, _m):
        return await esp_search()

    async def do_add(self, m):
        if m.get("driver") == "demo":
            found, address = {"driver": "demo", "model": "Demo-Zelt", "hw": "demo"}, "demo"
        elif m.get("driver") in ("shelly", "tasmota"):
            address = local_ip(m.get("address"))
            try:
                found, _ = await DRIVERS[m["driver"]].probe(address)
            except (TypeError, AttributeError, KeyError):
                raise ValueError("Unbekanntes Antwortformat des Geräts") from None
        elif m.get("account"):
            address = str(m.get("address"))
            a = self.accounts.get(str(m["account"]))
            c = a and a.controllers.get(address)
            if not c:
                raise ValueError("Dieses Gerät gibt es im Konto nicht")
            found = {"driver": a.driver, "model": a.about(c)["model"], "hw": address, "account": a.conf["id"]}
            m = {**m, "name": m.get("name") or "".join(x for x in str(c.get("devName") or "") if x.isprintable()).strip()[:40]}
        else:
            address = str(m.get("address"))
            found = next((x for x in self.nearby() if x["address"] == address), None)
            if not found:
                raise ValueError("Das Gerät ist gerade nicht zu sehen")
            if found["blocked"]:
                raise ValueError(found["blocked"])
        if any(d["driver"] == found["driver"] and (d.get("hw") or d["address"]) == (found["hw"] or address) for d in self.c["devices"]):
            raise ValueError("Dieses Gerät ist schon eingerichtet")
        conf = {"id": secrets.token_hex(4), "driver": found["driver"], "address": address, "hw": found["hw"], "product": found.get("product"), "model": found["model"],
                "name": text(m.get("name") or found["driver"] == "demo" and found["model"] or f"{DRIVERS[found['driver']].brand} {found['model']}"[:40], "Name"), "names": {}, "writes": False}
        if found.get("account"):
            conf["account"] = found["account"]
        self.c["devices"].append(conf)
        self.store.save()
        self.boot(conf)
        self.event("setup", f"{conf['name']} hinzugefügt")
        return {"id": conf["id"]}

    async def do_account_add(self, m):
        email, password = text(m.get("email"), "E-Mail", 200), m.get("password")
        if "@" not in email or not isinstance(password, str) or not 0 < len(password) <= 200:
            raise ValueError("Bitte E-Mail und Passwort eintragen")
        brand = m.get("brand", "acinfinity")
        if brand not in ACCOUNTS:
            raise ValueError("Für diese Marke gibt es keinen Weg über das Konto")
        conf = {"id": secrets.token_hex(4), "brand": brand, "email": email, "password": password}
        trial = ACCOUNTS[brand](conf, lambda: None)
        if brand == "vivosun":
            trial.client.bind(conf, self.store)
        async with self.setup:
            try:
                await trial.poll()                          # erst gespeichert, wenn die Anmeldung klappt
            finally:
                await trial.stop()
            old = next((a for a in self.c["accounts"] if a["email"].lower() == email.lower() and a.get("brand", "acinfinity") == brand), None)
            if old:
                conf["id"] = old["id"]
                await self.accounts.pop(old["id"]).stop()
            self.c["accounts"] = [a for a in self.c["accounts"] if a is not old] + [conf]
            self.store.save()
            self.open_account(conf)
            account = self.accounts[conf["id"]]
            account.controllers = trial.controllers         # sofort zeigen, die erste eigene Abfrage läuft schon
            if brand == "vivosun":
                account.listed = trial.listed
                account.client.calls = trial.client.calls
                account.client.last_http = trial.client.last_http
            for d in self.c["devices"]:
                if d.get("account") == conf["id"]:
                    await self.devices.pop(d["id"]).stop()
                    self.boot(d)
        self.event("setup", f"{account.title}: Konto verbunden")
        return {"id": conf["id"]}

    async def do_account_remove(self, m):
        a = self.accounts.get(str(m.get("id")))
        if not a:
            raise ValueError("Dieses Konto gibt es nicht")
        mine = [d for d in self.c["devices"] if d.get("account") == a.conf["id"]]
        if used := [r["name"] for r in self.c["rules"] if any(f"{d['id']}/" in str(r) for d in mine)]:
            raise ValueError("Wird noch benutzt von: " + ", ".join(used))
        async with self.setup:
            for d in mine:
                await self.devices.pop(d["id"]).stop()
            self.c["devices"] = [d for d in self.c["devices"] if d not in mine]
            self.c["accounts"] = [x for x in self.c["accounts"] if x["id"] != a.conf["id"]]
            self.store.save()
            await self.accounts.pop(a.conf["id"]).stop()
        self.event("setup", f"{a.title}: Konto und Zugangsdaten gelöscht")

    async def do_remove(self, m):
        c = self.conf(m)
        if c.get("ggs_saved") or any(t.startswith(c["id"] + "/") for t in self.working):
            raise ValueError("Erst laufende Schaltungen abschließen und gespeicherte Automatik zurückgeben")
        if used := [r["name"] for r in self.c["rules"] if f"{c['id']}/" in str(r)]:
            raise ValueError("Wird noch benutzt von: " + ", ".join(used))
        await self.devices.pop(c["id"]).stop()
        self.c["devices"].remove(c)
        self.store.save()
        self.event("setup", f"{c['name']} entfernt")

    async def do_rename(self, m):
        c, name = self.conf(m), text(m.get("name"), "Name")
        if key := m.get("output"):
            if key not in self.devices[c["id"]].outputs:
                raise ValueError("Diesen Ausgang gibt es nicht")
            c["names"][key] = name
        else:
            c["name"] = name
        self.store.save()

    async def do_writes(self, m):
        c = self.conf(m)
        c["writes"] = m.get("on") is True
        self.store.save()
        self.event("setup", f"{c['name']}: Schalten {'freigegeben' if c['writes'] else 'gesperrt'}")

    async def do_done(self, m):
        self.c["setup"] = m.get("on") is not False
        self.store.save()

    # Regeln
    def rules_changed(self) -> None:
        self.engine.configure(self.c["rules"], self.c["armed"], time.time())
        self.store.save()

    async def do_rule_save(self, m):
        sources = {f"{i}/{k}" for i, d in self.devices.items() for k in d.sensors} | {c["source"] for r in self.c["rules"] for c in r["when"] if c["type"] == "sensor"}
        outputs = {f"{i}/{k}": o for i, d in self.devices.items() for k, o in d.outputs.items()}
        r = parse_rule(m.get("rule") or {}, outputs, sources)
        at = next((i for i, x in enumerate(self.c["rules"]) if x["id"] == r["id"]), None)
        if at is None:
            if len(self.c["rules"]) >= 50:
                raise ValueError("Höchstens 50 Regeln")
            self.c["rules"] = [*self.c["rules"], r]
        else:
            self.c["rules"] = [r if i == at else x for i, x in enumerate(self.c["rules"])]
        self.rules_changed()
        self.event("rule", f"Regel „{r['name']}“ gespeichert")

    async def do_rule_delete(self, m):
        self.c["rules"] = [r for r in self.c["rules"] if r["id"] != m.get("id")]
        self.rules_changed()

    async def do_rule_toggle(self, m):
        self.c["rules"] = [{**r, "enabled": not r["enabled"]} if r["id"] == m.get("id") else r for r in self.c["rules"]]
        self.rules_changed()

    async def do_rule_up(self, m):
        rules = list(self.c["rules"])
        at = next((i for i, r in enumerate(rules) if r["id"] == m.get("id")), 0)
        if at:
            rules[at - 1], rules[at] = rules[at], rules[at - 1]
        self.c["rules"] = rules
        self.rules_changed()

    async def do_arm(self, m):
        self.c["armed"] = m.get("on") is True
        self.rules_changed()
        self.event("rule", "Regeln dürfen schalten" if self.c["armed"] else "Regeln gestoppt, nur Probelauf")
