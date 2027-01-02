"""Explizit aktivierte externe Dienste. Keine fremden Fehlertexte ins Protokoll."""
import asyncio
import re

from aiohttp import ClientError, ClientSession, ClientTimeout

from . import __version__

VERSION_URL = "https://raw.githubusercontent.com/ottco-dev/grower-cloudbuster/main/cloudbuster/__init__.py"
HOOK = re.compile(r"https://discord\.com/api/webhooks/[0-9]{15,22}/[A-Za-z0-9_.-]{30,200}")


async def update():
    try:
        async with ClientSession(timeout=ClientTimeout(total=10)) as client:
            async with client.get(VERSION_URL, allow_redirects=False) as response:
                match = re.fullmatch(r'__version__ = "(\d+\.\d+\.\d+)"', (await response.text()).strip())
                if response.status == 200 and match:
                    remote = match[1]
                    return {"version": remote, "new": list(map(int, remote.split("."))) > list(map(int, __version__.split(".")))}
    except (ClientError, TimeoutError, UnicodeError):
        pass
    raise ConnectionError("Version auf GitHub konnte nicht geprüft werden.")


async def notify(url, message):
    if not HOOK.fullmatch(url):
        return False
    try:
        async with ClientSession(timeout=ClientTimeout(total=8)) as client:
            payload = {"content": "Cloudbuster · " + message, "allowed_mentions": {"parse": []}}
            async with client.post(url, json=payload, allow_redirects=False) as response:
                return response.status in (200, 204)
    except (ClientError, TimeoutError, ValueError):
        return False


async def deliver(hub):
    while True:
        generation, message = await hub.alerts.get()
        if generation != hub.alert_generation or not hub.c.get("discord"):
            continue
        if not await notify(hub.c["discord"], message):
            hub.event("error", "Discord konnte den Alarm nicht empfangen. Webhook prüfen.")
        await asyncio.sleep(2)
