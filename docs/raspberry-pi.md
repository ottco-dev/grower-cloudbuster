# Grower-Cloudbuster auf dem Raspberry Pi

Der Pi steht beim Zelt, spricht per Bluetooth mit den Geräten und läuft rund um die Uhr. Du bedienst alles vom Handy oder PC im Heimnetz. Der PC kann aus bleiben.

Noch nicht mit einem echten Pi und echtem Bluetooth geprüft, bisher nur in nachgebauten Systemen (Debian 12 und 13).

## Welcher Pi

| Modell | Bluetooth | Geht |
|---|---|---|
| Pi 5 | 5.0 | ja |
| Pi 4 | 5.0 | ja |
| Pi 3 B+ und 3 A+ | 4.2 | ja |
| Pi 3 B | 4.1 | ja |
| Zero 2 W | 4.2 | ja, die Einrichtung dauert länger |
| Zero W (ohne 2) | 4.0 | nein, nur 32 Bit |

Dazu ein passendes Netzteil und eine SD-Karte: mindestens 8 GB für die Lite-Ausgabe, 32 GB mit Desktop.

## 1. SD-Karte beschreiben

Mit dem [Raspberry Pi Imager](https://www.raspberrypi.com/software/) am PC:

1. Unter **Device** dein Modell wählen.
2. Unter **OS** ein **Raspberry Pi OS (64-bit)** wählen. Am besten **Lite**, ein Bildschirm ist nicht nötig. Beim Zero 2 W auf jeden Fall Lite.
3. Unter **Storage** die SD-Karte wählen. Sie wird komplett gelöscht.
4. Unter **Customisation** eintragen:
   - Name des Pi, hier im Beispiel `zelt`
   - Zeitzone, zum Beispiel `Europe/Berlin`. Sonst schalten Uhrzeit-Regeln zur falschen Zeit
   - Benutzer und Passwort, hier im Beispiel `grow`
   - dein WLAN. Pi 3 B und Zero 2 W können nur 2,4 GHz
   - **SSH** einschalten
5. Schreiben lassen, Karte in den Pi, Strom an, ein paar Minuten warten.

## 2. Programm auf den Pi kopieren

Am PC ein Terminal öffnen (Windows: PowerShell), in den Ordner gehen, in dem `grower-cloudbuster` liegt, und eingeben:

```sh
scp -r grower-cloudbuster grow@zelt.local:
```

Der Doppelpunkt am Ende gehört dazu. Klappt `zelt.local` nicht, nimm die IP-Adresse des Pi. Sie steht im Router.

## 3. Einrichten

Auf dem Pi anmelden und das Skript starten, ohne `sudo` davor:

```sh
ssh grow@zelt.local
sh grower-cloudbuster/pi/install.sh
```

Der Pi braucht dafür Internet. Ist sein Python zu alt oder zu neu, holt das Skript ein passendes mit [uv](https://docs.astral.sh/uv/). Das Python des Systems bleibt, wie es ist.

Am Ende stehen Adresse und Zugangscode da. Beides aufschreiben.

## 4. Öffnen

Am Handy oder PC im selben WLAN die Adresse öffnen, zum Beispiel `http://zelt.local:4200`, und den Zugangscode eingeben. Im Assistenten den Weg **Bluetooth am PC** wählen. Mit „PC“ ist hier der Pi gemeint.

Code vergessen? Das Skript aus Schritt 3 noch einmal starten, es zeigt ihn wieder.

Für Spider Farmer gehört die `keys.json` (siehe [README](../README.md)) auf den Pi, dann neu starten:

```sh
scp keys.json grow@zelt.local:.config/.grower-cloudbuster/
ssh -t grow@zelt.local sudo systemctl restart grower-cloudbuster
```

Die Verbindung im Heimnetz ist nicht verschlüsselt. Port 4200 nie im Router ins Internet freigeben.

## Wenn etwas nicht geht

**Ein Gerät wird nicht gefunden**
- Die App des Herstellers am Handy ganz schließen oder dort Bluetooth ausschalten. Viele Geräte sprechen nur mit einem zur Zeit.
- Läuft Grower-Cloudbuster noch auf dem PC? Dort beenden.
- Den Pi näher heranstellen, am besten auf ein bis drei Meter. Zeltstoff mit Alu-Schicht und Metallgehäuse schlucken viel Funk.
- Das Gerät kurz vom Strom trennen, wenn das gefahrlos geht.

**Bluetooth ist aus oder gesperrt**
- `bluetoothctl show` muss `Powered: yes` zeigen.
- Das Einrichten hebt eine Sperre auf. Von Hand: `sudo rfkill unblock bluetooth`, danach `bluetoothctl power on`.
- Steht in `/boot/firmware/config.txt` eine Zeile `dtoverlay=disable-bt`, diese löschen und den Pi neu starten.

**Die Seite öffnet sich nicht**
- Handy im selben WLAN, nicht im Gastnetz? Mit der IP-Adresse statt `zelt.local` versuchen.
- Auf dem Pi nachsehen:

```sh
systemctl status grower-cloudbuster
journalctl -u grower-cloudbuster -n 50
```

**Regeln schalten zur falschen Zeit**
- `timedatectl` zeigt Uhrzeit und Zeitzone. Ändern mit `sudo timedatectl set-timezone Europe/Berlin`, danach `sudo systemctl restart grower-cloudbuster`.
- Nach einem Stromausfall holt sich der Pi die Uhrzeit aus dem Internet. Ohne Internet kann sie falsch sein.

## Aktualisieren

Auf dem Pi den alten Ordner zur Seite legen:

```sh
mv grower-cloudbuster grower-cloudbuster-alt
```

Dann Schritt 2 und 3 mit der neuen Fassung wiederholen. Einstellungen, Verlauf und Zugangscode bleiben. Läuft alles, kann der alte Ordner weg: `rm -rf grower-cloudbuster-alt`

## Entfernen

```sh
sh grower-cloudbuster/pi/uninstall.sh
```

Das entfernt nur den Dienst. Einstellungen und Verlauf bleiben in `~/.config/.grower-cloudbuster`, das Programm in seinem Ordner. Beides kannst du danach löschen.
