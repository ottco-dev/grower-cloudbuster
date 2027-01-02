"""Vivosun über das Konto, gegen einen nachgebauten Server."""
import asyncio
import inspect
import json
import logging
import time
import unittest
from datetime import UTC, datetime
from unittest import mock

from aiohttp.test_utils import TestServer
from fake_vivosun import CAM, EMAIL, HUB, HUM, PASSWORD, PLUG, Fake
from test_hub import ServerTest as Base

from cloudbuster.drivers import vivosun_account as vs
from cloudbuster.rules import Engine, parse_rule


class VivosunTest(Base):
    async def asyncSetUp(self):
        self.fake = Fake()
        server = TestServer(self.fake.app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        url = str(server.make_url("")).rstrip("/")
        for name, v in {"HOST": url, "COGNITO": url + "/cognito", "POLL": 0.1, "CONFIRM": 0.6, "endpoint": lambda host: url.replace("http", "ws")}.items():
            p = mock.patch.object(vs, name, v)
            p.start()
            self.addCleanup(p.stop)
        await super().asyncSetUp()

    async def until(self, check, limit=6):
        end = time.monotonic() + limit
        while not check():
            self.assertLess(time.monotonic(), end, inspect.getsource(check))
            await asyncio.sleep(0.02)

    async def ready(self, thing=HUB, writes=True):
        a = (await self.cmd("account.add", brand="vivosun", email=EMAIL, password=PASSWORD))["id"]
        i = (await self.cmd("add", account=a, address=thing))["id"]
        await self.until(lambda: self.view(i)["status"] == "verbunden" and self.view(i)["outputs"] and None not in [o["value"] for o in self.view(i)["outputs"].values()])
        if writes:
            await self.cmd("writes", id=i, on=True)
        return a, i

    def view(self, i):
        return next(d for d in self.hub.state()["devices"] if d["id"] == i)

    async def test_values_and_outputs(self):
        a, i = await self.ready(writes=False)
        v = self.view(i)
        self.assertEqual((v["name"], v["model"], v["driver"], v["sensors"]), ("GrowHub Zelt", "GrowHub E42A", "vivosun_account", {"temp": 25.2, "hum": 61.0, "vpd": 1.25, "temp2": 21.0}))
        self.assertEqual({k: (o["value"], o["max"], o["mode"]) for k, o in v["outputs"].items()}, {"light": (70, 100, None), "cFan": (3, 10, "Zeitplan der App"), "dFan": (4, 10, None)})
        self.assertIn("nicht freigegeben", await self.cmd("set", 423, target=i + "/light", value=50))
        j = (await self.cmd("add", account=a, address=PLUG))["id"]
        await self.until(lambda: self.view(j)["outputs"].get("outlet1", {}).get("value") == 0)
        self.assertEqual({k: (o["kind"], o["value"], o["mode"], o["name"]) for k, o in self.view(j)["outputs"].items()}, {"outlet1": ("switch", 0, None, "Steckdose 1"), "outlet2": ("switch", 1, "Programm der App", "Steckdose 2"), "usb": ("switch", 1, None, "USB")})
        self.assertEqual((self.fake.connects, self.fake.logins, self.fake.desired), (1, 1, []))
        self.assertNotIn(CAM, json.dumps(self.hub.account_views()))

    async def test_rejected_subscription(self):
        self.fake.reject = True
        a = (await self.cmd("account.add", brand="vivosun", email=EMAIL, password=PASSWORD))["id"]
        i = (await self.cmd("add", account=a, address=HUB))["id"]
        await self.until(lambda: "abgelehnt" in (self.view(i).get("switch_hint") or ""))
        self.assertEqual(self.fake.asked, [])
        self.assertTrue(self.hub.accounts[a].view()["live"])

    async def test_rate_limit(self):
        a, _ = await self.ready()
        account = self.hub.accounts[a]
        self.fake.limited = True
        account.wake.set()
        await self.until(lambda: account.error)
        self.assertIn("Pause", account.error)
        self.assertGreater(account.view()["pause"], 110)
        self.assertEqual(account.view()["http"]["status"], 429)
        self.assertTrue(account.client.token)
        saved = json.loads(self.store.file.read_text())
        self.assertGreater(saved["vivosun_limits"][account.client.limit_key] - time.time(), 110)
        again = vs.Client(EMAIL, PASSWORD)
        again.bind({}, mock.Mock(config=saved))
        with self.assertRaises(vs.RateLimited):
            await again.login()
        with self.assertRaises(vs.RateLimited):
            await account.client.live()
        self.fake.limited = False
        account.client.cooldowns[account.client.limit_key] = time.time() - 1
        account.wake.set()
        await self.until(lambda: not account.error)
        self.assertEqual(self.fake.logins, 1)

    async def test_restart_reuses_session(self):
        a, _ = await self.ready()
        await self.hub.accounts[a].stop()
        saved = json.loads(self.store.file.read_text())
        conf = saved["accounts"][0]
        again = vs.Account(conf, lambda: None)
        again.client.bind(conf, mock.Mock(config=saved))
        self.addAsyncCleanup(again.stop)
        await again.poll()
        self.assertIn(HUB, again.controllers)
        self.assertEqual(self.fake.logins, 1)

    async def test_write_only_mode_and_level(self):
        _, i = await self.ready()
        await self.cmd("set", target=i + "/light", value=55)
        await self.cmd("set", target=i + "/dFan", value=0)
        self.assertEqual(self.fake.desired, [(HUB, {"light": {"mode": 0, "manu": {"lv": 55}}}), (HUB, {"dFan": {"mode": 0, "manu": {"lv": 0}}})])
        self.assertEqual({k: self.view(i)["outputs"][k]["value"] for k in ("light", "dFan")}, {"light": 55, "dFan": 0})
        self.assertIn("ab 25", await self.cmd("set", 400, target=i + "/light", value=10))
        self.assertEqual(len(self.fake.desired), 2)

    async def test_native_mode_and_plan(self):
        _, i = await self.ready()
        self.assertIn("Zeitplan", await self.cmd("set", 423, target=i + "/cFan", value=8))
        self.fake.shadow[HUB]["dFan"]["mode"] = 1                                # gerade eben in der App umgestellt
        self.assertIn("Automatik", await self.cmd("set", 423, target=i + "/dFan", value=8))
        self.assertEqual(self.fake.desired, [])
        await self.cmd("set", target=i + "/cFan", value=8, force=True)
        self.assertEqual((self.view(i)["outputs"]["cFan"]["value"], self.view(i)["outputs"]["cFan"]["mode"]), (8, None))
        self.fake.shadow[HUB]["light"]["inPlan"] = 1
        self.assertIn("Anbauplan", await self.cmd("set", 423, target=i + "/light", value=50, force=True))
        self.assertEqual(len(self.fake.desired), 1)

    async def test_unconfirmed_command_is_an_error(self):
        _, i = await self.ready()
        self.fake.deaf = True
        self.assertIn("nicht bestätigt", await self.cmd("set", 400, target=i + "/light", value=40))
        self.assertEqual(self.view(i)["outputs"]["light"]["value"], 70)

    async def test_humidifier_on_and_off(self):
        _, i = await self.ready(HUM)
        self.assertEqual(self.view(i)["sensors"], {"temp": 24.9, "hum": 61.8})
        await self.cmd("set", target=i + "/hmdf", value=0)
        self.assertEqual(self.view(i)["outputs"]["hmdf"]["value"], 0)
        await self.cmd("set", target=i + "/hmdf", value=7)
        self.assertEqual([w for _, w in self.fake.desired], [{"hmdf": {"on": 0, "mode": 0}}, {"hmdf": {"on": 1, "mode": 0, "manu": {"lv": 7}}}])

    async def test_lost_live_link_hides_outputs_but_keeps_readings(self):
        _, i = await self.ready()
        self.fake.rest_only = True
        for ws in list(self.fake.sockets):
            await ws.close()
        await self.until(lambda: self.view(i)["outputs"]["light"]["value"] is None)
        self.assertEqual((self.view(i)["status"], self.view(i)["sensors"]["temp"]), ("verbunden", 25.2))
        self.assertIn("zum Schalten", (await self.cmd("set", 400, target=i + "/light", value=40)) + self.hub.accounts[self.hub.c["accounts"][0]["id"]].live_error)
        self.assertEqual(self.fake.desired, [])

    async def test_server_that_drops_on_state_query(self):
        self.fake.kick = True
        a = (await self.cmd("account.add", brand="vivosun", email=EMAIL, password=PASSWORD))["id"]
        i = (await self.cmd("add", account=a, address=HUB))["id"]
        with mock.patch.object(vs.base, "MAX_PAUSE", 0.1):
            await self.until(lambda: self.fake.connects >= 2 and self.fake.sockets, 9)
        await asyncio.sleep(0.8)
        self.assertEqual((self.fake.asked, len(self.fake.sockets)), ([HUB], 1))   # nur einmal gefragt, danach ruhig
        await self.fake.tell(HUB, "update/documents", {"current": {"state": {"reported": self.fake.shadow[HUB]}}})
        await self.until(lambda: self.view(i)["outputs"].get("light", {}).get("value") == 70)

    async def test_outage_and_expired_session(self):
        _, i = await self.ready()
        n, self.fake.expired = self.fake.logins, True
        with mock.patch.object(vs, "OLD", 30):
            await self.until(lambda: self.hub.accounts[self.hub.c["accounts"][0]["id"]].error)
            self.hub.accounts[self.hub.c["accounts"][0]["id"]].wake.set()
            await self.until(lambda: self.fake.logins == n + 1 and not self.hub.accounts[self.hub.c["accounts"][0]["id"]].error)
        self.assertEqual(self.view(i)["status"], "verbunden")
        self.fake.shadow[HUB]["connected"] = False
        await self.fake.tell(HUB, "update/accepted", {"state": {"reported": {"connected": False}}})
        await self.until(lambda: self.view(i)["status"] == "getrennt")
        self.assertEqual((self.view(i)["sensors"], self.view(i)["outputs"]["light"]["value"]), ({}, None))

    async def test_old_readings_disappear(self):
        _, i = await self.ready()
        self.fake.rows.clear()
        with mock.patch.object(vs, "OLD", 0.2):
            await self.until(lambda: self.view(i)["sensors"] == {})

    async def test_secrets_stay_in_the_file(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            a, _ = await self.ready()
            bad = await self.cmd("account.add", 400, brand="vivosun", email=EMAIL, password="NochGeheimer")
            self.assertEqual(bad, "E-Mail oder Passwort stimmt nicht")
        shown = json.dumps(self.hub.state()) + bad + "\n".join(logs.output) + json.dumps(self.store.events())
        for secret in (PASSWORD, "NochGeheimer", EMAIL, "sitzung-1", "zugang-1", "aws-geheim", "offen-geheim", "kamera-geheim"):
            self.assertNotIn(secret, shown)
        self.assertNotIn("kamera-geheim", self.store.file.read_text())
        both = (await self.cmd("account.remove", id=a))
        self.assertIsNone(both)
        for f in self.store.folder.iterdir():
            self.assertNotIn(PASSWORD.encode(), f.read_bytes(), f.name)

    async def test_unknown_brand(self):
        self.assertIn("keinen Weg", await self.cmd("account.add", 400, brand="x", email=EMAIL, password="x"))


class PartsTest(unittest.TestCase):
    def test_only_amazon_and_tls(self):
        self.assertEqual(vs.endpoint("x-ats.iot.us-east-2.amazonaws.com"), "wss://x-ats.iot.us-east-2.amazonaws.com")
        for bad in ("evil.example", "evil.example/.amazonaws.com", "x@amazonaws.com", "amazonaws.com.evil.example", "None"):
            with self.assertRaises(ConnectionError):
                vs.endpoint(bad)
        self.assertNotIn("ssl=", inspect.getsource(vs))
        self.assertTrue(vs.HOST.startswith("https://") and vs.COGNITO.startswith("https://"))

    def test_signature_is_stable(self):
        url = vs.signed("h.iot.us-east-2.amazonaws.com", "us-east-2", "AKIA", "geheim", "sitz/ung+=", datetime(2026, 12, 30, 12, tzinfo=UTC))
        self.assertIn("X-Amz-Credential=AKIA%2F20261230%2Fus-east-2%2Fiotdevicegateway%2Faws4_request&X-Amz-Date=20261230T120000Z", url)
        self.assertTrue(url.endswith("&X-Amz-Security-Token=sitz%2Fung%2B%3D"))

    def test_packets(self):
        for n in (0, 127, 128, 20000):
            b = bytearray(vs.packet(0x30, b"x" * n) + b"\xd0")
            self.assertEqual([(k, len(x)) for k, x in vs.packets(b)], [(0x30, n)])
            self.assertEqual(bytes(b), b"\xd0")
        with self.assertRaises(ConnectionError):
            list(vs.packets(bytearray(b"\x30\xff\xff\xff\xff\xff\xff")))

    def test_strange_shadows(self):
        for junk in ({}, {"light": 5}, {"light": {}}, {"light": {"lv": None, "manu": None}}, {"cFan": {"lv": "x"}}, {"hmdf": {"on": 1}}, {"outlet": {"on": 7}}):
            for o in vs.ports(junk).values():
                self.assertTrue(o["value"] is None or 0 <= o["value"] <= o["max"], (junk, o))
        self.assertEqual(vs.ports({"cFan": {"lv": 200, "mode": 0}})["cFan"]["mode"], "Natürlicher Wind")
        self.assertNotIn("ctlLock", vs.ports({"ctlLock": 1, "ctlLight": 0}))

    def test_rules_respect_the_lowest_light_level(self):
        out = {"a/light": {"kind": "dimmer", "max": 100}}
        r = parse_rule({"name": "L", "when": [{"type": "time", "from": "12:00", "to": "20:00", "days": [0, 1, 2, 3, 4, 5, 6]}], "do": {"type": "dimmer", "target": "a/light", "level": 60, "fade": 10}}, out, set())
        e, ts, state, seen = Engine(), datetime(2026, 12, 30, 12).timestamp(), {"a/light": 0}, []
        e.configure([r], True, ts)
        e.least = {"a/light": 25}
        for _ in range(400):
            ts += 2
            for w in e.step(datetime.fromtimestamp(ts), ts, {}, state, {})[0]:
                state["a/light"] = w["value"]
                seen.append(w["value"])
                e.done(w, True, ts)
        self.assertEqual((seen[0] in (0, 25), seen[-1], [v for v in seen if 0 < v < 25]), (True, 60, []))


for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(VivosunTest, _n, None)
del Base
