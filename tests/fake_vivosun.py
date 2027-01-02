"""Nachgebauter Vivosun-Server mit MQTT. Aufbau der Antworten nach GrowDeck und homeassistant-vivosun-growhub (MIT)."""
import copy
import hashlib
import json
import time

from aiohttp import WSMsgType, web
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from cloudbuster.drivers.vivosun_account import merge, packet, packets, word

EMAIL, PASSWORD, HUB, HUM, PLUG, CAM = "gaertner@example.org", "Geheim-Vivosun-1234", "101", "102", "108", "107"


def unpack(req, raw: bytes) -> dict:
    """Entpackt so, wie es der echte Server tun muss: Schlüssel aus Zeit, IV aus der Kopfzeile."""
    tag, a, b, c, d, salt = req.headers["Request-Code"].split("-")
    assert tag == "AC5"
    key = hashlib.md5(req.headers["Request-Time"].encode()).hexdigest()[int(a):int(b)].encode()
    dec = Cipher(algorithms.AES(key), modes.CBC(salt[int(c):int(d)].encode())).decryptor()
    out = dec.update(bytes.fromhex(json.loads(raw)["content"])) + dec.finalize()
    return json.loads(out[:-out[-1]])


class Fake:
    def __init__(self):
        self.logins = self.connects = self.lists = 0
        self.reject = self.limited = self.down = self.expired = self.deaf = self.kick = self.rest_only = False
        self.desired, self.asked, self.sockets, self.life = [], [], [], 3600
        self.shadow = {
            HUB: {"light": {"mode": 0, "lv": 70, "manu": {"lv": 70, "spec": 40}, "inPlan": 0}, "cFan": {"mode": 1, "lv": 60, "manu": {"lv": 60}, "osc": 1},
                  "dFan": {"mode": 0, "lv": 50, "manu": {"lv": 50}, "auto": {"tMax": 2800}}, "connected": True},
            HUM: {"hmdf": {"on": 1, "mode": 0, "lv": 4, "manu": {"lv": 4}, "targetHumi": 6200}, "connected": True},
            PLUG: {"outlet1": {"on": 0, "mode": 0}, "outlet2": {"on": 1, "mode": 1}, "usb": {"on": 1}, "netVer": "1", "connected": True}}
        self.rows = {HUB: {"inTemp": 2520, "inHumi": 6100, "inVpd": 125, "outTemp": 2100, "outHumi": -6666, "coreTemp": 3810, "rssi": -48}, HUM: {"pTemp": 2490, "pHumi": 6180, "waterLv": 71000}}
        self.app = web.Application()
        self.app.add_routes([web.post("/user/login", self.login), web.get("/iot/device/getTotalList", self.devices), web.post("/iot/data/getPointLog", self.points),
                             web.post("/iot/user/awsIdentity", self.identity), web.post("/cognito", self.cognito), web.get("/mqtt", self.mqtt)])

    @staticmethod
    def names(i):
        return f"vivosun-{dict([(HUB, 'VSCTLE42A'), (HUM, 'VSHMDH19'), (PLUG, 'VSCTLA22S')])[i]}-9-{i}", f"vivosun/VS_COMMON/9/{i}"

    def answer(self, req, data):
        if self.limited:
            return web.Response(status=429, text="limit", headers={"Retry-After": "120"})
        if self.down:
            return web.Response(status=503, text="weg")
        if self.expired or req.headers.get("login-token") != "sitzung-1" or req.headers.get("access-token") != "zugang-1":
            return web.json_response({"success": False, "message": "login token invalid", "data": None})
        return web.json_response({"success": True, "message": "ok", "data": data})

    async def login(self, req):
        self.logins += 1
        if self.down:
            return web.Response(status=503, text="weg")
        d = await req.json()
        if (d["email"], d["password"]) != (EMAIL, PASSWORD):
            return web.json_response({"success": False, "message": "invalid password " + d["password"], "data": None})
        self.expired = False
        return web.json_response({"success": True, "message": "ok", "data": {"accessToken": "zugang-1", "loginToken": "sitzung-1", "refreshToken": "x", "userId": "u"}})

    async def devices(self, req):
        self.lists += 1
        items = [{"deviceId": i, "clientId": self.names(i)[0], "topicPrefix": self.names(i)[1], "name": n, "onlineStatus": 1, "sceneId": s} for i, n, s in ((HUB, "GrowHub Zelt", 7), (HUM, "Nebel", 7), (PLUG, "Dosen", None))]
        return self.answer(req, {"deviceGroup": {"a": items, "kamera": [{"deviceId": CAM, "name": "GrowCam", "setting": {"jf": {"devUser": "admin", "devPass": "kamera-geheim"}}}]}})

    async def points(self, req):
        q = unpack(req, await req.read())
        assert 0 < q["endTime"] - q["startTime"] <= 300
        row = self.rows.get(q["deviceId"])
        return self.answer(req, {"iotDataLogList": [{"inTemp": 1}, row] if row else []})

    async def identity(self, req):
        assert unpack(req, await req.read())["attachPolicy"] is True
        return self.answer(req, {"awsHost": "x-ats.iot.us-east-2.amazonaws.com", "awsRegion": "us-east-2", "awsIdentityId": "id-1", "awsOpenIdToken": "offen-geheim", "awsPort": 443})

    async def cognito(self, req):
        d = json.loads(await req.text())
        assert d == {"IdentityId": "id-1", "Logins": {"cognito-identity.amazonaws.com": "offen-geheim"}}
        return web.json_response({"Credentials": {"AccessKeyId": "AKIA", "SecretKey": "aws-geheim", "SessionToken": "aws/sitzung+=", "Expiration": time.time() + self.life}}, content_type="application/x-amz-json-1.1")

    async def tell(self, i, kind, doc):
        for ws in list(self.sockets):
            await ws.send_bytes(packet(0x32, word(f"$aws/things/{self.names(i)[0]}/shadow/{kind}") + b"\x00\x07" + json.dumps(doc).encode()))

    async def mqtt(self, req):
        if self.rest_only:
            return web.Response(status=403)
        assert req.query["X-Amz-Security-Token"] == "aws/sitzung+="
        ws = web.WebSocketResponse(protocols=("mqtt",))
        await ws.prepare(req)
        self.connects += 1
        buffer, things = bytearray(), {f"$aws/things/{self.names(i)[0]}/shadow/": i for i in self.shadow}
        async for m in ws:
            if m.type is not WSMsgType.BINARY:
                break
            buffer += m.data
            for kind, body in packets(buffer):
                if kind == 0x10:
                    assert body.startswith(b"\x00\x04MQTT\x04\x02")
                    self.sockets.append(ws)
                    await ws.send_bytes(packet(0x20, b"\x00\x00"))
                elif kind == 0x82:
                    answer = packet(0x90, body[:2] + bytes([128 if self.reject else 1, 1, 1, 1]))
                    await ws.send_bytes(answer[:3])             # Pakete dürfen zerstückelt ankommen
                    await ws.send_bytes(answer[3:])
                elif kind == 0xC0:
                    await ws.send_bytes(packet(0xD0))
                elif kind >> 4 == 3:
                    n = int.from_bytes(body[:2], "big")
                    topic, rest = body[2:2 + n].decode(), body[2 + n:]
                    i = next(i for t, i in things.items() if topic.startswith(t))
                    if topic.endswith("/get"):
                        self.asked.append(i)
                        if self.kick:
                            await ws.close()
                            break
                        await self.tell(i, "get/accepted", {"state": {"desired": {"light": {"manu": {"lv": 1}}}, "reported": self.shadow[i]}})
                    else:
                        await ws.send_bytes(packet(0x40, rest[:2]))
                        want = json.loads(rest[2:])["state"]["desired"]
                        self.desired.append((i, want))
                        await self.tell(i, "update/accepted", {"state": {"desired": want}})
                        if not self.deaf:
                            merge(self.shadow[i], copy.deepcopy(want))
                            for k, b in want.items():
                                if isinstance(b, dict) and "manu" in b:
                                    self.shadow[i][k]["lv"] = b["manu"]["lv"]
                            await self.tell(i, "update/documents", {"current": {"state": {"reported": self.shadow[i]}}})
        if ws in self.sockets:
            self.sockets.remove(ws)
        return ws
