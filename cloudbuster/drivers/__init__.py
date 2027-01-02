"""Alle Treiber. Ein neuer Hersteller braucht eine Klasse mit match(), session() und set()."""
from .acinfinity import AcInfinity
from .acinfinity_account import Account as AcInfinityCloud
from .acinfinity_account import AcInfinityAccount
from .base import METRICS, Driver
from .demo import Demo
from .dimbox import Dimbox
from .ggs import Ggs
from .govee import Govee
from .network import Shelly, Tasmota
from .vivosun import Vivosun
from .vivosun_account import Account as VivosunCloud
from .vivosun_account import VivosunAccount

DRIVERS: dict[str, type[Driver]] = {d.id: d for d in (Ggs, Dimbox, AcInfinity, AcInfinityAccount, Vivosun, VivosunAccount, Govee, Shelly, Tasmota, Demo)}
ACCOUNTS = {"acinfinity": AcInfinityCloud, "vivosun": VivosunCloud}


def recognize(name: str, maker: dict) -> dict | None:
    for d in DRIVERS.values():
        if found := d.match(name, maker):
            return {"driver": d.id, "brand": d.brand, "proof": d.proof, "blocked": None, "readonly": False, **found}
    if name.startswith(("MH-", "Mars", "VIVOSUN", "GrowHub", "VS-", "AC Infinity", "ACI-")):
        return {"driver": None, "brand": "unbekannt", "model": name, "hw": "", "proof": "", "readonly": True, "blocked": "Sieht nach einem Grow-Gerät aus, dafür gibt es hier noch keinen Treiber"}
    return None


__all__ = ["ACCOUNTS", "DRIVERS", "METRICS", "Driver", "recognize"]
