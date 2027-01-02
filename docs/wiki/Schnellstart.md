# Schnellstart und Installation

[Übersicht](Home.md) · 0.2.0

Cloudbuster läuft auf einem Rechner oder Raspberry Pi. Das Handy ist die Fernbedienung. Sobald der Rechner schläft oder das Programm endet, werden keine Regeln mehr ausgewertet. Ein ESP32 erweitert die Bluetooth-Reichweite.

## Ohne Hardware ausprobieren

1. Python 3.12 bis 3.14 installieren. [ZIP von main herunterladen](https://github.com/ottco-dev/grower-cloudbuster/archive/refs/heads/main.zip) und vollständig entpacken.
2. Im entpackten Ordner die passende Startdatei ausführen. Beim ersten Start werden Abhängigkeiten in `.venv` installiert.
3. [Dashboard öffnen](http://localhost:4200) und **Erst mal ansehen** wählen. Das Demo-Zelt verwendet erfundene Werte.
4. Eine Messwertkachel anklicken und den Verlauf öffnen. Nach etwa einer Minute sollten erste Datenpunkte vorliegen. Unter **Einstellungen** lässt sich das Demo-Zelt wieder entfernen.

| System | Start | Falls der Browser geschlossen bleibt |
|---|---|---|
| macOS | Doppelklick auf `start.command` | Im Projektordner `sh start.command` ausführen |
| Linux | `sh start.sh` | Terminal auf Fehlermeldungen prüfen |
| Windows | `start.bat` | Aus der Eingabeaufforderung starten, Python-Launcher prüfen. Noch kein Windows-Praxistest |
| Raspberry Pi | `sh pi/install.sh` | [Pi-Anleitung](https://github.com/ottco-dev/grower-cloudbuster/blob/main/docs/raspberry-pi.md) |

## Erstes echtes Gerät

**Geräte → Gerät hinzufügen** öffnen. Bluetooth am Rechner oder **Über einen ESP32** wählen, alternativ die lokale IP oder ein Herstellerkonto verwenden. Gefundenes Gerät hinzufügen und den Namen prüfen. Die letzte Seite gibt Schreibrechte pro Gerät frei. Für reines Beobachten einfach **Fertig** wählen.

Unter **Einstellungen** kannst du Geräte und Ausgänge umbenennen. Beginne mit einem eindeutigen Namen wie „Zelt links · Abluft“. Beim ersten Schaltversuch den tatsächlichen Ausgang vor Ort kontrollieren.

## Startoptionen

`sh start.sh --port 4210 --no-browser` startet auf einem anderen Port ohne Browserfenster. `--data ./testdaten` trennt ein Testprofil vom Alltag. `--lan` erlaubt Zugriff aus dem Heimnetz. Mit Strg+C im Terminal sauber beenden.

---

[Übersicht](Home.md) · [Weiter zu Geräte und Verbindungswege](Geraete.md)
