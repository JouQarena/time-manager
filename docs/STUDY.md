# Study mode

Study mode is a dated sitting: on this date, at this time, study this subject,
with these applications and these websites allowed and nothing else. It is
deliberately separate from a usage rule. A rule answers "how much of this app
is allowed today"; a sitting answers "right now, this is the whole list".

## What a sitting is

- **Dated, local wall clock.** `date` and `start_time` are the machine's own
  day and clock, so a sitting moves with the machine instead of firing an hour
  off after a daylight-saving change.
- **An allow-list of applications.** Everything else the user owns is dealt
  with according to the study mode (below). Windows-critical images, extra
  protected processes, Time Manager itself and its PDF reader are never touched.
- **A website setting: Block all, Only the allowed websites, or Open
  internet.** Block all is the default for a new sitting. Open internet adds no
  study restriction of its own; ordinary site rules still apply. See
  "Websites during a sitting: three settings".
- **A pomodoro cycle**, optional, dividing the sitting's own time into work and
  breaks. Breaks are counted inside the window, never added to it.

## Strict close and Overlay

`study_mode` in Settings, under Monitoring, "When an app is not allowed":

| Mode | What happens to an app outside the allow-list |
| --- | --- |
| `strict_close` (default) | It is terminated. Apps that were already open before the sitting started are included, and so are games: there is no exemption for either. |
| `overlay` | It is covered by the study surface instead of being closed. |

The default applies to every profile, including one stored before the choice
existed: an absent `study_mode` reads as `strict_close`. The runner reads the
setting on every tick, so changing it applies at once rather than at the next
start.

## Away, breaks and the wait

Three different things happen to the allow-list, and they are not the same:

- **Away** (nobody at the keyboard for `study_away_pause_seconds`, default
  120 s): the sitting's remaining time freezes, and the allow-list keeps
  holding. Walking away does not reopen the machine. It resumes by itself when
  the user is back.
- **A pomodoro break**: the allow-list is released for the length of the break,
  and the screen says so ("Break: the apps are open until it ends").
- **The wait after a break**: the sitting stands still and nothing is enforced
  until the user presses «كمل». Pressing it re-arms the allow-list immediately.

## Weekly recurrence

A sitting can be a one-time date or a weekly rule.

- A `StudySchedule` holds the rule: subject, name, start time, duration,
  recurrence (`ONCE` or `WEEKLY`), weekdays (ISO 1-7, Monday first), an optional
  end date, and the application and website lists.
- The rule is **materialised**: its dates inside an eight-week horizon become
  ordinary dated sittings, each remembering `schedule_id`. The runner, the
  history and the reader only ever see dated sittings, so nothing about the
  existing behaviour changes.
- Syncing is idempotent. Editing a rule updates future sittings in place and
  removes future dates the rule no longer produces. **Sittings that have
  already started are never touched**: history survives an edit to the rule.
  Deleting a rule deletes only its future sittings; the past keeps its rows and
  their `schedule_id` becomes NULL.

## No two sittings over the same minutes

Two sittings cannot both hold the allow-list, so the app refuses to create one
that overlaps another: `add_study_session_checked` and
`update_study_session_checked` raise `StudyOverlap`, and the session editor
shows it as "Another sitting already covers that time." A generated sitting
that would clash is skipped and reported, never forced in.

The **plan importer** is the one exception, on purpose: it reports overlapping
entries in `ImportResult.overlaps` and imports them anyway, because refusing a
whole plan over one clash would lose the other ninety entries.

## Websites during a sitting: three settings

Each sitting, and each weekly rule, carries an explicit website setting, chosen
in the editor and stored with it:

| Setting | What it does |
| --- | --- |
| **Block all websites** (`block_all`) | The default for a new sitting. Every site is outside the list. |
| **Only the allowed websites** (`allowlist`) | Only the hosts in the sitting's list are allowed. An empty list allows nothing. |
| **Open internet** (`open`) | Study mode adds no website restriction of its own. |

Two rules that must not be lost:

- **The setting is never inferred from an empty list.** "No allowed websites"
  under *Only the allowed websites* means no site is allowed; that is a
  different thing from *Open internet*. The policy travels to the extension on
  every `STUDY_STATE` as `website_policy`, by name.
- **Open internet does not override the ordinary site rules.** Open internet
  means study mode adds no website restriction of its own; a normal rule that
  blocks a site still blocks it.

The browser extension is how a website setting is enforced. If it is not
connected, **Block all** and **Only the allowed websites** cannot be enforced,
so the browser is closed for the length of the sitting (it is closed even when
it is on the application allow-list, which is the usual case: he needs the
browser to read the allowed sites). **Open internet** leaves the browser alone,
connected or not.

The three values live in `app/core/study/models.py` as `WEBSITE_BLOCK_ALL`,
`WEBSITE_ALLOWLIST` and `WEBSITE_OPEN`, with `DEFAULT_WEBSITE_POLICY` naming the
default for a new sitting.

### What the upgrade does to a sitting stored before this existed

A sitting written by an earlier build had no website setting, and in practice
no website restriction. On the v9 upgrade those rows are given **Open
internet**, stored as a visible choice rather than left blank, so the editor
shows what the sitting actually did and he can change it. Nothing is silently
switched to Block all.

## The PDF library

A plan names a document per subject ("المنطق.pdf"). The chosen file is **copied**
into `study/` inside the profile:

- deduplicated by SHA-256, so importing the same book twice costs one file,
- written atomically (temp file in the same directory, then rename),
- validated (`%PDF-` header) before it is accepted,
- recorded with its original path as `source_path`, so the screen can say where
  it came from.

The reader opens the copy and the page counter is keyed by it, so moving or
deleting the original no longer breaks a sitting. A profile written before the
library holds the picked path; the first use copies it in and **moves the page
progress with it** (`move_study_progress`).

### Backups

`Database.backup()` copies the SQLite file. `AgentService.backup()` then writes
`timemanager-<stamp>-study.zip` beside it, containing that database copy **and**
every document in the library. Rows that point at PDFs are useless without the
PDFs, so the two travel together and cannot be restored a version apart.

## Schema v9

Additive and idempotent, in both directions:

- `study_sessions` gains `schedule_id`, `allowed_domains_json`,
  `counted_domains_json`, all with defaults that mean "no schedule, no website
  rule";
- `study_file_paths` gains `library_path`, `source_path`, `digest`;
- `study_schedules` is new, plus a partial unique index on
  `(schedule_id, date)`.

Columns are added before the index that uses them (a v8 file cannot index a
column it does not have yet), and nothing is dropped or rewritten, so an older
build opens the same file and reads every row it knew about. The page progress
and the path lookup keep their old values. `tests/test_schema_v9.py` builds a
v8 profile by hand, upgrades it, and checks the rows, the progress, a second
run, and an older build's SELECT.

## Importing a plan

`instinct-study-plan/1` entries may be:

- `recurrence: "ONCE"` with `one_time_date` — one dated sitting;
- `recurrence: "WEEKLY"` with `weekdays` (1-7, Monday first) and
  `one_time_date` as the first possible date — a schedule plus its horizon.

Both may carry `allowed_domains` and `counted_domains`. Earlier builds refused
both of those; v9 stores them.
