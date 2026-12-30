"""Nachgebautes Zelt zum Ausprobieren. Alle Werte sind erfunden und so beschriftet."""
from __future__ import annotations

import asyncio
import math
import time

from .base import Driver
from .vivosun import vpd


class Demo(Driver):
    id, brand, label = "demo", "Demo", "Erfundenes Zelt"
    proof = "Erfundene Werte, kein echtes Gerät"

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.value = {"light": 60, "o0": 1, "o1": 0, "o2": 0}

    @classmethod
    def match(cls, name, maker):
        return None

    def show(self) -> None:
        w, v = time.time() / 60, self.value
        temp = round(22 + v["light"] / 25 + 0.6 * math.sin(w / 7) - v["o0"] * 0.8 + v["o1"] * 2, 1)
        hum = round(58 + 4 * math.sin(w / 11) + v["o2"] * 6)
        self.sensors = {"temp": temp, "hum": hum, "vpd": vpd(temp, hum), "ppfd": round(v["light"] * 7.6), "co2": round(620 + 60 * math.sin(w / 5)), "soil": round(34 + math.sin(w / 60), 1)}
        self.outputs = {"light": {"kind": "dimmer", "max": 100, "value": v["light"], "mode": None, "name": "Licht"},
                        **{f"o{i}": {"kind": "switch", "max": 1, "value": v[f"o{i}"], "mode": None, "name": n} for i, n in enumerate(("Abluft", "Heizung", "Befeuchter"))}}
        self.fresh()

    async def set(self, key, value, force=False):
        if key not in self.value or not 0 <= value <= self.outputs[key]["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        await asyncio.sleep(0.3)
        self.value[key] = value
        self.show()

    async def session(self) -> None:
        while True:
            self.show()
            await asyncio.sleep(3)
