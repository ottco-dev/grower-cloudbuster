"""Webseite und Schnittstelle. Ohne Freigabe nur vom selben Rechner erreichbar, sonst mit Zugangscode."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

from .hub import Hub
from .tailscale import configure

WEB = Path(__file__).parent / "web"
FIRMWARE = "https://firmware.esphome.io/bluetooth-proxy/esp32-generic/"
LOCAL = {"localhost", "127.0.0.1", "::1"}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache",
}


def host(value: str) -> str:
    try:
        return urlsplit("//" + value).hostname or ""
    except ValueError:
        return ""


def build(hub: Hub) -> web.Application:
    fails: list[float] = []
    sums: dict[str, str] = {}

    tail_lock = asyncio.Lock()

    def direct(req: web.Request) -> bool:
        """Offen nur, wenn wirklich jemand am selben Rechner sitzt. Über LAN oder Weiterleitung gilt der Code."""
        return req.remote in LOCAL and host(req.host) in LOCAL and not any(h in req.headers for h in ("X-Forwarded-For", "Forwarded", "X-Forwarded-Host"))

    def allowed(req: web.Request) -> bool:
        code = hub.c["code"]
        return direct(req) or bool(code) and hmac.compare_digest(req.cookies.get("cloudbuster", "").encode(), code.encode())

    def same_origin(req: web.Request) -> bool:
        origin = req.headers.get("Origin")
        return origin is not None and urlsplit(origin).netloc == req.host

    @web.middleware
    async def guard(req: web.Request, handler):
        public = req.path in ("/login", "/style.css", "/fonts.css", "/logo.webp")
        if not public and not allowed(req):
            if req.path == "/":
                raise web.HTTPFound("/login")
            return web.json_response({"error": "Bitte anmelden"}, status=401, headers=HEADERS)
        if req.method == "POST" and not same_origin(req):
            return web.json_response({"error": "Nicht erlaubt"}, status=403, headers=HEADERS)
        try:
            res = await handler(req)
        except web.HTTPException as e:
            e.headers.update(HEADERS)
            raise
        if not res.prepared:
            res.headers.update(HEADERS)
        return res

    async def page(req: web.Request):
        name = req.match_info.get("name") or "index.html"
        file = (WEB / name).resolve()
        if not file.is_relative_to(WEB) or not file.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(file)

    async def login(req: web.Request):
        note = ""
        if req.method == "POST":
            fails[:] = [t for t in fails if time.monotonic() - t < 600]
            given = str((await req.post()).get("code", "")).strip().lower()
            if len(fails) >= 20:
                note = "Zu viele Versuche. Bitte zehn Minuten warten."
            elif hub.c["code"] and hmac.compare_digest(given.encode(), hub.c["code"].encode()):
                res = web.Response(status=303, headers={"Location": "/"})
                res.set_cookie("cloudbuster", given, max_age=90 * 86400, httponly=True, samesite="Strict", secure=req.headers.get("X-Forwarded-Proto") == "https")
                return res
            else:
                fails.append(time.monotonic())
                await asyncio.sleep(1)
                note = "Der Code stimmt nicht."
        return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Grower-Cloudbuster</title><link rel="stylesheet" href="/fonts.css"><link rel="stylesheet" href="/style.css">
<main class="login"><h1>Grower-Cloudbuster</h1><p>Der Zugangscode steht in dem Fenster, in dem das Programm läuft. Auf dem Raspberry Pi zeigt ihn <code>sh pi/install.sh</code> noch einmal.</p><form method="post"><input name="code" aria-label="Zugangscode" autocomplete="off" autofocus><button class="primary">Anmelden</button></form><p role="alert">{note}</p></main></html>""")

    async def state(_req):
        return web.json_response(hub.state())

    async def command(req: web.Request):
        try:
            body = json.loads(await req.text()) if req.content_type == "application/json" else None
            if not isinstance(body, dict):
                raise ValueError("Ungültige Anfrage")
            if str(body.get("kind")).replace(".", "_") in ("discord", "restore", "backup", "update") and not direct(req):
                raise PermissionError("Nur direkt am Host über localhost verfügbar")
            if body.get("kind") == "tailscale":
                if not direct(req):
                    raise PermissionError("Tailscale nur direkt am Host über localhost einrichten")
                async with tail_lock:
                    port = req.transport.get_extra_info("sockname")[1]
                    result = await configure(hub.store, port, body.get("action"))
                return web.json_response({"ok": True, "result": result})
            return web.json_response({"ok": True, "result": await hub.command(body)})
        except json.JSONDecodeError:
            return web.json_response({"error": "Ungültige Anfrage"}, status=400)
        except PermissionError as e:
            return web.json_response({"error": str(e)}, status=423)
        except (ValueError, ConnectionError) as e:
            return web.json_response({"error": str(e)}, status=400)

    async def history(req: web.Request):
        hours = {"6": 6, "24": 24, "168": 168, "720": 720}.get(req.query.get("hours", "24"))
        if not hours:
            raise web.HTTPBadRequest()
        return web.json_response(hub.store.history(req.query.get("source", ""), hours))

    async def socket(req: web.Request):
        if not same_origin(req):
            raise web.HTTPForbidden()
        ws, news = web.WebSocketResponse(heartbeat=25), asyncio.Event()
        await ws.prepare(req)

        async def feed() -> None:
            while True:
                news.clear()
                await ws.send_str(json.dumps(hub.state()))
                await asyncio.sleep(0.4)
                await news.wait()
        hub.listeners.add(news.set)
        job = asyncio.create_task(feed())
        try:
            async for m in ws:
                if m.type is WSMsgType.ERROR:
                    break
        finally:
            hub.listeners.discard(news.set)
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
        return ws

    async def firmware(req: web.Request):
        """Reicht die offizielle ESPHome-Firmware durch. Der Browser darf sie nicht direkt von dort laden."""
        path = req.match_info["path"]
        if not re.fullmatch(r"manifest\.json|\d[\w.]{0,20}/[\w-]+(\.[\w-]+){0,3}\.bin", path):
            raise web.HTTPNotFound()
        try:
            async with ClientSession(timeout=ClientTimeout(total=90)) as s, s.get(FIRMWARE + path, allow_redirects=False) as r:
                if r.status != 200 or (r.content_length or 0) > 8_000_000:
                    raise web.HTTPBadGateway()
                data = await r.read()
            if path == "manifest.json":
                sums.update({p["path"]: p["sha256"] for b in json.loads(data)["builds"] for p in b["parts"]})
            elif sums.get(path) != hashlib.sha256(data).hexdigest():       # nie eine halbe oder fremde Datei aufspielen
                raise web.HTTPBadGateway(text="Prüfsumme der Firmware stimmt nicht")
        except (ClientError, OSError, TimeoutError, ValueError, KeyError):
            raise web.HTTPBadGateway() from None
        return web.Response(body=data, content_type="application/json" if path.endswith("json") else "application/octet-stream")

    async def life(_app):
        await hub.start()
        yield
        await hub.stop()

    app = web.Application(middlewares=[guard], client_max_size=65536)
    app.cleanup_ctx.append(life)
    app.add_routes([
        web.get("/login", login), web.post("/login", login), web.get("/api/state", state), web.post("/api/command", command), web.get("/api/history", history), web.get("/api/ws", socket),
        web.get("/firmware/{path:.+}", firmware), web.get("/", page), web.get("/{name:.+}", page),
    ])
    return app
