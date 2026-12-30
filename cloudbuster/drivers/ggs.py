"""Spider Farmer GGS Steckdosenleisten AC5 und AC10.

Geschrieben wird nur eine Dose oder ein Lichtkanal. Zeitpläne, WLAN, Firmware und Konto sind nicht erreichbar.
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
    proof = "AC10 mit Firmware 3.14: Lesen am Gerät bestätigt, Schalten noch in Prüfung"

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.product, self.mac, self.uid = int(self.conf.get("product") or 0), self.conf.get("hw", ""), ""
        self.state, self.modes, self.waiting = {}, {}, {}
        self.send = None
        self.rx = self.last_set = 0.0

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
        if waiting and not waiting[1].done():
            waiting[1].set_result(m)
        if method == "getDevSta" and isinstance(m.get("data"), dict):
            self.state = {k: m["data"][k] for k in ("sensor", "sensors", "outlet", "light", "light2") if m["data"].get(k)}
            if self.state:
                self.apply()

    def apply(self) -> None:
        self.sensors, out = metrics(self.state), {}
        for key, b in blocks(self.state).items():
            if (mode := number(b.get("modeType"))) is not None:
                self.modes[key] = int(mode)
            on, level = number(b.get("on", b.get("mOnOff"))), number(b.get("level", b.get("mLevel")))
            light = key[0] == "l"
            if on is None or (light and on and level is None):
                continue
            out[key] = {"kind": "dimmer" if light else "switch", "max": 100 if light else 1, "value": (int(level) if on else 0) if light else int(on != 0),
                        "mode": "Automatik der Leiste" if self.modes.get(key) else None, "name": ("Licht " if light else "Steckdose ") + str(int(key[1:]) + 1)}
        self.outputs = out
        self.fresh()

    # ── Anfragen ───────────────────────────────────────────────
    async def ask(self, method: str, params: dict | None = None, limit: float = 12) -> dict:
        if not self.send:
            raise ConnectionError("Keine Verbindung zur Leiste")
        msg_id = str(max(int(time.time() * 1000), int(max(self.waiting, default="0")) + 1))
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

    async def set(self, key, value, force=False):
        if key not in self.outputs or not 0 <= value <= self.outputs[key]["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        async with self.busy:
            block = await self.read_block(key)
            if self.modes.get(key) and not force:
                raise PermissionError("Läuft gerade nach einem Zeitplan der Leiste")
            block.update(modeType=0, mOnOff=int(value > 0))
            if key[0] == "l" and value:
                block["mLevel"] = value
            for k in ("on", "level"):
                block.pop(k, None)
            path = ["outlet", f"O{int(key[1:]) + 1}"] if key[0] == "o" else ["device", LIGHTS[key]]
            await asyncio.sleep(max(0.0, 1 - (time.monotonic() - self.last_set)))
            self.last_set = time.monotonic()
            await self.ask("setConfigField", {"keyPath": path, path[1]: block})
            self.modes[key] = 0
            for _ in range(6):
                await asyncio.sleep(0.7)
                with contextlib.suppress(ConnectionError):
                    await self.ask("getDevSta", limit=4)
                    if self.outputs.get(key, {}).get("value") == value:
                        return
            raise ConnectionError("Schaltung nicht bestätigt, bitte am Gerät nachsehen")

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
                    if not answered or now - self.last >= ASK_EVERY:
                        await send(request("getDevSta", self.mac, self.uid))
                    if answered and now - config > CONFIG_EVERY and not self.busy.locked():
                        config = now
                        for key in ["o0", *(k for k in LIGHTS if k in self.outputs)]:
                            with contextlib.suppress(ConnectionError):
                                await self.read_block(key)
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(gone.wait(), 5)
            finally:
                self.send = None
