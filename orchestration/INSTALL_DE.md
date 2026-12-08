# Dream Loop: OpenAI und Claude gemeinsam Skills verbessern lassen

## Geprüfter Ausgangspunkt

Fork: [Berk9262/dream-loop](https://github.com/Berk9262/dream-loop), `main` bei
`9bddb901f7d071cfefdd21e264267c757177a9df`. Der bestehende Skill hat getrennte
Plus-/Pro-Abläufe unter `references/`, eine Fal-Batch-Hilfe mit Node-Tests
und einen Python-Preview-Server. Er ignoriert bereits `.dream-loop/`.
Das Paket ergänzt ihn. Es ersetzt keine vorhandenen Dateien und startet
weder Bildgenerierung noch Blender, Fal, Browser oder Preview-Server.

## Installation und kostenloser Start

Voraussetzungen: Git, Python 3.12 oder neuer (keine pip-Pakete). Node.js
ab 20 ist nur für die bestehenden Fal-Tests nötig. Befehle im Repo-Stamm
ausführen. Unter Windows bei Bedarf `python` durch `py -3.12` ersetzen.

```sh
git clone https://github.com/Berk9262/dream-loop.git
cd dream-loop
git switch -c feature/dual-agent-orchestration
git apply --check "<Pfad zum entpackten dream-loop-orchestration.patch>"
git apply "<Pfad zum entpackten dream-loop-orchestration.patch>"
python -m unittest discover -s orchestration/tests -v
python -m orchestration run --cases orchestration/examples/evidence-cases.json
```

Der Mocklauf liefert eine JSON-Zeile mit der Lauf-ID. Er nutzt zwei
deterministische simulierte Teilnehmer und erzeugt eine Demo-Änderung für
`SKILL.md`. Er ignoriert eigene Aufgabenformulierungen bei der Erzeugung;
dafür ist der Live-Modus gedacht. Mock-Ergebnisse sind nicht anwendbar.
Ergebnisse ansehen:

```sh
python -m orchestration diff LAUF_ID
python -m orchestration events LAUF_ID
python -m orchestration memory --target SKILL.md
node --test scripts/fal-batch.test.mjs
```

`events` ohne ID zeigt alle Ereignisse als JSONL. Der GitHub-Actions-Workflow
läuft ohne Modellaufrufe und ist noch nicht auf GitHub ausgeführt worden.
Er verwendet keine bezahlten KI-Schlüssel. GitHub-Runner-Kontingente sind
separat; der kostenlose lokale Test braucht kein GitHub Actions.

## Wie Verbesserungen geprüft werden

1. Du legst die Aufgabe und Fälle fest: `keep` schützt bestehende Anforderungen;
   `improve` beschreibt das erwartete neue Verhalten. Mindestens ein Improve-Fall
   muss beim Original fehlschlagen. Alle Keep-Fälle müssen beim Original bestehen.
   Vergleich ist zeilen-/textbasiert: `contains`, `absent`, `heading`, `ordered`.
2. Im ersten Durchlauf schreibt OpenAI, Claude prüft. In Runde zwei wechseln sie
   die Rollen. Maximal vier Runden. Mit `--start claude` drehst du die Reihenfolge um.
   Ein abgelehnter Entwurf wird nicht zur Basis der nächsten Runde. Ohne Vorschlag
   oder nach einem gescheiterten Test wird keine Review-Anfrage verschickt.
3. Der Orchestrator bewahrt Front Matter und bestehende Linkziele, begrenzt
   die Änderung auf 40 bearbeitete Zeilen und fordert alle lokalen Testfälle
   plus das Review des jeweils anderen Anbieters für den exakten SHA-256.
   Textprüfungen sind **kein** Blender-Screenshot-Test oder Nachweis, dass ein
   Skill in einem realen Modelllauf bessere Resultate liefert. Dafür vor der
   Übernahme separat an echten Dream-Loop-Beispielen testen.
4. Eine erfolgreiche Änderung wird nur vorgemerkt. Die Übernahme erfordert
   einen ausdrücklichen Befehl mit Hash, prüft Ausgangsversion und Fälle
   erneut und aktualisiert höchstens die eine Skill-Datei. Kein Commit,
   Push oder PR. Keine Änderungen parallel an der Zieldatei vornehmen.
5. Nur nach lokaler Übernahme kann eine geprüfte Lektion in künftige
   Live-Läufe für dieselbe Zieldatei einfließen (höchstens die letzten fünf).
   Beide Anbieter lesen denselben Bestand. Das ist kein Training und
   verändert keine Modellgewichte.

Erlaubte Zieldateien: `SKILL.md`, `references/plus-mode/workflow.md`,
`references/pro-mode/workflow.md`. Kandidaten ändern nur Markdown; sie
dürfen weder Skripte noch Testfälle, GitHub-Workflows oder Kostenregeln ändern.
Der Orchestrator führt zurückgelieferten Text nicht aus. Eigene JSON-Fälle
wie im Beispiel definieren; bei einer anderen Zieldatei passende Regeln
mitgeben.

## Live-Verbindung: nur wenn du sie ausdrücklich selbst freigibst

Diese Version verwendet die [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)
und die [Claude Messages API](https://platform.claude.com/docs/en/api/messages/create).
Wähle ein verfügbares OpenAI-Modell (auch ein Codex-Modell, sofern es die
Responses API unterstützt) und ein Claude-Modell. Die Programme
`codex exec` und `claude -p` und ihre Abo-Kontingente werden nicht benutzt:
Diese Integration begrenzt Modellkosten über die API-Tokennutzung und gibt
keinem der Modelle Terminal-, MCP- oder Dateizugriff. Kein Live-Test mit
echten API-Schlüsseln wurde ausgeführt.

1. `orchestration/examples/providers.template.json` als
   `orchestration/providers.local.json` kopieren. Echte, möglichst
   versionierte Modell-IDs, **das volle dokumentierte Kontextlimit** als
   konservative Obergrenze und Preise in USD pro Million Tokens angeben.
   Die Obergrenzen müssen auch etwaige Langkontext-Aufpreise abdecken:
   [OpenAI-Preise](https://developers.openai.com/api/docs/pricing),
   [Claude-Preise](https://platform.claude.com/docs/en/about-claude/pricing).
   Die Vorlage hat unbenutzbare Platzhalter, damit sie offline bleibt.
2. `OPENAI_API_KEY` und `ANTHROPIC_API_KEY` lokal als Umgebungsvariablen
   setzen, vorzugsweise über einen Secret Manager; nicht in Chat, Git,
   Konfiguration oder Prompt schreiben. Vorab **ohne Netzwerk** reservierten
   Maximalbetrag berechnen:
   `python -m orchestration quote --config orchestration/providers.local.json`.
   Ausgabe in Millionstel USD: 1.000.000 sind 1 USD.
3. Falls du die Kosten und die Übertragung der Daten ausdrücklich akzeptierst,
   mit selbst gewählten positiven Grenzen starten (hier sind beide Beträge
   Platzhalter; der Befehl funktioniert erst nach Ersetzen):

```sh
python -m orchestration run --mode live --allow-paid --config orchestration/providers.local.json --run-budget-usd RUN_LIMIT_USD --daily-budget-usd DAY_LIMIT_USD --cases orchestration/examples/evidence-cases.json --task "Require reproducible evidence at the acceptance gate."
```

Live sendet das ausgewählte Markdown, Aufgabenbeschreibung, Fälle, Entwürfe,
Feedback und passende frühere Lektionen an die beiden Anbieter. Keine
anderen Repo-Dateien werden hochgeladen. Keine vertraulichen Fälle oder
Dateiinhalte hineingeben. `store: false` bei OpenAI ersetzt keine
anbieter- oder kontospezifischen Datenschutzregeln. Übernahme nach Sichtung:

```sh
python -m orchestration diff LAUF_ID
python -m orchestration events LAUF_ID
python -m orchestration apply LAUF_ID --confirm-sha256 HASH_AUS_DEM_STAGED_EREIGNIS
git diff -- SKILL.md
```

### Was das Kostenlimit garantiert und was nicht

Ohne das explizite Flag werden keine Modellanfragen gestartet. Vor jedem
Aufruf prüft SQLite **transaktional** die Grenze für Lauf und UTC-Tag (beide
Anbieter zusammengenommen, in derselben DB). Reserviert wird der Preis des
vollen konfigurierten Kontextfensters plus maximale Antwort. Bei gemeldeter
Nutzung wird die Reservierung durch konservativ berechnete Tokenkosten
ersetzt. Bei Timeout oder fehlender Nutzung bleibt sie stehen. Es gibt keine
automatischen Wiederholungen und keine Modell-Fallbacks. Ein Budgetabbruch
legt keinen Teilentwurf zur Anwendung vor. Geldbeträge sind lokale
Sicherheitsgrenzen anhand korrekter Modellparameter, **kein Rechnungs- oder
Kontolimit beim Anbieter**. Falsche oder veraltete Preise, Steuern, andere
Projekte/Checkouts und externe Aufrufe werden damit nicht abgedeckt. Nutze
zusätzlich getrennte Provider-Projekte und dort verfügbare Ausgabelimits.

SQLite-Zustand: `.dream-loop/orchestrator.sqlite3`, lokal und gitignoriert.
Beide Agenten teilen ihn über den Orchestrator, nicht über die Cloud.
Er enthält Klartext von geprüften Entwürfen und Lektionen. Ereignisse
speichern Zeit, Rollen, Hashes, Fallresultate und Kostendaten, keine
API-Schlüssel oder vollständigen Modelltranskripte. Nicht manuell löschen,
um ein aktives Tageslimit zu umgehen. Wenn der Rechner exakt während
`apply` ausfällt, vor einem erneuten Lauf Datei und Git-Diff kontrollieren.

## Rückbau

Die Erweiterung ändert den Originalskill erst nach explizitem `apply`.
Vor der Übernahme kannst du die neuen Dateien über den Patch rückgängig
machen (`git apply -R …`). Lokale Änderungen vorher sichern. Die ignorierte
SQLite-Datei separat sichern, wenn du den Verlauf behalten willst.
