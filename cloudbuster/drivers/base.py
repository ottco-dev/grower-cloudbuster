"""Gemeinsames Modell: Jedes Gerät hat Messwerte und Ausgänge, egal von welchem Hersteller."""
from __future__ import annotations

import asyncio
import logging
import time

from ..radio import explain

METRICS = {   # Schlüssel: (Name, Einheit, Nachkommastellen, Abstand für Regeln)
    "power": ("Leistung", "W", 1, 2), "battery": ("Batterie", "%", 0, 2),
    "temp": ("Temperatur", "°C", 1, 0.5), "hum": ("Luftfeuchte", "%", 0, 3), "vpd": ("VPD", "kPa", 2, 0.1),
    "ppfd": ("PPFD", "µmol/m²/s", 0, 20), "co2": ("CO₂", "ppm", 0, 50), "soil": ("Bodenfeuchte", "%", 1, 2),
    "soilTemp": ("Bodentemperatur", "°C", 1, 0.5), "ec": ("EC", "mS/cm", 2, 0.05), "temp2": ("Temperatur Fühler 2", "°C", 1, 0.5), "hum2": ("Luftfeuchte Fühler 2", "%", 0, 3),
    "ph": ("pH", "pH", 2, 0.1), "waterTemp": ("Wassertemperatur", "°C", 1, 0.5), **{f"soil{n}": (f"Bodenfeuchte Fühler {n}", "%", 1, 2) for n in (2, 3, 4)},
}
LIMITS = {"temp": (-40, 85), "temp2": (-40, 85), "hum": (0, 100), "hum2": (0, 100), "vpd": (0, 15), "ppfd": (0, 5000), "co2": (0, 20000), "soilTemp": (-40, 85), "soil": (0, 100), "ec": (0, 50), "ph": (0, 14), "waterTemp": (-5, 85), **{f"soil{n}": (0, 100) for n in (2, 3, 4)}}


def number(v):
    if isinstance(v, bool) or v is None or v == "":
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) != float("inf") else None


class Driver:
    id = brand = label = ""
    proof = ""                      # was wirklich ausprobiert ist
    max_age = 90.0                  # ältere Werte gelten nicht mehr

    def __init__(self, radio, conf: dict, changed, event) -> None:
        self.radio, self.conf, self.changed, self.event = radio, conf, changed, event
        self.status, self.error, self.rssi = "sucht", None, None
        self.sensors: dict = {}
        self.outputs: dict = {}     # Schlüssel -> kind (switch, dimmer), max, value, mode (None = von Hand), name
        self.last = 0.0
        self.task: asyncio.Task | None = None
        self.busy = asyncio.Lock()

    @classmethod
    def match(cls, name: str, maker: dict) -> dict | None:
        """{'model': …, 'hw': feste Kennung oder ''} wenn die Werbung zu diesem Treiber passt."""
        raise NotImplementedError

    def mine(self, device, adv) -> bool:
        found = self.match(adv.local_name or device.name or "", adv.manufacturer_data)
        if not found:
            return False
        ok = found["hw"] == self.conf["hw"] if self.conf.get("hw") and found["hw"] else device.address == self.conf["address"]
        if ok:
            self.rssi = adv.rssi
        return ok

    async def session(self) -> None:
        raise NotImplementedError

    async def set(self, key: str, value: int, force: bool = False) -> None:
        raise PermissionError("Dieses Gerät lässt sich nur ablesen")

    def fresh(self) -> None:
        self.last = time.monotonic()
        self.put("verbunden")

    def put(self, status: str, error: str | None = None) -> None:
        if (status, error) != (self.status, self.error):
            logging.getLogger("cloudbuster").info("%s: %s%s", self.conf["name"], status, f" ({error})" if error else "")
        self.status, self.error = status, error
        self.changed()

    @property
    def alive(self) -> bool:
        return self.status == "verbunden" and time.monotonic() - self.last < self.max_age

    async def run(self) -> None:
        pause = 3.0
        while True:
            began = time.monotonic()
            try:
                self.put("sucht", self.error)
                await self.session()
                error = "Verbindung getrennt"
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - bleak kennt viele Fehlerarten; jede heißt: neu verbinden
                error = explain(e)
            self.put("getrennt", error)
            pause = 3.0 if time.monotonic() - began > 60 else min(pause * 2, 60)
            await asyncio.sleep(pause)

    def start(self) -> None:
        self.task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    def view(self) -> dict:
        ok = self.alive
        return {
            "status": self.status if ok or self.status != "verbunden" else "veraltet", "error": self.error, "rssi": self.rssi, "brand": self.brand, "label": self.label, "proof": self.proof,
            "age": round(time.monotonic() - self.last) if self.last else None,
            "sensors": {k: v for k, v in self.sensors.items() if ok and v is not None},
            "outputs": {k: {**o, "value": o["value"] if ok else None} for k, o in self.outputs.items()},
        }
