"""Nachgebauter AC-Infinity-Server mit den Testdaten aus homeassistant-acinfinity (MIT, über GrowDeck)."""
import copy
import json
from pathlib import Path

from aiohttp import web

DATA = json.loads((Path(__file__).parent / "data" / "acinfinity_api.json").read_text("utf-8"))
EMAIL, PASSWORD, TOKEN = "gaertner@example.org", "Geheim-Geheim-Geheim-Geheim-1234", "sitzung-1"
PRO, PLUS = (c["devId"] for c in DATA["controllers"])


class Fake:
    def __init__(self):
        self.controllers = copy.deepcopy(DATA["controllers"])
        self.ports, self.logins, self.lists, self.writes, self.reads = {}, 0, 0, [], 0
        self.down = self.expired = self.deaf = False
        for c in self.controllers:
            for p in c["deviceInfo"]["ports"]:
                d = {**copy.deepcopy(DATA["device_controls"]), "devId": c["devId"], "externalPort": p["port"], "atType": p["curMode"], "onSpead": p["speak"], "onSelfSpead": p["speak"]}
                d["devSetting"].update(devId=c["devId"], port=p["port"], externalPort=p["port"])
                self.ports[c["devId"], p["port"]] = d
        self.app = web.Application()
        self.app.add_routes([web.post("/api/user/appUserLogin", self.login), web.post("/api/user/devInfoListAll", self.devices), web.post("/api/dev/getdevModeSettingList", self.settings), web.post("/api/dev/addDevMode", self.write), web.put("/api/dev/modeAndSetting", self.write)])

    def answer(self, req, data=None):
        if self.down:
            return web.Response(status=503)
        if self.expired or req.headers.get("token") != TOKEN:
            return web.json_response({"code": 10001, "msg": "bitte anmelden"})
        return web.json_response({"code": 200, "data": data})

    async def login(self, req):
        self.logins += 1
        if self.down:
            return web.Response(status=503)
        d = await req.post()
        if (d["appEmail"], d["appPasswordl"]) != (EMAIL, PASSWORD[:25]):
            return web.json_response({"code": 10002, "msg": "falsch: " + d["appPasswordl"]})
        self.expired = False
        return web.json_response({"code": 200, "data": {"appId": TOKEN}})

    async def devices(self, req):
        self.lists += 1
        return self.answer(req, self.controllers)

    async def settings(self, req):
        self.reads += 1
        d = await req.post()
        return self.answer(req, self.ports[d["devId"], int(d["port"])])

    async def write(self, req):
        q = dict(req.query)
        ok = req.headers.get("token") == TOKEN and not self.expired and not self.down
        if ok:
            self.writes.append((req.method, q))
        if ok and not self.deaf:
            port = self.ports[q["devId"], int(q["externalPort"])]
            for k in ("atType", "onSpead", "onSelfSpead", "offSpead"):
                port[k] = int(q[k])
        return self.answer(req)
