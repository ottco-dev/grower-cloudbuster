"""Regeln, Freigaben und Webschnittstelle, mit dem Demo-Zelt."""
import asyncio
import json
import stat
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from cloudbuster.hub import Hub
from cloudbuster.rules import Engine, in_window, parse_rule
from cloudbuster.server import build
from cloudbuster.store import Store

ALL = [0, 1, 2, 3, 4, 5, 6]
OUT = {"a/fan": {"kind": "switch", "max": 1}, "b/lamp": {"kind": "dimmer", "max": 100}, "c/port": {"kind": "dimmer", "max": 10}}
SENS = {"a/temp", "b/hum"}


def rule(when, do, **kw):
    return parse_rule({"name": "R", "when": when, "do": do, **kw}, OUT, SENS)


class Sim:
    """Fährt die Regeln mit eigener Uhr."""

    def __init__(self, *rules, armed=True):
        self.e, self.ts = Engine(), datetime(2026, 12, 30, 12, 0).timestamp()
        self.values, self.state, self.modes, self.writes, self.log = {"a/temp": 24.0, "b/hum": 55.0}, {"a/fan": 0, "b/lamp": 0, "c/port": 0}, {}, [], []
        self.e.configure(list(rules), armed, self.ts)

    def run(self, seconds, ok=True):
        end = self.ts + seconds
        while self.ts < end:
            self.ts += 2
            w, ev = self.e.step(datetime.fromtimestamp(self.ts), self.ts, self.values, self.state, self.modes)
            self.log += [m for _, m in ev]
            for x in w[:1]:
                self.writes.append((x["target"], x["value"]))
                if ok:
                    self.state[x["target"]] = x["value"]
                self.e.done(x, ok, self.ts)


hot = [{"type": "sensor", "source": "a/temp", "op": ">", "value": 27}]
fan = {"type": "switch", "target": "a/fan", "on": True}


class RulesTest(unittest.TestCase):
    def test_sensor_with_hysteresis_across_brands(self):
        s = Sim(rule(hot, {"type": "dimmer", "target": "c/port", "level": 8, "back": 2}))
        s.run(4)
        s.values["a/temp"] = 27.2
        s.run(4)
        s.values["a/temp"] = 26.7
        s.run(60)
        self.assertEqual(s.state["c/port"], 8)
        s.values["a/temp"] = 26.4
        s.run(4)
        self.assertEqual(s.writes, [("c/port", 2), ("c/port", 8), ("c/port", 2)])

    def test_time_over_midnight(self):
        c = {"from": "20:00", "to": "06:00", "days": [2]}
        self.assertTrue(in_window(c, datetime(2026, 12, 30, 21)))       # Mittwoch
        self.assertTrue(in_window(c, datetime(2026, 12, 31, 5)))
        self.assertFalse(in_window(c, datetime(2026, 12, 30, 5)))

    def test_fade(self):
        s = Sim(rule([{"type": "time", "from": "12:00", "to": "20:00", "days": ALL}], {"type": "dimmer", "target": "b/lamp", "level": 60, "fade": 10}))
        s.run(300)
        self.assertTrue(20 <= s.state["b/lamp"] <= 35, s.state)
        s.run(400)
        self.assertEqual(s.state["b/lamp"], 60)

    def test_dry_run_manual_and_native_mode(self):
        s = Sim(rule(hot, fan), armed=False)
        s.values["a/temp"] = 30
        s.run(60)
        self.assertEqual(s.writes, [])
        self.assertTrue(any("würde" in m for m in s.log))
        s = Sim(rule(hot, fan))
        s.values["a/temp"] = 30
        s.run(4)
        s.state["a/fan"] = 0
        s.run(120)
        self.assertEqual(s.state["a/fan"], 0)
        s = Sim(rule(hot, fan))
        s.values["a/temp"], s.modes = 30, {"a/fan": "Auto"}
        s.run(60)
        self.assertEqual(s.writes, [])

    def test_missing_value_turns_off_and_device_loss_waits(self):
        s = Sim(rule(hot, fan))
        s.values["a/temp"] = 30
        s.run(40)
        del s.values["a/temp"]
        s.run(4)
        self.assertEqual(s.state["a/fan"], 0)
        s = Sim(rule(hot, fan))
        s.values["a/temp"], s.state["a/fan"] = 30, None
        s.run(60)
        self.assertEqual(s.writes, [])

    def test_max_run_time_and_stop(self):
        pump = rule(hot, fan, maxOn=1, pause=5)
        s = Sim(pump)
        s.values["a/temp"] = 30
        s.run(30)
        s.run(60)
        self.assertEqual(s.state["a/fan"], 0)
        s.run(320)
        self.assertEqual(s.state["a/fan"], 1)
        s.e.configure([pump], False, s.ts)
        s.run(4)
        self.assertEqual(s.state["a/fan"], 0)

    def test_failed_write_backs_off(self):
        s = Sim(rule(hot, fan))
        s.values["a/temp"] = 30
        s.run(120, ok=False)
        self.assertLessEqual(len(s.writes), 5)

    def test_validation(self):
        for bad in ({"when": []}, {"do": {"target": "x/y"}}, {"when": [{"type": "sensor", "source": "fremd", "op": ">", "value": 1}]}, {"when": [{"type": "output", "target": "a/fan", "on": True}]}, {"when": [{"type": "time", "from": "25:00", "to": "06:00", "days": ALL}]}, {"name": ""}, {"maxOn": -1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                parse_rule({"name": "R", "when": hot, "do": fan, **bad}, OUT, SENS)
        with self.assertRaises(ValueError):
            rule(hot, {"target": "c/port", "level": 11})


class ServerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = Store(Path(self.dir.name) / "daten")
        self.store.config["code"] = "abc123"
        self.hub = Hub(self.store)
        self.client = TestClient(TestServer(build(self.hub)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.origin = {"Origin": str(self.client.make_url("")).rstrip("/")}

    async def cmd(self, kind, status=200, headers=None, **body):
        r = await self.client.post("/api/command", json={"kind": kind, **body}, headers=headers or self.origin)
        v = await r.json()
        self.assertEqual(r.status, status, v)
        return v.get("result") if status == 200 else v["error"]

    async def demo(self):
        i = (await self.cmd("add", driver="demo"))["id"]
        await asyncio.sleep(0.05)
        return i

    async def test_page_is_there_while_bluetooth_hangs(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d))
            store.config["radio"]["mode"] = "pc"
            hub, begun = Hub(store), asyncio.Event()

            async def hang(*_):
                begun.set()
                await asyncio.sleep(3600)
            hub.radio.start = hang
            async with asyncio.timeout(5), TestClient(TestServer(build(hub))) as c:
                self.assertEqual((await c.get("/login")).status, 200)
                await begun.wait()

    async def test_writes_locked_until_released(self):
        i = await self.demo()
        self.assertIn("nicht freigegeben", await self.cmd("set", 423, target=i + "/o1", value=1))
        await self.cmd("writes", id=i, on=True)
        await self.cmd("set", target=i + "/o1", value=1)
        s = await (await self.client.get("/api/state")).json()
        self.assertEqual(s["devices"][0]["outputs"]["o1"]["value"], 1)
        for v in (2, -1, True, "1", None, 1.0):
            await self.cmd("set", 400, target=i + "/o1", value=v)

    async def test_rule_runs_end_to_end_and_survives_restart(self):
        i = await self.demo()
        r = {"name": "Lampe", "when": [{"type": "time", "from": "00:00", "to": "00:00", "days": ALL}], "do": {"type": "dimmer", "target": i + "/light", "level": 80}}
        await self.cmd("rule.save", rule=r)
        await self.cmd("arm", on=True)
        await self.hub.automate()
        self.assertEqual(self.hub.devices[i].value["light"], 60)            # noch gesperrt
        self.assertIn("nicht freigegeben", self.store.events()[0]["msg"])
        await self.cmd("writes", id=i, on=True)
        self.hub.engine.retry.clear()
        await self.hub.automate()
        self.assertEqual(self.hub.devices[i].value["light"], 80)
        self.assertIn("Wird noch benutzt", await self.cmd("remove", 400, id=i))
        again = Hub(Store(self.store.folder))
        self.assertEqual((again.c["rules"][0]["name"], again.c["armed"], again.c["devices"][0]["id"]), ("Lampe", True, i))
        self.assertEqual(stat.S_IMODE(self.store.file.stat().st_mode), 0o600)

    async def test_history(self):
        i = await self.demo()
        await self.hub.record()
        h = await (await self.client.get(f"/api/history?source={i}/temp&hours=24")).json()
        self.assertEqual(len(h), 1)
        self.assertEqual((await self.client.get("/api/history?hours=5")).status, 400)

    async def test_access(self):
        await self.cmd("done", 403, headers={"Origin": "http://boese.example"})
        await self.cmd("done", 403, headers={"X": "1"})
        far = {"Host": "192.168.1.9:4200"}
        self.assertEqual((await self.client.get("/api/state", headers=far)).status, 401)
        self.assertEqual((await self.client.get("/api/state", headers={"X-Forwarded-For": "1.2.3.4"})).status, 401)
        self.assertEqual((await self.client.get("/", headers=far, allow_redirects=False)).status, 302)
        self.assertEqual((await self.client.get("/api/state", headers={**far, "Cookie": "cloudbuster=abc123"})).status, 200)
        self.assertEqual((await self.client.get("/api/state", headers={**far, "Cookie": "cloudbuster=falsch"})).status, 401)
        r = await self.client.post("/login", data={"code": "abc123"}, headers=self.origin, allow_redirects=False)
        self.assertEqual(r.status, 303)
        with self.assertRaises(WSServerHandshakeError):
            await self.client.ws_connect("/api/ws", headers={"Origin": "http://boese.example"})
        for path in ("/../hub.py", "/%2e%2e/hub.py", "/firmware/../x.bin", "/firmware/https://x.de/a.bin"):
            self.assertEqual((await self.client.get(path)).status, 404, path)

    async def test_state_has_no_secrets(self):
        self.store.config["radio"]["proxies"] = [{"address": "1.2.3.4", "key": "SUPERGEHEIM", "name": "E"}]
        t = json.dumps(self.hub.state())
        self.assertNotIn("SUPERGEHEIM", t)
        self.assertNotIn("abc123", t)

    async def test_socket_pushes_state(self):
        ws = await self.client.ws_connect("/api/ws", headers=self.origin)
        self.assertEqual((await ws.receive_json())["devices"], [])
        await self.demo()
        end = time.monotonic() + 3
        while not (await ws.receive_json(timeout=3))["devices"]:
            self.assertLess(time.monotonic(), end)
        await ws.close()


if __name__ == "__main__":
    unittest.main()
