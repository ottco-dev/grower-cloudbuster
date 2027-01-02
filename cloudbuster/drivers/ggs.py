"""Spider Farmer GGS Steckdosenleisten AC5 und AC10.

Geschrieben wird nur eine Dose oder ein Lichtkanal. Bestehende Automatik wird vor dem Übernehmen gesichert.
Der Schlüssel des Bluetooth-Kanals wird nicht mitgeliefert. Er gehört in keys.json im Datenordner.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import re
import time

from . import ggs_codec as codec
from .base import LIMITS, Driver, number

PRODUCTS = {"SF-GGS-PS5": 1002, "SF-GGS-PS10": 1003}
MODELS = {1002: "AC5", 1003: "AC10"}
LIGHTS = {"l0": "light", "l1": "light2"}
READS = ("getDevSta", "getSysSta", "getConfigField")
SILENCE, ASK_EVERY, CONFIG_EVERY = 60.0, 10.0, 300.0


def load_keys(path) -> None:
    """keys.json: {"ggs": {"1003": ["16 Zeichen Schlüssel", "16 Zeichen IV"]}}"""
    codec._KEYS.clear()
    with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
        for product, pair in json.loads(path.read_text()).get("ggs", {}).items():
            key, iv = (x.encode() for x in pair)
            if len(key) == len(iv) == 16:
                codec._KEYS[int(product)] = (key, iv)


def request(method: str, mac: str, uid: str, params: dict | None = None, msg_id: str = "") -> bytes:
    """Baut eine Anfrage. Alles außer Lesen und dem Schalten eines einzelnen Ziels wird abgelehnt."""
    if method == "setConfigField":
        path = (params or {}).get("keyPath")
        ok = isinstance(path, list) and len(path) == 2 and set(params) == {"keyPath", path[1]} and isinstance(params[path[1]], dict) and (
            (path[0] == "outlet" and re.fullmatch(r"O([1-9]|10)", str(path[1]))) or (path[0] == "device" and path[1] in LIGHTS.values()))
        if not ok:
            raise ValueError("Dieser Schreibbefehl ist nicht erlaubt")
    elif method not in READS:
        raise ValueError("Dieser Befehl ist nicht erlaubt")
    body = {"method": method, "pid": mac, "msgId": msg_id or str(int(time.time() * 1000)), "uid": uid}
    if params is not None:
        body["params"] = params
    return json.dumps(body, separators=(",", ":")).encode()


def metrics(data: dict) -> dict:
    air = data.get("sensor") if isinstance(data.get("sensor"), dict) else {}
    soil = next((s for s in data.get("sensors") or [] if isinstance(s, dict) and s.get("id") == "avg"), {})
    raw = {**air, **soil}
    if number(air.get("temp")) == 0 and number(air.get("humi")) == 0:      # kein Klimafühler angesteckt
        for k in ("temp", "humi", "vpd"):
            raw.pop(k, None)
    out = {}
    for k, name in {"temp": "temp", "humi": "hum", "vpd": "vpd", "ppfd": "ppfd", "co2": "co2", "tempSoil": "soilTemp", "humiSoil": "soil", "ECSoil": "ec"}.items():
        n = number(raw.get(k))
        if n is not None and LIMITS[name][0] <= n <= LIMITS[name][1]:
            out[name] = n
    return out


def blocks(data: dict) -> dict:
    out = {f"o{n - 1}": b for n in range(1, 11) if isinstance(b := (data.get("outlet") or {}).get(f"O{n}"), dict)}
    return {**out, **{k: data[name] for k, name in LIGHTS.items() if isinstance(data.get(name), dict)}}


class Ggs(Driver):
    id, brand, label = "ggs", "Spider Farmer", "GGS Steckdosenleiste"
    proof = "AC10: Lesen und Übernahme von Dose 1 im AC10-Projekt bestätigt. Cloudbuster mit Testleiste geprüft"

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.product, self.mac, self.uid = int(self.conf.get("product") or 0), self.conf.get("hw", ""), ""
        self.state, self.modes, self.waiting = {}, {}, {}
        self.send = None
        self.rx = self.last_set = 0.0
        self.persist = None
        self.last_id = 0

    @classmethod
    def match(cls, name, maker):
        if not name.startswith("SF-GGS-"):
            return None
        data = maker.get(0xFFFF, b"")
        product = int.from_bytes(data[:2], "little") if len(data) >= 9 else 0
        if product not in MODELS:
            product = PRODUCTS.get(name, 0)
        hw = data[3:9].hex().upper() if len(data) >= 9 else ""
        if not product:
            return {"model": name, "hw": hw, "blocked": "Erkannt, aber bisher gehen nur die Leisten AC5 und AC10"}
        blocked = None if codec.supported(product) else "Es fehlt der Bluetooth-Schlüssel (keys.json), siehe Anleitung"
        return {"model": "GGS " + MODELS[product], "hw": hw, "product": product, "blocked": blocked}

    # ── Empfang ────────────────────────────────────────────────
    def heard(self, raw: bytes) -> None:
        try:
            m = json.loads(raw)
        except ValueError:
            return
        if not isinstance(m, dict):
            return
        self.rx = time.monotonic()
        self.uid, method = str(m.get("uid") or self.uid), m.get("method")
        waiting = self.waiting.get(str(m.get("msgId"))) or next((w for w in self.waiting.values() if w[0] == method and not m.get("msgId")), None)
        if waiting and (not method or waiting[0] == method) and not waiting[1].done():
            waiting[1].set_result(m)
        if method == "getDevSta" and isinstance(m.get("data"), dict):
            self.state = {k: m["data"][k] for k in ("sensor", "sensors", "outlet", "light", "light2") if m["data"].get(k)}
            if self.state:
                self.apply()

    @staticmethod
    def actual(block, light):
        on = number(block.get("on", block.get("mOnOff")))
        if on is None:
            return None
        if not light or not on:
            return int(on != 0)
        level = number(block.get("level", block.get("mLevel")))
        return int(level) if level is not None and 0 <= level <= 100 else None

    def view(self):
        view = super().view()
        for key, output in view["outputs"].items():
            output["mode"] = "Automatik der Leiste" if self.modes.get(key) else None
            output["saved"] = key in self.conf.get("ggs_saved", {})
        return view

    def apply(self) -> None:
        self.sensors, out = metrics(self.state), {}
        for key, b in blocks(self.state).items():
            if (mode := number(b.get("modeType"))) is not None:
                self.modes[key] = int(mode)
            light = key in LIGHTS
            value = self.actual(b, light)
            if value is None:
                continue
            out[key] = {"kind": "dimmer" if light else "switch", "max": 100 if light else 1, "value": value,
                        "mode": "Automatik der Leiste" if self.modes.get(key) else None, "name": ("Licht " if light else "Steckdose ") + str(int(key[1:]) + 1)}
        self.outputs = out
        self.fresh()

    # ── Anfragen ───────────────────────────────────────────────
    async def ask(self, method: str, params: dict | None = None, limit: float = 12) -> dict:
        if not self.send:
            raise ConnectionError("Keine Verbindung zur Leiste")
        self.last_id = max(int(time.time() * 1000), self.last_id + 1)
        msg_id = str(self.last_id)
        answer = asyncio.get_running_loop().create_future()
        self.waiting[msg_id] = (method, answer)
        try:
            await self.send(request(method, self.mac, self.uid, params, msg_id))
            reply = await asyncio.wait_for(answer, limit)
        except TimeoutError:
            raise ConnectionError("Leiste antwortet nicht") from None
        finally:
            self.waiting.pop(msg_id, None)
        if number(reply.get("code", 200)) != 200:
            raise ConnectionError(f"Leiste lehnt ab (Code {reply.get('code')})")
        return reply["data"] if isinstance(reply.get("data"), dict) else {}

    async def read_block(self, key: str) -> dict:
        """Vollständige Einstellungen eines Ausgangs. Schreiben ersetzt sie ganz, deshalb nie ohne sie."""
        if key[0] == "o":
            data = await self.ask("getConfigField", {"keyPath": ["outlet"]})
            outlets, name = data["outlet"] if isinstance(data.get("outlet"), dict) else data, f"O{int(key[1:]) + 1}"
            for k, b in blocks({"outlet": outlets}).items():
                self.modes[k] = int(number(b.get("modeType")) or 0)
            block = outlets.get(name)
            if not isinstance(block, dict):
                block = await self.empty_block(key, name)
        else:
            name = LIGHTS[key]
            data = await self.ask("getConfigField", {"keyPath": ["device", name]})
            inner = data["device"] if isinstance(data.get("device"), dict) else data
            block = (inner[name] if isinstance(inner.get(name), dict) else inner if "modeType" in inner else None) or None
            if block:
                self.modes[key] = int(number(block.get("modeType")) or 0)
        if not isinstance(block, dict):
            raise ConnectionError("Einstellungen nicht lesbar, zur Sicherheit nicht geschaltet")
        return copy.deepcopy(block)

    async def empty_block(self, key: str, name: str) -> dict | None:
        """Dosen ohne eigene Einstellungen lässt die Leiste weg. Einzeln nachfragen, erst dann neu anlegen."""
        data = await self.ask("getConfigField", {"keyPath": ["outlet", name]})
        inner = data["outlet"] if isinstance(data.get("outlet"), dict) else data
        block = inner.get(name)
        if isinstance(block, dict):
            self.modes[key] = int(number(block.get("modeType")) or 0)
            return block
        live = self.outputs.get(key)
        if block is not None or set(inner) - {f"O{n}" for n in range(1, 11)} or not live or live["mode"]:
            return None
        self.modes[key] = 0
        return {}

    async def write_block(self, key, block):
        block = copy.deepcopy(block)
        for k in ("on", "level"):
            block.pop(k, None)
        path = ["device", LIGHTS[key]] if key in LIGHTS else ["outlet", f"O{int(key[1:]) + 1}"]
        await asyncio.sleep(max(0.0, 1 - (time.monotonic() - self.last_set)))
        if not self.conf.get("writes"):
            raise PermissionError("Schalten ist nicht freigegeben")
        self.last_set = time.monotonic()
        await self.ask("setConfigField", {"keyPath": path, path[1]: block})

    async def current(self, key):
        data = await self.ask("getDevSta", limit=4)
        return self.actual(blocks(data).get(key, {}), key in LIGHTS)

    async def manual_block(self, key, block, value):
        block.update(modeType=0, mOnOff=int(value > 0))
        if key in LIGHTS and value:
            block["mLevel"] = value
        await self.write_block(key, block)
        for _ in range(6):
            await asyncio.sleep(0.7)
            with contextlib.suppress(ConnectionError):
                if await self.current(key) == value:
                    return
        raise ConnectionError("Schaltung nicht bestätigt, bitte am Gerät nachsehen")

    async def set(self, key, value, force=False):
        if key not in self.outputs or not 0 <= value <= self.outputs[key]["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        async with self.busy:
            block = await self.read_block(key)
            if self.modes.get(key):
                raise PermissionError("Automatik der Leiste aktiv. Erst übernehmen.")
            await self.manual_block(key, block, value)

    async def takeover(self, key, back):
        if not self.conf.get("writes") or not self.persist:
            raise PermissionError("Schalten ist nicht freigegeben")
        async with self.busy:
            if key not in self.outputs or not self.alive:
                raise ConnectionError("Ausgang nicht erreichbar")
            saved = self.conf.setdefault("ggs_saved", {})
            block = await self.read_block(key)
            if back:
                if key not in saved:
                    raise PermissionError("Keine gespeicherte Automatik vorhanden")
                expected = saved[key]
                if not self.modes.get(key):
                    await self.write_block(key, expected)
                # Auch nach einem Verbindungsabbruch niemals eine neue Automatik überschreiben.
                restored = await self.read_block(key)
                if not self.modes.get(key) or any(restored.get(k) != v for k, v in expected.items() if k not in ("on", "level")):
                    raise ConnectionError("Automatik weicht von der Sicherung ab. Sicherung bleibt erhalten.")
                del saved[key]
                self.persist()
                with contextlib.suppress(ConnectionError):
                    await self.current(key)
            else:
                if key in saved:
                    raise PermissionError("Es gibt bereits eine Sicherung. Erst an die Leiste zurückgeben.")
                if not self.modes.get(key):
                    raise PermissionError("Läuft schon im Handbetrieb")
                value = await self.current(key)
                if value is None:
                    raise ConnectionError("Zustand unbekannt, Übernahme abgebrochen")
                if not number(block.get("modeType")):
                    raise ConnectionError("Einstellungen der Automatik nicht lesbar")
                saved[key] = copy.deepcopy(block)
                self.persist()
                await self.manual_block(key, block, value)
                changed = await self.read_block(key)
                if number(changed.get("modeType")) != 0:
                    raise ConnectionError("Handbetrieb nicht bestätigt. Sicherung bleibt erhalten.")
            self.changed()

    async def session(self) -> None:
        await self.radio.free("SF-GGS")
        device, adv = await self.radio.find(self.mine)
        found = self.match(adv.local_name or device.name or "", adv.manufacturer_data)
        if found["blocked"]:
            raise ConnectionError(found["blocked"])
        self.product, self.mac = found["product"], found["hw"] or self.mac
        self.put("verbindet")
        gone, decoder, line = asyncio.Event(), codec.Decoder(self.product), asyncio.Lock()
        version, answered = codec.AES, False

        def received(_c, data) -> None:
            for raw in decoder.feed(bytes(data)):
                self.heard(raw)
        async with self.radio.connect(device, gone.set) as client:
            await client.start_notify(codec.NOTIFY_UUID, received)

            async def send(payload: bytes) -> None:
                async with line:
                    for frame in codec.encode(self.product, payload, version=version):
                        await asyncio.wait_for(client.write_gatt_char(codec.WRITE_UUID, frame, response=True), 15)
            self.rx = began = time.monotonic()
            first, config, self.modes = self.last, 0.0, {}
            self.send = send
            try:
                while not gone.is_set():
                    now = time.monotonic()
                    answered = answered or self.last != first
                    if now - self.rx > SILENCE:
                        raise ConnectionError("Verbunden, aber die Leiste antwortet nicht")
                    if not answered and now - began > 20:       # ältere Firmware spricht unverschlüsselt
                        version, began = codec.PLAIN if version == codec.AES else codec.AES, now
                    if not self.busy.locked() and (not answered or now - self.last >= ASK_EVERY):
                        await send(request("getDevSta", self.mac, self.uid))
                    if answered and now - config > CONFIG_EVERY and not self.busy.locked():
                        config = now
                        async with self.busy:
                            for key in ["o0", *(k for k in LIGHTS if k in self.outputs)]:
                                with contextlib.suppress(ConnectionError):
                                    await self.read_block(key)
                            self.changed()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(gone.wait(), 5)
            finally:
                self.send = None
