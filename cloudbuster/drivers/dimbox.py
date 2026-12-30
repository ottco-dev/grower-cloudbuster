"""Mars Hydro Dimmer (Bluetooth-Name MH-DIMBOX).

Er meldet alle sechs Sekunden unverschlüsseltes JSON. Nur eine Antwort mit "code":200 zählt, ein bloßes "OK" schickt er
auch auf unbekannte Befehle. Seine Meldungen enthalten WLAN-Name und Passwort: Davon wird nichts gelesen oder gespeichert.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

from .base import Driver

NAME = "MH-DIMBOX"
NOTIFY_UUID, WRITE_UUID = "0000ff01-0000-1000-8000-00805f9b34fb", "0000ff02-0000-1000-8000-00805f9b34fb"
SILENCE = 30.0
_STATE = re.compile(rb'"mode":(\d+),"on":(\d+),"pwm":(\d+)')
_FIELD = {k: re.compile(rb'"' + k.encode() + rb'":"([^"]*)"') for k in ("pid", "uid", "msgId")}


def command(pid: str, uid: str, value: int, last: int, msg_id: str) -> bytes:
    """Der einzige erlaubte Befehl: Helligkeit 0 bis 100. Bei 0 bleibt die letzte Stufe gemerkt."""
    if not 0 <= value <= 100:
        raise ValueError("Dimmstufe: 0 bis 100 erlaubt")
    return json.dumps({"method": "outletCtrl", "params": {"pid": pid, "num": 0, "on": int(value > 0), "pwm": value or last}, "pid": pid, "msgId": msg_id, "uid": uid}, separators=(",", ":")).encode()


class Dimbox(Driver):
    id, brand, label = "dimbox", "Mars Hydro", "Dimmer für Lampen"
    proof = "MH-DIMBOX: Lesen und Dimmen am Gerät bestätigt"

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.pid = self.uid = ""
        self.level, self.keep, self.seen = None, 100, 0.0
        self.write, self.waiting = None, {}

    @classmethod
    def match(cls, name, maker):
        if name != NAME:
            return None
        data = maker.get(0xFFFF, b"")
        return {"model": "Dimmer", "hw": data[3:9].hex().upper() if len(data) >= 9 else ""}

    def heard(self, _char, data) -> None:
        raw = bytes(data)
        got = {k: m[1].decode("utf-8", "replace") for k, p in _FIELD.items() if (m := p.search(raw))}
        if b'"upDevSta"' not in raw:
            waiting = self.waiting.get(got.get("msgId"))
            if waiting and not waiting.done() and b'"code"' in raw:
                waiting.set_result(b'"code":200' in raw)
            return
        self.seen = time.monotonic()
        self.pid, self.uid = got.get("pid") or self.pid, got.get("uid") or self.uid
        if state := _STATE.search(raw):
            pwm = min(100, int(state[3]))
            self.keep, self.level = pwm or self.keep, pwm if int(state[2]) else 0
            self.outputs = {"light": {"kind": "dimmer", "max": 100, "value": self.level, "mode": None, "name": "Licht"}}
            self.fresh()

    async def set(self, key, value, force=False):
        if key != "light":
            raise ValueError("Diesen Ausgang gibt es nicht")
        async with self.busy:
            if not self.write or self.level is None or not self.pid:
                raise ConnectionError("Keine Verbindung zum Dimmer")
            msg_id, answer = str(int(time.time() * 1000)), asyncio.get_running_loop().create_future()
            self.waiting[msg_id] = answer
            try:
                await asyncio.wait_for(self.write(command(self.pid, self.uid, value, self.keep, msg_id)), 10)
                if not await asyncio.wait_for(answer, 8):
                    raise ConnectionError("Dimmer lehnt ab")
            except TimeoutError:
                raise ConnectionError("Dimmer antwortet nicht") from None
            finally:
                self.waiting.pop(msg_id, None)
            for _ in range(50):                 # seine nächste Meldung muss den neuen Wert zeigen
                if self.level == value:
                    return
                await asyncio.sleep(0.2)
            raise ConnectionError("Dimmstufe nicht bestätigt")

    async def session(self) -> None:
        await self.radio.free(NAME)
        device, _ = await self.radio.find(self.mine)
        self.put("verbindet")
        async with self.radio.connect(device) as client:
            self.seen, self.level = time.monotonic(), None
            await client.start_notify(NOTIFY_UUID, self.heard)
            self.write = lambda payload: client.write_gatt_char(WRITE_UUID, payload, response=True)
            try:
                while client.is_connected:
                    if time.monotonic() - self.seen > SILENCE:
                        raise ConnectionError("Dimmer meldet sich nicht")
                    await asyncio.sleep(1)
            finally:
                self.write = None
