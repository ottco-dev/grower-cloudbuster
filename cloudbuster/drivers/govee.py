"""Passive BLE-Telegramme, auch vom ESPHome Bluetooth-Proxy."""
import asyncio
import re

from .base import Driver
from .vivosun import vpd


def decode(maker):
    data = maker.get(0xEC88, b"")
    if len(data) != 6:
        return {}
    raw = int.from_bytes(data[1:4], "big")
    t, h = divmod(raw & 0x7FFFFF, 1000)
    t = t / (-10 if raw & 0x800000 else 10)
    if not -40 <= t <= 85 or data[4] > 100:
        return {}
    result = dict(temp=t, hum=h / 10, battery=data[4])
    if h:
        result["vpd"] = vpd(t, h / 10)
    return result


class Govee(Driver):
    id, brand, label = "govee", "Govee", "Thermo-Hygrometer"
    proof = "Bluetooth, nur Messwerte. Mit Beispieltelegrammen getestet"

    @classmethod
    def match(cls, name, maker):
        match = re.search(r"H(5075|5072)(?:_|$)", name or "", re.I)
        if match and decode(maker):
            return dict(model="H" + match[1], hw="", readonly=True)

    async def session(self):
        def receive(device, adv):
            if device.address == self.conf["address"] and (values := decode(adv.manufacturer_data)):
                self.sensors, self.rssi = values, adv.rssi
                self.fresh()

        self.radio.listeners.append(receive)
        try:
            device, adv = await self.radio.find(self.mine, 60)
            receive(device, adv)
            while self.alive:
                await asyncio.sleep(10)
            raise ConnectionError("Govee sendet keine aktuellen Messwerte")
        finally:
            self.radio.listeners.remove(receive)
