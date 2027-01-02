# Plan: restliche Oberfläche unter `/next`

Für ein Coding-Modell, das das Projekt nicht kennt. Jede Aufgabe ist einzeln umsetzbar.
**Immer genau eine Aufgabe bearbeiten, dann stoppen und berichten.**

**Stand 2. Januar 2027:** Alle Aufgaben außer U1 sind umgesetzt. Die Beschreibungen bleiben als Referenz für das erwartete Verhalten.

**Modelle:** Claude über den Hermes-Provider `anthropic` (`hermes -p dev chat -m sonnet` oder `-m haiku`), nicht über OpenRouter oder opencode.

## 1. Feste Regeln

1. Branch ist `feat/frontend-next`. Nie auf `main` arbeiten, nie mergen, nie force-pushen.
2. Kein Backend, keine Migration, keine neuen Pakete. Die Testversion nutzt die **Produktionsdatenbank**.
3. Nur die unter „Dateien“ genannten Dateien ändern. Fehlt etwas in einem Baustein: stoppen und melden.
4. Alte Oberfläche (`src/routes/+page.svelte`, `src/lib/components/`) ist nur Lesequelle. Nichts daraus importieren, außer es steht in der Aufgabe.
5. Fachliche Logik (Dosis, Grenzwerte, Zeiträume, Prüfungen) **nie neu schreiben**. Sie liegt fertig und getestet in `src/lib/next/*.ts`.
6. Keine Code-Kommentare. Texte auf Deutsch, per Du, kurz. Keine Emojis außer den Symbolen, die aus Daten kommen.
7. Zum Laden `request()` benutzen: Die Funktionen in `#lib/api/*.js` liefern bei Serverfehlern still `[]` oder `null`. Gespeichert wird erst nach erfolgreicher Antwort. Fehler sichtbar mit `class="c-error" role="alert"`. Nie einen Standardwert anzeigen, wenn das Laden scheiterte: dann Fehler und „Erneut versuchen“, kein Formular.
8. Tests nur mit `next-check.py` (simulierte API). Nie gegen Port 5004 oder die Produktion schreiben.

**Stoppen und melden**, wenn eine Prüfung nach drei Versuchen rot bleibt, ein Feld der API anders heißt als hier beschrieben oder die Aufgabe einer Regel widerspricht.

## 2. Arbeitsablauf je Aufgabe

Im Ordner `frontend/`:

```bash
git status -sb                       # muss sauber sein
npx vite dev --host 127.0.0.1 --port 5199 --strictPort   # eigener Prozess, laufen lassen
```

Prüfen, alles muss fehlerfrei sein:

```bash
npx prettier --write src/lib/next src/routes/next
npx eslint src/lib/next src/routes/next
npm run check                        # 0 errors, höchstens 90 warnings
npm test
npm run build
env -u PYTHONPATH ../backend/.venv/bin/python scripts/next-check.py <PFAD> --do /tmp/steps.py
env -u PYTHONPATH ../backend/.venv/bin/python scripts/next-check.py <PFAD> --dark
```

`next-check.py` misst in iPhone-13-mini-Größe (375×812 und 375×629) JS-Fehler, seitliches Überlaufen,
Tippflächen unter 44 px und zu kleine Eingabeschrift. Die Bilder in `/tmp/next-check/` **ansehen**.
Weitere Schalter: `--role patient`, `--low` (kritisch tiefer Wert).

`/tmp/steps.py` enthält die Abnahme der Aufgabe, zum Beispiel:

```python
def steps(page, sent):
    page.get_by_label("Tief (mg/dL)", exact=True).fill("72")
    page.get_by_role("button", name="Speichern").click()
    page.wait_for_timeout(400)
    assert sent[0][0:2] == ("POST", "/api/settings/thresholds"), sent
    assert sent[0][2]["low"] == 72
```

Danach ein Commit je Aufgabe (`feat(next): …`), **nicht pushen**. Ein Push rollt die Testversion aus und passiert nach der Durchsicht.

## 3. Bausteine

Vorlage für jede Formularseite: **`src/routes/next/mehr/grenzwerte/+page.svelte`**. Laden, Fehler, Speichern und Meldung genauso bauen.

| Baustein | Zweck |
|---|---|
| `Page.svelte` | Seitenrahmen: `title`, optional `back`, optional Snippet `action` |
| `Segments.svelte` | Umschalter: `label`, `options: {value, text}[]`, `value`, `onselect` |
| `Curve.svelte` | Kurve. Feste Fenster: `ahead={0}`. Extras: `windows`, `compare` |
| `Icon.svelte` | Namen stehen in der Datei. Neue Symbole nur, wenn die Aufgabe es sagt |
| `shell.svelte.ts` | `getShell()`: `open(label, snippet)` öffnet ein Blatt, `close()`, `say(text)`, `live`, `saved` |
| `live.svelte.ts` | `shell.live`: `limits`, `clock`, `last`, `zone`, `profiles`, `profileId`, `reload()` |
| `request.ts` | `request<T>(pfad, methode?, body?)` → `{ok: true, data}` oder `{ok: false, error}`, wirft nie |
| `history.ts` | Zeiträume, Filter, Gruppierung, `isEditable`, `editChanges`, `insulinWindows` |
| `trends.ts` | Kachelnamen, `streakText`, `stockItems`, `shortestStock`, `scoreTips`, `accuracyText` |
| `rules.ts` | `toNumber` und alle Formularprüfungen |
| `push.ts`, `mlJob.ts`, `wakeLock.svelte.ts` | Push, Trainingsläufe, Bildschirm anlassen |
| `paths.ts` | `BASE`. Interne Links immer `` `${BASE}/…` `` |
| `controls.css` | `c-group`, `c-row`, `c-value`, `c-field`, `c-switch`, `c-hint`, `c-error`, `c-primary`, `c-secondary`, `c-danger` |

Farben nur über `var(--ink)`, `--muted`, `--line`, `--press`, `--paper`, `--ok`, `--high`, `--low`, `--peak`. Keine Karten, keine Schatten, keine Rahmen außer `--line`.
Bewegung: `slide` aus `svelte/transition` mit `duration: prefersReducedMotion.current ? 0 : 260`.
Zahlen mit `decimal()` aus `glucose.ts` (Komma statt Punkt).
In Snippets für Blätter beginnt der Inhalt mit `<h2>`. `h2` im Blatt: `padding: 4px 0 14px; font-size: 22px`.

---

## 4. Aufgaben

Reihenfolge einhalten. „Modell“ ist die Empfehlung.

### V1 Logbuch im Verlauf (erledigt)
**Dateien:** neu `src/lib/next/LogList.svelte`, ändern `src/routes/next/verlauf/+page.svelte`.
Kurve, Blättern und Laden sind dort fertig und bleiben unverändert.

- `LogList` bekommt `groups: DayGroup[]` und `onselect(log)`. Je Gruppe ein `section.c-group` mit `h2` = Tag, darunter je Eintrag ein `button.c-row`: Uhrzeit (`clockTime`), Text (`log.notes || ENTRY_NAME[log.entry_type]`), rechts `entryAmount(log)`. `log.sync_state` gesetzt: rechts „wartet“.
- Alarme, Erfolge und Notizen haben keine Menge.
- Lange Notizen höchstens zwei Zeilen (`-webkit-line-clamp: 2`).
- Einträge in der Seite: `sortLogsByCreatedAtDesc([...logs, ...wartende])` aus `#lib/stores/pendingLogs.js`, wobei wartende (`$pendingLogEntries`) nur zählen, wenn `created_at` zwischen `range.start` und `range.end` liegt. Dann `groupByDay(…, filters, live.clock)`.
- Filter: unter der Kurve eine waagerecht scrollbare Reihe aus sechs Knöpfen (`aria-pressed`, 44 px hoch) in der Reihenfolge von `FILTER_LABEL`, Startwert `DEFAULT_FILTERS`.
- Beim Ziehen auf der Kurve wird der nächstgelegene Eintrag (höchstens 20 Minuten entfernt) mit `background: var(--press)` hervorgehoben, ohne zu scrollen.
- Leer: „Keine Einträge in diesem Zeitraum“.

**Abnahme `/next/verlauf`:** „Pasta“ sichtbar, „Alarm: hoch“ nicht; nach Tipp auf „Alarme“ schon. Nach „Woche“ gibt es mehrere Tage.

### V2 Eintrag bearbeiten und löschen (erledigt)
**Dateien:** neu `src/lib/next/LogEditor.svelte`, ändern `src/routes/next/verlauf/+page.svelte`.

- Tipp auf eine Zeile öffnet das Blatt über `shell.open('Eintrag', snippet)`. `LogList` hat dafür schon `onselect`, in der Seite ist es noch leer.
- `isEditable(log)`: Felder Menge (nicht bei Notiz, `inputmode="decimal"`, Start `decimal(log.value)`), Uhrzeit (`type="time"`, Start `timeInput(log.created_at)`), Notiz. Speichern: `editChanges(log, form, Date.now())`. Bei `error` anzeigen; bei leeren `changes` nur schließen; sonst `request('/api/log/' + log.id, 'PATCH', changes)`.
- Nicht bearbeitbar: nur Anzeige von Zeit, Text und Menge, dazu der Satz „Dieser Eintrag lässt sich nicht ändern.“
- Löschen: `c-danger`. Erster Tipp ändert den Text in „Wirklich löschen?“, erst der zweite sendet `request('/api/log/' + log.id, 'DELETE')`.
- **Wartende Einträge (`isPending`) haben noch keine echte ID: weder PATCH noch DELETE anbieten**, nur „Wird übertragen, sobald du online bist.“
- Nach Erfolg: `shell.close()`, `shell.say('Gespeichert')` oder `'Gelöscht'`, `live.refresh()`, Liste neu laden.

**Abnahme:** Menge von „Pasta“ auf `5` → genau ein `PATCH /api/log/1` mit `{"value": 5}`. Löschen sendet erst beim zweiten Tipp. Die Notiz „KE-Faktor von …“ zeigt keine Felder.

### V3 Wirkdauer und frühere Prognosen (erledigt)
**Dateien:** `src/routes/next/verlauf/+page.svelte`.

- `windows`: nur bei `span === 'day'`, `insulinWindows(logs, stunden)`, Stunden aus `GET /api/settings/global` → `insulin_action_hours`. Schlägt das Laden fehl, keine Balken.
- Schalterzeile (`label.c-row` mit `input.c-switch`) „Frühere Prognosen (30 min)“, nur bei Tag und `offset === 0`. An: `GET /api/dashboard/predictions/history?horizon=30&hours=24` → `{timestamp, predicted_sgv}[]` → `compare: {t, v}[]`. Aus oder geblättert: `compare={[]}`.

**Abnahme:** Schalter an → gestrichelte zweite Linie im Bild. Nach „Zurückblättern“ ist der Schalter weg.

### T1 Trends (erledigt)
**Dateien:** `src/routes/next/trends/+page.svelte`, neu `src/lib/next/RangeBar.svelte`.

- Oben `Segments` „Heute“, „7 Tage“, „14 Tage“, „30 Tage“. Laden mit `request<StatsData>('/api/dashboard/stats?start=…&end=…')`: Heute ab Mitternacht, sonst `jetzt − n Tage`. Schutz vor überholten Antworten wie in `verlauf/+page.svelte`.
- Hauptfläche: `tir_percent` groß (64 px, Gewicht 700) mit „im Zielbereich“, darunter `RangeBar` aus `tir_below`, `tir_percent`, `tir_above` (16 px hoch, rund, `--low`/`--ok`/`--high`, Breiten animiert) und den drei Zahlen als Text.
- Darunter `c-row`-Zeilen in der Reihenfolge `TILE_ORDER` mit `TILE_LABEL`, Wert rechts:

| Kachel | Wert |
|---|---|
| `tir` | ist die Hauptfläche, keine Zeile |
| `gmi` | `decimal(gmi) %` |
| `min-mean-max` | `min / mean / max`, gerundet |
| `prediction` | „In 60 min etwa X“ aus `fetchPrediction(60)`: **letzter** Punkt `points.at(-1)`, nur bei `status === 'ready'` und `!live.stale` |
| `daily-score` | `daily_score.total` Punkte |
| `streak` | `streakText(streak_hours)` |
| `badges` | „n von m“ aus `achievements` |
| `readings` | `readings` |
| `insulin-stock` | `shortestStock(stockItems(insulin_stock))`: „Name, n Tage“, bei `low` fett |

- Fehlender Wert: „keine Daten“, nie 0.
- Letzte Zeile „AGP-Bericht“ → `/report`.
- Hinweis unter der Hauptfläche: „Zielbereich hier fest 70 bis 180 mg/dL“ (so rechnet der Server, unabhängig von eigenen Grenzwerten).

**Abnahme `/next/trends`:** „78,4“, „6,7 %“, „12 Std. 30 min“, „Basalinsulin, 9 Tage“ sichtbar.

### T2 Detailblätter (erledigt)
**Dateien:** neu `src/lib/next/TrendDetail.svelte` (Props `tile`, `stats`, `prediction`), ändern `trends/+page.svelte`.
Zeilen `tir`, `daily-score`, `streak`, `badges`, `prediction`, `insulin-stock` werden Knöpfe, die `shell.open(TILE_LABEL[tile], snippet)` aufrufen. `gmi`, `min-mean-max`, `readings` bleiben reine Anzeige.

- `daily-score`: `breakdown` als Zeilen (Label, `+points`), sieben Balken aus `weekly_scores`, darunter `scoreTips(daily_score)`.
- `streak`: aktuell, seit (`dateTimeText(streak_started_at)`), Rekord, Rekord am.
- `badges`: freigeschaltete zuerst. Gesperrte mit `opacity: .5` und dem Wort „gesperrt“.
- `prediction`: Werte für 30, 60, 120 min (je letzter Punkt), `accuracyText(model_mae)`, Satz „Nur eine Schätzung, kein Ersatz für eine Messung.“
- `insulin-stock`: je `stockItems` eine Gruppe mit `rows`, dazu Link zu `${BASE}/mehr/vorraete`.

**Abnahme:** Jedes Blatt öffnet sich ohne JS-Fehler, Serie zeigt „47 Std. 30 min“ als Rekord.

### T3 Kacheln wählen (erledigt)
**Dateien:** `trends/+page.svelte`.
Knopf „Anpassen“ im Snippet `action` öffnet ein Blatt mit `c-switch` je `TILE_ORDER`.

- Laden: `GET /api/settings/preferences` → `dashboard_tiles` über `parseDashboardTiles` aus `#lib/dashboardTiles.js`. `null` bedeutet: alle an.
- Speichern: `PUT /api/settings/preferences` mit `{dashboard_tiles: […]}`. **`graph` und `logbook` unverändert mitsenden, falls sie vorher enthalten waren**, sonst verschwinden sie in der alten Ansicht. Bei `null` vorher gelten beide als enthalten.
- Nur dieses eine Feld senden. Bei Fehler Schalter zurückstellen.

**Abnahme:** GMI aus → `PUT` enthält `graph` und `logbook`, aber nicht `gmi`; die Zeile verschwindet.

### M1 Übersicht Mehr (erledigt)
**Dateien:** `src/routes/next/mehr/+page.svelte`; Platzhalterseiten nicht anlegen, Links dürfen bis zur jeweiligen Aufgabe ins Leere gehen.
Vier `c-group` mit `a.c-row` und `Icon name="next"` rechts:

- **Alltag:** Grenzwerte `grenzwerte`, Behandlung `behandlung`, Vorräte `vorraete`, Darstellung `darstellung`
- **Alarme:** Profile `profile`, Push `push`, Anrufe `anrufe`
- **Verwaltung:** Konto `konto`, Benutzer `benutzer`, Prognose `prognose`
- **Info:** Hilfe `hilfe`, Was ist neu `neu`

Rolle aus `GET /api/auth/me` → `role` (`patient`, `observer`, `admin`). „Benutzer“ und „Prognose“ nur bei `admin`, „Vorräte“ nicht bei `patient`.
Unten `c-hint` mit Version aus `GET /api/version`.

**Abnahme `/next/mehr`:** mit `--role patient` fehlen Benutzer, Prognose und Vorräte.

### M2 Behandlung (erledigt)
**Dateien:** neu `src/routes/next/mehr/behandlung/+page.svelte`.
Diese Werte steuern Insulin-Vorschläge.

- Laden: `GET /api/log/carb-factor` → `current.factor`, `GET /api/settings/global` → `correction_factor`, `insulin_action_hours`, `compression_low_enabled`, und die Rolle. **Scheitert eine Anfrage, kein Formular.** `factor === null`: Feld leer.
- KE-Faktor mit Hilfetext `carbFactorExample(toNumber(…))`, Korrekturfaktor mit `correctionExample(…)`, beide live. Wirkdauer in Stunden. Schalter „Kompressionstiefs erkennen“.
- Patient darf nur den KE-Faktor ändern: übrige Werte als Text anzeigen. Geprüft wird trotzdem mit allen geladenen Werten.
- Vor dem Senden `treatmentProblem(…)`.
- **Nur Geändertes senden:** `POST /api/log/carb-factor` `{factor}` nur bei neuem Faktor (jeder Aufruf erzeugt einen Verlaufseintrag), `POST /api/settings/global` nur mit geänderten Feldern. Nacheinander, nicht parallel. Scheitert der zweite Aufruf, genau sagen, was gespeichert ist.
- Nach jedem erfolgreichen Aufruf die Vergleichswerte aktualisieren.
- Nicht für Patienten: Zeile „Letzte 12 Stunden neu laden“ → `POST /api/settings/libre/reload-history`.

**Abnahme `/next/mehr/behandlung`:** KE-Faktor `1,4` → genau ein POST mit `{"factor": 1.4}`. Wert `0` → Fehler, kein POST. Ohne Änderung kein POST. `--role patient`: nur ein Eingabefeld.

### M3 Vorräte (erledigt)
**Dateien:** neu `src/routes/next/mehr/vorraete/+page.svelte`.
Felder `insulin_stock`, `basal_stock` (Einheiten), `needle_stock`, `sensor_stock` (Stück, ganze Zahlen), `low_stock_days` (1 bis 365, ganze Zahl, Pflicht). Laden und Speichern über `/api/settings/global`.

- Leeres Feld = `null` = „nicht verfolgen“.
- Prüfung: `stockProblem({…}, ['Spritzenköpfe', 'Sensoren'])`, Schlüssel sind die angezeigten Namen.
- **Nur geänderte Felder senden:** Eine neue Zahl startet die Zählung neu.
- Hinweis: „Trag ein, was gerade da ist. Ab dem Speichern wird der Verbrauch abgezogen.“

**Abnahme:** Sensoren `3` → POST-Body exakt `{"sensor_stock": 3}`. Sensoren leer → `{"sensor_stock": null}`.

### M4 Darstellung (erledigt)
**Dateien:** neu `src/routes/next/mehr/darstellung/+page.svelte`, neu `src/lib/next/accent.ts`, ändern `src/routes/next/+layout.svelte`.

- `Segments` Automatisch/Hell/Dunkel → `color_mode` `auto|light|dark`, wirkt sofort: `data-theme` am `document.documentElement` setzen, bei `auto` entfernen; `localStorage['bgmon_color_mode']`.
- Akzentfarbe je für Hell und Dunkel (`input type="color"`, 44 px) mit „Zurücksetzen“ → `color_primary_light`, `color_primary_dark`, `localStorage['bgmon_color_primary_light' | '…_dark']`.
- `accent.ts`: reine Funktion `accentStyle(hex)` → `--accent:…;--accent-ink:…` oder `''`. `--accent-ink` ist `#fff` oder `#101614`, je nachdem, was nach WCAG den höheren Kontrast hat. Ungültiger Wert ergibt `''`. Mit Vitest-Test (`#ffff00` → dunkel, `#1b3a8f` → weiß).
- Layout: `style={accentStyle(…)}` auf `.nx`, **außer bei `live.zone === 'crit'`**.
- Stummschalten-Standard: 5, 10, 15, 20, 30, 60 min → `snooze_default_minutes`.
- `PUT /api/settings/preferences` immer nur mit dem geänderten Feld. Hintergrundfarbe gibt es nicht mehr, vorhandene Werte nicht löschen.

**Abnahme:** „Dunkel“ → Seite wird sofort dunkel, PUT `{"color_mode": "dark"}`.

### M5 Alarmprofile (erledigt)
**Dateien:** neu `src/routes/next/mehr/profile/+page.svelte`, neu `src/lib/next/ProfileEditor.svelte`.

- Liste aus `GET /api/notifications/profiles` (`id, name, icon, start_time, assignments[], webhook_token`). Aktives Profil (`live.profileId`) mit „aktiv“. Tipp öffnet den Editor als Blatt.
- Editor: Name (1 bis 100 Zeichen), Symbol (höchstens 4 Zeichen), Beginn (`type="time"`, leer = `null`).
- Je Schwelle ein `select` mit Aus/Push/Anruf (`push`, `call`): `critical_low` „Kritisch tief“, `low` „Tief“, `high` „Hoch“, `critical_high` „Kritisch hoch“, `no_data` „Keine Daten“, `no_basal` „Basal fehlt“.
- Steht `critical_low` auf Aus: `c-error` „Bei kritisch tiefen Werten kommt dann kein Alarm.“ Speichern bleibt möglich.
- Speichern: `PATCH /api/notifications/profiles/<id>` mit `{name, icon, start_time, assignments}`. **`assignments` ersetzt die ganze Liste**, deshalb immer alle aktiven Schwellen senden.
- Neu: `POST /api/notifications/profiles` mit `{name, icon: '🔔', assignments: []}`, danach gleich den Editor öffnen.
- Löschen mit zwei Tipps. Das aktive Profil nicht löschbar: „Aktiviere zuerst ein anderes Profil.“
- Webhook: Knopf „Webhook-Adresse kopieren“, URL wie `webhookUrl()` in `SettingsDialog.svelte`. Die Adresse nicht anzeigen, sie ist ein Geheimnis.
- Nach jeder Änderung `live.reload()`. Auf einer Kopie arbeiten, nicht auf dem Listenobjekt.

**Abnahme:** Profil „Tag“, Tief auf Anruf → PATCH enthält genau `high: push`, `critical_low: call`, `low: call`.

### M6 Push und Anrufe (erledigt)
**Dateien:** neu `src/routes/next/mehr/push/+page.svelte`, neu `src/routes/next/mehr/anrufe/+page.svelte`.

- Push: `!pushSupported()` → „Push geht nur in der installierten App über HTTPS.“ Sonst Status aus `pushActive()`, Schlüssel vorab aus `GET /api/alarms/vapid-public-key`. Leer → „Push ist auf diesem Server nicht eingerichtet.“ Ein-/Ausschalten mit `enablePush(key)`/`disablePush()`, **direkt im Klick, vorher kein `await`**. Test: `POST /api/alarms/test-push`.
- Anrufe: eigene Nummer aus `/api/auth/me` → `phone_number`, Auswahl aus `GET /api/settings/twilio/numbers` (`numbers`, `current`). `POST /api/settings/twilio` `{from_number, phone_number}`. Testanruf `POST /api/settings/twilio/test` nur, wenn nichts ungespeichert ist, mit zwei Tipps, weil wirklich ein Telefon klingelt.

**Abnahme:** Testanruf sendet erst beim zweiten Tipp. Beide Seiten ohne JS-Fehler.

### M7 Konto (erledigt)
**Dateien:** neu `src/routes/next/mehr/konto/+page.svelte`.
Laden aus `/api/auth/me`. Drei getrennte Formulare mit eigenem Knopf und eigener Fehlermeldung:

- Name → `PUT /api/users/<id>` **nur** `{display_name}`, nicht leer
- E-Mail → `POST /api/settings/email` `{email}`
- Passwort → `passwordProblem(…)`, dann `POST /api/settings/password` `{current_password, new_password}`, danach Felder leeren. `autocomplete="current-password"` und `"new-password"`.

Abmelden: `c-danger`, zwei Tipps, `logout()` aus `#lib/auth.js`. Warten noch Einträge (`$pendingLogEntries.length > 0`), vorher warnen: „n Einträge sind noch nicht übertragen.“

**Abnahme:** ungleiche Passwörter → Fehler, kein POST.

### M8 Benutzer (erledigt)
**Dateien:** neu `src/routes/next/mehr/benutzer/+page.svelte`.
`GET /api/users` (ohne Schrägstrich am Ende). Nur `admin`, sonst Hinweis statt Inhalt. Anlegen: `POST /api/users` `{email, password, role, display_name}`, Passwort mindestens 6 Zeichen, Rolle Begleitung (`observer`) oder Patient (`patient`). **Gibt es schon einen Patienten, „Patient“ nicht anbieten.** Keine Rollenänderung, kein Löschen.

**Abnahme:** Auswahl „Patient“ fehlt mit den Testdaten; Anlegen sendet `role: observer`.

### M9 Prognose-Training (erledigt)
**Dateien:** neu `src/routes/next/mehr/prognose/+page.svelte`.
Nur `admin`. Zwei Knöpfe über `runJob('train' | 'evaluate', onProgress, signal)`. `AbortController` in `onMount` anlegen und beim Verlassen abbrechen; bei `error === ''` nichts anzeigen. Währenddessen beide gesperrt, Fortschritt mit `progressPct`, `stageLabel`, `fmtDuration` aus `#lib/mlProgress.js`.

- Training: `metrics[]` (`horizon`, `model_mae`, `baseline_mae`), `samples`, `duration_s`.
- Auswertung: `summaries[]` (`horizon`, `mae`, `matched_points`), `window_days`, `evaluated_runs`. `quality` und `versions` wie `SettingsDialog.svelte:1873-1925`, mit den Helfern, die dort importiert sind.

**Abnahme:** Klick auf Training sendet genau einen POST auf `/api/settings/ml/train`.

### M10 Hilfe und Was ist neu (erledigt)
**Dateien:** neu `src/routes/next/mehr/hilfe/+page.svelte`, neu `src/routes/next/mehr/neu/+page.svelte`.

- Hilfe: `<details>` mit `<summary class="c-row">`. Themen: Werte und Farben, Eintragen, Verlauf, Alarme und Push, Prognose, Familienansicht. Nur beschreiben, was es in `/next` gibt. Farben: Grün im Ziel, Gelb hoch, Orange tief, Rot kritisch, Grau veraltet.
- Was ist neu: `getVisibleWhatsNewEntries(version)` und `markVisibleWhatsNewSeen(version)` aus `#lib/whatsNew/`, Version aus `/api/version`.

### R1 Login (erledigt)
**Dateien:** neu `src/routes/next/login/+page.svelte`, ändern `src/routes/next/+layout.svelte`.
Logik aus `src/routes/login/+page.svelte` übernehmen, inklusive `safeLoginTarget`, Ziel ohne `next`: `HOME`. Auf `${BASE}/login` zeigt das Layout nur die Seite: keine Tableiste, **kein `live.start`**. Nach dem Login muss `live.start` laufen, also als `$effect` abhängig von „ist Login-Seite“, mit Aufräumfunktion. Die 401-Umleitung zeigt auf `${BASE}/login`. Falsches Passwort: „E-Mail oder Passwort stimmt nicht.“

**Abnahme:** `/next/login` löst keine `/api/dashboard`-Anfragen aus.

### R2 Hinweis auf neue Version (erledigt)
**Dateien:** neu `src/lib/next/version.svelte.ts`, ändern `src/routes/next/+layout.svelte`.
`GET /api/version` beim Start, alle 5 Minuten und bei Rückkehr in die App. Weicht sie von der **beim Start gelesenen** ab, Leiste über der Tableiste: „Neue Version“ mit „Laden“ → `location.reload()`. Nie automatisch neu laden und nicht zeigen, solange ein Blatt offen ist. Kein `localStorage`.

### R3 Große Anzeige und 120 Minuten (erledigt)
**Dateien:** neu `src/routes/next/gross/+page.svelte`, ändern `src/routes/next/+page.svelte`, `src/routes/next/+layout.svelte`.

- Tipp auf die große Zahl → `${BASE}/gross`: Zahl bildschirmfüllend mit `Digits`, Pfeil, Alter, Prognose für 30, 60, 120 min. Ohne Tableiste, mit Schließen-Knopf. `data-zone` wie auf der Startseite.
- `WakeLock`: in `onMount` `set(true)` und `watch()` zurückgeben.
- Veraltet: grau, Text „Veraltet“, keine Prognose.
- 120 min per `fetchPrediction(120)` nur auf dieser Seite, **letzter Punkt**. Die Kurve auf „Jetzt“ bleibt bei 60 min.

### R4 Familienansicht (erledigt)
**Dateien:** neu `src/routes/next/family/[...token]/+page.svelte`, ändern `src/routes/next/+layout.svelte` (ohne Tableiste und `live.start`, wie R1).
Öffentlich und ohne Login: nur `fetch('/api/family/<token>')`, **nie `apiFetch`**. Alle 30 Sekunden. Zahl, Pfeil (`trendOf`), Alter, Durchschnitt, Zielbereich. **Älter als 15 Minuten: grau und „Veraltet“** (fehlt in der alten Ansicht). Feste Grenzen 54/70/180/250 über `zoneOf`.

### R5 Bericht (erledigt)
**Dateien:** `src/routes/report/+page.svelte`, nur Markup und Styles innerhalb von `.no-print`.
Kopf mit Zurück zu `${BASE}/trends`, Schnellwahl 7/14/30 Tage, Datumsfelder, Knöpfe im neuen Stil. `theme.css` und `controls.css` importieren, `.nx` nur um den Bedienteil. `ReportView`, Drucken, PDF und Teilen unverändert.

**Abnahme:** `git diff --stat` zeigt nur diese Datei; die Druckansicht (`page.emulate_media(media="print")`) ist vorher und nachher gleich.

### U1 Umschalten (nicht an ein kleines Modell geben)
Erst nach Daniels Freigabe und dem Test auf dem iPhone 13 mini. Entscheidet über Alarme in Produktion.
`BASE = ''`, Routen verschieben, alte Ansicht nach `/alt`, Push-Klickziel, `/login`, `/family/<token>`, Prerender-Liste, `start_url`, „Was ist neu“, `bgmon-next` abbauen.

---

## 5. Durchsicht nach jeder Aufgabe

Ein stärkeres Modell oder ein Mensch liest den Diff:

- Nur erlaubte Dateien geändert, keine neue Fachlogik in `.svelte`
- Kein Formular bei Ladefehler, nur geänderte Felder gesendet
- Keine doppelte Anfrage bei schnellem Doppeltipp (Knopf während des Sendens gesperrt)
- Bilder in hell, dunkel und 375×629 angesehen

Pflicht vor dem Push bei **V2, M2, M5, R3, R4**.

## 6. Startprompt

> Arbeite in `~/development/bgmon` auf `feat/frontend-next`. Lies `docs/plans/frontend-next.md` Abschnitt 1 bis 3 vollständig, dann nur Aufgabe **<ID>**. Lies danach `frontend/src/routes/next/mehr/grenzwerte/+page.svelte` als Vorlage und die genannten Bausteine. Setze genau diese Aufgabe um, schreibe die Abnahme als `/tmp/steps.py`, führe alle Prüfungen aus Abschnitt 2 aus und sieh dir die Bilder an. Ein Commit, kein Push. Berichte: geänderte Dateien, Ausgabe der Prüfungen, offene Punkte.
