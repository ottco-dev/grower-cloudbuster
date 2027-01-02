# Fernzugriff und Discord

[Übersicht](Home.md) · 0.2.0

## Welche Adresse ist die richtige?

| Zugang | Adresse | Voraussetzung |
|---|---|---|
| Host | `http://localhost:4200` | Cloudbuster läuft auf diesem Rechner |
| Heimnetz | im Startfenster angezeigte IP und Port | `--lan` und Zugangscode |
| Privates Tailnet | angezeigte HTTPS-Adresse mit Port 9443 | Tailscale, erlaubter Zugriff und Zugangscode |

Die LAN-Verbindung verwendet unverschlüsseltes HTTP. Konten am Host einrichten. Keine öffentliche Portweiterleitung für das Dashboard oder ESPHome anlegen.

## Tailscale Serve

1. Tailscale auf Host und Handy verbinden. Auf dem Host müssen die CLI, MagicDNS, HTTPS und die Berechtigung für [Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) verfügbar sein.
2. Am Host über localhost **Einstellungen → Tailscale → Status prüfen** öffnen. Bei einem Pi lässt sich die lokale Oberfläche mit `ssh -L 4210:127.0.0.1:4200 grow@zelt.local` unter `http://localhost:4210` erreichen. Benutzer und Rechnernamen anpassen.
3. **Im Tailnet freigeben** bestätigen. Auf dem Handy die angezeigte URL verwenden. Der Code steht im Startfenster oder in der Ausgabe der Pi-Installation.
4. Vor Portwechsel oder Deinstallation **Freigabe beenden** wählen. Tailscale Serve behält die Weiterleitung nach Programmende. Belegte Ports werden nicht überschrieben.

## Discord

Am Host in **Einstellungen → Discord** die Webhook-URL des gewünschten Kanals eintragen. Nach Bestätigung sendet Cloudbuster beim Aktivwerden einer Alarmregel deren Namen. Einen neutralen Regelnamen wählen. Ein Test mit dem Demo-Zelt erzeugt bei aktivem Webhook eine echte Nachricht.

Die URL ist ein Geheimnis. Sie steht lokal in `config.json`. **Webhook entfernen** beendet die lokale Nutzung. Falls die URL bekannt geworden ist, auch bei Discord widerrufen. Fehlgeschlagene Sendungen erscheinen im Protokoll und werden nicht erneut gesendet.

---

[Übersicht](Home.md) · [Weiter zu Daten, Sicherungen und Updates](Daten.md)
