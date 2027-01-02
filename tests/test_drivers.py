"""Treiber gegen nachgebaute Geräte. Kein Bluetooth nötig."""
import asyncio
import contextlib
import copy
import json
import time
import tempfile
from pathlib import Path
import unittest

from cloudbuster.store import Store
from cloudbuster.hub import Hub
from cloudbuster.drivers import DRIVERS, recognize
from cloudbuster.drivers import ggs, ggs_codec
from cloudbuster.drivers.acinfinity import AcInfinity
from cloudbuster.drivers.dimbox import Dimbox, command
from cloudbuster.drivers.vivosun import Vivosun, decode

HW = bytes.fromhex("aabbccddeeff")
STRIP_ADV = {0xFFFF: (1003).to_bytes(2, "little") + b"\x00" + HW}


class Adv:
    def __init__(self, name, maker):
        self.local_name, self.manufacturer_data, self.rssi = name, maker, -50


class Dev:
    def __init__(self, address, name=""):
        self.address, self.name = address, name


class Radio:
    """Funkweg mit einem einzigen nachgebauten Gerät."""
    mode = "test"

    def __init__(self, device, adv, client):
        self.device, self.adv, self.client, self.listeners, self.seen = device, adv, client, [], {}

    async def free(self, *_): ...

    async def find(self, wanted, limit=30):
        if wanted(self.device, self.adv):
            return self.device, self.adv
        raise ConnectionError("Nicht in Reichweite")

    @contextlib.asynccontextmanager
    async def connect(self, _device, on_gone=None):
        yield self.client

    @contextlib.asynccontextmanager
    async def quiet(self):
        yield


class Strip:
    """Spricht das echte Rahmenformat der AC10, mit einem Schlüssel nur für diesen Test."""
    is_connected = True

    def __init__(self, bare=()):
        self.sets, self.bare, self.deaf, self.decoder = [], set(bare), False, ggs_codec.Decoder(1003)
        self.outlet = {f"O{n}": {"modeType": 0, "mOnOff": 0, "timePeriod": [{"enabled": 1}]} for n in range(1, 11)}
        self.outlet["O1"]["modeType"] = 1
        self.light = {"light": {"modeType": 0, "mOnOff": 1, "mLevel": 40}}

    async def start_notify(self, uuid, cb):
        assert uuid == ggs_codec.NOTIFY_UUID
        self.cb = cb

    async def write_gatt_char(self, uuid, frame, response=True):
        assert uuid == ggs_codec.WRITE_UUID
        for raw in self.decoder.feed(bytes(frame)):
            m = json.loads(raw)
            p, data = m.get("params", {}), {}
            path = p.get("keyPath")
            if m["method"] == "getDevSta":
                data = {"sensor": {"temp": 24.5, "humi": 61, "vpd": 1.2, "ppfd": 400}, "outlet": {k: {"on": b.get("mOnOff", 0)} for k, b in self.outlet.items()}, "light": {"on": 1, "level": self.light["light"]["mLevel"]}}
            elif m["method"] == "getConfigField":
                if path == ["outlet"]:
                    data = {"outlet": {k: b for k, b in self.outlet.items() if k not in self.bare}}
                else:
                    src = self.outlet if path[0] == "outlet" else self.light
                    data = {} if path[1] in self.bare else {path[1]: src[path[1]]}
            elif m["method"] == "setConfigField":
                self.sets.append(p)
                if not self.deaf:
                    (self.outlet if path[0] == "outlet" else self.light)[path[1]] = copy.deepcopy(p[path[1]])
                    self.bare.discard(path[1])
            for f in ggs_codec.encode(1003, json.dumps({"method": m["method"], "msgId": m["msgId"], "code": 200, "data": data}).encode()):
                for at in range(0, len(f), 100):           # Meldungen kommen in Häppchen
                    asyncio.get_running_loop().call_soon(self.cb, None, f[at:at + 100])


async def until(check, limit=6.0):
    end = time.monotonic() + limit
    while not check():
        if time.monotonic() > end:
            raise AssertionError("Zeit abgelaufen")
        await asyncio.sleep(0.02)


def make(cls, radio, **conf):
    return cls(radio, {"name": "Test", "address": radio.device.address, "hw": "", **conf}, lambda: None, lambda *_: None)


class GgsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ggs_codec._KEYS[1003] = (b"nur-fuer-Tests-1", b"nur-fuer-Tests-2")
        self.addCleanup(ggs_codec._KEYS.clear)

    async def start(self, **kw):
        self.strip = Strip(**kw)
        d = make(ggs.Ggs, Radio(Dev("X"), Adv("SF-GGS-PS10", STRIP_ADV), self.strip), hw=HW.hex().upper())
        d.conf["writes"] = True
        self.saved = []
        d.persist = lambda: self.saved.append(copy.deepcopy(d.conf["ggs_saved"]))
        d.start()
        self.addAsyncCleanup(d.stop)
        await until(lambda: d.alive and d.send)
        return d

    async def test_reads_values_and_outputs(self):
        d = await self.start()
        v = d.view()
        self.assertEqual(v["sensors"], {"temp": 24.5, "hum": 61, "vpd": 1.2, "ppfd": 400})
        self.assertEqual((len(v["outputs"]), v["outputs"]["l0"]["value"]), (11, 40))

    async def test_switch_keeps_settings_and_respects_schedule(self):
        d = await self.start()
        await d.set("o3", 1)
        self.assertEqual(self.strip.sets, [{"keyPath": ["outlet", "O4"], "O4": {"modeType": 0, "mOnOff": 1, "timePeriod": [{"enabled": 1}]}}])
        with self.assertRaises(PermissionError):
            await d.set("o0", 1)
        with self.assertRaises(PermissionError):
            await d.set("o0", 1, force=True)
        await d.takeover("o0", False)
        await d.set("o0", 1)
        self.assertEqual(self.strip.sets[-1]["O1"]["timePeriod"], [{"enabled": 1}])

    async def test_restart_after_takeover(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        strip = Strip()
        radio = Radio(Dev("X"), Adv("SF-GGS-PS10", STRIP_ADV), strip)
        for back in (False, True):
            store = Store(folder)
            self.addCleanup(store.db.close)
            if not back:
                store.config["devices"] = [dict(id="ac", name="Test", driver="ggs", hw=HW.hex().upper(),
                                                address="X", product=1003, model="AC10", writes=True, names={})]
            hub = Hub(store)
            hub.radio = radio
            hub.boot(store.config["devices"][0])
            d = hub.devices["ac"]
            try:
                await until(lambda: d.alive)
                self.assertEqual(d.view()["outputs"]["o0"]["saved"], back)
                await hub.command(dict(kind="takeover", target="ac/o0", back=back))
                if not back:
                    with self.assertRaises(ValueError):
                        await hub.do_remove({"id": "ac"})
            finally:
                await d.stop()
        self.assertEqual(strip.outlet["O1"]["modeType"], 1)
        self.assertFalse(json.loads(store.file.read_text())["devices"][0]["ggs_saved"])

    async def test_takeover_and_return(self):
        d = await self.start()
        self.strip.outlet["O1"].update(mOnOff=1, custom={"opaque": 42})
        original = copy.deepcopy(self.strip.outlet["O1"])
        await d.takeover("o0", False)
        self.assertEqual(self.saved[0], {"o0": original})
        self.assertTrue(d.view()["outputs"]["o0"]["saved"])
        self.assertNotIn("opaque", json.dumps(d.view()))
        self.assertEqual(self.strip.sets[0]["O1"]["mOnOff"], 1)
        await d.set("o0", 0)
        await d.takeover("o0", True)
        self.assertEqual(self.strip.outlet["O1"], original)
        self.assertEqual(self.saved[-1], {})
        self.assertTrue(d.view()["outputs"]["o0"]["mode"])

    async def test_takeover_denied_and_failed(self):
        d = await self.start()
        d.conf["writes"] = False
        with self.assertRaises(PermissionError):
            await d.takeover("o0", False)
        self.assertFalse(self.strip.sets)
        d.conf["writes"] = True
        self.strip.deaf = True
        with self.assertRaises(ConnectionError):
            await d.takeover("o0", False)
        self.assertIn("o0", d.conf["ggs_saved"])
        self.strip.outlet["O1"]["modeType"] = 2
        with self.assertRaises(ConnectionError):
            await d.takeover("o0", True)
        self.assertEqual(len(self.strip.sets), 1)
        self.assertIn("o0", d.conf["ggs_saved"])

    async def test_light_preserves_level(self):
        d = await self.start()
        self.strip.light["light"]["modeType"] = 2
        await d.takeover("l0", False)
        self.assertEqual(self.strip.sets[0]["light"]["mLevel"], 40)
        await d.set("l0", 65)
        await d.takeover("l0", True)
        self.assertEqual(self.strip.light["light"]["mLevel"], 40)

    async def test_outlet_without_settings(self):
        d = await self.start(bare={"O5"})
        await d.set("o4", 1)
        self.assertEqual(self.strip.sets, [{"keyPath": ["outlet", "O5"], "O5": {"modeType": 0, "mOnOff": 1}}])

    async def test_unconfirmed_and_invalid(self):
        d = await self.start()
        self.strip.deaf = True
        with self.assertRaisesRegex(ConnectionError, "nicht bestätigt"):
            await d.set("o3", 1)
        for key, value in (("o10", 1), ("o3", 2), ("l0", 101)):
            with self.assertRaises(ValueError):
                await d.set(key, value)

    async def test_whitelist(self):
        for method, params in (("setWifi", {}), ("upgrade", None), ("setConfigField", {"keyPath": ["system"], "system": {}}), ("setConfigField", {"keyPath": ["outlet", "O11"], "O11": {}}), ("setConfigField", {"keyPath": ["outlet", "O1"], "O1": {}, "wifi": {}})):
            with self.assertRaises(ValueError):
                ggs.request(method, "A", "", params)

    async def test_other_strip_is_ignored(self):
        d = make(ggs.Ggs, Radio(Dev("X"), Adv("SF-GGS-PS10", STRIP_ADV), None), hw="112233445566")
        self.assertFalse(d.mine(d.radio.device, d.radio.adv))

    def test_missing_key_is_explained(self):
        ggs_codec._KEYS.clear()
        self.assertIn("keys.json", recognize("SF-GGS-PS10", STRIP_ADV)["blocked"])
        self.assertIn("AC5 und AC10", recognize("SF-GGS-CB", {})["blocked"])


class Box:
    is_connected = True

    def __init__(self):
        self.on, self.pwm = 1, 58

    async def start_notify(self, _u, cb):
        self.cb = cb
        self.report()

    def report(self):
        self.cb(None, json.dumps({"method": "upDevSta", "pid": "AA", "params": {"pcode": 2002, "uid": "U", "mode": 6, "on": self.on, "pwm": self.pwm, "wifi": {"ssid": "geheim", "pass": "geheim"}}}, separators=(",", ":")).encode())

    async def write_gatt_char(self, _u, payload, response=True):
        m = json.loads(payload)
        self.on, self.pwm = m["params"]["on"], m["params"]["pwm"]
        self.cb(None, json.dumps({"msg": "OK", "method": "outletCtrl", "code": 200, "msgId": m["msgId"]}, separators=(",", ":")).encode())
        self.report()


class DimboxTest(unittest.IsolatedAsyncioTestCase):
    async def test_read_and_dim(self):
        d = make(Dimbox, Radio(Dev("Y"), Adv("MH-DIMBOX", {}), Box()))
        d.start()
        self.addAsyncCleanup(d.stop)
        await until(lambda: d.alive)
        self.assertEqual(d.view()["outputs"]["light"]["value"], 58)
        await d.set("light", 0)
        self.assertEqual((d.level, d.keep), (0, 58))
        await d.set("light", 80)
        self.assertEqual(d.view()["outputs"]["light"]["value"], 80)
        self.assertNotIn("geheim", str(vars(d)))

    def test_limits(self):
        with self.assertRaises(ValueError):
            command("A", "U", 101, 50, "1")


def ac_adv(kind=11, version=6, temp=2512, hum=6033):
    d = bytearray(27)
    d[6:11], d[11], d[12] = b"ABCDE", version, kind
    d[14:16], d[16:18], d[18], d[21:23] = temp.to_bytes(2, "big"), hum.to_bytes(2, "big"), 4, (118).to_bytes(2, "big")
    return {2306: bytes(d)}


class OthersTest(unittest.IsolatedAsyncioTestCase):
    def test_ac_infinity_is_recognized(self):
        f = recognize("ACI", ac_adv())
        self.assertEqual((f["driver"], f["model"], f["blocked"], f["readonly"]), ("acinfinity", "Controller 69 Pro", None, False))
        self.assertTrue(recognize("", ac_adv(kind=3))["readonly"])
        self.assertIsNotNone(recognize("", {2306: b"\x01"})["blocked"])

    async def test_ac_infinity_ports(self):
        from ac_infinity_ble import PortState, parse_manufacturer_data
        from dataclasses import replace
        state = parse_manufacturer_data(ac_adv()[2306])
        state = replace(state, ports={1: PortState(1, kind="light", level=7, mode=2), 2: PortState(2, kind="fan", level=0, mode=3), 3: PortState(3, kind="switch", level=10, mode=2), 4: PortState(4, connected=False)})
        d = make(AcInfinity, Radio(Dev("Z"), Adv("", ac_adv()), None))
        d.take(state)
        v = d.view()
        self.assertEqual(v["sensors"], {"temp": 25.12, "hum": 60.33, "vpd": 1.18})
        self.assertEqual({k: (o["value"], o["max"], o["mode"]) for k, o in v["outputs"].items()}, {"p1": (7, 10, None), "p2": (0, 10, "Auto"), "p3": (1, 1, None)})

        class Ctl:                                          # Betriebsart wird vor jedem Schalten frisch gelesen
            log = []
            async def update(self, port): self.log.append(("lesen", port))
            async def set_output(self, port, *, on, level): self.log.append((port, on, level))
        d.ctl = Ctl()
        await d.set("p1", 5)
        await d.set("p3", 0)
        with self.assertRaises(PermissionError):
            await d.set("p2", 3)
        self.assertEqual(Ctl.log, [("lesen", 1), (1, True, 5), ("lesen", 3), (3, False, None), ("lesen", 2)])

    def test_vivosun(self):
        def frame(*v): return b"\x0d" + b"".join(x.to_bytes(2, "little", signed=True) for x in v)
        self.assertEqual(decode(frame(400, 960, 0, -1, -1) + b"\0"), {"temp": 25.0, "hum": 60.0, "vpd": 1.27})
        self.assertEqual(decode(frame(400, 960, 0, 320, 800) + b"\0")["temp2"], 20.0)
        for bad in (b"", b"\x0d\x01", b"\x0e" + bytes(12)):
            with self.assertRaises(ValueError):
                decode(bad)
        with self.assertRaises(PermissionError):
            asyncio.run(make(Vivosun, Radio(Dev("V"), Adv("ThermoBeacon2", {}), None)).set("x", 1))

    def test_strangers_are_ignored(self):
        self.assertIsNone(recognize("Kopfhörer", {76: b"\x01"}))
        self.assertIsNone(recognize("", {}))
        self.assertIsNotNone(recognize("GrowHub E42A", {})["blocked"])
        self.assertEqual(set(DRIVERS), {"ggs", "dimbox", "acinfinity", "acinfinity_account", "vivosun", "vivosun_account", "govee", "shelly", "tasmota", "demo"})


if __name__ == "__main__":
    unittest.main()
