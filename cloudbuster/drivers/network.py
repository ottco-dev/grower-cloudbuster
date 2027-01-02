"""Lokale Relais. Feste private IPv4, kein DNS, keine Weiterleitungen."""
import asyncio
import ipaddress
import json
import re

from aiohttp import ClientError, ClientSession, ClientTimeout

from .base import Driver, number

NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def local_ip(value):
    try:
        ip = ipaddress.IPv4Address(str(value).strip())
        if any(ip in net for net in NETWORKS):
            return str(ip)
    except ValueError:
        pass
    raise ValueError("Bitte eine private IPv4-Adresse ohne Port eingeben")


async def request(ip, path, **params):
    try:
        async with ClientSession(timeout=ClientTimeout(total=5)) as client:
            async with client.get(f"http://{local_ip(ip)}{path}", params=params, allow_redirects=False) as r:
                if r.status in (401, 403):
                    raise ConnectionError("Passwortgeschützte Geräte werden noch nicht unterstützt")
                if r.status == 200 and isinstance(data := await r.json(content_type=None), dict):
                    return data
    except (TimeoutError, ClientError, json.JSONDecodeError, UnicodeError):
        pass
    raise ConnectionError("Gerät antwortet nicht wie erwartet. IP und Gerätetyp prüfen.")


def identity(mac):
    value = str(mac).replace(":", "").upper()
    if not re.fullmatch("[0-9A-F]{12}", value):
        raise ConnectionError("Keine Gerätekennung empfangen")
    return value


def decode(protocol, data):
    outputs, sensors, watts = {}, {}, []

    def relay(key, state):
        if isinstance(state, bool):
            outputs[key] = dict(kind="switch", max=1, value=int(state), mode=None, name=f"Relais {len(outputs)+1}")

    if protocol == "tasmota":
        for key, state in data.get("StatusSTS", {}).items():
            if re.fullmatch(r"POWER\d*", key) and state in ("ON", "OFF"):
                relay(key, state == "ON")
        sns = data.get("StatusSNS", {})
        watts.append(sns.get("ENERGY", {}).get("Power"))
        for block in sns.values():
            if isinstance(block, dict):
                t, h = number(block.get("Temperature")), number(block.get("Humidity"))
                if t is not None and sns.get("TempUnit", "C") == "C" and -40 <= t <= 85:
                    sensors.setdefault("temp", t)
                if h is not None and 0 <= h <= 100:
                    sensors.setdefault("hum", h)
    elif protocol == "gen1":
        for i, block in enumerate(data.get("relays", [])):
            relay(str(i), block.get("ison"))
        watts = [m.get("power") for m in data.get("meters", []) if m.get("is_valid", True)]
    else:
        for key, block in sorted(data.items()):
            if re.fullmatch(r"switch:\d+", key):
                relay(key.split(":")[1], block.get("output"))
                watts.append(block.get("apower"))
    if watts and all(number(w) is not None for w in watts):
        sensors["power"] = round(sum(map(float, watts)), 1)
    if not outputs and not sensors:
        raise ConnectionError("Keine unterstützten Relais oder Messwerte gefunden")
    return sensors, outputs


class Network(Driver):
    proof = "Lokal per HTTP, bisher mit Testdaten geprüft"
    max_age = 35

    @classmethod
    def match(cls, name, maker):
        return None

    @classmethod
    async def probe(cls, ip):
        if cls.id == "shelly":
            info = await request(ip, "/shelly")
            protocol = "gen1" if "gen" not in info else "rpc"
            model, mac = info.get("type") or info.get("model"), info.get("mac")
            data = await request(ip, "/status" if protocol == "gen1" else "/rpc/Shelly.GetStatus")
        else:
            protocol = "tasmota"
            data = await request(ip, "/cm", cmnd="Status 0")
            mac = data.get("StatusNET", {}).get("Mac")
            model = data.get("Status", {}).get("DeviceName")
        decode(protocol, data)
        return dict(driver=cls.id, hw=identity(mac), model=str(model or cls.label)[:35], product=protocol), data

    async def refresh(self):
        found, data = await self.probe(self.conf["address"])
        if (found["hw"], found["product"]) != (self.conf["hw"], self.conf["product"]):
            raise ConnectionError("An dieser IP antwortet ein anderes Gerät")
        self.sensors, self.outputs = decode(found["product"], data)
        self.fresh()

    async def session(self):
        while True:
            async with self.busy:
                await self.refresh()
            await asyncio.sleep(10)

    async def set(self, key, value, force=False):
        async with self.busy:
            await self.refresh()
            if key not in self.outputs or value not in (0, 1):
                raise ValueError("Ungültiges Relais oder Schaltziel")
            ip, protocol = self.conf["address"], self.conf["product"]
            state = "on" if value else "off"
            if protocol == "tasmota":
                await request(ip, "/cm", cmnd=f"{key} {state.upper()}")
            elif protocol == "gen1":
                await request(ip, "/relay/" + key, turn=state)
            else:
                await request(ip, "/rpc/Switch.Set", id=key, on="true" if value else "false")
            await self.refresh()
            if self.outputs.get(key, {}).get("value") != value:
                raise ConnectionError("Gerät hat den Schaltzustand nicht bestätigt")


class Shelly(Network):
    id, brand, label = "shelly", "Shelly", "WLAN-Relais"


class Tasmota(Network):
    id, brand, label = "tasmota", "Tasmota", "WLAN-Gerät"
