![Grower-Cloudbuster – Digitale Unabhängigkeit für deinen Grow](docs/cloudbuster-banner.svg)

<p align="center">
  <a href="docs/wiki/Home.md">Wiki</a> ·
  <a href="#start">Installation</a> ·
  <a href="#geräte">Geräte</a> ·
  <a href="#grow-gateway">Board-Pläne</a> ·
  <a href="#sicherheit">Sicherheit</a> ·
  <a href="#gerätewunsch">Gerät vorschlagen</a>
</p>

## Dein Grow gehört dir

Was passiert mit deinem Licht und deiner Lüftung, wenn der Hersteller seine Cloud abschaltet? Mit **Grower-Cloudbuster** wollen wir dir die Kontrolle über deine Geräte erhalten. Du verbindest kompatible Geräte verschiedener Marken per Bluetooth oder Heimnetz und steuerst sie gemeinsam im Browser. Für diese lokalen Verbindungen brauchst du weder Internet noch ein Herstellerkonto.

Der Einrichtungsassistent hilft dir, Geräte zu finden und das Schalten freizugeben. Regeln können auf Uhrzeiten, Intervalle, Messwerte und andere Ausgänge reagieren. Du kannst eine Höchstlaufzeit festlegen und das Licht stufenweise hochfahren.

**Beispiel für eine Regel**

Meldet ein Govee-Sensor zu hohe Luftfeuchtigkeit, kann eine Regel über ein Shelly-Relais den Lüfter einschalten. Im Probelauf siehst du zuerst, wann die Regel auslösen würde. Im lokalen Verlauf kannst du die Messwerte der letzten 120 Tage vergleichen.

> [!IMPORTANT]
> **Version 0.2.0 ist in der frühen Testphase.** Regeln laufen nur, solange Cloudbuster läuft. Viele Geräte wurden bislang simuliert. Den genauen Teststand findest du in der [Geräteliste](#geräte).

Für einige AC-Infinity-Controller mit WLAN und den Vivosun GrowHub gibt es zusätzlich einen Weg über das eigene Herstellerkonto. [Diese Verbindungen](#konto-bei-ac-infinity-oder-vivosun) sind von der jeweiligen Cloud abhängig.

## Grow-Gateway

Unser Ziel ist ein kleines Board direkt am Zelt. Heute läuft die Steuerung auf einem Rechner oder Raspberry Pi. So wollen wir Schritt für Schritt zum eigenständigen Gateway kommen.

| Schritt | Was wir vorhaben | Stand |
| --- | --- | --- |
| Funkreichweite prüfen | Mit einem Pi Zero W am geplanten Standort die Messwerte eines Bluetooth-Thermometers empfangen. | Erster Praxistest geplant |
| Bluetooth über LAN | Ein ESP32 reicht die Funkverbindung per Netzwerkkabel an Cloudbuster weiter. Der Rechner führt die Regeln aus. | LAN-Profil für den WT32-ETH01 validiert, Hardwaretest offen |
| Eigenständiges Board | Treiber, Zeitpläne, Weboberfläche und MQTT direkt auf dem ESP32 ausführen. | Geplant, Firmware noch nicht entwickelt |

Für die einfache Variante ist der **WT32-ETH01** ohne Display vorgesehen. Beim **Waveshare ESP32-S3-ETH** planen wir ein Display für Status und QR-Code zur Einrichtung per Handy. Der Gehäuseentwurf für diese Variante ist noch nicht gedruckt oder montiert.

[3D-Bauplan](docs/Grow-Gateway-Bauplan.html) · [LAN-Profil](cloudbuster/web/profiles/grow-wt32.yaml) · [ESP32 einrichten](#esp32)

Für die interaktive Ansicht den HTML-Bauplan herunterladen und im Browser öffnen.

## Gerätewunsch

[Schlage ein Gerät auf GitHub vor](https://github.com/ottco-dev/grower-cloudbuster/issues/new?title=Ger%C3%A4tewunsch%3A%20). Nenne Hersteller, genaue Modellbezeichnung und die Funktion, die du lokal nutzen möchtest. Falls bekannt, ergänze die Verbindungsart und ob du beim Testen helfen kannst. Lass Zugangsdaten, Geräteschlüssel und Seriennummern weg.

## Diagnose und Wartung ab 0.2.0

- Unter **Diagnose** stehen Geräte- und Bluetooth-Status sowie bei Vivosun die MQTT-Verbindung, letzte HTTP-Anfrage und verbleibende Sperrzeit. Der Zähler umfasst die letzten 60 Minuten seit Programmstart oder erneuter Einrichtung einschließlich AWS. Der JSON-Bericht spart Gerätenamen, Adressen, freie Fehlertexte, Sensorwerte und Anmeldedaten aus.
- **Auf GitHub prüfen** liest auf Klick die Versionsnummer aus dem Hauptbranch. Es werden keine Updates installiert.
- Unter **Einstellungen** lassen sich Regeln, Geräte- und Ausgangsnamen sichern. Vor Änderungen daran speichert Cloudbuster automatisch den letzten Stand. Die zehn neuesten Dateien liegen als `settings-<Zeitstempel>.json` im Datenordner. Die Sicherungen enthalten weder Konten noch Verlauf. Zur Wiederherstellung dieselben Geräte verbinden, Messwerte abwarten und Regeln auf Probelauf stellen. Aktuelle Schaltfreigaben bleiben erhalten.
- **Discord** ist aus, bis du einen Webhook hinterlegst. Der Webhook liegt wie ein Passwort unverschlüsselt in der lokalen Konfiguration. Aktive Alarmregeln senden ihren Namen beim Übergang in den Alarmzustand, auch im Probelauf. Erwähnungen sind gesperrt. Fehlgeschlagene Meldungen stehen im lokalen Protokoll und werden nicht erneut gesendet. Webhook bei Bedarf im Discord-Kanal widerrufen.
- Updateprüfung, Sicherungsverwaltung und Discord-Konfiguration erfolgen am Host über localhost. Bei einem Pi geht das auch per SSH-Tunnel wie im Abschnitt Tailscale beschrieben.

## Geräte

| Marke | Gerät | Umfang | Stand |
|---|---|---|---|
| Shelly | Gen1-Relais und RPC-Switch | Schalten, Leistung in Watt sofern verfügbar | simuliert |
| Tasmota | POWER und nummerierte POWER-Kanäle | Schalten, Leistung, Temperatur in °C und Feuchte je nach Sensor | simuliert |
| Govee | H5075 und H5072 mit passendem BLE-Telegramm | Temperatur, Feuchte, VPD, Batterie | Beispieltelegramme |
| Spider Farmer | GGS Leisten AC5, AC10 | Dosen, Lichtkanäle, Fühler | AC10-Projekt: Lesen und Übernahme von Steckdose 1 am Gerät bestätigt. Cloudbuster mit Testleiste geprüft. Braucht `keys.json`, siehe unten |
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

## Automatik der AC10 übernehmen und zurückgeben

Nach der Schaltfreigabe erscheint bei Ausgängen mit aktiver Leistenautomatik **Übernehmen**. Cloudbuster sichert den vollständigen Einstellungsblock dieses Ausgangs in der lokalen config.json und übernimmt den aktuellen Schaltzustand oder die Dimmstufe. Danach sind Handbetrieb und Cloudbuster-Regeln möglich. Eine aktive Leistenautomatik lässt sich nicht durch normales Schalten überschreiben.

**An Leiste zurückgeben** stellt den gespeicherten Block wieder her. Der Zeitplan kann sofort schalten. Cloudbuster prüft die Einstellungen durch erneutes Auslesen. Bei Abweichungen bleibt die Sicherung erhalten. Vor Entfernen der Leiste zuerst alle übernommenen Ausgänge zurückgeben. Die Sicherung ist an das eingerichtete Gerät gebunden und gehört nicht zu den Regelbackups.

Einen separaten Mars-Hydro-Dimmer als eigenes Gerät einrichten und für Lichtregeln dessen Ausgang wählen.

## Konto bei AC Infinity oder Vivosun

Beim ersten Start nach dem Update zieht der bisherige Ordner `~/.grower-cloudbuster` mit Einstellungen, Schlüsseln und Verlauf nach `~/.config/.grower-cloudbuster` um. Existiert das Ziel schon, verwendet Cloudbuster es und lässt den alten Ordner unverändert. Mit `--data` bleibt der eigene Pfad erhalten. Auf dem Raspberry Pi bitte für das Update erneut `sh pi/install.sh` ausführen.

Freiwillig und nur nötig, wenn das Gerät kein Bluetooth anbietet. E-Mail, Passwort und bei Vivosun die Sitzungstokens liegen in `~/.config/.grower-cloudbuster/config.json`, nur für den eigenen Benutzer lesbar, aber nicht verschlüsselt. Sie gehen nur an den jeweiligen Hersteller. Wer die Oberfläche über das Heimnetz öffnet, schickt das Passwort unverschlüsselt an das Programm, sicherer ist die Einrichtung am selben Rechner. Konto entfernen löscht die Zugangsdaten.

Vivosun nimmt nur Anfragen an, die so verpackt sind wie die der eigenen App. Das Programm bildet diese Verpackung nach, einen geheimen Schlüssel enthält es nicht. Vivosun sieht das nicht vor und kann es jederzeit abstellen. Geschaltet wird nur im Handbetrieb des Geräts, und ein Befehl gilt erst, wenn das Gerät ihn bestätigt.

## Shelly und Tasmota

Unter „Gerät hinzufügen“ → „Shelly oder Tasmota“ die lokale IPv4 eintragen. Im Router am besten reservieren. Cloudbuster prüft die Gerätekennung vor dem Schalten und fragt den Zustand anschließend erneut ab. Die Freigabe ist anfangs aus. Nur HTTP auf Port 80 im vertrauenswürdigen Heimnetz ohne Gerätepasswort wird unterstützt. Vorhandenen Passwortschutz beibehalten.

## Tailscale

Am Host über localhost unter Einstellungen → Tailscale den Status prüfen. Die Tailscale-CLI braucht eine aktive Verbindung, MagicDNS, HTTPS und die Berechtigung für [Serve](https://tailscale.com/docs/reference/tailscale-cli/serve). Auf einem Pi ist die lokale Ansicht auch über einen SSH-Tunnel erreichbar, etwa mit `ssh -L 4210:127.0.0.1:4200 grow@zelt.local` und danach `http://localhost:4210`.

Nach Bestätigung leitet Serve HTTPS-Port 9443 im Tailnet zum lokalen Cloudbuster-Port weiter. Auf dem Handy die angezeigte Adresse öffnen und den Zugangscode aus dem Terminal verwenden. Die Freigabe bleibt nach Programmende aktiv. Vor Portwechsel, anderweitiger Portnutzung oder Deinstallation in den Einstellungen beenden. Fremde Dienste auf 9443 blockieren die Einrichtung.

## ESP32

Govee über die Bluetooth-Suche direkt oder über einen Proxy hinzufügen. Die Sensoren senden nur Messwerte.

Für den WT32-ETH01 den [HTML-Bauplan](docs/Grow-Gateway-Bauplan.html) und das [LAN-Profil](cloudbuster/web/profiles/grow-wt32.yaml) verwenden. Der WLAN-Installer ist dafür ungeeignet. In secrets.yaml einen eigenen api_key mit 32 zufälligen Bytes in Base64 eintragen. ESPHome 2026.12.3 hat das Profil validiert. Erstinstallation über USB-UART, anschließend per LAN und API-Schlüssel im Assistenten verbinden.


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
