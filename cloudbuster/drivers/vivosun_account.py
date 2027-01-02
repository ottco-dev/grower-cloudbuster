"""Vivosun GrowHub und Zubehör über das eigene Konto. Freiwillig: Dieser Weg läuft über die Cloud des Herstellers.

Messwerte kommen per Abfrage, Zustand und Schalten über eine stehende MQTT-Verbindung zu AWS IoT.
Abläufe nach lientry/homeassistant-vivosun-growhub, Zuordnung der Werte nach GrowDeck (beide MIT).
"""
from __future__ import annotations

import asyncio
from collections import deque
import copy
import hashlib
import hmac
import json
import logging
import re
import secrets
import string
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote
from uuid import uuid4

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from yarl import URL

from . import acinfinity_account as base
from .acinfinity_account import NeedLogin, WrongLogin, whole
from .base import LIMITS, Driver, number

log = logging.getLogger("cloudbuster")
HOST, COGNITO = "https://api-prod.next.vivosun.com", "https://cognito-identity.us-east-2.amazonaws.com/"
POLL, LIST_EVERY, SHADOW_EVERY, OLD, CONFIRM = 60.0, 300.0, 300.0, 600.0, 10.0
APP = {"Server-Platform": "android", "Api-Version": "1.0.5", "App-Version": "4.63.1"}
LOGIN_WORDS = ("auth", "credential", "forbidden", "login", "password", "token")
NOTHING = -6666                                         # so meldet Vivosun einen fehlenden Fühler
UMLUFT, ABLUFT, NATURAL = (0, 44, 51, 60, 64, 70, 75, 80, 85, 90, 100), (0, 30, 35, 40, 50, 60, 70, 80, 85, 90, 100), 200
PLUG = re.compile(r"(outlet|otlt|otl|socket|plug|switch|relay|port|usb)[_-]?\d{0,2}", re.I)
MODELS = (("VSCTLA10", "GrowHub A10 Steckdose"), ("VSCTLA22", "GrowHub A22 Steckdose"), ("VSCTLE42AP", "GrowHub E42A+"), ("VSCTLE42A", "GrowHub E42A"), ("VSCTLE42", "GrowHub E42"), ("VSCTLE25", "GrowHub E25"), ("VSCTL", "GrowHub"),
          ("VSHMD", "AeroStream Befeuchter"), ("VSHUM", "AeroStream Befeuchter"), ("VSHT", "AeroFlux Heizung"), ("VSDRY", "AeroDrain Entfeuchter"), ("VSACA", "AeroLush Klimagerät"), ("VSCB", "VCure"))


def model(client_id: str) -> str:
    token = (client_id.split("-") + [""])[1].upper()
    return next((name for start, name in MODELS if token.startswith(start)), "Vivosun-Gerät")


# ── Werte ─────────────────────────────────────────────────────
def scaled(v):
    n = number(v)
    return None if n is None or n == NOTHING else n / 100


def readings(t: dict) -> dict:
    out: dict = {}

    def offer(key, v) -> None:
        if v is not None and LIMITS[key][0] <= v <= LIMITS[key][1]:
            out[key] = round(v, 2)
    main = next((p for p in ("in", "p", "b") if scaled(t.get(p + "Temp")) is not None), None)      # Zeltfühler, Sonde, Gerät selbst
    if main:
        for key, name in (("temp", "Temp"), ("hum", "Humi"), ("vpd", "Vpd")):
            offer(key, scaled(t.get(main + name)))
    offer("temp2", scaled(t.get("outTemp")))
    offer("hum2", scaled(t.get("outHumi")))
    return out


def level(block: dict):
    """Die laufende Stufe, sonst die von Hand eingestellte."""
    v = number(block.get("lv"))
    return number((block.get("manu") or {}).get("lv")) if v is None or v == NOTHING else v


def step(v, table: tuple):
    return None if v is None else 0 if v <= 0 else min(range(1, 11), key=lambda i: abs(table[i] - v))


def ports(shadow: dict) -> dict:
    out: dict = {}

    def add(key, name, value, mode, most=10, **more) -> None:
        out[key] = {"kind": "switch" if most == 1 else "dimmer", "max": most, "value": None if value is None else int(value), "mode": mode, "name": name, **more}

    def mode(b: dict, one: str):
        if b.get("inPlan"):
            return "Anbauplan der App"
        return {0: None, 1: one, 2: "Anbauplan der App"}.get(whole(b.get("mode")), "Automatik")
    blocks = {k: v for k, v in shadow.items() if isinstance(v, dict)}
    if b := blocks.get("light"):
        add("light", "Licht", level(b), mode(b, "Zeitplan der App"), 100, min=25)
    if b := blocks.get("cFan"):
        natural = level(b) == NATURAL
        add("cFan", "Umluft", 10 if natural else step(level(b), UMLUFT), mode(b, "Zeitplan der App") or ("Natürlicher Wind" if natural else None))
    if b := blocks.get("dFan"):
        add("dFan", "Abluft", step(level(b), ABLUFT), mode(b, "Automatik"))
    for key, name in (("hmdf", "Befeuchter"), ("heat", "Heizung")):
        if (b := blocks.get(key)) and b.get("on") is not None:
            lv = number(b.get("lv")) or number((b.get("manu") or {}).get("lv")) or 0
            add(key, name, min(10, max(1, lv)) if b["on"] else 0, mode(b, "Automatik"))
    if (b := blocks.get("dhmdf")) and b.get("pause") is not None:
        add("dhmdf", "Entfeuchter", not b["pause"], None, 1)
    for key, b in sorted(blocks.items()):                # A10 und A22: Aufbau nicht beschrieben, nur eindeutige Schalter zählen
        if PLUG.fullmatch(key) and b.get("on") in (0, 1):
            n = "".join(c for c in key if c.isdigit())
            add(key, "USB" if key.lower().startswith("usb") else f"Steckdose {n}".strip(), b["on"], mode(b, "Programm der App"), 1)
    return out


def wish(key: str, v: int) -> dict:
    """Was beim Schalten geschrieben wird: nur Handbetrieb und Stufe."""
    if key == "light":
        return {key: {"mode": 0, "manu": {"lv": v}}}
    if key in ("cFan", "dFan"):
        return {key: {"mode": 0, "manu": {"lv": (UMLUFT if key == "cFan" else ABLUFT)[v]}}}
    if key in ("hmdf", "heat"):
        return {key: {"on": 1, "mode": 0, "manu": {"lv": v}} if v else {"on": 0, "mode": 0}}
    if key == "dhmdf":
        return {key: {"pause": 0 if v else 1}}
    return {key: {"on": v}}


def holds(have, want) -> bool:
    if not isinstance(want, dict):
        return number(have) == want or have is not None and have == want
    if not isinstance(have, dict):
        return False
    return all(holds(have.get(k), v) or k == "manu" and k not in have and holds(have, v) for k, v in want.items())


def merge(into: dict, new: dict) -> None:
    for k, v in new.items():
        if isinstance(v, dict) and isinstance(into.get(k), dict):
            merge(into[k], v)
        else:
            into[k] = copy.deepcopy(v)


# ── Anmeldung ─────────────────────────────────────────────────
def wrap(body: bytes, ms: int) -> tuple[dict, bytes]:
    """Verpackt eine Anfrage so wie die App, sonst nimmt der Server sie nicht an. Der Code dazu steht offen in der Kopfzeile."""
    md5, size = hashlib.md5(str(ms).encode(), usedforsecurity=False).hexdigest(), secrets.choice((16, 24, 32))
    a, salt = secrets.randbelow(33 - size), "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16 + secrets.randbelow(84)))
    b = secrets.randbelow(len(salt) - 15)
    pad = PKCS7(128).padder()
    enc = Cipher(algorithms.AES(md5[a:a + size].encode()), modes.CBC(salt[b:b + 16].encode())).encryptor()
    content = enc.update(pad.update(body) + pad.finalize()) + enc.finalize()
    return {"Request-Time": str(ms), "Request-Code": f"AC5-{a}-{a + size}-{b}-{b + 16}-{salt}"}, json.dumps({"content": content.hex()}, separators=(",", ":")).encode()


def endpoint(host: str) -> str:
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.amazonaws\.com", host):
        raise ConnectionError("Vivosun nennt einen unbekannten Server, die Verbindung wird nicht aufgebaut")
    return "wss://" + host


def signed(host: str, region: str, key: str, secret: str, session: str, now: datetime) -> str:
    """Anmeldung bei AWS mit den kurzlebigen Zugangsdaten des eigenen Kontos (AWS Signature 4)."""
    day, stamp = now.strftime("%Y%m%d"), now.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{day}/{region}/iotdevicegateway/aws4_request"
    query = "&".join(f"{k}={quote(v, safe='-_.~')}" for k, v in (("X-Amz-Algorithm", "AWS4-HMAC-SHA256"), ("X-Amz-Credential", f"{key}/{scope}"), ("X-Amz-Date", stamp), ("X-Amz-SignedHeaders", "host")))
    request = f"GET\n/mqtt\n{query}\nhost:{host}\n\nhost\n{hashlib.sha256(b'').hexdigest()}"
    text = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(request.encode()).hexdigest()}"
    k = f"AWS4{secret}".encode()
    for part in (day, region, "iotdevicegateway", "aws4_request", text):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    return f"/mqtt?{query}&X-Amz-Signature={k.hex()}&X-Amz-Security-Token={quote(session, safe='')}"


class RateLimited(ConnectionError):
    pass


def retry_delay(value: str) -> float:
    if value.isascii() and value.isdigit() and len(value) <= 10:
        return max(1, int(value))
    try:
        return max(1, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 3600


class Client:
    """Eine Sitzung. Fehlertexte sind eigene, damit nie Zugangsdaten hineinrutschen."""

    def __init__(self, email: str, password: str) -> None:
        self.email, self.password, self.web = email, password, None
        self.calls = deque()
        self.last_http = None
        self.conf = {}
        self.cooldowns = {}
        self.save = lambda: None
        self.limit_key = hashlib.sha256(email.casefold().encode()).hexdigest()

    def bind(self, conf, store) -> None:
        self.conf = conf
        self.save = store.save
        # Eine Sperre gilt auch für neue Einrichtungsversuche ohne gespeichertes Konto.
        self.cooldowns = store.config.setdefault("vivosun_limits", {})

    @property
    def token(self):
        return self.conf.get("session")

    @token.setter
    def token(self, value):
        if self.token == value:
            return
        if value is None:
            self.conf.pop("session", None)
        else:
            self.conf["session"] = value
        self.save()

    def check_limit(self, delay: float = 0) -> None:
        key = self.limit_key
        now = time.time()
        if delay:
            self.cooldowns[key] = max(self.cooldowns.get(key, 0), now + delay)
            self.save()
        remaining = self.cooldowns.get(key, 0) - now
        if remaining > 0:
            raise RateLimited(f"Vivosun begrenzt die Anfragen. Pause für ca. {max(1, round(remaining / 60))} Min.")
        if self.cooldowns.pop(key, None) is not None:
            self.save()

    async def fetch(self, method: str, url: str, **kw) -> tuple[int, dict]:
        self.check_limit()
        self.calls.append(time.monotonic())
        self.last_http = {"path": "Cognito" if url == COGNITO else url.removeprefix(HOST), "status": None}
        call = self.last_http
        if not self.web:
            self.web = ClientSession(timeout=ClientTimeout(total=15))
        try:
            async with self.web.request(method, url, allow_redirects=False, **kw) as r:
                call["status"] = r.status
                retry = r.headers.get("Retry-After", "")
                if r.status == 429:
                    self.check_limit(retry_delay(retry))
                status, body = r.status, await r.json(content_type=None)
        except (ClientError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
            raise ConnectionError("Vivosun ist gerade nicht erreichbar. Läuft das Internet?") from None
        if not isinstance(body, dict):
            raise ConnectionError("Vivosun hat unverständlich geantwortet")
        message = str(body.get("message", "")).lower()
        if str(body.get("code")) == "429" or any(w in message for w in ("too many", "rate limit", "too frequent")):
            self.check_limit(retry_delay(retry))
        return status, body

    async def ask(self, path: str, body: dict | None = None, plain: bool = False) -> dict:
        session = self.token
        headers, data = {**APP, **(session or {})}, None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
            if not plain:
                extra, data = wrap(data, int(time.time() * 1000))
                headers.update(extra)
        status, answer = await self.fetch("GET" if body is None else "POST", HOST + path, headers=headers, data=data)
        if status in (401, 403) or answer.get("success") is False and any(w in str(answer.get("message")).lower() for w in LOGIN_WORDS):
            if session is not self.token:
                raise ConnectionError("Vivosun-Sitzung wurde inzwischen erneuert")
            raise NeedLogin("Vivosun hat die Anmeldung abgelehnt")
        if status != 200 or answer.get("success") is not True:
            raise ConnectionError("Vivosun hat die Anfrage abgelehnt")
        return answer["data"] if isinstance(answer.get("data"), dict) else {}

    async def login(self) -> None:
        self.token = None
        try:
            d = await self.ask("/user/login", {"email": self.email, "password": self.password, "spAppId": "com.vivosun.android", "spClientId": str(uuid4()), "spSessionId": str(uuid4())}, plain=True)
        except NeedLogin:
            raise WrongLogin("E-Mail oder Passwort stimmt nicht") from None
        if not d.get("loginToken") or not d.get("accessToken"):
            raise ConnectionError("Vivosun hat unverständlich geantwortet")
        self.token = {"login-token": str(d["loginToken"]), "access-token": str(d["accessToken"])}

    async def devices(self) -> dict:
        """Nur das Nötige. Die Antwort enthält auch Zugangsdaten von Kameras, die bleiben draußen."""
        out = {}
        for group in ((await self.ask("/iot/device/getTotalList")).get("deviceGroup") or {}).values():
            for d in group if isinstance(group, list) else []:
                if isinstance(d, dict) and d.get("deviceId") and d.get("clientId") and d.get("topicPrefix"):
                    out[str(d["deviceId"])] = {"devName": str(d.get("name") or "Vivosun"), "thing": str(d["clientId"]), "prefix": str(d["topicPrefix"]), "scene": d.get("sceneId"), "online": whole(d.get("onlineStatus")) == 1}
        return out

    async def row(self, i: str, scene) -> dict:
        now = int(time.time())
        ask = {"deviceId": i, "startTime": now - 300, "endTime": now, "reportType": 0, "orderBy": "asc", "timeLevel": "ONE_MINUTE", **({"sceneId": scene} if scene else {})}
        rows = (await self.ask("/iot/data/getPointLog", ask)).get("iotDataLogList")
        return rows[-1] if isinstance(rows, list) and rows and isinstance(rows[-1], dict) else {}

    async def live(self) -> tuple[str, float]:
        """Adresse der stehenden Verbindung und wann sie erneuert werden muss."""
        d = await self.ask("/iot/user/awsIdentity", {"awsIdentityId": "", "attachPolicy": True})
        host, region = str(d.get("awsHost")), str(d.get("awsRegion"))
        where = endpoint(host)
        status, body = await self.fetch("POST", COGNITO, headers={"Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": "AWSCognitoIdentityService.GetCredentialsForIdentity"},
                                        data=json.dumps({"IdentityId": d.get("awsIdentityId"), "Logins": {"cognito-identity.amazonaws.com": d.get("awsOpenIdToken")}}))
        c = body.get("Credentials")
        if status != 200 or not isinstance(c, dict) or not re.fullmatch(r"[a-z0-9-]+", region):
            raise ConnectionError("AWS hat die Anmeldung von Vivosun nicht angenommen")
        try:
            end = c["Expiration"]
            end = float(end) if number(end) is not None else datetime.fromisoformat(end).timestamp()
            return where + signed(host, region, c["AccessKeyId"], c["SecretKey"], c["SessionToken"], datetime.now(UTC)), time.monotonic() + max(60.0, end - time.time() - 300)
        except (KeyError, TypeError, ValueError):
            raise ConnectionError("AWS hat unverständlich geantwortet") from None

    async def close(self) -> None:
        if self.web:
            await self.web.close()
            self.web = None


# ── MQTT, nur was hier gebraucht wird ─────────────────────────
def packet(kind: int, body: bytes = b"") -> bytes:
    size, n = b"", len(body)
    while True:
        size += bytes([n % 128 | (128 if n > 127 else 0)])
        n //= 128
        if not n:
            return bytes([kind]) + size + body


def word(s: str) -> bytes:
    return len(s.encode()).to_bytes(2, "big") + s.encode()


def packets(buffer: bytearray):
    """Nimmt fertige Pakete vorn aus dem Puffer: (erstes Byte, Inhalt)."""
    while len(buffer) > 1:
        n = shift = 0
        for at in range(1, 6):
            if at == 5:
                raise ConnectionError("Vivosun hat unverständlich geantwortet")
            if at >= len(buffer):
                return
            n |= (buffer[at] & 127) << shift
            shift += 7
            if buffer[at] < 128:
                break
        if len(buffer) < at + 1 + n:
            return
        kind, body = buffer[0], bytes(buffer[at + 1:at + 1 + n])
        del buffer[:at + 1 + n]
        yield kind, body


class Account(base.Account):
    reset_on_error = False
    title, driver, client_type = "Vivosun", "vivosun_account", Client

    def __init__(self, conf: dict, changed) -> None:
        super().__init__(conf, changed)
        self.values: dict[str, dict] = {}               # Messwerte je Gerät
        self.valued: dict[str, float] = {}
        self.shadow: dict[str, dict] = {}               # vom Gerät gemeldeter Zustand
        self.heard: dict[str, float] = {}
        self.listed, self.ws, self.number, self.live_task, self.live_error = 0.0, None, 0, None, None
        self.asked: tuple | None = None
        self.mute: set[str] = set()                     # Zustandsabfrage hat hier die Verbindung gekostet
        self.sub_errors = {}
        self.writing = asyncio.Lock()

    def about(self, c: dict) -> dict:
        return {"name": c["devName"][:40], "model": model(c["thing"]), "online": c["online"]}

    def view(self):
        client = self.client
        while client.calls and client.calls[0] < time.monotonic() - 3600:
            client.calls.popleft()
        return {**super().view(), "live": bool(self.ws), "live_error": self.live_error,
                "session_saved": bool(client.token), "calls": len(client.calls), "http": client.last_http,
                "pause": max(0, int(client.cooldowns.get(client.limit_key, 0) - time.time() + .99))}

    def pace(self) -> float:
        return POLL

    async def poll(self) -> None:
        async with self.lock:
            if not self.client.token:
                await self.client.login()
            if not self.controllers or time.monotonic() - self.listed > LIST_EVERY:
                self.controllers, self.listed = await self.client.devices(), time.monotonic()
            mine, failed = [i for i in self.wanted if i in self.controllers], 0
            for i in mine:
                try:
                    if row := await self.client.row(i, self.controllers[i]["scene"]):
                        self.values.setdefault(i, {}).update(row)
                        self.valued[i] = time.monotonic()
                except (NeedLogin, RateLimited):
                    raise
                except ConnectionError:                 # manche Geräte führen kein Messprotokoll
                    failed += 1
                    if failed == len(mine) and not self.ws:
                        raise
        self.error, self.last = None, time.monotonic()
        self.count += 1

    def start(self) -> None:
        super().start()
        self.live_task = asyncio.create_task(self.stay())

    async def stop(self) -> None:
        if self.live_task:
            self.live_task.cancel()
            await asyncio.gather(self.live_task, return_exceptions=True)
            self.live_task = None
        await super().stop()

    # ── stehende Verbindung ────────────────────────────────────
    async def stay(self) -> None:
        pause = 5.0
        while True:
            if not self.client.token or not self.wanted & set(self.controllers):
                await asyncio.sleep(0.5)
                continue
            began = time.monotonic()
            try:
                await self.talk()
                self.live_error = None
            except asyncio.CancelledError:
                raise
            except NeedLogin:
                self.client.token, self.live_error = None, "Vivosun hat die Anmeldung abgelehnt"
                self.wake.set()
            except Exception as e:  # noqa: BLE001 - ein fremder Server darf das Programm nicht anhalten
                if not isinstance(e, ConnectionError):
                    log.warning("Vivosun-Konto: %s in der stehenden Verbindung", type(e).__name__)
                self.live_error = str(e) if isinstance(e, ConnectionError) else "Die Verbindung zu Vivosun ist abgerissen"
            if self.asked and time.monotonic() - self.asked[1] < 5:
                self.mute.add(self.asked[0])
                log.warning("Vivosun trennt nach der Zustandsabfrage, sie entfällt für dieses Gerät")
            self.ws, self.asked = None, None
            self.count += 1
            self.changed()
            if self.live_error is None:
                continue
            pause = 5.0 if time.monotonic() - began > 60 else pause
            await asyncio.sleep(pause)
            pause = min(pause * 2, base.MAX_PAUSE)

    async def talk(self) -> None:
        url, renew = await self.client.live()
        try:
            ws = await self.client.web.ws_connect(URL(url, encoded=True), protocols=("mqtt",), max_msg_size=1 << 20)
        except (ClientError, TimeoutError):
            raise ConnectionError("Die Verbindung zum Schalten kommt nicht zustande") from None
        buffer, subscribed, told = bytearray(), set(), {}
        awaiting, confirmed = {}, set()
        self.sub_errors.clear()
        heard = pinged = time.monotonic()
        async with ws:
            await ws.send_bytes(packet(0x10, word("MQTT") + b"\x04\x02\x00\x3c" + word(f"cloudbuster-{uuid4().hex[:16]}")))
            while time.monotonic() < renew:
                try:
                    m = await ws.receive(timeout=0.5)
                except TimeoutError:
                    m = None
                now = time.monotonic()
                if m is not None:
                    if m.type is not WSMsgType.BINARY:
                        raise ConnectionError("Vivosun hat die Verbindung zum Schalten getrennt")
                    heard = now
                    buffer += m.data
                    for kind, body in packets(buffer):
                        if kind >> 4 == 2:
                            if body[1:2] != b"\x00":
                                raise ConnectionError("Vivosun hat die Verbindung zum Schalten abgelehnt")
                            self.ws, self.live_error = ws, None
                        elif kind >> 4 == 3:
                            await self.take(ws, kind, body)
                        elif kind >> 4 == 9 and body[:2] in awaiting:
                            device, _ = awaiting.pop(body[:2])
                            if body[2:3] in (bytes([0]), bytes([1])):
                                confirmed.add(device)
                            else:
                                self.sub_errors[device] = "Vivosun hat das Abonnement für den Gerätezustand abgelehnt."
                                self.changed()
                if now - heard > 90 or not self.ws and now - pinged > 15:
                    raise ConnectionError("Vivosun antwortet nicht mehr")
                if not self.ws:
                    continue
                if now - pinged > 30:
                    await ws.send_bytes(packet(0xC0))
                    pinged = now
                if any(now - since > 15 for _, since in awaiting.values()):
                    raise ConnectionError("Vivosun bestätigt das MQTT-Abonnement nicht")
                for i in sorted(self.wanted & set(self.controllers)):
                    c = self.controllers[i]
                    if i not in subscribed:
                        subscribed.add(i)
                        t = f"$aws/things/{c['thing']}/shadow/"
                        packet_id = self.next()
                        awaiting[packet_id] = (i, now)
                        await ws.send_bytes(packet(0x82, packet_id + b"".join(word(x) + b"\x01" for x in (t + "get/accepted", t + "update/accepted", t + "update/documents", c["prefix"] + "/channel/app"))))
                    if i in confirmed and now - told.get(i, -SHADOW_EVERY) >= SHADOW_EVERY and await self.query(i):
                        told[i] = now

    def next(self) -> bytes:
        self.number = self.number % 65535 + 1
        return self.number.to_bytes(2, "big")

    async def query(self, i: str) -> bool:
        """Fragt den Zustand ab, immer nur ein Gerät zur Zeit."""
        now = time.monotonic()
        if i in self.mute or not self.ws or self.asked and now - self.asked[1] < 5:
            return False
        self.asked = (i, now)
        await self.publish(f"$aws/things/{self.controllers[i]['thing']}/shadow/get", b"{}", 0)
        return True

    async def publish(self, topic: str, payload: bytes, qos: int) -> None:
        try:
            await self.ws.send_bytes(packet(0x30 | qos << 1, word(topic) + (self.next() if qos else b"") + payload))
        except (ClientError, OSError, AttributeError):
            raise ConnectionError("Die Verbindung zum Schalten ist gerade getrennt") from None

    async def take(self, ws, kind: int, body: bytes) -> None:
        n = int.from_bytes(body[:2], "big")
        topic, rest = body[2:2 + n].decode("utf-8", "replace"), body[2 + n:]
        if kind & 6:
            await ws.send_bytes(packet(0x40, rest[:2]))
            rest = rest[2:]
        try:
            doc = json.loads(rest or b"{}")
        except ValueError:
            return
        i = next((i for i, c in self.controllers.items() if topic.startswith((f"$aws/things/{c['thing']}/", c["prefix"] + "/"))), None)
        if i is None or not isinstance(doc, dict):
            return
        if topic.endswith("/channel/app"):
            if new := {k: v for k, v in doc.items() if number(v) is not None}:
                self.values.setdefault(i, {}).update(new)
                self.valued[i] = time.monotonic()
        else:
            whole_doc = not topic.endswith("/update/accepted")
            state = ((doc.get("current") or {}) if topic.endswith("/documents") else doc).get("state") or {}
            reported = state.get("reported")            # „desired“ ist nur unser eigener Wunsch und zählt nicht als Zustand
            if topic.endswith("/get/accepted") and self.asked and self.asked[0] == i:
                self.asked = None
            if not isinstance(reported, dict):
                return
            if whole_doc:
                self.shadow[i] = reported
            else:
                merge(self.shadow.setdefault(i, {}), reported)
            self.heard[i] = time.monotonic()
        self.count += 1
        self.changed()

    # ── Sicht und Schalten ─────────────────────────────────────
    def online(self, i: str) -> bool:
        s = self.shadow.get(i, {})
        c = s["connection"].get("connected") if isinstance(s.get("connection"), dict) else s.get("connected")
        return self.controllers[i]["online"] if c is None else bool(c)

    def sensors(self, i: str) -> dict:
        return readings(self.values.get(i, {})) if time.monotonic() - self.valued.get(i, -OLD) < OLD else {}

    def outputs(self, i: str) -> dict:
        return {k: {**o, "value": o["value"] if self.ws else None} for k, o in ports(self.shadow.get(i, {})).items()}

    async def until(self, check, limit: float) -> bool:
        end = time.monotonic() + limit
        while not check():
            if time.monotonic() > end:
                return False
            await asyncio.sleep(0.05)
        return True

    async def set_output(self, i: str, key: str, value: int, force: bool) -> None:
        async with self.writing:
            if not self.ws:
                raise ConnectionError(self.live_error or "Die Verbindung zum Schalten ist gerade getrennt")
            if i not in self.mute:                      # Betriebsart frisch lesen, nicht aus der Erinnerung
                before = self.heard.get(i, 0.0)
                await self.until(lambda: not self.ws or not self.asked or time.monotonic() - self.asked[1] > 5, 6)
                if not await self.query(i) or not await self.until(lambda: self.heard.get(i, 0.0) > before, 5):
                    raise ConnectionError("Vivosun meldet den Zustand nicht, es wurde nichts geändert")
            o = self.outputs(i).get(key)
            if not o:
                raise ValueError("Diesen Ausgang gibt es nicht")
            if o["mode"] == "Anbauplan der App":
                raise PermissionError("Ein Anbauplan in der Vivosun-App steuert diesen Ausgang. Bitte dort beenden")
            if o["mode"] and not force:
                raise PermissionError(f"Läuft gerade im Modus {o['mode']} des Controllers")
            want = wish(key, value)
            await self.publish(f"$aws/things/{self.controllers[i]['thing']}/shadow/update", json.dumps({"state": {"desired": want}}, separators=(",", ":")).encode(), 1)
            if not await self.until(lambda: holds(self.shadow.get(i), want), CONFIRM):
                raise ConnectionError("Vivosun hat den Befehl bekommen, das Gerät hat ihn aber nicht bestätigt")


class VivosunAccount(Driver):
    id, brand, label = "vivosun_account", "Vivosun", "GrowHub über Konto"
    proof = "Über die Cloud von Vivosun, braucht Internet. Nur mit nachgebautem Server getestet"
    max_age = 180.0
    account: Account | None = None

    @classmethod
    def match(cls, name, maker):
        return None                     # wird nicht über Bluetooth gefunden

    def view(self):
        result = super().view()
        a, i = self.account, self.conf["hw"]
        if not a:
            return result
        if a.live_error or a.error:
            hint = a.live_error or a.error
        elif i in a.sub_errors:
            hint = a.sub_errors[i]
        elif i in a.mute and i not in a.shadow:
            hint = "Vivosun trennt bei der Zustandsabfrage. Warte auf eine Meldung vom Gerät."
        elif not a.ws:
            hint = "Verbindung zum Schalten wird aufgebaut."
        elif i not in a.shadow:
            hint = "MQTT verbunden. Warte auf den Gerätezustand."
        elif not self.outputs:
            hint = "Zustand empfangen, aber keine unterstützten Ausgänge erkannt."
        else:
            hint = None
        result["switch_hint"] = hint
        return result

    async def set(self, key, value, force=False):
        o, i = self.outputs.get(key), self.conf["hw"]
        if not o or not 0 <= value <= o["max"]:
            raise ValueError("Diesen Ausgang oder Wert gibt es nicht")
        if 0 < value < o.get("min", 0):
            raise ValueError(f"Dieses Licht geht erst ab {o['min']} %")
        await self.account.set_output(i, key, value, force)
        self.outputs = self.account.outputs(i)

    async def session(self) -> None:
        a, i, seen = self.account, self.conf["hw"], None
        if not a:
            raise ConnectionError("Das Konto zu diesem Gerät fehlt")
        a.want(i)
        while True:
            if a.error:                                 # kurze Aussetzer übergehen, solange die Werte frisch sind
                if not self.alive:
                    self.put("getrennt", a.error)
            elif a.last and i not in a.controllers:
                self.put("getrennt", "Das Gerät ist nicht mehr in diesem Konto")
            elif a.last and not a.online(i):
                self.put("getrennt", "Das Gerät ist laut Vivosun nicht mit dem Internet verbunden")
            elif a.last and a.count != seen:
                seen = a.count
                self.sensors, self.outputs = a.sensors(i), a.outputs(i)
                self.fresh()
            await asyncio.sleep(0.5)
