"""Private HTTPS-Freigabe auf einem eigenen Port. Keine Änderungen an anderen Diensten."""
import asyncio
import json
import re
import shutil
import sys
from pathlib import Path

PORT = 9443


async def cli(*args):
    exe = shutil.which("tailscale")
    if not exe and sys.platform == "darwin":
        exe = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    if not exe or not Path(exe).is_file():
        raise ConnectionError("Bitte Tailscale auf dem Cloudbuster-Rechner installieren und anmelden.")
    try:
        proc = await asyncio.create_subprocess_exec(exe, *args, stdin=asyncio.subprocess.DEVNULL,
                                                   stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), 12)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode == 0:
            return (json.loads(stdout) or {}) if "--json" in args else None
    except (OSError, TimeoutError, ValueError):
        pass
    raise ConnectionError("Tailscale nicht erreichbar. Anmeldung, HTTPS und Serve-Berechtigung prüfen.")


async def configure(store, port, action):
    if action not in ("status", "enable", "disable"):
        raise ValueError("Unbekannte Tailscale-Aktion")
    node = await cli("status", "--json")
    dns = (node.get("Self") or {}).get("DNSName", "").rstrip(".")
    if node.get("BackendState") != "Running" or not re.fullmatch(r"[a-zA-Z0-9.-]+", dns):
        raise ConnectionError("Bitte Tailscale verbinden und MagicDNS aktivieren.")
    endpoint = f"{dns}:{PORT}"
    target = f"http://127.0.0.1:{port}"
    config = await cli("serve", "status", "--json")
    routes = {k: v for k, v in (config.get("Web") or {}).items() if k.endswith(f":{PORT}")}
    tcp = (config.get("TCP") or {}).get(str(PORT))
    public = any(v and k.endswith(f":{PORT}") for k, v in (config.get("AllowFunnel") or {}).items())
    own = (store.config.get("tailscale") == [endpoint, target] and tcp == {"HTTPS": True}
           and routes == {endpoint: {"Handlers": {"/": {"Proxy": target}}}} and not public)
    if not own and (routes or tcp or public):
        raise ValueError(f"Tailscale-Port {PORT} ist bereits belegt. Bestehende Dienste bleiben unverändert.")
    if action == "enable" and not own:
        await cli("serve", "--bg", f"--https={PORT}", target)
        store.config["tailscale"] = [endpoint, target]
        store.save()
    elif action == "disable" and own:
        await cli("serve", f"--https={PORT}", "off")
        store.config.pop("tailscale", None)
        store.save()
    if action != "status":
        result = await configure(store, port, "status")
        if result["active"] != (action == "enable"):
            raise ConnectionError("Tailscale hat die Änderung nicht bestätigt")
        return result
    return {"active": own, "url": f"https://{endpoint}/" if own else ""}
