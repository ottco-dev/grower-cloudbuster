# Grower-Cloudbuster

Steuert Grow-Geräte verschiedener Hersteller in einer Oberfläche. Per Bluetooth, zu Hause, ohne Konto und ohne Cloud. Für AC-Infinity-Controller mit WLAN und den Vivosun GrowHub gibt es zusätzlich den freiwilligen Weg über das eigene Konto.

- **Einrichtungs-Assistent** im Browser: Weg wählen, Geräte finden, Schalten freigeben
- **Drei Wege:** Bluetooth am PC, ein Raspberry Pi am Zelt, auf dem alles läuft, oder ein ESP32, der Bluetooth über WLAN weiterreicht. Das Bespielen geht direkt im Assistenten
- **Regeln über Marken hinweg:** Uhrzeit, Messwert, Intervall, anderer Ausgang. Mit Probelauf, Höchstlaufzeit und Rampe fürs Licht
- **Verlauf** aller Messwerte, 120 Tage

Stand 0.1.0, früher Test. Regeln laufen nur, solange das Programm läuft.

## Geräte

| Marke | Gerät | Umfang | Stand |
|---|---|---|---|
| Spider Farmer | GGS Leisten AC5, AC10 | Dosen, Lichtkanäle, Fühler | Protokoll an einer AC10 (Firmware 3.14) bestätigt: Lesen. Schalten in Prüfung. Braucht `keys.json`, siehe unten |
| Mars Hydro | Dimmer MH-DIMBOX | Licht 0 bis 100 % | Protokoll am Gerät bestätigt: Lesen und Dimmen |
| AC Infinity | Controller, die [ac-infinity-ble](https://github.com/hunterjm/ac-infinity-ble) kennt (67, 69, 69 Pro, 69 Pro+, AI+ und weitere) | Ports 0 bis 10, Klima | nur mit nachgebauten Daten getestet |
| AC Infinity | 69 Pro, 69 Pro+, AI+, Outlet AI über das eigene Konto | Ports 0 bis 10 oder an/aus, Klima, Zusatzfühler | nur mit nachgebautem Server getestet. Läuft über die Cloud des Herstellers |
| Vivosun | Thermo-Hygrometer THB-1S | Messwerte | nur mit nachgebauten Daten getestet |
| Vivosun | GrowHub E42, E42A, E42A+, AeroStream, AeroFlux, AeroDrain, Steckdosen A10 und A22, über das eigene Konto | Licht, Umluft, Abluft, Befeuchter, Heizung, Entfeuchter, Klima | nur mit nachgebautem Server getestet. Läuft über die Cloud des Herstellers. Der Aufbau bei A10 und A22 ist eine Annahme |

Die Treiber dieses Programms selbst liefen bisher nur gegen nachgebaute Geräte. Auch der ESP32-Weg ist noch nicht mit einem echten ESP32 geprüft.

## Start

Nötig ist Python 3.12, 3.13 oder 3.14.

Herunterladen: oben auf **Code** und **Download ZIP**, dann entpacken. Oder:

```sh
git clone https://github.com/ottco-dev/grower-cloudbuster.git
```

- **Mac:** `start.command` doppelklicken
- **Linux:** `./start.sh`
- **Windows:** `start.bat` doppelklicken (noch nicht auf Windows getestet)

Der Browser öffnet <http://localhost:4200>. Fürs Handy im Heimnetz mit `--lan` starten, dann steht der Zugangscode im Fenster. Die Verbindung im Heimnetz ist nicht verschlüsselt, also nicht ins Internet freigeben.

## Raspberry Pi

Der Pi steht beim Zelt und lässt das ganze Programm selbst laufen, auch wenn der PC aus ist. Programmordner auf den Pi kopieren, dann dort:

```sh
sh pi/install.sh
```

Am Ende stehen Adresse und Zugangscode da. Ausführlich in [docs/raspberry-pi.md](docs/raspberry-pi.md).

## Konto bei AC Infinity oder Vivosun

Beim ersten Start nach dem Update zieht der bisherige Ordner `~/.grower-cloudbuster` mit Einstellungen, Schlüsseln und Verlauf nach `~/.config/.grower-cloudbuster` um. Existiert das Ziel schon, verwendet Cloudbuster es und lässt den alten Ordner unverändert. Mit `--data` bleibt der eigene Pfad erhalten. Auf dem Raspberry Pi bitte für das Update erneut `sh pi/install.sh` ausführen.

Freiwillig und nur nötig, wenn das Gerät kein Bluetooth anbietet. E-Mail, Passwort und bei Vivosun die Sitzungstokens liegen in `~/.config/.grower-cloudbuster/config.json`, nur für den eigenen Benutzer lesbar, aber nicht verschlüsselt. Sie gehen nur an den jeweiligen Hersteller. Wer die Oberfläche über das Heimnetz öffnet, schickt das Passwort unverschlüsselt an das Programm, sicherer ist die Einrichtung am selben Rechner. Konto entfernen löscht die Zugangsdaten.

Vivosun nimmt nur Anfragen an, die so verpackt sind wie die der eigenen App. Das Programm bildet diese Verpackung nach, einen geheimen Schlüssel enthält es nicht. Vivosun sieht das nicht vor und kann es jederzeit abstellen. Geschaltet wird nur im Handbetrieb des Geräts, und ein Befehl gilt erst, wenn das Gerät ihn bestätigt.

## ESP32

Es gehen ESP32, S3, C3 und C6, kein ESP8266. Der Assistent spielt die offizielle Firmware [ESPHome Bluetooth Proxy](https://github.com/esphome/bluetooth-proxies) auf und prüft ihre Prüfsumme. Dafür braucht es Chrome oder Edge am selben Rechner. Das WLAN-Passwort geht direkt auf den ESP32.

Wichtig: Die Standard-Firmware hat keinen Schlüssel. Jeder im selben WLAN könnte den ESP32 benutzen. Wer das nicht will, vergibt in ESPHome einen API-Schlüssel und trägt ihn im Assistenten ein.

## keys.json für Spider Farmer

Die Leisten verschlüsseln Bluetooth mit einem Schlüssel je Modell. Er wird hier nicht mitgeliefert. Ablage in `~/.config/.grower-cloudbuster/keys.json`:

```json
{"ggs": {"1003": ["Schlüssel, 16 Zeichen", "IV, 16 Zeichen"]}}
```

1002 ist die AC5, 1003 die AC10. Danach neu starten.

## Sicherheit

- Neue Geräte sind nur lesbar. Schalten wird pro Gerät freigegeben und vom Programm geprüft, nicht nur im Browser
- Geschrieben werden nur Ausgänge. WLAN, Firmware und Konto der Geräte sind nicht erreichbar
- Läuft ein Ausgang nach der Automatik des Geräts, greifen Regeln nicht ein
- Fehlt ein Messwert, gilt die Bedingung als nicht erfüllt
- Heizungen und Pumpen trotzdem nie ohne eigene Sicherung betreiben

## Neuer Hersteller

Eine Klasse in `cloudbuster/drivers/` mit `match()`, `session()` und `set()`, dann in `drivers/__init__.py` eintragen. `vivosun.py` ist das kürzeste Beispiel.

```sh
.venv/bin/python -m unittest discover -s tests
```

## Herkunft

Protokolle und Bausteine: [spider_farmer_bridge](https://github.com/cobragt2000/spider_farmer_bridge), [ac-infinity-ble](https://github.com/hunterjm/ac-infinity-ble), [vivosun-thermo](https://github.com/sormy/vivosun-thermo), [homeassistant-acinfinity](https://github.com/dalinicus/homeassistant-acinfinity), [homeassistant-vivosun-growhub](https://github.com/lientry/homeassistant-vivosun-growhub), [GrowDeck](https://github.com/flippowitch/GrowDeck) (alle MIT), [ESP Web Tools](https://github.com/esphome/esp-web-tools) (Apache 2.0), Schriften Unbounded und Spline Sans Mono (OFL 1.1). Lizenzen in `licenses/`. Marken gehören ihren Inhabern, dieses Projekt hat mit den Herstellern nichts zu tun.
