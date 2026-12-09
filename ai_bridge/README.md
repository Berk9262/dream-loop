# Claude Code ↔ ChatGPT für Dream-Loop-Bilder

Claude Code bereitet die Bildaufträge vor und verarbeitet die fertigen PNGs lokal. ChatGPT erzeugt oder überarbeitet sie in einem Chat mit integrierter Bildgenerierung. Die Bridge läuft offline, nutzt keine Schlüssel, keinen MCP-Server und keine kostenpflichtige Modell-API. Die normalen Nutzungslimits der beiden Oberflächen gelten weiterhin.

## Installation

1. Klone [Berk9262/dream-loop](https://github.com/Berk9262/dream-loop) oder aktualisiere deinen bestehenden Checkout auf den Stand mit der Bridge.
2. Öffne ein Terminal im Repository-Hauptordner. Verwende Python 3.10+ und installiere Pillow am besten in einer virtuellen Umgebung.

   **Windows PowerShell**

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r ai_bridge/requirements.txt
   ```

   **macOS / Linux**

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r ai_bridge/requirements.txt
   ```

3. Starte Claude Code aus dem Hauptordner und verwende `/dream-loop-image-bridge`. Die Befehle unten verwenden `python`. Ersetze es bei nicht aktivierter Umgebung durch den oben gezeigten Python-Pfad. Bitte Claude, denselben Interpreter zu verwenden. Die Freigabe erfordert einen sichtbaren PNG-Kandidaten, keine weitere Anbieterinstallation.

## Der normale Ablauf

Bitte Claude Code zum Beispiel: **„Lege ein Angriffssheet für einen Papier-Eulenboss an. Sechs Frames, ein Angriff, 3×2 Raster, echter Alphakanal. Exportiere den ChatGPT-Prompt.“**

| Wer | Was passiert |
| --- | --- |
| Claude Code | Erstellt den Auftrag, exportiert den Prompt und nennt dir die Referenzen. |
| Du und ChatGPT | Lade den Prompt und ggf. Referenzbilder in einem Chat hoch und bitte ChatGPT, das Bild zu erstellen. Lade das Original-PNG herunter, möglichst ohne Neukomprimierung. |
| Claude Code | Du gibst Claude den lokalen Downloadpfad. Claude importiert, prüft und veröffentlicht das Bild oder fordert eine konkrete Revision an. |

Für ChatGPT mit autorisiertem Repository-Zugriff kann der Start auch so aussehen: „Lies im Branch `<branch>` die Datei `ai_bridge/jobs/eulenboss-sturzflug.json`. Erstelle Revision 1 mit der eingebauten Bildgenerierung. Verwende den Brief, die Maße, das Raster, die gespeicherten Designregeln und die separat angehängten Referenzen.“ Wenn das Repo, der Branch oder die Datei nicht lesbar ist, nimm den exportierten Markdown-Prompt. Der Pfad im Prompt allein überträgt kein Referenzbild.

## Beispiel im Terminal

```text
python ai_bridge/bridge.py new eulenboss-sturzflug --kind sheet --size 1536x1024 --grid 3x2 --frames 6 --brief "Papier-Eulenboss, Seitenansicht. Sturzflug: Ausholen, Abstoß, Fallen, Treffer, Abfangen, Landen. In jeder Zelle ganze Figur, konsistente Größe."
python ai_bridge/bridge.py prompt eulenboss-sturzflug
python ai_bridge/bridge.py import eulenboss-sturzflug "/Pfad/zum/Download.png" --revision 1
python ai_bridge/bridge.py approve eulenboss-sturzflug --note "Sechs Phasen in Reihenfolge, Körper nicht beschnitten, Grundlinie und Stil geprüft."
```

`prompt` gibt den Pfad zur fertigen Markdown-Datei aus. `check ID DATEI` prüft ein Bild ohne den Auftrag zu ändern. `list` zeigt alle Aufträge in Erstellungsreihenfolge und `show ID` Details und Verlauf. `list --status queued` filtert nach Status. Mit `--reference assets/beispiel.png` können vorhandene Bildreferenzen angegeben werden. Für ein Dream-Loop-Zielbild kann ein Auftrag vom Typ `target` mit `--destination .dream-loop/target.png` freigegeben werden. Ohne Zieloption landet er wie andere Assets unter `assets/generated/`. Bestehende Dateien mit anderem Inhalt werden nicht überschrieben.

## Status und Revisionen

| Status | Bedeutung |
| --- | --- |
| `queued` | Auftrag erfasst. |
| `awaiting_image` | Prompt exportiert, aktuelles PNG steht aus. |
| `review` | PNG lokal importiert und technisch geprüft, Sichtprüfung steht aus. |
| `revision_requested` | Korrektur protokolliert und Revisionsnummer erhöht. Erneut `prompt ID` ausführen. |
| `approved` | Sichtprüfung dokumentiert, freigegebenes PNG liegt am Zielpfad. |

Wenn ein Sheet technisch scheitert, bleibt es in `awaiting_image`. Technisch korrigierbare Dateien können für dieselbe Revision neu importiert werden, solange noch kein Kandidat angenommen wurde. Für eine neue Generierungsrunde oder eine visuelle Änderung:

```text
python ai_bridge/bridge.py revise eulenboss-sturzflug --note "In Frame 4 fehlt die linke Flügelspitze. Pose, Farben und übrige Frames beibehalten."
python ai_bridge/bridge.py prompt eulenboss-sturzflug
python ai_bridge/bridge.py import eulenboss-sturzflug "/Pfad/zur/Revision-2.png" --revision 2
```

Der neue Prompt enthält die Korrekturen und verweist auf den vorherigen angenommenen Kandidaten, sofern es einen gab. Hänge das frühere Bild für eine gezielte Bearbeitung separat an. Frühere Kandidaten bleiben lokal als `ID-r001.png`, `ID-r002.png` usw. erhalten, die JSON-Datei dokumentiert Status, Notizen und SHA-256 der importierten Versionen. Ein bereits freigegebenes Asset kann über einen neuen Auftrag mit neuem Ziel und Referenz auf die Vorversion weiterentwickelt werden.

## Was wird geprüft?

Die Bridge prüft, ob die Datei ein lesbares, statisches PNG mit den exakten Zielmaßen ist und ob sie sichtbare Pixel hat. Bei Transparenzpflicht muss sie auch komplett transparente Pixel enthalten. Bei Sprite-Sheets kontrolliert sie die gleichmäßige Unterteilung, ob alle angeforderten Zellen belegt und restliche Zellen leer sind, sowie den transparenten Abstand zum Zellenrand (Standard 2 px, konfigurierbar über `--margin`). Eine veränderte Kandidatendatei kann nicht auf Basis der alten Freigabeprüfung veröffentlicht werden.

Die Sichtprüfung bleibt bei Claude Code oder dir. Das Raster sagt nichts über die richtige Bewegung, den Pivot, Stiltreue oder saubere Konturen aus. Der Bildgenerator kann exakte Maße, transparente Ränder und saubere Sprite-Raster verfehlen. Claude kann eine technisch passende Größe oder Raster-Ausrichtung lokal nacharbeiten, wenn das ohne Qualitätsverlust möglich ist. Andernfalls ist eine Revision sinnvoll. Projektweite Vorgaben stehen in [style_guide.json](style_guide.json) und werden beim Anlegen im Auftrag eingefroren.

## Git und Grenzen der Dateiübertragung

- Auftragsdateien unter `ai_bridge/jobs/` sind Git-Dateien. Teile sie über einen gemeinsamen Branch per Commit und Push. Ein Job pro Datei hält Änderungen an verschiedenen IDs getrennt. Bearbeitet denselben Auftrag nur in einem Checkout zur gleichen Zeit, synchronisiert vor Übergaben und löst Git-Konflikte bewusst auf. Die lokale Schreibsperre sperrt keine anderen Computer.
- `ai_bridge/.exchange/` ist ignoriert. Dort liegen Prompt-Exporte und Kandidaten. ChatGPT kann nicht automatisch in den lokalen Rechner schreiben, Claude Code sieht nicht automatisch den ChatGPT-Download oder Dateien in deiner ChatGPT-Bibliothek. Ohne gemeinsam zugänglichen Workspace bleiben Prompt/Referenz in den Chat und PNG zurück auf den Rechner die manuellen Übergaben. Die JSON-Warteschlange überträgt keine Kandidatenbilder. Für ein Review in einem anderen Checkout muss auch das unveränderte PNG ankommen.
- Dein Fork ist öffentlich. Committe nur Auftragsinhalte und Grafiken, die öffentlich sein dürfen. `.dream-loop/` bleibt lokal ignoriert. Teilbare freigegebene PNGs unter `assets/generated/` kannst du ausdrücklich in Git aufnehmen.
- Wenn ein Prozess abgebrochen wurde und kein Bridge-Prozess mehr läuft, kann ein übrig gebliebener leerer Ordner `ai_bridge/.exchange/write.lock` gelöscht werden.

## Tests

```text
python -m unittest discover -s ai_bridge/tests -v
node --test scripts/fal-batch.test.mjs
```

Die Bridge-Tests verwenden ausschließlich lokal erzeugte Testbilder. Referenz für den Projekt-Skill: [Claude Code – Extend Claude with skills](https://code.claude.com/docs/en/skills).
