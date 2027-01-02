# Diagnose und Fehlersuche

[Übersicht](Home.md) · 0.2.0

## Erst eingrenzen

| Symptom | Erste Prüfung |
|---|---|
| Browser erreicht die Seite nicht | Terminal, Port und Rechner prüfen. localhost zeigt immer auf das gerade verwendete Gerät. |
| Bluetooth-Suche bleibt leer | Funkberechtigung, Reichweite, Stromversorgung und andere Apps prüfen. Beim Proxy online gemeldete ESP32 zählen. |
| Messwerte sichtbar, kein Schalter | Reiner Sensor? Bei GrowHub MQTT und Zustandsmeldung kontrollieren. Bei AC10 auf die Geräteautomatik achten. |
| Schalter deaktiviert | Gerätestatus und Schreibfreigabe prüfen. Bei laufendem Befehl die Bestätigung abwarten. |
| Zeitplan läuft versetzt | Uhr und Zeitzone des Hosts prüfen, auf dem Pi etwa mit `timedatectl`. |
| Regel bleibt im Probelauf | Freigaben, Priorität, manuelle Änderung und fehlende Werte prüfen. |
| Alte Messwerte | Verbindung zum Sensor wiederherstellen und auf eine neue Meldung warten. |

## Hilfreicher Fehlerbericht

Unter **Diagnose → Bericht speichern** wird eine JSON-Datei mit Status, Zählern und Verbindungsdaten erstellt. Sie lässt Namen, Passwörter, freie Fehlertexte, Sensorwerte und Adressen weg. Datei trotzdem vor dem Teilen durchsehen. Keine vollständige Konfiguration, Webhooks oder Terminalfotos mit Zugangscode hochladen.

[Fehler auf GitHub melden](https://github.com/ottco-dev/grower-cloudbuster/issues/new). Diese Vorlage kannst du kopieren.

```text
Cloudbuster-Version und Betriebssystem
Gerätemodell und Firmware
Verbindung (Bluetooth, ESP32, Heimnetz oder Konto)
Schritte zum Nachstellen
Erwartetes Ergebnis
Beobachtung und ungefähre Uhrzeit
Diagnosebericht geprüft und beigefügt
```

---

[Übersicht](Home.md) · [Weiter zu Architektur und Mitarbeit](Entwicklung.md)
