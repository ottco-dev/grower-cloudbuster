"""AC Infinity Controller über die offene Bibliothek ac-infinity-ble (MIT)."""
from __future__ import annotations

import asyncio
import time

import bleak_retry_connector

from .base import LIMITS, Driver, number

MAKER = 2306
KINDS = {"light": "Licht", "fan": "Lüfter", "humidifier": "Befeuchter", "dehumidifier": "Entfeuchter", "heater": "Heizung", "air_conditioner": "Klimagerät", "switch": "Steckdose"}
MODES = {3: "Auto", 4: "Timer an", 5: "Timer aus", 6: "Zyklus", 7: "Zeitplan", 8: "VPD", 9: "Temperatur", 10: "Feuchte", 11: "Erweitert", 12: "KI"}
SETTINGS_EVERY = 300.0


def readings(state) -> dict:
    out = {}
    for key, v in (("temp", state.tmp), ("hum", state.hum), ("vpd", state.vpd)):
        n = number(v)
        if n is not None and LIMITS[key][0] <= n <= LIMITS[key][1]:
            out[key] = round(n, 2)
    return out


def ports(state) -> dict:
    out = {}
    for p in state.outputs:
        switch = p.kind == "switch"
        on = p.power if p.power is not None else None if p.level is None else p.level > 0
        value = None if on is None else int(on) if switch else (p.level or 0) if on else 0
        manual = state.profile.separate_power or p.mode in (None, 1, 2)
        out[f"p{p.id}"] = {"kind": "switch" if switch else "dimmer", "max": 1 if switch else 10, "value": value, "mode": None if manual else MODES.get(p.mode, "Automatik"),
                           "name": KINDS.get(p.kind, "Anschluss") + (f" (Port {p.id})" if p.id else "")}
    return out


class AcInfinity(Driver):
    id, brand, label = "acinfinity", "AC Infinity", "Controller"
    proof = "Über die offene Bibliothek ac-infinity-ble, von uns noch an keinem Gerät ausprobiert"
    max_age = 150.0

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.ctl = None

    @classmethod
    def match(cls, name, maker):
        data = maker.get(MAKER)
        if not data:
            return None
        from ac_infinity_ble import parse_manufacturer_data
        try:
            info = parse_manufacturer_data(bytes(data))
        except (ValueError, IndexError):
            return {"model": "unbekanntes Modell", "hw": "", "blocked": "AC Infinity erkannt, aber dieses Modell ist noch nicht unterstützt"}
        return {"model": info.profile.model_name, "hw": info.name, "readonly": not info.profile.writable}

    def take(self, state) -> None:
        self.sensors, self.outputs = readings(state), ports(state)
        self.fresh()

    def heard(self, device, adv) -> None:
        if self.ctl and self.mine(device, adv) and len(adv.manufacturer_data.get(MAKER, b"")) == 27:
            self.ctl.set_ble_device_and_advertisement_data(device, adv)

    async def set(self, key, value, force=False):
        o = self.outputs.get(key)
        if not o or not 0 <= value <= o["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        if not self.ctl:
            raise ConnectionError("Keine Verbindung zum Controller")
        async with self.busy, self.radio.quiet():
            port = int(key[1:])
            await self.ctl.update(port)                 # Betriebsart frisch lesen, nicht aus der Erinnerung
            if self.outputs[key]["mode"] and not force:
                raise PermissionError(f"Läuft gerade im Modus {self.outputs[key]['mode']} des Controllers")
            await self.ctl.set_output(port, on=value > 0, level=value if value and o["kind"] == "dimmer" else None)

    async def session(self) -> None:
        from ac_infinity_ble import ACInfinityController
        from ac_infinity_ble import device as library
        # habluetooth tauscht diese Klasse beim ESP32-Weg aus, die Bibliothek merkt sich sonst die alte
        library.BleakClientWithServiceCache = bleak_retry_connector.BleakClientWithServiceCache
        device, adv = await self.radio.find(self.mine)
        self.ctl = ctl = ACInfinityController(device, advertisement_data=adv)
        ctl.register_callback(lambda state, _kind: self.take(state))
        self.radio.listeners.append(self.heard)
        try:
            self.take(ctl.state)
            settings = -SETTINGS_EVERY
            while True:
                if ctl.state.profile.writable:
                    async with self.busy, self.radio.quiet():
                        await ctl.refresh_telemetry()
                        if time.monotonic() - settings > SETTINGS_EVERY:
                            for p in ctl.state.outputs:
                                await ctl.update(p.id)
                            settings = time.monotonic()
                elif time.monotonic() - self.last > self.max_age:
                    raise ConnectionError("Der Fühler meldet sich nicht mehr")
                await asyncio.sleep(30)
        finally:
            self.radio.listeners.remove(self.heard)
            self.ctl = None
            await asyncio.wait_for(ctl.stop(), 10)
