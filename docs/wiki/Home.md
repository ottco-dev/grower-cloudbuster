# Grower-Cloudbuster · Handbuch

**Version 0.2.0** · [Download](https://github.com/ottco-dev/grower-cloudbuster/archive/refs/heads/main.zip) · [Quellcode](https://github.com/ottco-dev/grower-cloudbuster) · [Fehler melden](https://github.com/ottco-dev/grower-cloudbuster/issues/new)

Cloudbuster verbindet Geräte verschiedener Hersteller in einem lokalen Dashboard. Ein PC oder Raspberry Pi sammelt Messwerte, führt Regeln aus und zeigt den Verlauf. Für Bluetooth und lokale WLAN-Geräte brauchst du kein Herstellerkonto. Die optionalen Kontointegrationen benötigen Internet.

**Zum ersten Mal hier?** Starte mit dem [Demo-Zelt](Schnellstart.md). Wenn du schon eine AC10 nutzt, lies vor dem ersten Schalten die [Anleitung zur Rückgabe der Automatik](AC10.md). Für fehlende Schalter am GrowHub gibt es die [Vivosun-Fehlersuche](Vivosun.md).

## Kapitel

| Anleitung | Inhalt |
|---|---|
| [Schnellstart und Installation](Schnellstart.md) | Vom Download zum ersten Messwert |
| [Geräte und Verbindungswege](Geraete.md) | Passenden Treiber finden und Grenzen erkennen |
| [Spider Farmer AC10 und AC5](AC10.md) | Zeitpläne übernehmen, bedienen und zurückgeben |
| [Vivosun und GrowHub](Vivosun.md) | Leere Schaltliste und Rate-Limits verstehen |
| [Raspberry Pi, ESP32 und WT32-ETH01](Gateway.md) | Host und Bluetooth-Proxy einrichten |
| [Regeln und Handbetrieb](Regeln.md) | Eine Automatik mit dem Demo-Zelt testen |
| [Fernzugriff und Discord](Fernzugriff.md) | Tailscale einrichten und Alarme versenden |
| [Daten, Sicherungen und Updates](Daten.md) | Was beim Neustart und beim Umzug bleibt |
| [Diagnose und Fehlersuche](Diagnose.md) | Ein Problem nachvollziehen und melden |
| [Architektur und Mitarbeit](Entwicklung.md) | Datenfluss, Tests und neue Treiber |

Die Software ist im Testbetrieb. Aktive Regeln brauchen einen laufenden Host. Heizungen und Pumpen brauchen eigene Schutzvorrichtungen.
