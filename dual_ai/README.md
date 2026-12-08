# Dream Loop Dual AI

Python koordiniert OpenAI und Anthropic als Builder und Reviewer. In Runde 1 baut
OpenAI, Anthropic prüft. In Runde 2 wechseln die Rollen. Beide erhalten den
freigegebenen Quelltext, das gemeinsame Gedächtnis und die bisherigen Befunde.
Eine Runde allein genügt nicht. Der letzte **konkrete Patch** braucht bestandene
Checks und eine Freigabe vom jeweils anderen Modell.

Die Erweiterung ist unabhängig vom vorhandenen Plus-/Pro-Skill. Der Fork enthält
das Dream-Loop-Skill sowie Vorschau- und fal-Skripte, aber kein mitgeliefertes
Godot-Spiel. Die Beispielkonfiguration nutzt deshalb den bestehenden
Node-Test des Forks. Für dein Spiel änderst du Repository, Quellpfade,
Docker-Image und Prüfkommandos.

## Ohne Anbieter oder Kosten ausprobieren

Voraussetzungen sind Git und Python **3.12+**. Keine Python-Pakete nötig.

```bash
git clone https://github.com/Berk9262/dream-loop.git
cd dream-loop
# Solange der Entwurf noch nicht gemergt ist:
git switch codex/dream-loop-dual-ai

python3 -m dual_ai demo
python3 -m unittest discover -s dual_ai/tests -v
python3 -m dual_ai skills --demo
```

Der Demo-Modus nutzt zwei feste Fake-Adapter und **echte lokale Python-Tests
für das mitgelieferte Mini-Beispiel**. Er greift weder auf Docker noch auf
die Provider zu und speichert getrennt von echten Läufen. Das Demo-Setup
führt ausschließlich seinen eigenen Beispielcode lokal aus.

## Start mit echten Modellen

1. Docker installieren und das vertrauenswürdige Check-Image vorab lokal
   bereitstellen. Für das Beispiel `docker pull node:24`. Der Runner lädt
   keine Images und startet die Container ohne Netzwerk und ohne API-Schlüssel.
2. `cp dual_ai/config.example.json .dream-loop/config.json` ausführen.
   Falls der Ordner noch nicht existiert, vorher `mkdir -p .dream-loop` ausführen.
3. In der Konfiguration die zwei für dein Konto verfügbaren Modell-IDs und
   ihre aktuellen USD-Preise pro Million Tokens eintragen. Schlüssel im
   lokalen Terminal über `OPENAI_API_KEY` und `ANTHROPIC_API_KEY` bereitstellen.
   Keine Schlüssel in Konfiguration, Aufgabenprompt oder Kontextdateien ablegen.
4. Wenn du diesen konkreten Lauf freigeben willst, den folgenden Befehl ausführen
   und ein passendes eigenes Budget wählen.

```bash
python3 -m dual_ai run \
  --config .dream-loop/config.json \
  --task "Verbessere das Fehlerhandling in scripts/fal-batch.mjs." \
  --rounds 2 --max-calls 4 --budget-usd 2 --allow-paid
```

Ohne `--allow-paid` wird kein Live-Aufruf gestartet. Die freigegebenen
Kontextdateien, Testausgaben, Screenshots und Modellausgaben können an beide
Anbieter gehen. Die Check-Kommandos kommen ausschließlich aus deiner lokalen
Konfiguration. Halte die Tests außerhalb von `allowed_paths`, wenn der Agent
sie nicht ändern soll. Ein Pfad mit abschließendem `/` ist eine Präfixfreigabe.
Die Testdateien des Repositories stehen schreibgeschützt in `/project`.
Ein Check kann temporär in `/tmp` und Ergebnisse in `/output` schreiben.
Für ein anderes Git-Repository `--repo /pfad/zum/projekt` nutzen. Nur Dateien
aus dem aktuellen Commit werden verwendet, keine uncommitteten Änderungen.

### Alternative Codex und Claude Code

Pro Anbieter kann statt des API-Blocks eine CLI konfiguriert werden, zum Beispiel
`{"mode":"cli","reserve_usd_per_call":0.50}`. `model` ist in diesem Modus
optional. Installiere und authentifiziere die CLIs separat. Beide laufen in
einem leeren temporären Verzeichnis und geben Patches als Text zurück.
Codex läuft schreibgeschützt mit deaktivierten Shell-Werkzeugen und Hooks.
Claude Code läuft ohne aktivierte File-/Shell-/MCP-Werkzeuge.

Der lokale USD-Deckel ist **kein garantierter Rechnungsdeckel**. Im API-Modus
reserviert der Runner vor jedem Request eine konservative Schätzung und rechnet
danach die gemeldeten Tokens nach den eingetragenen Preisen ab. Unklare
Fehler lassen die Reservierung stehen und werden nicht automatisch wiederholt.
Claude Code erhält zusätzlich sein CLI-Kostenlimit, das überschritten werden
kann. Bei Codex CLI ist der Betrag ein manuell gesetzter Buchungswert pro Aufruf,
kein vom Anbieter durchgesetztes Dollar-Limit. `charged_usd` meint daher
den lokal angesetzten Wert, nicht den Rechnungsbetrag. Wer verlässliche
Abrechnung braucht, sollte die APIs und die für sein Konto verfügbaren
Anbieter-Limits nutzen. Jede Freigabe und jedes Budget gilt nur für den
jeweils gestarteten Prozess.

Offizielle Referenzen für [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create),
[Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create),
[Codex CLI](https://learn.chatgpt.com/docs/cli/reference) und
[Claude Code](https://code.claude.com/docs/en/cli-reference).

### Optionaler visueller Vergleich für Blender oder Godot

Das Zielbild kommt von dir. Der Runner generiert es nicht. Ein Headless-Check
in deinem lokalen Docker-Image muss einen aktuellen Screenshot nach
`$DREAM_LOOP_OUTPUT/current.png` rendern. Ergänze einen entsprechenden Check
mit der ID `render` und folgenden Konfigurationsblock.

```json
"visual": {
  "target_png": ".dream-loop/target.png",
  "check_id": "render",
  "screenshot": "current.png"
}
```

Der Zielpfad ist relativ zum aktuellen Arbeitsverzeichnis. PNGs dürfen bis zu
4 MB groß sein und maximal 2048 × 2048 Pixel haben. Der Reviewer bekommt
Ziel und aktuelles Bild, der folgende Builder Ziel und letztes Bild.
Ein fehlender Render blockiert die Freigabe. Für Anthropic ist im Bildmodus
der API-Adapter erforderlich. Der optionale Ablauf braucht ein projektspezifisches
Blender-/Godot-Image und einen Render-Check.

## Ergebnisse und gemeinsames Lernen

`.dream-loop/dual-ai/runs/<run>/` enthält `events.jsonl`, `result.json`,
Patch-Kandidaten, optionale PNGs und nur nach Freigabe `accepted.patch`.
Ein Patch wird nie automatisch ins Original-Repository übernommen, gepusht
oder gemergt. Prüfe ihn im Zielrepo beim passenden Basis-Commit.

```bash
git apply --check .dream-loop/dual-ai/runs/<run>/accepted.patch
git apply .dream-loop/dual-ai/runs/<run>/accepted.patch
```

SQLite sammelt erfolgreiche Durchläufe. Ein Skill-Vorschlag wird nur
gespeichert, wenn das Gegenmodell ihn ausdrücklich bestätigt, sein
referenzierter Check in derselben Runde bestanden wurde und der Patch
freigegeben wurde. Der Check ist ein Nachweis zum Lauf, kein eigenständiger
mathematischer Beweis für jede Regel. Erst deine Freigabe macht den Tipp
zum wiederverwendbaren Kontext. Das Haupt-`SKILL.md` bleibt unverändert.

```bash
python3 -m dual_ai skills
python3 -m dual_ai skills --approve <tip-id>
```

Bei `--repo` für ein anderes Projekt gib beim Skill-Befehl dessen
Statusordner mit `--state-dir /pfad/zum/projekt/.dream-loop/dual-ai` an.
Der Pfad steht vor dem Unterbefehl. Die historischen Logs enthalten Feedback
und Auszüge aus Testausgaben und sind deshalb standardmäßig nicht versioniert.
