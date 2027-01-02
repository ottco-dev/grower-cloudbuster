"""AC Infinity über das eigene Konto, für Controller mit WLAN. Freiwillig: Dieser Weg läuft über die Cloud des Herstellers.

Abfragen nach dalinicus/homeassistant-acinfinity, Zuordnung der Werte nach GrowDeck (beide MIT).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from aiohttp import ClientError, ClientSession, ClientTimeout

from .acinfinity_fields import AI_FIELDS, PORT_FIELDS
from .base import LIMITS, Driver, number

log = logging.getLogger("cloudbuster")
HOST = "https://www.acinfinityserver.com"
POLL, SETTINGS_EVERY, MAX_PAUSE, WRONG_LOGIN_PAUSE = 15.0, 120.0, 300.0, 3600.0
MODELS = {11: "Controller 69 Pro", 18: "Controller 69 Pro+", 20: "Controller AI+", 21: "Outlet AI", 22: "Outlet AI+"}
AI, OUTLETS = {20, 21, 22}, {21, 22}
OFF, ON = 1, 2
MODES = {3: "Auto", 4: "Timer an", 5: "Timer aus", 6: "Zyklus", 7: "Zeitplan", 8: "VPD", 9: "CO₂", 10: "CO₂-Lüfter", 11: "Bodenfeuchte", 12: "Wassertemperatur", 13: "pH", 14: "EC", 15: "Wassermelder"}
AUTOMATION = "Automation der App"
# Fühlerart -> (Messwert, Rang). Der höhere Rang gewinnt: Fühler vor Gerät, Celsius vor Fahrenheit
PROBES = {0: ("temp", 3), 1: ("temp", 4), 2: ("hum", 3), 3: ("vpd", 3), 4: ("temp", 1), 5: ("temp", 2), 6: ("hum", 1), 7: ("vpd", 1), 11: ("co2", 1), 13: ("ph", 1), 14: ("ec", 1), 15: ("ec", 2), 18: ("waterTemp", 1), 19: ("waterTemp", 2)}


class WrongLogin(ValueError):
    pass


class NeedLogin(ConnectionError):
    """Der Server hat die Anfrage abgelehnt, meist weil die Sitzung abgelaufen ist."""


def whole(v) -> int:
    return int(number(v) or 0)


def flat(settings: dict | None) -> dict:
    """Neuere Controller legen einen Teil der Einstellungen eine Ebene tiefer ab."""
    s = settings or {}
    return {**(s.get("devSetting") or {}), **{k: v for k, v in s.items() if k != "devSetting"}}


def readings(info: dict) -> dict:
    best: dict = {}

    def offer(key: str, rank: int, v) -> None:
        if v is not None and LIMITS[key][0] <= v <= LIMITS[key][1] and rank > best.get(key, (0,))[0]:
            best[key] = (rank, round(v, 2))
    soils = 0
    for x in sorted(info.get("sensors") or [], key=lambda x: whole(x.get("accessPort"))):
        kind, v = x.get("sensorType"), number(x.get("sensorData"))
        if v is None:
            continue
        v /= 10 ** max(0, (whole(x.get("sensorPrecision")) or 1) - 1)
        if kind in (0, 4, 18) or kind in (1, 5, 19) and not whole(x.get("sensorUnit")):
            v = (v - 32) * 5 / 9
        if kind == 14:
            v /= 1000                                   # µS/cm
        if kind == 10:
            soils += 1
            if soils <= 4:
                offer("soil" if soils == 1 else f"soil{soils}", 1, v)
        elif kind in PROBES:
            offer(*PROBES[kind], v)
    if not info.get("sensors"):
        for key, name in (("temp", "temperature"), ("hum", "humidity"), ("vpd", "vpdnums")):
            n = number(info.get(name))
            offer(key, 1, None if n is None else n / 100)
    return {k: v for k, (_, v) in best.items()}


def speed_field(ai: bool) -> str:
    return "onSelfSpead" if ai else "onSpead"


def ports(controller: dict, settings: dict) -> dict:
    kind, out = controller.get("devType"), {}
    ai, outlet = kind in AI, kind in OUTLETS
    for p in (controller.get("deviceInfo") or {}).get("ports") or []:
        n = whole(p.get("port"))
        if n <= 0:
            continue
        s = flat(settings.get(n))
        mode, speed = whole(s.get("atType")) or whole(p.get("curMode")), whole(p.get("speak"))
        level = int(speed > 0 or whole(p.get("loadState")) == 1) if outlet else min(10, speed)
        empty = not outlet and not whole(p.get("online"))
        fault = whole(p.get("overcurrentStatus")) or whole(p.get("abnormalState"))
        if s and not fault:                             # An und Aus sind feste Stufen, die laufende Stufe kommt mit Verzögerung
            if mode == ON:
                level = 1 if outlet else min(10, whole(s.get(speed_field(ai))))
            elif mode == OFF:
                level = 0 if ai else min(10, whole(s.get("offSpead")))
        auto = AUTOMATION if whole(p.get("isOpenAutomation")) else None if mode in (OFF, ON) else MODES.get(mode, "Automatik")
        name = str(p.get("portName") or f"Port {n}")[:40]
        out[f"p{n}"] = {"kind": "switch" if outlet else "dimmer", "max": 1 if outlet else 10, "value": None if empty else level, "mode": auto, "name": name + (" (nichts angeschlossen)" if empty else " (Störung)" if fault else "")}
    return out


class Client:
    """Eine Sitzung. Fehlertexte sind eigene, damit nie Zugangsdaten hineinrutschen."""

    def __init__(self, email: str, password: str) -> None:
        self.email, self.password, self.token, self.web = email, password, None, None

    async def ask(self, method: str, path: str, *, data=None, params=None, new=False):
        if not self.web:
            self.web = ClientSession(timeout=ClientTimeout(total=15))
        headers = {"User-Agent": "okhttp/4.12.0", **({"token": self.token} if self.token else {}), **({"minversion": "3.5"} if new else {})}
        try:
            async with self.web.request(method, HOST + path, data=data, params=params, headers=headers, allow_redirects=False) as r:
                if r.status != 200:
                    raise ConnectionError(f"AC Infinity antwortet mit Fehler {r.status}")
                body = await r.json(content_type=None)
        except (ClientError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
            raise ConnectionError("AC Infinity ist gerade nicht erreichbar. Läuft das Internet?") from None
        if not isinstance(body, dict):
            raise ConnectionError("AC Infinity hat unverständlich geantwortet")
        if body.get("code") != 200:
            raise NeedLogin("AC Infinity hat die Anfrage abgelehnt")
        return body.get("data")

    async def login(self) -> None:
        self.token = None
        try:
            # Die App kürzt lange Passwörter auf 25 Zeichen, der Server kennt nur diese
            data = await self.ask("POST", "/api/user/appUserLogin", data={"appEmail": self.email, "appPasswordl": self.password[:25]})
        except NeedLogin:
            raise WrongLogin("E-Mail oder Passwort stimmt nicht") from None
        token = data.get("appId") if isinstance(data, dict) else None
        if not token:
            raise ConnectionError("AC Infinity hat unverständlich geantwortet")
        self.token = str(token)

    async def controllers(self) -> list:
        data = await self.ask("POST", "/api/user/devInfoListAll", data={"userId": self.token})
        return [c for c in data or [] if isinstance(c, dict) and c.get("devId") is not None]

    async def settings(self, controller: str, port: int, new: bool = False) -> dict:
        return await self.ask("POST", "/api/dev/getdevModeSettingList", data={"devId": controller, "port": port}, new=new) or {}

    async def write(self, controller: str, port: int, ai: bool, existing: dict, change: dict) -> None:
        have = {**(flat(existing) if ai else existing), **change}
        for name in ("externalPort", "port") if ai else ("externalPort",):
            if have.get(name) is not None and whole(have[name]) != port:
                raise ConnectionError("AC Infinity hat Einstellungen eines anderen Ports geliefert, es wurde nichts geändert")
        if str(have.get("devId") or controller) != controller:
            raise ConnectionError("AC Infinity hat Einstellungen eines anderen Geräts geliefert, es wurde nichts geändert")
        have.update(devId=controller, externalPort=port, **({"port": port} if ai else {}))

        def plain(v):
            return 0 if v is None else str(v).lower() if isinstance(v, bool) else json.dumps(v) if isinstance(v, (dict, list)) else v
        params = {k: str(plain(v)) for k in (AI_FIELDS if ai else PORT_FIELDS) for v in [have.get(k, 0)]}
        if ai:
            params["modeAndSettingIdStr"] = "[16,18]" if have["atType"] == ON else "[16,17]"
            await self.ask("PUT", "/api/dev/modeAndSetting", params=params, new=True)
        else:
            await self.ask("POST", "/api/dev/addDevMode", params=params)

    async def close(self) -> None:
        if self.web:
            await self.web.close()
            self.web = None


class Account:
    """Ein Konto, eine Anmeldung, eine Abfrage für alle Controller darin. Vivosun baut darauf auf."""
    reset_on_error = True
    title, driver, client_type = "AC Infinity", "acinfinity_account", Client

    def __init__(self, conf: dict, changed) -> None:
        self.conf, self.changed = conf, changed
        self.client = self.client_type(conf["email"], conf["password"])
        self.controllers: dict[str, dict] = {}
        self.settings: dict[str, dict[int, dict]] = {}
        self.read: dict[str, tuple] = {}                # wann und in welchem Zustand die Einstellungen gelesen wurden
        self.wanted: set[str] = set()                   # nur für eingerichtete Controller werden Ports gelesen
        self.error, self.last, self.count = None, 0.0, 0
        self.lock, self.wake, self.task = asyncio.Lock(), asyncio.Event(), None

    def view(self) -> dict:
        name, _, domain = self.conf["email"].partition("@")
        return {"id": self.conf["id"], "brand": self.conf.get("brand", "acinfinity"), "title": self.title, "name": f"{name[:1]}•••@{domain}", "error": self.error, "ready": self.last > 0,
                "controllers": [{"id": i, **self.about(c)} for i, c in self.controllers.items()]}

    def about(self, c: dict) -> dict:
        return {"name": str(c.get("devName") or "Controller")[:40], "model": model(c), "online": whole(c.get("online")) == 1}

    def pace(self) -> float:
        return POLL

    async def poll(self) -> None:
        async with self.lock:
            if not self.client.token:
                await self.client.login()
            self.controllers = {str(c["devId"]): c for c in await self.client.controllers()}
            for i in self.wanted & set(self.controllers):
                await self.look(i)
        self.error, self.last = None, time.monotonic()
        self.count += 1

    async def look(self, i: str) -> None:
        """Einstellungen der Ports: alle zwei Minuten und sofort, wenn sich am Port etwas geändert hat."""
        c = self.controllers[i]
        now, before = time.monotonic(), self.read.get(i, (0.0, {}))
        state = {whole(p.get("port")): (p.get("curMode"), p.get("speak"), p.get("loadState")) for p in (c.get("deviceInfo") or {}).get("ports") or []}
        old = not before[0] or now - before[0] > SETTINGS_EVERY
        for n, s in state.items():
            if n > 0 and (old or s != before[1].get(n)):
                self.settings.setdefault(i, {})[n] = await self.client.settings(i, n, c.get("devType") in AI)
        self.read[i] = (now if old else before[0], state)

    async def run(self) -> None:
        pause = 5.0
        while True:
            wait = self.pace()
            try:
                await self.poll()
                pause = 5.0
            except asyncio.CancelledError:
                raise
            except WrongLogin as e:
                self.error, wait = f"{e}. Bitte unter Einstellungen neu anmelden.", WRONG_LOGIN_PAUSE
            except Exception as e:  # noqa: BLE001 - ein fremder Server darf das Programm nicht anhalten
                known = isinstance(e, ConnectionError)
                if not known:
                    log.warning("%s-Konto: %s bei der Abfrage", self.title, type(e).__name__)
                if self.reset_on_error or isinstance(e, NeedLogin):
                    self.client.token = None
                self.error, wait = str(e) if known else f"{self.title} hat unverständlich geantwortet", pause
                pause = min(pause * 2, MAX_PAUSE)
            self.changed()
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), wait)
            except TimeoutError:
                pass

    def want(self, controller: str) -> None:
        self.wanted.add(controller)
        if self.last:
            self.wake.set()

    async def set_port(self, i: str, port: int, value: int, force: bool) -> None:
        async with self.lock:
            try:
                if not self.client.token:
                    if self.error:
                        raise ConnectionError(self.error)
                    await self.client.login()
                c = self.controllers.get(i) or {}
                ai, outlet = c.get("devType") in AI, c.get("devType") in OUTLETS
                p = next((p for p in (c.get("deviceInfo") or {}).get("ports") or [] if whole(p.get("port")) == port), None)
                if not p:
                    raise ValueError("Diesen Port gibt es nicht")
                before = await self.client.settings(i, port, ai)            # Betriebsart frisch lesen, nicht aus der Erinnerung
                have = flat(before)
                mode = whole(have.get("atType"))
                if whole(p.get("isOpenAutomation")) or whole(have.get("isOpenAutomation")):
                    raise PermissionError("Eine Automation in der AC-Infinity-App steuert diesen Port. Bitte dort ausschalten")
                if not mode:
                    raise ConnectionError("Die Betriebsart des Ports ist unbekannt, es wurde nichts geändert")
                if mode not in (OFF, ON) and not force:
                    raise PermissionError(f"Läuft gerade im Modus {MODES.get(mode, 'Automatik')} des Controllers")
                change = {"atType": ON if value else OFF}
                if value and not outlet:
                    change[speed_field(ai)] = value
                elif not value and not ai:
                    change["offSpead"] = 0                                  # sonst liefe „Aus“ mit einer Reststufe weiter
                await self.client.write(i, port, ai, before, change)
                after = await self.client.settings(i, port, ai)
                got = flat(after)
                self.settings.setdefault(i, {})[port] = after
                if any(whole(got.get(k)) != v for k, v in change.items()):
                    raise ConnectionError("AC Infinity hat den Befehl angenommen, aber nicht übernommen")
            except NeedLogin:
                self.client.token = None
                raise
        self.wake.set()

    def start(self) -> None:
        self.task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        await self.client.close()


def model(controller: dict) -> str:
    return MODELS.get(controller.get("devType"), f"Controller (Typ {whole(controller.get('devType'))})")


class AcInfinityAccount(Driver):
    id, brand, label = "acinfinity_account", "AC Infinity", "Controller über Konto"
    proof = "Über die Cloud von AC Infinity, braucht Internet. Nur mit nachgebautem Server getestet"
    max_age = 120.0
    account: Account | None = None

    @classmethod
    def match(cls, name, maker):
        return None                     # wird nicht über Bluetooth gefunden

    async def set(self, key, value, force=False):
        o = self.outputs.get(key)
        if not o or not 0 <= value <= o["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        if o["value"] is None:
            raise ConnectionError("An diesem Port ist nichts angeschlossen")
        i = self.conf["hw"]
        await self.account.set_port(i, int(key[1:]), value, force)
        if i in self.account.controllers:
            self.outputs = ports(self.account.controllers[i], self.account.settings.get(i, {}))

    async def session(self) -> None:
        a, i, seen = self.account, self.conf["hw"], None
        if not a:
            raise ConnectionError("Das Konto zu diesem Gerät fehlt")
        a.want(i)
        while True:
            c = a.controllers.get(i)
            if a.error:                                 # kurze Aussetzer übergehen, solange die Werte frisch sind
                if not self.alive:
                    self.put("getrennt", a.error)
            elif a.last and not c:
                self.put("getrennt", "Der Controller ist nicht mehr in diesem Konto")
            elif a.last and whole(c.get("online")) != 1:
                self.put("getrennt", "Der Controller ist laut AC Infinity nicht mit dem Internet verbunden")
            elif a.last and a.count != seen:
                seen = a.count
                self.sensors, self.outputs = readings(c.get("deviceInfo") or {}), ports(c, a.settings.get(i, {}))
                self.fresh()
            await asyncio.sleep(1)
