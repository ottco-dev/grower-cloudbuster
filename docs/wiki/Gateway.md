# Raspberry Pi, ESP32 und WT32-ETH01

[Übersicht](Home.md) · 0.2.0

## Welche Hardware übernimmt welche Aufgabe?

```text
Govee / AC10 ── Bluetooth ── ESP32 ── LAN oder WLAN ──┐
Shelly / Tasmota ─────────────── lokales HTTP ──────┤
                                                    Pi oder PC ── Browser
Vivosun GrowHub ── Herstellerdienst ── HTTP / MQTT ──┘
```

Der Pi oder PC führt Regeln aus und speichert den Verlauf. Ein ESP32 ist optional. Er reicht Bluetooth an diesen Host weiter. Bei einem Pi direkt am Zelt kann dessen eigener Adapter ausreichen.

## Raspberry Pi als dauerhafter Host

Raspberry Pi OS mit 64 Bit verwenden. Im kopierten Projektordner als normaler Benutzer `sh pi/install.sh` ausführen. Adresse und Zugangscode am Ende aufbewahren. Mit `systemctl status grower-cloudbuster` den Dienst prüfen. Bei Problemen zeigt `journalctl -u grower-cloudbuster -n 50 --no-pager` die letzten Einträge. Vor Weitergabe private Daten entfernen. [Ausführliche Pi-Anleitung](https://github.com/ottco-dev/grower-cloudbuster/blob/main/docs/raspberry-pi.md)

## WLAN-Proxy

Unter **Über einen ESP32** ein unterstütztes Board mit Datenkabel an den Rechner anschließen. Für die Browserinstallation Chrome oder Edge am Host verwenden. Das richtige Board und den seriellen Anschluss prüfen. Nach Einrichtung mit dem 2,4-GHz-WLAN verbinden. **Im Heimnetz suchen** oder die IP von Hand eintragen. Bei verschlüsselter ESPHome-API den Schlüssel eingeben.

## WT32-ETH01 über Ethernet

Den [Bauplan](https://github.com/ottco-dev/grower-cloudbuster/blob/main/docs/Grow-Gateway-Bauplan.html) herunterladen und lokal öffnen. Das 3D-Gehäuse dort gehört zur Waveshare-Variante. Für den WT32 das [eigene YAML-Profil](https://github.com/ottco-dev/grower-cloudbuster/blob/main/cloudbuster/web/profiles/grow-wt32.yaml) verwenden. Der generische WLAN-Installer passt nicht.

1. In `secrets.yaml` neben dem Profil einen eigenen `api_key` eintragen. Einen zufälligen Wert erzeugt `openssl rand -base64 32`.
2. Mit `esphome config grow-wt32.yaml` prüfen. Für USB-UART und IO0 die Anschlussfolge im Bauplan beachten.
3. Nach dem Flashen den normalen Startmodus herstellen und Ethernet anschließen. DHCP-Adresse im Router prüfen.
4. In Cloudbuster direkt zum Verbinden gehen. TCP 6053 muss vom Host aus erreichbar sein. Zuerst ein Thermometer testen.

Das Profil wurde mit ESPHome 2026.12.3 validiert. Hardwarebetrieb, Firmware-Build und Langzeittest stehen aus.

---

[Übersicht](Home.md) · [Weiter zu Regeln und Handbetrieb](Regeln.md)
