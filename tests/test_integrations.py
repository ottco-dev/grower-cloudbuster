import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_hub
from cloudbuster.drivers import recognize
from cloudbuster.drivers.govee import decode, Govee
from cloudbuster.drivers import network
from cloudbuster.radio import Radio


class DeviceTest(unittest.IsolatedAsyncioTestCase):
    def test_addresses(self):
        for addr in ("127.0.0.1", "localhost", "169.254.169.254", "192.168.1.1:8080", "8.8.8.8", "::1"):
            with self.assertRaises(ValueError):
                network.local_ip(addr)

    def test_measurements(self):
        sensors, outputs = network.decode("gen1", {"relays": [{"ison": True}], "meters": [{"power": 14}]})
        self.assertEqual((sensors["power"], outputs["0"]["value"]), (14, 1))
        sensors, outputs = network.decode("tasmota", {"StatusSTS": {"POWER1": "OFF", "POWER2": "ON"},
            "StatusSNS": {"ENERGY": {"Power": 25}, "DHT22": {"Temperature": 22, "Humidity": 65}}})
        self.assertEqual(sensors, dict(power=25, temp=22, hum=65))
        self.assertEqual(outputs["POWER2"]["value"], 1)

    async def test_govee_proxy(self):
        radio = Radio()
        adv = SimpleNamespace(local_name="GVH5075_ABCD", manufacturer_data={0xec88: bytes.fromhex("0003215d5800")}, rssi=-50)
        dev = SimpleNamespace(address="test")
        radio._heard(dev, adv)
        self.assertTrue(recognize(adv.local_name, adv.manufacturer_data)["readonly"])
        self.assertEqual(decode({0xec88: b"bad"}), {})
        d = Govee(radio, dict(address="test", name="Test"), lambda: None, None)
        d.start()
        try:
            await asyncio.sleep(.02)
            self.assertEqual((d.sensors["temp"], d.sensors["hum"], d.sensors["battery"]), (20.5, 14.9, 88))
            adv.manufacturer_data = {0xec88: bytes.fromhex("0083215d5700")}
            radio._heard(dev, adv)
            self.assertEqual(d.sensors["temp"], -20.5)
        finally:
            await d.stop()
        self.assertFalse(radio.listeners)


class IntegrationTest(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_hub.ServerTest.asyncSetUp
    cmd = test_hub.ServerTest.cmd

    async def test_shelly(self):
        mac, state = "ABCDEF012345", False

        async def fake(ip, path, **params):
            nonlocal state
            if path == "/shelly":
                return dict(gen=3, mac=mac, model="Plug")
            if path == "/rpc/Switch.Set":
                state = params["on"] == "true"
                return {}
            return {"switch:0": dict(output=state, apower=6.4)}

        with patch.object(network, "request", fake):
            i = (await self.cmd("add", driver="shelly", address="192.168.0.11"))["id"]
            await asyncio.sleep(.02)
            await self.cmd("set", 423, target=i+"/0", value=1)
            self.assertFalse(state)
            await self.cmd("writes", id=i, on=True)
            await self.cmd("set", target=i+"/0", value=1)
            self.assertTrue(state)
            mac = "000000000001"
            await self.cmd("set", 400, target=i+"/0", value=0)
            self.assertTrue(state)

    async def test_tasmota_switch(self):
        state = "OFF"

        async def fake(ip, path, cmnd):
            nonlocal state
            self.assertEqual(path, "/cm")
            if cmnd == "POWER2 ON":
                state = "ON"
            return {"StatusNET": {"Mac": "12:34:56:78:90:AB"}, "StatusSTS": {"POWER2": state}}

        with patch.object(network, "request", fake):
            i = (await self.cmd("add", driver="tasmota", address="10.0.0.80"))["id"]
            await asyncio.sleep(.02)
            await self.cmd("writes", id=i, on=True)
            await self.cmd("set", target=i+"/POWER2", value=1)
            self.assertEqual(state, "ON")

    async def test_serve(self):
        config = {"TCP": {"443": {"HTTPS": True}}}
        async def fake(*args):
            if args[0] == "status":
                return dict(BackendState="Running", Self=dict(DNSName="grow.example.ts.net."))
            if args[1] == "status":
                return config
            if args[-1] == "off":
                config["TCP"].pop("9443")
                config.pop("Web")
            else:
                config["TCP"]["9443"] = {"HTTPS": True}
                config["Web"] = {"grow.example.ts.net:9443": {"Handlers": {"/": {"Proxy": args[-1]}}}}
        with patch("cloudbuster.tailscale.cli", fake):
            self.assertTrue((await self.cmd("tailscale", action="enable"))["active"])
            self.assertFalse((await self.cmd("tailscale", action="disable"))["active"])
            self.assertIn("443", config["TCP"])
            config["TCP"]["9443"] = {"TCPForward": "other"}
            await self.cmd("tailscale", 400, action="enable")
            self.assertIn("TCPForward", config["TCP"]["9443"])
