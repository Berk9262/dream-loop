---
name: dream-loop-image-bridge
description: Erstellt und verwaltet Dream-Loop-Bildaufträge für ChatGPT ohne API-Aufrufe. Verwenden für PNG-Assets, Zielbilder, Hintergründe, Effekte, Sprite-Sheets, Bildimporte und Revisionen über die gemeinsame Warteschlange.
---

# Dream Loop Image Bridge

Lies [die Anleitung](../../../ai_bridge/README.md) und arbeite vom Repository-Root aus.

1. Prüfe mit `python ai_bridge/bridge.py list` die offenen Aufträge. Verwende vorhandene IDs, wenn sie zum gleichen Asset gehören. Lege neue Aufträge mit `new` an. Formuliere den Brief mit Einsatz im Spiel, Stil, Motiv, Kamerawinkel und ggf. Frame-Abfolge. Ein Angriff pro Sheet.
2. Exportiere mit `prompt ID` und gib dem Nutzer den Pfad zur fertigen Markdown-Datei und ggf. die separat anzuhängenden Bildreferenzen. Wenn ein autorisierter ChatGPT-Workspace Zugriff auf das Repo hat, kannst du stattdessen ID, Branch und die getrackte Auftragsdatei nennen. ChatGPT nicht per API aufrufen.
3. Wenn der Nutzer eine heruntergeladene PNG bereitstellt, importiere sie mit `import ID DATEI --revision N`. N muss zur tatsächlich angeforderten Bildrevision passen, nicht nur zur neuesten Version des Auftrags. Korrigiere technische Formatprobleme lokal, sofern das ohne visuelle Beschädigung möglich ist. Kein Strecken, kein blindes Zuschneiden von Frames und keine vorgetäuschte Transparenz.
4. Öffne das importierte PNG visuell. Prüfe Motiv, Stil, Silhouette, Crop und Konsistenz. Bei Sheets prüfe besonders Reihenfolge, Animation, Pivot und abgeschnittene Teile. Wenn du das Bild nicht sehen kannst, lass es in `review`. Bei Abweichungen verwende `revise ID --note "Konkrete Korrektur"` und exportiere erneut. Benenne Veränderungen und Details, die erhalten bleiben sollen.
5. Verwende `approve ID --note "Was visuell geprüft wurde"` erst nach der Sichtprüfung. Integriere nur das freigegebene Ergebnis. Wenn du Git zum Teilen nutzt, synchronisiere die Auftragsdatei und ausdrücklich ausgewählte freigegebene Assets, keine lokalen Downloads oder privaten Referenzen.

Für den bestehenden Dream-Loop-Skill ist `.dream-loop/target.png` ein optionales Ziel. Die Bridge startet weder den Original-Skill noch dessen optionale Anbieter.
