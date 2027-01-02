# Architektur und Mitarbeit

[Übersicht](Home.md) · 0.2.0

## Vom Messwert zum Browser

| Modul | Aufgabe |
|---|---|
| `cloudbuster/__main__.py` | Startoptionen, Datenordner und Webserver |
| `server.py` | HTTP, Zugriffskontrolle, WebSocket und statische Dateien |
| `hub.py` | Gerätelebenszyklus, Freigaben, Schaltaufträge und Ereignisse |
| `radio.py` und `drivers/` | Lokales BLE, ESPHome-Proxy und Herstellerprotokolle |
| `rules.py` | Bedingungen, Prioritäten, Handbetrieb und Wiederholungen |
| `store.py` | JSON-Konfiguration, Sicherungen und SQLite |
| `services.py` und `tailscale.py` | Updateprüfung, Discord und privater Fernzugriff |
| `web/app.js` | Einrichtung, Dashboard, Regeln und Diagnose |

Der Browser empfängt den Zustand über `/api/ws`. `/api/state` liefert eine Momentaufnahme. `/api/history` erhält Quelle und Stunden. Schreibbefehle laufen über `POST /api/command` mit JSON und Origin-Prüfung. Das sind interne Schnittstellen, die sich mit dem Programm ändern können.

## Lokal testen

Nach dem ersten Start im Projektordner ausführen.

```sh
.venv/bin/python -m unittest discover -s tests
node --check cloudbuster/web/app.js
```

Unter Windows für Python `.venv\Scripts\python.exe` verwenden. Node wird nur für die optionale JavaScript-Prüfung benötigt. Die Tests verwenden lokale Testserver und nachgebildete Geräte. Eine erfolgreiche Suite ersetzt keinen Hardwaretest.

## Treiber ergänzen

1. Eine Klasse in [drivers](https://github.com/ottco-dev/grower-cloudbuster/tree/main/cloudbuster/drivers) anlegen. Eindeutige ID, Marke, Name und tatsächlichen Teststand angeben.
2. Für BLE die Erkennung über `match` implementieren. In `session` gültige Messwerte und Ausgänge veröffentlichen. `fresh()` nur für aktuelle Daten aufrufen.
3. Schreibbare Geräte brauchen `set`, Wertebereichsprüfung, Modusschutz und eine Bestätigung am Istwert. Für reine Sensoren die Schreibsperre beibehalten.
4. Treiber registrieren. Bei IP- oder Kontogeräten auch Einrichtung und Hub ergänzen. Tests für ungültige Antworten, Verbindungsverlust und gesperrte Schreibzugriffe hinzufügen.
5. Keine echten Schlüssel, Konten oder Mitschnitte mit personenbezogenen Daten einchecken. Hinweise zu Drittsoftware stehen in [licenses](https://github.com/ottco-dev/grower-cloudbuster/tree/main/licenses).

---

[Übersicht](Home.md) · [Weiter zu Schnellstart und Installation](Schnellstart.md)
