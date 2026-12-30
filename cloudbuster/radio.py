"""Der Funkweg: Bluetooth am PC oder über ESP32 mit der ESPHome-Firmware „Bluetooth Proxy“.

Die Treiber merken davon nichts. Beim ESP32-Weg ersetzt habluetooth die Klassen in bleak, deshalb greifen alle
erst im Moment der Benutzung auf bleak.BleakClient und bleak.BleakScanner zu.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import subprocess
import sys
import time

import bleak

log = logging.getLogger("cloudbuster.radio")
FRESH = 60.0


def explain(e: BaseException) -> str:
    """Verständlicher Text zu einem Bluetooth-Fehler."""
    text = str(e) or type(e).__name__
    low = text.lower()
    if "denied" in low or "not authorized" in low or "unauthorized" in low:
        return "Bluetooth ist für dieses Programm gesperrt. Mac: Systemeinstellungen, Datenschutz & Sicherheit, Bluetooth, dort das Terminal erlauben."
    if "powered" in low or "turned off" in low or "not ready" in low:
        return "Bluetooth ist ausgeschaltet."
    if "no bluetooth adapter" in low or "adapter" in low and "not found" in low:
        return "Dieser Rechner hat kein Bluetooth. Nimm einen USB-Bluetooth-Stick oder den ESP32."
    if "org.bluez" in low and "was not provided" in low or "no such file" in low:
        return "Der Bluetooth-Dienst fehlt. Linux: Paket bluez installieren und den Dienst bluetooth starten."
    if "inprogress" in low or "in progress" in low:
        return "Bluetooth ist gerade beschäftigt, neuer Versuch folgt."
    return text


class Radio:
    def __init__(self) -> None:
        self.mode = "off"                       # off, pc, esp
        self.error: str | None = None
        self.seen: dict = {}                    # Adresse -> (Gerät, Werbung, Zeit)
        self.listeners: list = []
        self.scanner = None
        self.lock = asyncio.Lock()
        self.proxies: list = []
        self._managers: list = []
        self._tasks: list = []

    # ── Start und Ende ─────────────────────────────────────────
    async def start(self, mode: str, proxies: list | None = None) -> None:
        await self.stop()
        self.mode, self.error, self.proxies = mode, None, proxies or []
        if mode == "esp":
            await self._start_esp()
        if mode != "off":
            await self._scan()

    async def _start_esp(self) -> None:
        import habluetooth
        from bleak_esphome import APIConnectionManager
        from habluetooth.usage import install_multiple_bleak_catcher
        try:
            habluetooth.get_manager()
        except RuntimeError:
            class Manager(habluetooth.BluetoothManager):
                def _discover_service_info(self, service_info) -> None:
                    """Hier nicht gebraucht, die Suche läuft über bleak."""
            await Manager().async_setup()
        install_multiple_bleak_catcher()
        for p in self.proxies:
            m = APIConnectionManager({"address": p["address"], "noise_psk": p.get("key") or None})
            self._managers.append(m)
            self._tasks.append(asyncio.create_task(self._quiet(m)))

    @staticmethod
    async def _quiet(manager) -> None:
        try:
            await manager.start()
        except Exception as e:  # noqa: BLE001 - ESPHome versucht es selbst weiter
            log.info("ESP32: %s", e)

    async def stop(self) -> None:
        if self.scanner:
            with contextlib.suppress(Exception):
                await self.scanner.stop()
            self.scanner = None
        for m in self._managers:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(m.stop(), 5)
        for t in self._tasks:
            t.cancel()
        self._managers, self._tasks, self.seen = [], [], {}
        if self.mode == "esp":
            from habluetooth.usage import uninstall_multiple_bleak_catcher
            uninstall_multiple_bleak_catcher()
        self.mode = "off"

    async def _scan(self) -> None:
        try:
            self.scanner = bleak.BleakScanner(self._heard)
            await self.scanner.start()
            self.error = None
        except Exception as e:  # noqa: BLE001 - jede Plattform meldet andere Fehler
            self.scanner, self.error = None, explain(e)

    def _heard(self, device, adv) -> None:
        self.seen[device.address] = (device, adv, time.monotonic())
        for f in list(self.listeners):
            try:
                f(device, adv)
            except Exception:  # noqa: BLE001 - fremde Funkdaten dürfen nichts anhalten
                log.debug("Werbung nicht lesbar", exc_info=True)

    # ── für die Treiber ────────────────────────────────────────
    @contextlib.asynccontextmanager
    async def quiet(self):
        """Ein Verbindungsaufbau zur Zeit, ohne laufende Suche. Viele Adapter können beides nicht zugleich."""
        async with self.lock:
            if self.scanner:
                with contextlib.suppress(Exception):
                    await self.scanner.stop()
                self.scanner = None
            try:
                yield
            finally:
                if self.mode != "off":
                    await self._scan()

    async def find(self, wanted, limit: float = 30):
        """Wartet auf ein Gerät, für das wanted(Gerät, Werbung) gilt."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if self.scanner is None and not self.lock.locked() and self.mode != "off":
                await self._scan()
            for device, adv, t in list(self.seen.values()):
                if time.monotonic() - t < FRESH and wanted(device, adv):
                    return device, adv
            if self.error:
                raise ConnectionError(self.error)
            await asyncio.sleep(0.5)
        raise ConnectionError("Nicht in Reichweite, oder die Hersteller-App ist gerade damit verbunden")

    @contextlib.asynccontextmanager
    async def connect(self, device, on_gone=None):
        client = bleak.BleakClient(device, disconnected_callback=(lambda _c: on_gone()) if on_gone else None, timeout=30)
        try:
            async with self.quiet():
                await client.connect()
            self.seen.pop(device.address, None)
            yield client
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.disconnect(), 10)

    async def free(self, *names: str) -> None:
        """Linux: trennt eine liegen gebliebene Verbindung. Solange sie besteht, ist das Gerät unsichtbar."""
        tool = shutil.which("bluetoothctl")
        if self.mode != "pc" or not tool or not sys.platform.startswith("linux"):
            return

        def ask(*args: str) -> str:
            return subprocess.run([tool, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10).stdout

        def work() -> None:
            for line in ask("devices").splitlines():
                parts = line.split(" ", 2)
                if len(parts) == 3 and parts[0] == "Device" and parts[2].startswith(names) and "Connected: yes" in ask("info", parts[1]):
                    ask("disconnect", parts[1])
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            await asyncio.to_thread(work)

    def status(self) -> dict:
        online = 0
        if self.mode == "esp":
            online = sum(getattr(m, "_unregister_scanner", None) is not None for m in self._managers)
        error = self.error
        if self.mode == "esp" and not online:
            error = "Der ESP32 antwortet nicht. Hat er Strom und ist er im selben WLAN?"
        return {"mode": self.mode, "error": error, "scanning": self.scanner is not None, "online": online, "proxies": [{"address": p["address"], "name": p.get("name", "")} for p in self.proxies]}


async def esp_search(seconds: float = 4) -> list[dict]:
    """ESPHome-Geräte im Heimnetz."""
    from zeroconf import ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
    kind, names = "_esphomelib._tcp.local.", set()

    def changed(zeroconf, service_type, name, state_change) -> None:
        if state_change is ServiceStateChange.Added:
            names.add(name)
    zc = AsyncZeroconf()
    try:
        browser = AsyncServiceBrowser(zc.zeroconf, [kind], handlers=[changed])
        await asyncio.sleep(seconds)
        await browser.async_cancel()
        out = []
        for name in sorted(names)[:30]:
            info = AsyncServiceInfo(kind, name)
            if await info.async_request(zc.zeroconf, 1500) and info.parsed_addresses():
                text = {k.decode(errors="replace"): (v or b"").decode(errors="replace") for k, v in info.properties.items()}
                out.append({"address": info.parsed_addresses()[0], "name": text.get("friendly_name") or name.removesuffix("." + kind), "locked": "api_encryption" in text})
        return out
    finally:
        await zc.async_close()


async def esp_test(address: str, key: str = "") -> dict:
    """Verbindet sich einmal und prüft, ob der ESP32 Bluetooth weiterreichen kann."""
    from aioesphomeapi import APIClient, APIConnectionError, InvalidEncryptionKeyAPIError, RequiresEncryptionAPIError
    client = APIClient(address=address, port=6053, password=None, noise_psk=key or None)
    try:
        await asyncio.wait_for(client.connect(login=True), 12)
        info = await client.device_info()
        flags = info.bluetooth_proxy_feature_flags_compat(client.api_version)
        if not flags & 2:
            raise ValueError("Der ESP32 antwortet, kann aber keine Bluetooth-Verbindungen aufbauen. Bitte die Firmware „Bluetooth Proxy“ aufspielen.")
        return {"name": info.friendly_name or info.name, "version": info.esphome_version}
    except (RequiresEncryptionAPIError, InvalidEncryptionKeyAPIError):
        raise ValueError("Dieser ESP32 braucht seinen Schlüssel (API-Key), oder der Schlüssel stimmt nicht.") from None
    except (APIConnectionError, TimeoutError, OSError):
        raise ValueError("Unter dieser Adresse antwortet kein ESP32.") from None
    finally:
        with contextlib.suppress(Exception):
            await client.disconnect(force=True)
