# Changelog

All notable changes to Madhura are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [2.3.0] — unreleased

Plan your day by talking to Claude or Codex, see why it matters in every reminder, and sessions that never pause by themselves.

### Added

- **Claude and Codex can plan your day** (Settings → Connections). Connect the Claude app, Claude Code or Codex with one button, then just talk: *"Plan my day"*, *"Move the report to Friday"*, *"I took my meds"*. Every change happens in the open Madhura window and is announced. Off until you connect, and one switch turns it off again.
- **"What if I don't?"** Write what happens if you skip a habit, a goal or a block, in your own words. Madhura shows it with every reminder: habit reminders, check-ins, planning nudges, strict mode and the running session. Nobody but you writes these.
- **Plan: your goals day by day, linked like a chain** (<kbd>Ctrl</kbd>+<kbd>2</kbd>). Add a goal in one line (*"Call @Riya 15:00 30m"*), give it a person, a time and a length, and drag it along the chain or to another day. Goals with a time stay in time order; the others stay where you put them.
- **Reminders for planned goals** when their time comes, with your *What if I don't?* and one click to start (Settings → Accountability).

### Changed

- **Madhura never pauses a session by itself.** Missed check-ins, being away and sleep no longer pause it; time the computer was asleep still isn't counted. The old behavior is Settings → Check-ins → *Pause when I seem away* (off).
- **Quitting doesn't pause it either.** The session carries on at the next start, without the time in between.
- **A session that goes on the next day counts for both days**: what you did yesterday stays with yesterday, and the rest counts for today. It is still one session: finishing shows all of it, and abandoning discards all of it.
- *Export everything* includes your preferences.
- **Shortcuts moved by one** to make room for Plan: Habits is now <kbd>Ctrl</kbd>+<kbd>3</kbd>, Insights <kbd>Ctrl</kbd>+<kbd>4</kbd> and Settings <kbd>Ctrl</kbd>+<kbd>5</kbd> (<kbd>Ctrl</kbd>+<kbd>,</kbd> still works).
- The next goal in the chain is offered by name after a session, on a break and in nudges. A goal you skipped waits until the others are done, unless you move it.

### Fixed

- Quitting while another program was connected to Madhura could log an error.
- Restoring a backup made during a session started that old session running again. It now waits paused.
- The plan card kept a goal's old length and project after they were changed on its row.
- The plan card was empty after Madhura was started, although a goal was next.

## [2.2.1] — 2026-12-15

### Fixed

- **Sessions no longer pause while you're working.** Two unanswered check-ins paused the session even when you were typing or using the mouse the whole time (with *Keep nudging when I'm away* on, the default, Madhura never checked). Now an unanswered check-in only counts towards pausing if there was no keyboard or mouse input since it appeared; it's still recorded as missed. Strict mode keeps pausing on a missed check-in.

## [2.2.0] — 2026-12-08

Check-ins as often as every 30 seconds, and nudging that never stops while you're away.

### Added

- **Check-ins every 30 seconds, 1 minute or 2 minutes** (Settings → Check-ins → *Interval*), next to the 5–30 minute choices. An open check-in never stays up longer than the interval, so *every 30 sec* really asks every 30 seconds.
- **Keep nudging when I'm away** (Settings → Accountability, on by default). Check-ins, planning nudges and habit reminders keep coming while you're idle, away from the computer or in a full-screen app. *Quiet for 1 hour* still holds them; turning the switch off brings back the old wait-until-you're-back behavior.
- **"Back on <task>?"** When missed check-ins (or being away at the end of a block) pause a session, Madhura keeps asking every interval of clock time until you answer. *Back on it* or *Focusing back* resumes the session and is recorded; an unanswered one isn't, because paused time never counts.

### Fixed

- A session that paused while you were away stopped all nudging until you came back ([#3](https://github.com/snehccurry/Madhura/issues/3)).
- When missed check-ins pause a session, the pause now starts when you went idle if that was before the first miss, so no away time is counted as focus.

## [2.1.0] — 2026-12-03

Strict mode, and Madhura on macOS and Linux as packaged apps.

### Added

- **Strict mode**, a fourth accountability mode next to *Off*, *Gentle* and *Firm* (Settings → Accountability, or the first-run setup).
  - **Between blocks, Madhura covers your screen** with a dimmed backdrop and a card that stays above every window until you choose: plan a block right there (task, length, *Lock in*), start your first Up next task, log a rest, log a meeting, or end the day. It comes up after at most 1 minute between blocks, and for a session paused 5 minutes. It waits for a pause in your typing, and gives you a minute while you're working in Madhura itself.
  - **No snoozing.** The overlay has no snooze, no close button and ignores <kbd>Esc</kbd>. *Snooze nudges* is off in the tray, and *End my day* unlocks only once today's focus goal is met.
  - **Resting is logged, and limited.** *Log rest* starts a Rest block. Rest (including the post-session *Break*) is capped by a daily **rest budget** (45 min by default) and a **longest rest** (15 min), and you can't rest more than twice in a row without a focus block.
  - **Strict check-ins** are spot checks: at most 5 minutes apart, at unpredictable moments (±40%), with no adaptive spacing, and a single missed check-in pauses the session from the moment it was asked.
  - **Strict habit reminders** can't be snoozed or closed, still remind you about habits that are already overdue, and chime again every 5 minutes until you mark them done or skip them.
  - Leaving strict mode during work hours asks you to type *leave strict*.
- **macOS app:** CI builds `Madhura-<version>-macos-arm64.zip` with `Madhura.app`. **Launch at login** now works on macOS too (a LaunchAgent).
- **Linux app:** CI builds `Madhura-<version>-linux-x64.tar.gz` with an `install.sh` that adds Madhura to your app menu and a `madhura` command.
- **Away detection on Linux** (X11 sessions, through the XScreenSaver extension).
- A rest log (kv `rest_log`) of every rest and break, with the time actually taken.

### Changed

- Releases now include Windows, macOS and Linux builds.
- The check-in planner supports a random spread per interval (used by strict mode).

## [2.0.0] — 2026-10-11

Madhura 2.0 is a complete rebuild. It keeps the original idea (plan the hour, stay with it,
check in every 7 minutes, build habits 1% at a time) and rewrites everything around it in Qt 6
(PySide6), with a new design, honest time tracking, local data you can back up and export, and a
Windows build produced by CI.

### Added

- **Planning:** a *Plan your next hour* card whose heading follows the chosen length. It has 15m–90m presets plus a custom length (5–240 min), an optional project, autocompletion from your history and a live *"Ends at … · check-ins every 7 min"* preview.
- **Up next** list for the day: check off, start, reorder, edit, move to tomorrow, carry over unfinished items from earlier days. The next item is filled in when a block ends.
- **Today** card with each finished block and its focus score, a daily goal ring (2 h by default) and a day streak.
- **Parking lot** for stray thoughts captured mid-session (<kbd>C</kbd>), turned into tasks later.
- Labelled **Break / Lunch / Meeting / Admin** blocks (*"Not a focus block?"*).
- **Session view:** a countdown ring, pause/resume, +5 min (sessions up to 8 hours), finish, abandon and hide to the mini timer.
- **Session summary:** a check-in timeline, a note, *Mark done* for Up next tasks, *Keep going +15* and a 5/10/15-minute break. A non-intrusive completion panel appears when the window is hidden, and the summary waits for your return.
- **Check-ins** that never take keyboard focus: inline on the Focus page or as a small corner panel.
  - Optional drift reasons (Phone, Social media, Messages, Email, Browsing, Daydreaming, Other).
  - Adaptive spacing after consistent focus.
  - Unanswered check-ins count as *missed*, and two misses in a row pause the session.
  - Check-ins wait while you present or run a full-screen app (Windows) and in quiet mode.
- **Away detection** (Windows, macOS): after 5+ idle minutes, choose whether to keep or remove the away time.
- **Mini timer:** a floating pill that expands on hover, can be dragged and snaps to edges, remembers its position per monitor, and shows paused, break and done states.
- **Planning nudges:** *Gentle*, *Firm* or *Off*, only during your work days and hours.
  - One-click start of the next planned task.
  - Snooze, *In a meeting…*, *Done for today*.
  - A morning nudge with the first block you planned.
  - A once-a-day *Wrap up your day?* prompt.
- **Habits**, redesigned around *Atomic Habits*:
  - emoji, cue, time or anytime, and repeat days;
  - grouping by time of day;
  - skip without breaking a streak, current and best streaks, last-7-days dots, *"don't miss twice"*;
  - reminders with Done / Snooze / Skip that wait until a focus block ends (unless urgent);
  - habits that complete themselves from focused time;
  - starter suggestions, archive.
- **Insights** for 7 days, 30 days or 12 weeks:
  - focus time, sessions, focus score and habit completion compared with the previous period;
  - a bar chart with your goal line;
  - a *when you focus best* heatmap;
  - top projects and tasks, and what pulls you away;
  - recent sessions with delete and undo;
  - CSV export.
- **Daily wrap-up:** today against your goal, then move or drop unfinished tasks, turn parking-lot notes into tasks, *one thing that went well*, tomorrow's first block, *Shutdown complete*.
- **Weekly recap** card at the start of each week.
- **Onboarding** in four steps: welcome, your day, accountability style, first block.
- **Settings** page in 10 groups, every change applied instantly.
- **Appearance and accessibility:** dark, light or system theme; five accent colors; reduce motion; 12/24-hour time; accessible names for icon buttons and charts.
- **Keyboard shortcuts** for every action, with a shortcuts sheet (<kbd>?</kbd>).
- **System tray** icon showing session progress, with a full menu: start, pause, +5 min, finish, mini timer, *Quiet for 1 hour*, snooze nudges, wrap up, quit.
- **Launch at login** on Windows and Linux; keep running in the tray; start minimized.
- **Single instance:** launching again brings the running window forward.
- **Local SQLite database** in the per-user data folder:
  - daily backups (the newest 7 are kept) and *Restore from backup*;
  - *Export everything* (JSON);
  - *Reset all data* (with a backup first);
  - automatic recovery from a damaged database.
- **Crash-safe sessions:** the running session is saved every 30 seconds and on every change. After a restart it resumes, or pauses with an *away* notice if the gap was long.
- **Import of 1.x habits** (`habits.json`) during onboarding or from Settings.
- **Windows build** with PyInstaller (one folder, app icon, version resource), built by GitHub Actions and published as a release zip for `v*` tags.
- A hidden **`--self-test [REPORT]`** flag that checks an install or build headlessly.
- **`pip install .`** support with a `madhura` command; `python -m madhura`.
- **Development:** about 1,400 automated tests, CI on Linux (Python 3.10 and 3.13) and Windows, deterministic screenshot (`tools/screenshots.py`) and demo-data (`tools/seed_demo.py`) tools, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Bundled typeface:** Inter (SIL OFL 1.1) ships with the app and is used on Linux and macOS, so the layout looks the same whether or not Inter is installed. Windows keeps Segoe UI.

### Changed

- Rebuilt on **PySide6 / Qt 6** instead of Tkinter, with a new calm, dark-first design. Windows-first, and it also runs on Linux and macOS.
- **Check-ins follow focused time.** Paused time doesn't count toward the 7 minutes, and the interval (5–30 min), the auto-dismiss time and adaptive spacing are configurable.
- **"Forced" planning became configurable nudges.** The 1.x window stayed on top of everything until a session was planned. 2.0 nudges only during work hours, gently by default. *Firm* mode brings the window forward without taking the keyboard.
- **Session lengths:** presets 15/25/45/60/90 min plus custom (1.x offered 10–240 min in a drop-down). *Lock* is now *Lock in*.
- **Habit times** can be any `HH:MM` or *anytime* (1.x used whole hours), and habits can repeat on chosen days.
- **Streaks:** the 1.x "return streak" of consecutive *Focused* answers is replaced by a day streak for meeting your daily goal and per-habit streaks. Drifts are shown as *came back*, never as failures.
- **Data** moved from JSON files next to the app (`madhura_sessions.json`, `habits.json`) to a SQLite database in the per-user data folder (`%LOCALAPPDATA%\Madhura` on Windows).
- **Sound:** one soft chime with a volume control and per-event switches. It stays silent while you present and in quiet mode.
- **Starting with Windows** is a setting (*Launch at login*) instead of a manual Startup-folder shortcut.

### Removed

- The Tkinter, Heema, BlurWindow, tkextrafont, pygame and TinyDB dependencies. The only runtime dependency is `PySide6-Essentials`.
- The 1.x scripts (`madhura.py`, `madhura_with_atomic_habits_concept.py`, `test.py`), the bundled sample data files and the MP3 copy of the notification sound. The git history keeps them.
- Importing 1.x session history (`madhura_sessions.json`). Only habits are imported.

### Fixed

- **Honest time.** Timing is computed from the clock rather than by counting timer ticks, so it doesn't drift. Sleep, suspend, clock changes and time away from the computer are detected and never credited as focus.
- **A running session survives a crash, restart or reboot.** 1.x kept it in memory only.
- **No more focus stealing.** Check-in and reminder panels never take the keyboard, and the window is never forced to stay on top.
- **Data and the notification sound no longer depend on the folder Madhura is started from.** 1.x used paths relative to the working directory, which could break when started from a shortcut or at login.

## [1.x] — March 2026

The original Tkinter app for Windows, released in three builds:

- **[3.29.2026](https://github.com/snehccurry/Madhura/releases/tag/Madhura-3.29.2026)**: the
  *Atomic Habits* page. Daily habits with a time and a reminder (*Done* / *Skip*), suggestions
  and the *"Improve by 1% every day"* motto.
- **[3.10.2026](https://github.com/snehccurry/Madhura/releases/tag/version-3.10.2026)**: a
  frameless window without the title bar, a hide button, and a fix for a flickering glitch.
- **[3.7.2026](https://github.com/snehccurry/Madhura/releases/tag/version-3.7.2026)**: the
  first release.
  - *Plan your next hour*: name the task, choose the minutes (60 by default) and **Lock** it. The
    window stayed on top until a session was planned.
  - A countdown with a draggable, hover-to-expand **focus pill** while the window was minimized.
  - **Check-ins every 7 minutes**, *Focused* / *Focusing back*, with a notification sound, a
    return streak and a drift count.
  - A **today's focus** summary of completed minutes.

Data lived in TinyDB JSON files (`madhura_sessions.json`, `habits.json`) next to the app.

[2.2.1]: https://github.com/snehccurry/Madhura/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/snehccurry/Madhura/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/snehccurry/Madhura/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/snehccurry/Madhura/compare/Madhura-3.29.2026...v2.0.0
[1.x]: https://github.com/snehccurry/Madhura/releases/tag/Madhura-3.29.2026
