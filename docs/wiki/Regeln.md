# Regeln und Handbetrieb

[Übersicht](Home.md) · 0.2.0

## Beispiel mit Temperatur und Abluft

1. Im Demo-Zelt die angezeigte Temperatur ablesen. **Regeln** öffnen und eine neue Regel mit dem Namen „Abluft testen“ anlegen.
2. Als Bedingung die Temperatur des Demo-Zelts wählen. Für den ersten Test die Schwelle knapp unter dem aktuellen Messwert setzen und „größer als“ wählen.
3. Als Ziel die Demo-Abluft und als Aktion „an“ wählen. Festlegen, ob der Ausgang nach Ende der Bedingung zurückschalten oder im letzten Zustand bleiben soll.
4. Im Probelauf den Regelstatus und das Protokoll prüfen. Schwelle über den Messwert setzen und erneut beobachten. So testest du beide Fälle ohne einen realen Verbraucher.
5. Vor der Aktivierung **alle** Regeln prüfen. Die Freigabe am Gerät und die gemeinsame Freigabe der Regeln sind getrennt. Bei echten Geräten zuerst einen beaufsichtigten Test machen.

## Bedingungen und Prioritäten

- Bis zu sechs Bedingungen pro Regel lassen sich mit „alle“ oder „eine“ verbinden. Zeitfenster, Messwerte, wiederkehrende Intervalle und andere Ausgänge können kombiniert werden.
- Für dasselbe Ziel gewinnt die erste aktive Regel in der Liste. Die Reihenfolge beeinflusst also das Ergebnis. Wenn keine greift, kann die erste Regel mit Rückstellung den Ausgang zurücksetzen.
- Verzögerung filtert kurze Ausschläge. Hysterese verhindert ständiges Umschalten an der Grenze. Die Hysterese hängt von der Messgröße ab.
- Für Dimmer lassen sich Stufe, Rückkehrwert und Rampe einstellen. Höchstlaufzeit, Pause und Verhalten bei fehlenden Werten bewusst festlegen.
- Bei Handbedienung wartet die Regelsteuerung auf eine Änderung des angeforderten Zielwerts. Eine aktive Geräteautomatik hat Vorrang.

Cloudbuster verarbeitet Schaltwünsche nacheinander. Bei Verbindungsverlust kann ein Schaltbefehl ausbleiben. Probelauf verhindert reguläre automatische Schaltvorgänge. Beim Stoppen können zuvor laufzeitbegrenzte Ausgänge noch abgeschaltet werden. Alarmregeln können auch im Probelauf Discord-Nachrichten senden.

---

[Übersicht](Home.md) · [Weiter zu Fernzugriff und Discord](Fernzugriff.md)
