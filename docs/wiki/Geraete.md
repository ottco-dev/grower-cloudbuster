# Geräte und Verbindungswege

[Übersicht](Home.md) · 0.2.0

| Modell | Verbindung | Im Dashboard | Teststand |
|---|---|---|---|
| Spider Farmer AC5 / AC10 | BLE, eigener Modellschlüssel | Steckdosen, Lichtkanäle, Sensoren | AC10-Vorprojekt und Testleiste |
| Mars Hydro MH-DIMBOX | BLE | Licht 0–100 % | Protokoll am Dimmer bestätigt |
| Govee H5075 / H5072 | BLE | Temperatur, Feuchte, VPD, Batterie | Beispieltelegramme |
| Vivosun THB-1S | BLE | Klima | Testdaten |
| AC Infinity 67, 69 und kompatible Varianten | BLE | Klima und unterstützte Ports | simuliert |
| AC Infinity 69 Pro, 69 Pro+, AI+, Outlet AI | Herstellerkonto | Klima, Zusatzfühler, Ausgänge | Testserver |
| Vivosun GrowHub und Zubehör | Herstellerkonto | Messwerte und erkannte Ausgänge | Testserver, Modellunterschiede möglich |
| Shelly Gen1 und RPC-Switch | lokale IPv4 | Relais, ggf. Leistung | simuliert |
| Tasmota | lokale IPv4 | POWER-Kanäle, ggf. Leistung und Klima | simuliert |

## Shelly und Tasmota

Im Router die lokale IPv4 ermitteln und möglichst reservieren. **Gerät hinzufügen → Shelly oder Tasmota** öffnen. Firmware auswählen, Adresse ohne Protokoll oder Port eintragen und **Prüfen und hinzufügen** wählen. Der Host fragt etwa alle zehn Sekunden ab. Vor dem Schalten prüft er die Gerätekennung. Nach dem Befehl liest er den Status erneut.

Unterstützt sind private IPv4-Adressen und HTTP-Port 80 ohne Gerätepasswort. Vorhandenen Passwortschutz beibehalten. Eine Meldung über eine fremde Gerätekennung bedeutet, dass zuerst die IP-Zuordnung im Router geprüft werden sollte. Watt bezeichnet die momentane Leistung. Der Wert ist keine Verbrauchsabrechnung in kWh.

## Bluetooth und Herstellerkonten

Bei AC Infinity möglichst zuerst die lokale Verbindung prüfen. Nur einen Weg je Gerät einrichten, damit zwei Instanzen nicht gegeneinander schalten. Govee und THB-1S melden Messwerte. Für einen Sensor erscheint deshalb kein eigener Schaltknopf. Seine Werte lassen sich als Bedingung für ein anderes Gerät verwenden.

Ein externer Mars-Hydro-Dimmer ist ein eigenes Gerät. In Lichtregeln den zugehörigen Ausgang auswählen. Bei 0 % merkt sich der Treiber die letzte Stufe für das Ausschaltkommando.

---

[Übersicht](Home.md) · [Weiter zu Spider Farmer AC10 und AC5](AC10.md)
