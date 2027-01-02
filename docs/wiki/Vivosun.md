# Vivosun und GrowHub

[Übersicht](Home.md) · 0.2.0

**Gerät hinzufügen → Vivosun verbinden** wählen. Zugangsdaten am Host eingeben, den gewünschten Controller im Konto hinzufügen und auf die erste Zustandsmeldung warten. Für den THB-1S stattdessen die Bluetooth-Suche verwenden.

## Werte da, aber keine Schalter?

**Diagnose** zeigt zwei getrennte Verbindungen. Über HTTP kommen Anmeldung, Geräteliste und Messwerte. Für die Steuerung baut Cloudbuster eine MQTT-Verbindung zu AWS IoT auf. Erst gemeldete Ausgänge können freigegeben werden.

| Anzeige | Was du prüfen kannst |
|---|---|
| Sitzung gespeichert | Tokens liegen lokal vor. Ob sie gültig sind, zeigt erst die nächste Serverantwort. |
| MQTT wartet | Prüfen, ob ein Gerät aus dem Konto wirklich hinzugefügt wurde. |
| MQTT getrennt | Fehlermeldung im Dashboard sowie Internetverbindung des Hosts prüfen. |
| Abonnement abgelehnt | Modell, Firmware und Diagnosebericht festhalten. Die erste Zustandsabfrage erfolgt erst nach bestätigtem Abonnement. |
| Zustand empfangen, keine Ausgänge | Das gemeldete Format oder Zubehör wird womöglich noch nicht erkannt. |
| Anbauplan aktiv | Bestehende Pläne in der Vivosun-App prüfen. Cloudbuster überschreibt den Anbauplan nicht. |

Unterstützt werden je nach Modell Licht, Umluft, Abluft, Befeuchter, Heizung, Entfeuchter und erkennbare Steckdosen. Besonders A10 und A22 brauchen noch Praxistests.

## Bei einer Sperre

1. In **Diagnose** den letzten Pfad, HTTP-Status und Countdown ansehen. Keine weiteren Loginversuche starten.
2. Die Wartezeit ablaufen lassen. Bei HTTP 429 wertet Cloudbuster `Retry-After` aus. Fehlt eine verwertbare Zeitangabe, setzt die Anwendung eine Stunde an. Das ist eine lokale Annahme. Ein allgemeines Serverlimit ist unbekannt.
3. Sitzung und Sperrfrist bleiben bei einem Neustart erhalten. Nur eine Cloudbuster-Instanz mit demselben Konto verwenden.
4. Bei Wiederholung **Bericht speichern** und den ungefähren Zeitpunkt ergänzen. Die HTTP-Zahl zählt auch AWS-Aufrufe und beginnt beim Programmstart oder erneuter Einrichtung neu.

Die reguläre Abfrage erfolgt ungefähr einmal pro Minute je eingerichtetem Gerät, die Geräteliste typischerweise alle fünf Minuten. Verbindungsaufbau und Sonderfälle erzeugen weitere Anfragen. Die Integration ist inoffiziell und hängt vom Herstellerdienst ab.

---

[Übersicht](Home.md) · [Weiter zu Raspberry Pi, ESP32 und WT32-ETH01](Gateway.md)
