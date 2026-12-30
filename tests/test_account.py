"""AC Infinity über das Konto, gegen einen nachgebauten Server."""
import asyncio
import copy
import json
import logging
import stat
import time
from unittest import mock

from aiohttp.test_utils import TestServer
from fake_acinfinity import DATA, EMAIL, PASSWORD, PLUS, PRO, Fake
from test_hub import ServerTest as Base

from cloudbuster.drivers import acinfinity_account as ac
from cloudbuster.hub import Hub
from cloudbuster.store import Store


class AccountTest(Base):
    async def asyncSetUp(self):
        self.fake = Fake()
        server = TestServer(self.fake.app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        for name, v in {"HOST": str(server.make_url("")).rstrip("/"), "POLL": 0.05}.items():
            p = mock.patch.object(ac, name, v)
            p.start()
            self.addCleanup(p.stop)
        await super().asyncSetUp()

    async def until(self, check, what=""):
        end = time.monotonic() + 5
        while not check():
            self.assertLess(time.monotonic(), end, what)
            await asyncio.sleep(0.02)

    async def ready(self, controller=PRO, writes=True):
        a = (await self.cmd("account.add", email=EMAIL, password=PASSWORD))["id"]
        i = (await self.cmd("add", account=a, address=controller))["id"]
        await self.until(lambda: self.hub.devices[i].alive and self.hub.devices[i].outputs["p1"]["mode"], "verbunden")
        if writes:
            await self.cmd("writes", id=i, on=True)
        return a, i

    def view(self, i):
        return next(d for d in self.hub.state()["devices"] if d["id"] == i)

    async def test_two_controllers_share_one_login_without_radio(self):
        a, i = await self.ready(writes=False)
        self.assertEqual(self.hub.radio.mode, "off")
        j = (await self.cmd("add", account=a, address=PLUS))["id"]
        await self.until(lambda: self.hub.devices[j].alive)
        self.assertEqual(self.fake.logins, 2)                                   # Probe beim Eintragen, dann eine Sitzung für alles
        v = self.view(i)
        self.assertEqual((v["name"], v["model"], v["writes"], v["sensors"]), ("Grow Tent", "Controller 69 Pro", False, {"temp": 24.17, "hum": 72.0, "vpd": 0.83}))
        self.assertEqual({k: (o["value"], o["mode"]) for k, o in v["outputs"].items()}, {"p1": (5, "Zeitplan"), "p2": (7, None), "p3": (5, None), "p4": (None, None)})
        self.assertEqual(self.view(j)["sensors"], {"temp": 24.5, "hum": 31.6, "vpd": 2.05, "co2": 723.0, "soil": 2.5, "ph": 5.76, "ec": 0.0, "waterTemp": 23.3})
        self.assertIn("schon eingerichtet", await self.cmd("add", 400, account=a, address=PRO))
        self.assertIn("nicht freigegeben", await self.cmd("set", 423, target=i + "/p2", value=3))
        self.assertEqual(self.fake.writes, [])
        await self.cmd("radio", mode="off")                                     # Funk umstellen stört das Konto nicht
        await self.until(lambda: self.hub.devices[i].alive)

    async def test_write_changes_only_mode_and_level(self):
        for controller, method, field in ((PRO, "POST", "onSpead"), (PLUS, "PUT", "onSelfSpead")):
            _, i = await self.ready(controller)
            before = ac.flat(copy.deepcopy(self.fake.ports[controller, 2])) if controller == PLUS else copy.deepcopy(self.fake.ports[controller, 2])
            self.fake.writes.clear()
            await self.cmd("set", target=i + "/p2", value=3)
            (m, q), = self.fake.writes
            self.assertEqual((m, q["devId"], q["externalPort"], q["atType"], q[field]), (method, controller, "2", "2", "3"))
            for k, v in q.items():
                if k not in ("atType", field, "modeAndSettingIdStr") and isinstance(before.get(k), int) and not isinstance(before[k], bool):
                    self.assertEqual(v, str(before[k]), k)
            self.assertEqual(self.view(i)["outputs"]["p2"]["value"], 3)
            await self.cmd("set", target=i + "/p2", value=0)
            self.assertEqual((self.fake.writes[-1][1]["atType"], self.fake.writes[-1][1]["offSpead"]), ("1", "0"))
            self.assertEqual(self.view(i)["outputs"]["p2"]["value"], 0)

    async def test_native_mode_needs_force_and_is_read_fresh(self):
        _, i = await self.ready()
        self.assertIn("Zeitplan", await self.cmd("set", 423, target=i + "/p1", value=2))
        self.fake.ports[PRO, 2]["atType"] = 8                                   # gerade eben in der App umgestellt
        self.assertIn("VPD", await self.cmd("set", 423, target=i + "/p2", value=2))
        self.assertEqual(self.fake.writes, [])
        await self.cmd("set", target=i + "/p1", value=2, force=True)
        self.assertEqual((self.view(i)["outputs"]["p1"]["mode"], self.view(i)["outputs"]["p1"]["value"]), (None, 2))
        self.fake.ports[PRO, 3]["isOpenAutomation"] = 1
        self.assertIn("Automation", await self.cmd("set", 423, target=i + "/p3", value=2, force=True))

        await self.cmd("set", 400, target=i + "/p4", value=2)
        self.assertEqual(len(self.fake.writes), 1)

    async def test_wrong_port_and_lost_command(self):
        _, i = await self.ready()
        self.fake.ports[PRO, 2]["externalPort"] = 3
        self.assertIn("anderen Ports", await self.cmd("set", 400, target=i + "/p2", value=2))
        self.assertEqual(self.fake.writes, [])
        self.fake.ports[PRO, 2]["externalPort"], self.fake.deaf = 2, True
        self.assertIn("nicht übernommen", await self.cmd("set", 400, target=i + "/p2", value=2))
        self.assertEqual(self.view(i)["outputs"]["p2"]["value"], 7)

    async def test_wrong_password_is_not_saved_or_repeated(self):
        with mock.patch.object(ac, "POLL", 0.01):
            msg = await self.cmd("account.add", 400, email=EMAIL, password="falsch-und-lang")
            self.assertEqual((msg, self.fake.logins, self.hub.c["accounts"]), ("E-Mail oder Passwort stimmt nicht", 1, []))
            _, i = await self.ready()
            account, = self.hub.accounts.values()
            account.client.password, account.client.token, n = "neu", None, self.fake.logins
            await self.until(lambda: account.error)
            await asyncio.sleep(0.3)
            self.assertEqual(self.fake.logins, n + 1)
            self.assertIn("neu anmelden", account.error)
            await self.cmd("account.add", email=EMAIL, password=PASSWORD)       # neu anmelden behält Gerät und Freigabe
            await self.until(lambda: self.hub.devices[i].alive)
            self.assertEqual((len(self.hub.c["accounts"]), self.view(i)["writes"]), (1, True))

    async def test_outage_backs_off_and_session_expiry_recovers(self):
        _, i = await self.ready()
        self.fake.expired, n = True, self.fake.logins
        real, waits = asyncio.wait_for, []

        async def quick(job, t):
            if t >= 5:
                waits.append(t)
                t = 0.01
            return await real(job, t)
        with mock.patch.object(ac.asyncio, "wait_for", quick):
            account, = self.hub.accounts.values()
            await self.until(lambda: self.fake.logins == n + 1 and not self.fake.expired and waits and account.error is None)
            waits.clear()
            self.fake.down = True
            await self.until(lambda: len(waits) >= 3)
            self.assertEqual(waits[:3], [5.0, 10.0, 20.0])
            self.assertTrue(self.hub.devices[i].alive)                          # kurzer Aussetzer
            with mock.patch.object(self.hub.devices[i], "max_age", 0):
                await self.until(lambda: self.view(i)["status"] == "getrennt")
                self.assertEqual((self.view(i)["sensors"], self.view(i)["outputs"]["p2"]["value"]), ({}, None))
            self.fake.down = False
            await self.until(lambda: self.view(i)["status"] == "verbunden")

    async def test_controller_offline_shows_nothing(self):
        _, i = await self.ready()
        self.fake.controllers[0]["online"] = 0
        await self.until(lambda: self.view(i)["status"] == "getrennt")
        self.assertEqual(self.view(i)["sensors"], {})

    async def test_polls_settings_rarely(self):
        _, i = await self.ready()
        n, lists = self.fake.reads, self.fake.lists
        await self.until(lambda: self.fake.lists > lists + 5)
        self.assertEqual(self.fake.reads, n)
        self.fake.controllers[0]["deviceInfo"]["ports"][1]["speak"], self.fake.ports[PRO, 2]["onSpead"] = 9, 9
        await self.until(lambda: self.view(i)["outputs"]["p2"]["value"] == 9)
        self.assertEqual(self.fake.reads, n + 1)

    async def test_secrets_stay_in_the_file_and_leave_with_the_account(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            a, i = await self.ready()
            bad = await self.cmd("account.add", 400, email=EMAIL, password="NochGeheimer")
        self.assertEqual(stat.S_IMODE(self.store.file.stat().st_mode), 0o600)
        self.assertIn(PASSWORD, self.store.file.read_text())
        shown = json.dumps(self.hub.state()) + bad + "\n".join(logs.output) + json.dumps(self.store.events())
        for secret in (PASSWORD, PASSWORD[:25], EMAIL, "gaertner", "NochGeheimer", "sitzung-1"):
            self.assertNotIn(secret, shown)
        again = Hub(Store(self.store.folder))
        self.assertEqual(again.c["devices"][0]["account"], a)
        rule = {"name": "Luft", "when": [{"type": "sensor", "source": i + "/temp", "op": ">", "value": 27}], "do": {"type": "dimmer", "target": i + "/p2", "level": 8}}
        await self.cmd("rule.save", rule=rule)
        self.assertIn("Luft", await self.cmd("account.remove", 400, id=a))
        await self.cmd("rule.delete", id=self.hub.c["rules"][0]["id"])
        await self.cmd("account.remove", id=a)
        self.assertEqual((self.hub.c["devices"], self.hub.accounts), ([], {}))
        for f in self.store.folder.iterdir():
            self.assertNotIn(PASSWORD.encode(), f.read_bytes(), f.name)

    async def test_tls_is_checked_and_host_is_https(self):
        import inspect
        self.assertNotIn("ssl=", inspect.getsource(ac))
        self.assertIn('HOST = "https://', inspect.getsource(ac))

    async def test_outlet_model(self):
        c = {**copy.deepcopy(DATA["controllers"][1]), "devType": 21}
        out = ac.ports(c, {2: {"atType": 1}, 3: {"atType": 6}})
        self.assertEqual((out["p1"]["kind"], out["p2"]["value"], out["p3"]["mode"], out["p3"]["value"]), ("switch", 0, "Zyklus", 1))


# die geerbten Prüfungen laufen schon in test_hub
for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(AccountTest, _n, None)
del Base
