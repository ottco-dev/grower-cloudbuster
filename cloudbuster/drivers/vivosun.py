"""Vivosun AeroLab Thermo-Hygrometer THB-1S (Bluetooth-Name ThermoBeacon2). Nur Messwerte.

Aufbau der Antwort nach https://github.com/sormy/vivosun-thermo (MIT, siehe licenses/).
"""
from __future__ import annotations

import asyncio
import math
import struct

from .base import LIMITS, Driver

STATUS_UUID, COMMAND_UUID = "0000fff3-0000-1000-8000-00805f9b34fb", "0000fff5-0000-1000-8000-00805f9b34fb"


def vpd(temp: float, hum: float) -> float:
    return round(0.61078 * math.exp(17.27 * temp / (temp + 237.3)) * (1 - hum / 100), 2)


def decode(data: bytes) -> dict:
    """Antwort auf 0x0D: innen ab Byte 1, externer Fühler ab Byte 7, jeweils Temperatur und Feuchte in 1/16."""
    if len(data) < 11 or data[0] != 0x0D:
        raise ValueError("Unbekannte Antwort")
    out = {}
    for at, t, h in ((1, "temp", "hum"), (7, "temp2", "hum2")):
        a, b = struct.unpack_from("<hh", data, at)
        if -1 in (a, b):                                    # kein Fühler angesteckt
            continue
        if LIMITS[t][0] <= a / 16 <= LIMITS[t][1] and 0 <= b / 16 <= 100:
            out[t], out[h] = round(a / 16, 1), round(b / 16, 1)
    if "temp" in out:
        out["vpd"] = vpd(out["temp"], out["hum"])
    return out


class Vivosun(Driver):
    id, brand, label = "vivosun", "Vivosun", "Thermo-Hygrometer"
    proof = "Nach dem offenen Projekt vivosun-thermo, von uns noch an keinem Gerät ausprobiert"
    max_age = 180.0

    @classmethod
    def match(cls, name, maker):
        return {"model": "THB-1S", "hw": "", "readonly": True} if name == "ThermoBeacon2" else None

    async def session(self) -> None:
        while True:
            device, _ = await self.radio.find(self.mine)
            got = asyncio.get_running_loop().create_future()

            def answer(_c, data) -> None:
                if not got.done() and data and data[0] == 0x0D:
                    got.set_result(bytes(data))
            async with self.radio.connect(device) as client:
                await client.start_notify(STATUS_UUID, answer)
                await client.write_gatt_char(COMMAND_UUID, b"\x0d")
                self.sensors = decode(await asyncio.wait_for(got, 10))
            self.fresh()
            await asyncio.sleep(45)
