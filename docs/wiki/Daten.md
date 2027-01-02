# Daten, Sicherungen und Updates

[Übersicht](Home.md) · 0.2.0

Der Standardordner ist `~/.config/.grower-cloudbuster`. Beim ersten Start verschiebt Cloudbuster den alten Ordner `~/.grower-cloudbuster`, sofern das Ziel noch fehlt. Existieren beide, bleibt der alte Ordner unverändert. `--data` wählt einen eigenen Pfad.

| Datei | Inhalt |
|---|---|
| `config.json` | Geräte, Regeln, Freigaben, Zugangscode, optionale Kontodaten, Vivosun-Sitzung, Webhook und übernommene AC10-Automatiken |
| `keys.json` | Eigene Bluetooth-Schlüssel für Spider Farmer |
| `history.sqlite` | Messwerte und Ereignisse, Aufbewahrung 120 Tage |
| `settings-*.json` | Bis zu zehn Stände von Regeln sowie Geräte- und Ausgangsnamen |

**Diese Dateien privat halten.** Die Konfiguration enthält Zugangsdaten im Klartext. Auch Namen in Sicherungen können persönliche Informationen enthalten.

## Einzelne Änderung zurücknehmen

Unter **Einstellungen → Sicherungen** am Host **Jetzt sichern** wählen oder einen automatisch vor Änderungen angelegten Stand auswählen. Dieselben Geräte müssen eingerichtet sein. Aktuelle Sensoren und Ausgänge abwarten, Regeln auf Probelauf stellen und **Wiederherstellen** bestätigen. Namen und Regeln kontrollieren, bevor du die Regeln wieder aktivierst. Die Schaltfreigaben bleiben erhalten.

## Rechner wechseln

Cloudbuster sauber beenden, auf dem Pi mit `sudo systemctl stop grower-cloudbuster`. Den gesamten Datenordner inklusive eventueller SQLite-Begleitdateien geschützt kopieren. Am neuen Host vor dem ersten Start an den vorgesehenen Ort legen. Alte Instanz ausgeschaltet lassen. Bluetooth-Adressen, Zugangscode, Zeitzone, aktive Regeln und eventuelle Tailscale-Freigaben kontrollieren.

## Aktualisieren

**Diagnose → Auf GitHub prüfen** vergleicht Versionsnummern auf Klick. Änderungen mit unveränderter Versionsnummer erkennst du über die [Commit-Liste](https://github.com/ottco-dev/grower-cloudbuster/commits/main/). Vor dem Update Daten sichern. Bei einem sauberen Git-Checkout im Projektordner `git pull --ff-only` verwenden. Bei ZIP-Installation in einen frischen Ordner entpacken und starten. Auf dem Pi erneut `sh pi/install.sh` ausführen.

---

[Übersicht](Home.md) · [Weiter zu Diagnose und Fehlersuche](Diagnose.md)
