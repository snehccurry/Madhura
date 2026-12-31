<div align="center">

<img src="madhura/assets/icon.png" width="96" height="96" alt="Madhura logo: an indigo ring with an offset dot">

<h1>Madhura</h1>

<p><strong>Plan the hour. Stay with it.</strong></p>

<p>Made by <a href="https://longai-industries.pages.dev/">Longai Industries</a> · Abhay Gaur and Aman Jaiswal</p>

<p>A calm, intentional focus companion for your desktop.<br>
Decide what the next block of time is for, then let Madhura quietly help you stay with it.</p>

<p>
<a href="https://github.com/snehccurry/Madhura/actions/workflows/ci.yml"><img src="https://github.com/snehccurry/Madhura/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-7A86FF" alt="MIT License"></a>
</p>

<p>
<a href="https://github.com/snehccurry/Madhura/releases/latest"><strong>Download for Windows, macOS & Linux</strong></a> ·
<a href="#features">Features</a> ·
<a href="#download--install">Install</a> ·
<a href="#keyboard-shortcuts">Shortcuts</a> ·
<a href="CHANGELOG.md">Changelog</a>
</p>

<img src="docs/mockups/01-hero.webp" width="900" alt="Madhura on a laptop during a focus session: the timer ring at 24:02 of 45 minutes, a check-in panel and the mini timer">

</div>

## What you get

- **Hours that go where you meant them to.** Name one thing, pick a length from 15 to 90 minutes (or 5 to 240), and Lock in.
- **Gentle accountability.** About every 7 minutes a quiet check-in asks whether you're still on it, and coming back counts.
- **A timer that stays out of your way.** The window shrinks to a small floating timer that never takes the keyboard.
- **Days you can see ahead.** The Plan page links your goals day by day, with a time and a person when you need them.
- **Days that don't drift.** Between blocks, Madhura nudges you to plan the next one: Gentle, Firm or Strict, or off.
- **Small habits that stick.** Habits with cues and forgiving streaks.
- **An honest picture of your focus.** Insights over 7 days, 30 days or 12 weeks, with CSV export. Your data stays on your computer.

## Why Madhura

An hour slips away easily when nobody decided what it was for. Madhura makes you decide.
Before you start, you name **one thing** and pick a length: an hour by default, so the heading
reads *"Plan your next hour"*. Press **Lock in** and the window gets out of your way, shrinking to
a small floating timer at the edge of your screen. About **every 7 minutes** a quiet check-in
asks whether you're still on it: **Focused** or **Focusing back**. Saying "Focusing back" isn't a
failure. It counts as coming back, because noticing is the skill.

Between blocks, during your work hours, Madhura **nudges you to plan the next one**. Gently, with
a small panel, or firmly, by bringing its window forward, so the day never drifts without a
plan. And a habits page built on *Atomic Habits*, *"Improve by 1% every day — by the end of the
year, you'll reach ~37x growth"*, keeps the small daily things moving.

Madhura is built on a few promises:

- **It never steals your keyboard.** Panels appear without taking focus, so you never type into the wrong window.
- **Honest time.** Only time you actually focused counts. Paused time and sleep never do, and after 5+ minutes away Madhura asks whether to keep or remove that time.
- **Motivation without guilt.** Attainable defaults, forgiving streaks, no red grades.
- **Quiet by default.** Fewer, smarter interruptions, and silence while you present.
- **It keeps going until you say stop.** Madhura never pauses your session by itself.
- **Your data stays on your computer.** No account, no cloud, no telemetry. You choose if an AI app may help you plan.

Madhura 2.0 is a complete rebuild of the original app. See [what changed](CHANGELOG.md).

## Made with ADHD in mind

Madhura is a focus tool for anyone whose hours slip away, and many people with ADHD find it
helpful. These are struggles people with ADHD often describe, and the parts of Madhura built for them:

| If this sounds like you | Madhura helps with |
| --- | --- |
| **Time slips away.** An hour feels like ten minutes, until it's gone. | The [mini timer](#check-ins--the-mini-timer) keeps the minutes left in the corner of your screen, and every block shows when it ends (*"Ends at 11:50"*). Goal reminders can come 5, 10 or 15 minutes early. |
| **Starting is the hardest part.** | You name **one thing** and press *Lock in*. Nudges offer your next task in one click, and the wrap-up lets you set tomorrow's first block the night before. |
| **Your attention wanders off without you noticing.** | A quiet [check-in](#check-ins--the-mini-timer) asks *"Still on it?"*, every 7 minutes by default and as often as every 30 seconds. *Focusing back* counts as a win, because noticing is the skill. |
| **Thoughts pop up mid-task.** | Press <kbd>C</kbd> and drop it in the **parking lot**. It's kept for later, and you get straight back to work. |
| **The day drifts between tasks.** | [Planning nudges](#planning-nudges) ask *"What's next?"* between blocks, from a gentle panel to a firm window. |
| **Gentle reminders are easy to ignore.** | [Strict mode](#strict-mode) covers the screen between blocks until you choose what's next, with a limited rest budget. |
| **Knowing why it matters only helps if you remember it.** | Write [*"What if I don't?"*](#what-if-i-dont) in your own words, and Madhura shows it with every reminder about that thing. |
| **Daily routines fall through the cracks.** | [Habits](#habits) come with cues and reminders at the right time. If you connect Claude, telling it *"I took my meds"* checks off that habit. |
| **One missed day makes you give up.** | Streaks are forgiving: *skip today* never breaks one, a missed day reads *"don't miss twice"*, and there are no red grades. |
| **Too many interruptions are overwhelming.** | Check-ins space out while you're focused, panels never steal your keyboard, and *Quiet for 1 hour* and *Reduce motion* are a click away. |
| **Planning the day feels like a task of its own.** | Ask Claude or Codex to [plan your day](#talk-to-claude-or-codex): it looks at your goals, habits and free hours and talks it through with you. |

Madhura is not a medical product. It doesn't diagnose or treat ADHD, and it doesn't replace care
from a doctor or therapist.

## Screenshots

Framed mockups of the real app, rendered from the screenshots in [`docs/screenshots/`](docs/screenshots) (demo data).

<p>
<img src="docs/mockups/02-plan-your-next-hour.webp" width="49%" alt="The Focus page with Plan your next hour, Up next and the parking lot, and the Session complete summary">
<img src="docs/mockups/03-check-ins.webp" width="49%" alt="A running session with a 'Still on Prepare slides for Thursday's sync?' check-in and the 'What pulled you?' reasons">
<img src="docs/mockups/04-habits.webp" width="49%" alt="The Habits page with cues, streaks and an Auto habit, and a habit reminder with Done, Snooze 15m and Skip today">
<img src="docs/mockups/05-insights.webp" width="49%" alt="Insights for 30 days in light and dark: focus time, focus score, daily focus chart and heatmap">
<img src="docs/mockups/06-accountability.webp" width="49%" alt="Settings, Accountability: nudges Off, Gentle, Firm or Strict, rest budget, work days and hours, and a 'What's next?' nudge">
<img src="docs/mockups/07-windows-macos-linux.webp" width="49%" alt="Madhura in a Windows window, a macOS window and a Linux window side by side">
</p>

Regenerate them with `node tools/mockups/generate.mjs` after `python tools/screenshots.py --readme` (see [Development](#development)).

## Features

A focus session in progress: the main window with the timer ring, a quiet check-in and the mini timer at the edge of the screen.

<img src="docs/screenshots/hero-dark.png" width="900" alt="Madhura during a focus session: the main window with the timer ring, a check-in panel asking 'Still on Prepare slides for Thursday's sync?' and the mini timer in the corner of the screen">

### Focus & planning

<img src="docs/screenshots/focus-planning-dark.png" width="900" alt="The Focus page: greeting, goal ring and streak, the 'Plan your next hour' card with duration chips and Lock in, Up next tasks, today's sessions and the parking lot">

- **Plan one block.** Name the task, pick 15m · 25m · 45m · 1h · 90m or a custom length (5–240 min) and optionally a project. The caption previews the block, e.g. *"Ends at 11:50 · check-ins every 7 min"*. Task and project names autocomplete from your history.
- **Lock in** with the button, <kbd>Enter</kbd> or <kbd>Ctrl</kbd>+<kbd>Enter</kbd>. By default the window then hides to the mini timer; set *After Lock in* to *Stay open* if you prefer to keep it in view.
- **Up next** is today's short plan. Check items off, start one with a click, see the time and person of a planned goal, reorder with <kbd>Alt</kbd>+<kbd>↑</kbd>/<kbd>↓</kbd> or move it to the next work day. Unfinished items from earlier days can be carried over in one click. When a block ends, the next item is offered by name.
- **Today** lists every block you've finished with its focus score. The header shows a goal ring for your daily goal (2 h by default) and your day streak.
- **Parking lot.** A stray thought mid-session? Press <kbd>C</kbd>, type it, and get back to work. Later, turn it into a task or clear it.
- **Not a focus block?** Start a labelled *Break*, *Lunch*, *Meeting* or *Admin* block (15–60 min) so that time is accounted for too.
- **During a session:** a ring counting down, the task and its project, the end time and a running check-in tally. Pause (<kbd>Space</kbd>), add 5 minutes, finish early (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F</kbd>), hide to the mini timer (<kbd>Ctrl</kbd>+<kbd>H</kbd>) or abandon it.
- **When a block ends** a short summary shows how many check-ins you were focused for. Add a note, mark the Up next task done, then *Keep going +15* or *Take a 5-min break* (5, 10 or 15 min). If the window is hidden, a small panel appears instead and the summary waits until you come back.

<p align="center">
<img src="docs/screenshots/focus-active-dark.png" width="49%" alt="A running focus session: a 27:35 countdown ring of 45 minutes, the task title, project badge, end time, check-in tally and the Pause, +5 min and Finish buttons">
<img src="docs/screenshots/session-complete-dark.png" width="49%" alt="The 'Session complete' summary: 45 of 45 minutes, a check-in timeline with 4 of 6 focused, a note, 'Mark done' and break choices">
</p>

### Plan

<img src="docs/screenshots/plan-dark.png" width="900" alt="The Plan page: days as large nodes on one line, today's goals joined below each other, a finished goal filled in, the next goal marked with Start, and a goal with a time and a person">

- **Your days as one chain.** Today comes first, then the days after it, each linked to the next. Inside a day every goal is linked to the one after it. Finish a goal and its node and link fill in, so you see the day move down the line.
- **Add a goal anywhere.** At the end of a day, or with the **+** on the link between two goals. Type *"Call @Riya 15:00 30m"* and Madhura shows what it understood before you save, or fill in the fields yourself.
- **Time and person.** Give a goal a time, a length, a project and somebody's name. Goals with a time stay in time order, the others stay where you put them, and overlapping times are pointed out. Choose a name to see everything planned with that person.
- **Move things around.** Drag a goal within a day or to another day, use <kbd>Alt</kbd>+<kbd>↑</kbd>/<kbd>↓</kbd>, or pick a date. Deleting and moving to another day can be undone.
- **Nothing gets lost.** Unfinished goals from earlier days hang above today as loose links. Pull them in when you want them.
- **What if I don't?** Write down what happens if you skip a goal, in your own words. Madhura shows it with the goal and never writes it for you.
- **Reminders.** When a goal's time comes, a small panel offers *Start*, *10 min later* or *Done*, on time or 5, 10 or 15 minutes early. It never interrupts a running timer. During a focus block it waits for the end, unless the goal is with somebody.

<p align="center">
<img src="docs/screenshots/goal-reminder-dark.png" width="428" alt="A goal reminder panel: 'Call about the demo' with Daniel, its time and length, and the buttons Start, 10 min later and Done">
</p>

### Check-ins & the mini timer

<p align="center">
<img src="docs/screenshots/checkin-popup-pill-dark.png" width="45%" alt="A check-in panel above the mini timer: 'Still on Prepare slides for Thursday's sync? 21 min in · 24 left' with Focused and Focusing back buttons">
<img src="docs/screenshots/checkin-reasons-dark.png" width="45%" alt="After 'Focusing back': 'What pulled you? (optional)' with Phone, Social media, Messages, Email, Browsing, Daydreaming and Other">
</p>

- **"Still on it?"** every 7 minutes of *focused* time. In Settings choose anything from **every 30 seconds** (1 and 2 minutes too, for when you want it constant) up to every 30 minutes. When Madhura's Focus page is in front, the question appears inline (answer with <kbd>F</kbd> or <kbd>B</kbd>). Otherwise a small panel slides in at the bottom-right of your screen without taking keyboard focus.
- **"Focusing back"** optionally asks what pulled you away: Phone, Social media, Messages, Email, Browsing, Daydreaming or Other. Insights later shows your most common pulls.
- **Adaptive spacing.** After 3 focused answers in a row the next check-in comes 1.5× later, after 6 in a row 2× later. A drift or a miss resets it.
- **Honest scoring.** A check-in left unanswered for a minute counts as *missed*: not focused, and left out of the score. The session keeps running.
- **It never pauses by itself.** Missed check-ins, being away or closing the laptop don't pause your session. Quitting doesn't either: the session carries on when you open Madhura again. Time the computer was asleep or Madhura was closed isn't counted as focus, and what you do the next morning counts for that day. Prefer the strict old way? Turn on Settings → Check-ins → *Pause when I seem away*: two misses in a row then pause the session (*"Paused · were you away?"*), and *"Back on <task>?"* keeps coming until you answer.
- **Never stops when you're away.** By default check-ins, nudges and reminders keep coming while you're idle, away from the computer or in a full-screen app (Settings → Accountability → *Keep nudging when I'm away*). Only *Quiet for 1 hour* (tray menu) holds them back. Turn the switch off and they wait while you present, run a full-screen app or are away, and at most one check-in is shown when you're back. No check-in comes in a session's last minute. On Windows, macOS and Linux (X11), after 5+ minutes away from the keyboard Madhura asks whether to keep or remove that time.
- **The mini timer** floats above your windows and shows the minutes left. Hover to expand it (time, task, pause and open), drag it anywhere (it snaps to screen edges and remembers its spot per monitor), double-click to open Madhura, right-click for a menu. It appears when the main window is hidden; set it to *Always* or *Never* in Settings.

<p align="center">
<img src="docs/screenshots/pill-states-dark.png" width="490" alt="Mini timer states: expanded on hover with 23:58 and the task, then collapsed running, paused, on a break and done">
</p>

### Planning nudges

<p align="center">
<img src="docs/screenshots/nudge-dark.png" width="428" alt="A nudge: 'What's next? Plan your next block to stay intentional.' with a one-click 'Start Refactor the onboarding… · 90m', Snooze and Done for today">
</p>

- When you're between blocks during your work hours (Mon–Fri, 09:00–18:00 by default) and a few idle minutes have passed (5 by default), Madhura asks **"What's next?"**, even while you're away from the computer, so it's waiting when you come back
- **One click to start.** The nudge offers your first Up next task, continuing your last task (if it ended less than 2 hours ago), or *Plan now*.
- **Snooze** for 15 min, 30 min or 1 hour, or choose *In a meeting…*, which starts a 30- or 60-minute Meeting block. *Done for today* stops nudges until tomorrow.
- **Choose how firm.** *Gentle* (default) is a small panel that hides itself after 30 seconds. *Firm* brings the Madhura window forward with a banner (the original "plan before you continue" behavior), but never steals the keyboard. *Strict* covers your screen until you choose (see [Strict mode](#strict-mode)). *Off* turns nudges off.
- A session paused for 20+ minutes gets a nudge too (*"Still paused on …"*). After work hours, Madhura offers once to **wrap up your day**.

### "What if I don't?"

Write down what happens if you skip something: *"I'll lose hair"*, *"They'll find another freelancer"*.
Madhura shows it with **every reminder** about it, so you see why it matters at the moment you'd put it off.

- **Your words only.** Madhura never writes one for you, and never makes one up. Where you wrote nothing, nothing is shown.
- **On anything:** a habit, a goal, the block you're planning, and one for planning nudges (Settings → Accountability).
- **Everywhere you're reminded:** habit reminders, check-ins, planning nudges, strict mode's cover screen and the running session.

### Talk to Claude or Codex

Tell Claude *"plan my day"* and it does: it looks at your goals, habits, free hours and last week, talks it through with you, and puts the plan into Madhura.

1. Open **Settings → Connections** and press **Connect** next to *Claude app*, *Claude Code* or *Codex*.
2. Close that app completely and open it again.
3. Ask it: *"Plan my day in Madhura"*, *"Move the report to Friday at 10"*, *"I took my meds"*, *"Start 45 minutes on the invoice"*, or *"Review my day"*.

- **It works inside the running app.** You see every change at once, with a short note such as *"Claude added 4 goals"*.
- **It asks for your "What if I don't?"** and saves exactly what you say. It isn't allowed to write one, and it removes yours only when you ask. Madhura shows you the words each time.
- **You're in control.** Nothing is shared until you connect, and *Let AI apps use Madhura* switches it off at any moment.
- **Other apps** that work with MCP servers can use *Copy command*. It works with apps on this computer, not with Claude on your phone.

### Strict mode

For days when gentle reminders aren't enough, choose **Strict** in Settings → Accountability (or
during the first-run setup). During your work hours:

<img src="docs/screenshots/settings-accountability-dark.png" width="900" alt="Settings, Accountability: Nudges set to Gentle with Off, Firm and Strict beside it, Nudge after 5 min, the strict-mode Rest budget (45 min) and Longest rest (15 min), work days Monday to Friday and work hours 09:00 to 18:00">

- **Madhura covers your screen between blocks.** At most a minute after a block or a rest ends, a
  dimmed backdrop and a card come up above every window and stay until you choose what's next:
  plan a block right there (type the task, pick a length, *Lock in*), start your first Up next
  task, **log a rest**, log a meeting, or end the day. It waits for a pause in your typing, so
  keystrokes never land in it. A session left paused for 5 minutes gets the same treatment.
- **No snoozing.** There's no snooze, no close button, and <kbd>Esc</kbd> does nothing. *End my
  day* unlocks only once you've reached today's focus goal.
- **Resting counts, and it's limited.** A rest is logged like any block. Strict mode gives you a
  daily **rest budget** (45 min by default, breaks after a session included), a **longest rest**
  (15 min) and no more than two rests in a row without a focus block. Both limits are in Settings.
- **Spot check-ins.** Check-ins come at most 5 minutes apart, at unpredictable moments. With
  *Pause when I seem away* on, a single missed one pauses the session from the moment it was asked.
- **Habit reminders you can't put off.** No snooze and no close button: mark the habit done or
  skip it on purpose. Unanswered reminders chime again every 5 minutes, and habits you're already
  late for are still reminded.
- **Leaving strict mode** during work hours asks you to type *leave strict*.

Outside your work hours strict mode stays quiet, so set your work days and hours to the time you
want to be held to (start = end means all day).

### Habits

<img src="docs/screenshots/habits-dark.png" width="900" alt="The Habits page: 1 of 6 done today, habits grouped by Afternoon, Evening and Anytime with cues, times, last-7-days dots, streaks and an Auto habit">

- **Small habits, big results.** Each habit has an optional emoji, a cue (*"After morning coffee"*), a time or *anytime*, and the days it repeats. The page groups them into Morning, Afternoon, Evening and Anytime. Habits not due today sit in a collapsed *Not today* list.
- **Forgiving streaks.** Check a habit off, or *skip today*, which never breaks a streak. Each row shows the last 7 days and your current streak. A habit missed yesterday reads *"Missed yesterday · don't miss twice"*, a nudge rather than a red mark.
- **Reminders at the right moment.** At a habit's time a small panel offers Done, Snooze 15m or Skip today. During a focus block, reminders wait and arrive together when the block ends, unless you mark a habit *urgent*.
- **Habits that complete themselves.** Turn on *Count focus time* and a habit like *"Work deeply on your main project"* is checked off automatically after 60 focused minutes, optionally counting only one project.
- **Suggestions to start from:** Work deeply on your main project · Ship something small · Learn and apply one concept · Read 10 pages · Move your body · Plan tomorrow.

<p align="center">
<img src="docs/screenshots/habit-reminder-dark.png" width="428" alt="A habit reminder panel: 'Stretch for five minutes · After a focus block · Due now' with Done, Snooze 15m and Skip today">
</p>

### Insights

<img src="docs/screenshots/insights-30d-dark.png" width="900" alt="Insights for 30 days: focus time 74h 29m, 85 sessions, 84% focus score, 84% habits, a daily focus bar chart with a 2h goal line, a heatmap and top projects">

- **7 days · 30 days · 12 weeks** of focus time, sessions, focus score and habit completion, each compared with the previous period. A drop shows as a neutral ▼, never in red.
- A daily (or weekly) **bar chart** with your goal line. Hover a bar for details.
- **When you focus best**: a weekday × hour heatmap of your focused time.
- **Top projects and tasks**, **what pulls you away** (your drift reasons, plus how often you came back) and **recent sessions** with their notes. Delete a session with undo.
- **Export sessions as CSV** from the download button.
- Only real focus counts: totals include the focused time of completed and ended-early blocks. Paused, asleep and abandoned time never counts. Time away counts unless you remove it when Madhura asks.

### Daily wrap-up & weekly recap

<img src="docs/screenshots/wrap-up-dark.png" width="900" alt="The 'Wrap up the day' sheet: today's focus against the goal, sessions and habits, unfinished tasks with Tomorrow and Drop, parking-lot notes, 'One thing that went well' and Shutdown complete">

- **Wrap up the day** from the Focus page, the tray menu, or the prompt after work hours. See today's focus against your goal, sessions and habits. Then:
  - move unfinished tasks to the next work day, or drop them;
  - turn parking-lot notes into tomorrow's tasks;
  - write down one thing that went well;
  - set **tomorrow's first block**. The next morning's first nudge reads *"Good morning — your first block: …"*.
- **Shutdown complete** ends the day's nudges.
- **Weekly recap.** The first time you open Madhura in a new week, a card sums up the last one, e.g. *"Last week: 18h 44m (+50%) · best day Tue · top project Madhura · 85% focused"*.

### Settings, themes & accessibility

<p align="center">
<img src="docs/screenshots/settings-dark.png" width="49%" alt="Settings: default duration, daily goal, After Lock in, day start, check-in interval, adaptive spacing and auto-dismiss">
<img src="docs/screenshots/onboarding-welcome-dark.png" width="49%" alt="First-run welcome: 'Welcome to Madhura — Plan the hour. Stay with it.' with three benefits and Get started">
</p>

- **Every setting applies instantly.** Settings are grouped into Focus, Check-ins, Breaks, Accountability (nudge mode, work days and hours), Mini timer, Sound, Appearance, System, Connections, Data and About.
- **A guided first run** in four short steps: welcome, your day (daily goal, work days and hours, launch at login), accountability style, and your first block.
- **Dark, light or follow the system**, with five accent colors (Indigo, Teal, Rose, Amber, Violet) and 24- or 12-hour time.
- **Reduce motion** turns animations off. On first run it follows Windows' animation setting.
- **Keyboard first.** Every action has a shortcut (press <kbd>?</kbd>), focus rings show only for keyboard use, and icon buttons and charts have accessible names and descriptions.
- **One soft chime** with volume and per-event switches (check-ins, session complete, break over, habit and goal reminders, nudges). It stays silent while you present and in quiet mode.
- **Your day can end late.** With *Day starts at* 04:00 (the default), a session at 01:30 still counts toward the previous day.
- **System tray.** The icon shows the session's progress, and the menu has Start focus…, Pause, +5 min, Finish, show or hide the mini timer, *Quiet for 1 hour*, *Snooze nudges 30 min* and *Wrap up the day…*. Closing the window keeps Madhura running in the tray, and it can start at login (Windows, macOS and Linux).

<p align="center">
<img src="docs/screenshots/focus-planning-light.png" width="49%" alt="The Focus page in the light theme">
<img src="docs/screenshots/insights-30d-light.png" width="49%" alt="Insights in the light theme">
</p>

## How a day with Madhura looks

1. **Morning.** Madhura starts with your computer, quietly in the tray. The first nudge offers the block you planned last night: *"Good morning — your first block: Write the release announcement"*. One click and you're in.
2. **Lock in.** The window steps aside and the mini timer counts down in the corner.
3. **Stay with it.** Every 7 minutes or so, *Still on it?* → **Focused**. Caught yourself on your phone? **Focusing back**, and you're back. Stray thoughts go to the parking lot.
4. **The block ends.** A soft chime and a short summary, then a 5-minute break. When the break is over, the next goal in your chain is already filled in.
5. **Between blocks.** If you haven't planned the next block after 5 minutes, Madhura asks *What's next?*
6. **Habits fit around your blocks.** Reminders wait until the current block ends, and *Work deeply on your main project* checks itself off after an hour of focus.
7. **Evening.** *Wrap up your day?* Move leftovers to tomorrow, note one thing that went well, set tomorrow's first block, then **Shutdown complete**.
8. **Each week.** A recap of the week, and Insights shows when you focus best.

## Download & install

### Windows

1. Download **`Madhura-<version>-windows-x64.zip`** from the [latest release](https://github.com/snehccurry/Madhura/releases/latest).
2. Unzip it anywhere you like (for example `%LOCALAPPDATA%\Programs\Madhura`). Keep the folder together.
3. Run **`Madhura.exe`**. The build isn't code-signed, so Windows SmartScreen may warn the first time. Choose *More info → Run anyway*.
4. Optional: turn on **Settings → System → Launch at login**, or leave it on during the first-run setup. Madhura then starts quietly in the tray when you sign in. If you later move the folder, Settings offers to repair the entry.

Windows 10 or 11, 64-bit. To uninstall, turn off *Launch at login*, quit Madhura from the tray and delete the folder. Your data is kept in `%LOCALAPPDATA%\Madhura` (see [Your data](#your-data)).

### macOS

1. Download **`Madhura-<version>-macos-arm64.zip`** from the [latest release](https://github.com/snehccurry/Madhura/releases/latest) and unzip it.
2. Move **`Madhura.app`** to your Applications folder.
3. The app isn't signed, so the first time, right-click it and choose **Open**, then **Open** again. If macOS still refuses, run `xattr -dr com.apple.quarantine /Applications/Madhura.app` in Terminal.
4. Optional: **Settings → System → Launch at login**.

Apple silicon Macs, macOS 11 or newer. Intel Macs can [run from source](#from-source-windows-linux-macos). Your data is kept in `~/Library/Application Support/Madhura`.

### Linux

1. Download **`Madhura-<version>-linux-x64.tar.gz`** from the [latest release](https://github.com/snehccurry/Madhura/releases/latest).
2. Unpack it and run the installer, which needs no root:

   ```bash
   tar -xzf Madhura-*-linux-x64.tar.gz
   ./Madhura/install.sh
   ```

   It installs to `~/.local/opt/Madhura`, adds Madhura to your app menu and a `madhura` command
   to `~/.local/bin`. `./Madhura/install.sh --uninstall` removes it (your data stays). You can
   also just run `./Madhura/Madhura` from the unpacked folder.

64-bit x86 with glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 and later). Qt's `xcb`
plugin needs `libxcb-cursor0` (`sudo apt install libxcb-cursor0` on Debian and Ubuntu).

### From source (Windows, Linux, macOS)

Requires Python 3.10 or newer.

```bash
git clone https://github.com/snehccurry/Madhura.git
cd Madhura
python -m pip install -r requirements.txt
python -m madhura
```

Or install it as a package, which adds a `madhura` command:

```bash
python -m pip install .
madhura
```

Command-line options: `--minimized` starts in the tray, `--data-dir FOLDER` keeps the data in that folder, `--version` prints the version.
`--autostart` is what *Launch at login* uses.

- **Linux:** the tray and *Launch at login* (an XDG autostart entry) need a desktop with a system tray. On GNOME that means the AppIndicator extension. Under Wayland, Madhura prefers XWayland (`xcb`) when it's available, because the tray, window raising and positioning work better there, and falls back to native Wayland. Qt's `xcb` plugin needs `libxcb-cursor0`.
- **Away detection:** Windows and macOS read the system's input idle time. Linux does too on X11 (through `libXss`, present on most desktops); native Wayland has no portable way to tell, so there away detection is off.
- **macOS:** presentation and full-screen detection is Windows-only.

## Build the app yourself

On Windows, in PowerShell, from the repository folder:

```powershell
python -m pip install -r requirements-dev.txt
pyinstaller --noconfirm madhura.spec
Start-Process dist\Madhura\Madhura.exe -ArgumentList '--self-test','report.txt' -Wait
Get-Content report.txt
```

`madhura.spec` builds a windowed, one-folder app in `dist\Madhura\` (`Madhura.exe` plus
`_internal\`) with the app icon and a version resource taken from `madhura/__init__.py` and
`LICENSE`. Zip the `dist\Madhura` folder to share it.

On macOS and Linux the same spec works: `pyinstaller --noconfirm madhura.spec` builds
`dist/Madhura/` (plus `dist/Madhura.app` on macOS). Check it with
`dist/Madhura/Madhura --self-test` (Linux) or `dist/Madhura.app/Contents/MacOS/Madhura --self-test`
(macOS).

`--self-test [REPORT]` is a headless check that an install or build is complete. It imports
every module, checks the bundled assets (icon sizes, the chime), then builds the whole app on a
throwaway data folder: every page, the onboarding, shortcut and wrap-up sheets, and a focus
session that is started and abandoned. It exits with `0` when everything works and `1`
otherwise (add `-PassThru` to `Start-Process` to read `.ExitCode`), and never touches your data
or a running Madhura. `Madhura.exe` is a windowed program with no console, so the report goes to
the file you name. `python -m madhura --self-test` works for source installs too.

[CI](.github/workflows/ci.yml) builds and self-tests the Windows, macOS and Linux apps on every
push to `main`. A tag `vX.Y.Z`, which must match `__version__` in `madhura/__init__.py`,
publishes all three as a GitHub release.

## Keyboard shortcuts

On macOS, <kbd>Ctrl</kbd> is <kbd>⌘</kbd>. Press <kbd>?</kbd> in Madhura for this list.

| Where | Keys | Action |
| --- | --- | --- |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>1</kbd> · <kbd>2</kbd> · <kbd>3</kbd> · <kbd>4</kbd> | Focus · Plan · Habits · Insights |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>,</kbd> (or <kbd>Ctrl</kbd>+<kbd>5</kbd>) | Settings |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>N</kbd> | New task (focuses the plan field) · on Plan: new goal · on Habits: new habit |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>H</kbd> | Hide to the mini timer (during a session) |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>Z</kbd> | Undo, while an undo toast is showing |
| Anywhere | <kbd>?</kbd> or <kbd>Ctrl</kbd>+<kbd>/</kbd> | Keyboard shortcuts |
| Anywhere | <kbd>Esc</kbd> | Close a popover or sheet, or leave a field |
| Anywhere | <kbd>Ctrl</kbd>+<kbd>Q</kbd> | Quit Madhura |
| Focus | <kbd>Enter</kbd> (in the plan field) or <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | Lock in |
| Focus | <kbd>Space</kbd> | Pause · resume (when no text field has focus) |
| Focus | <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F</kbd> | Finish the session |
| Focus | <kbd>C</kbd> | Capture a stray thought |
| Focus | <kbd>F</kbd> · <kbd>B</kbd> | Answer a check-in: Focused · Focusing back |
| Up next | <kbd>↑</kbd> <kbd>↓</kbd> · <kbd>Space</kbd> · <kbd>Enter</kbd> | Select · mark done · start it |
| Up next | <kbd>Alt</kbd>+<kbd>↑</kbd> <kbd>↓</kbd> · <kbd>F2</kbd> · <kbd>Del</kbd> | Reorder · edit · delete (with undo) |
| Plan | <kbd>↑</kbd> <kbd>↓</kbd> · <kbd>PgUp</kbd> <kbd>PgDn</kbd> · <kbd>Home</kbd> | Select a goal or day · previous or next day · today |
| Plan | <kbd>Space</kbd> · <kbd>S</kbd> · <kbd>Enter</kbd> · <kbd>A</kbd> | Mark done · start focus on it · edit · add a goal below |
| Plan | <kbd>Alt</kbd>+<kbd>↑</kbd> <kbd>↓</kbd> · <kbd>Del</kbd> | Move along the chain, also to another day · delete (with undo) |
| Habits | <kbd>↑</kbd> <kbd>↓</kbd> · <kbd>Space</kbd> · <kbd>S</kbd> | Select · mark done · skip today |
| Habits | <kbd>E</kbd> · <kbd>Del</kbd> | Edit · delete |
| Insights | <kbd>Del</kbd> | Delete the selected recent session (with undo) |
| Sheets | <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | The sheet's main action (e.g. *Take a 5-min break*) |

## Your data

**Everything stays on your computer.** Madhura has no account and makes no network connections:
no cloud, no analytics, no telemetry, no update checks. Its only channel to other programs is a local
socket, open only to you: a second launch uses it to bring the running window forward, and the AI
apps you connect use it to read and change your plan.

**If you connect an AI app** (Settings → Connections, off by default), what it reads from Madhura, such
as goals, names, habits and your *What if I don't?* words, goes to that app and the company behind it,
like anything you type there. Connecting adds one entry named `madhura` to that app's settings file
and keeps the previous version next to it (`….before-madhura`). *Disconnect* removes the entry.

| OS | Data folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\Madhura` |
| macOS | `~/Library/Application Support/Madhura` |
| Linux | `$XDG_DATA_HOME/madhura` (usually `~/.local/share/madhura`) |

Set the `MADHURA_DATA_DIR` environment variable, or start Madhura with `--data-dir FOLDER`, to keep the data somewhere else, for example
for a portable copy on a USB drive. Settings → Data → *Open folder* opens the folder. It holds:

- `madhura.db`: one SQLite database with your sessions, check-ins, tasks, habits and notes.
- `settings.json`: your preferences.
- `backups/`: **a copy of the database each day you use Madhura** (the newest 7 are kept), plus a copy before every import, reset or restore.
- `logs/`: a small rotating log, useful for bug reports.

**Export:** Settings → Data → *Export everything* writes all of it, your preferences too, to one JSON file. Insights →
download button → *Export sessions (CSV)* gives you a spreadsheet of your sessions.

**Restore:** Settings → Data → *Restore from backup…* lists your backups (or choose any
Madhura `.db` file). Madhura restarts with it and keeps the database it replaced in `backups/`.
Backups hold the database, not the preferences in `settings.json`. A session that was running when
the backup was made waits paused.

**Safety nets:** before a database upgrade Madhura saves the old file next to it
(`madhura.db.bak-v<N>`). If the database is ever damaged, it is set aside, renamed
`madhura.corrupt-<time>.db`, and a fresh one is started, and Madhura tells you once. *Reset all
data* (type `reset` to confirm) takes a backup first and keeps your settings.

## Upgrading from Madhura 1.x

Madhura 2.0 is a new app, rebuilt from scratch with a new design. It replaces the 1.x Tkinter app
([March 2026 releases](https://github.com/snehccurry/Madhura/releases)). It keeps its data in the
per-user folder above instead of next to the program. Your 1.x files are never modified.

- **Habits come with you.** On first run, Madhura looks for the 1.x `habits.json` in the current
  folder, next to `Madhura.exe`, and in your Desktop and Downloads folders (two levels deep). If
  it finds one, it offers *Import N habits from old Madhura*. You can also import later from
  Settings → Data → *Import old Madhura habits…*, which lists the files it found and offers
  *Choose file…*.
- **What's imported:** each habit's name and its time (`HH:MM`, otherwise *anytime*). Each
  habit repeats every day with reminders on. Habits you already have (same name) are skipped, so
  importing twice is safe, and a backup is taken first.
- **What isn't:** the 1.x "done today" flags and the 1.x session history
  (`madhura_sessions.json`). Your focus history starts fresh in 2.0.
- **Startup:** if you added 1.x to your Startup folder, remove that shortcut (press
  <kbd>Win</kbd>+<kbd>R</kbd>, run `shell:startup`) and use Settings → System → *Launch at login*
  instead.

## Development

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
```

The suite has about 1,400 tests (pytest + pytest-qt) and runs headless in about two minutes. In
PowerShell, set the platform with `$env:QT_QPA_PLATFORM = "offscreen"` first.

Handy tools:

- `python tools/screenshots.py --readme` regenerates the README images in `docs/screenshots/`. The
  output is deterministic: same demo data, clock and pixels every time.
- `python tools/screenshots.py` renders every screen and state, dark and light, into
  `build/screenshots/` for review (`--list`, `--only`, `--theme`, `--scale`).
- `python tools/seed_demo.py --data-dir /tmp/madhura-demo` seeds 8 weeks of realistic demo data.
  Then run `MADHURA_DATA_DIR=/tmp/madhura-demo python -m madhura`.
- `python tools/ui_gallery.py` renders the UI kit, every widget in its states, to PNGs.
- `node tools/mockups/generate.mjs` frames the README screenshots into the mockups in
  `docs/mockups/` (run `npm install` in `tools/mockups/` once; it uses your installed Chrome).
- `python tools/make_assets.py` re-renders the app icon (`icon.png`, `icon.ico`, `icon.icns`).
- `python tools/check_docs.py` checks that the links, images, anchors and tables in these docs
  resolve.

Environment switches: `MADHURA_DATA_DIR` (data folder), `MADHURA_NO_SOUND=1`,
`MADHURA_NO_SINGLE_INSTANCE=1`, `MADHURA_FORCE_TRAY=0|1`.

```text
Madhura/
├── madhura/                 the application package
│   ├── app.py               startup, shutdown and command-line flags
│   ├── context.py           AppContext (shared services), AppEvents (signals)
│   ├── paths.py             data folder, bundled assets, environment switches
│   ├── log.py               log file, crash log, friendly error dialog
│   ├── selftest.py          --self-test: is this install or build complete?
│   ├── core/                pure logic: clock, logical day, models, analytics
│   ├── data/                SQLite repository, settings, backups, export, import
│   ├── services/            focus engine, check-ins, nudges, reminders, sound
│   ├── platform/            OS integration: idle, presentation, launch at login
│   ├── ui/                  design system, main window, sidebar, tray
│   │   ├── widgets/         UI kit: buttons, inputs, sheets, panels, charts
│   │   ├── pages/           Focus, Plan, Habits, Insights and Settings
│   │   └── overlays/        mini timer, panels, session summary, wrap-up
│   └── assets/              app icon and the notification chime
├── tests/                   pytest + pytest-qt suite, end-to-end flows
├── tools/                   screenshots, demo data, gallery, icon, docs check
├── docs/                    ARCHITECTURE.md, the README screenshots and mockups
├── packaging/               PyInstaller entry script, Linux install.sh
├── madhura.spec             PyInstaller build (Windows, macOS .app, Linux)
├── .github/workflows/       CI: tests, Windows/macOS/Linux builds, releases
└── pyproject.toml           package metadata (pip install .)
```

How it fits together (layers, the focus engine's state machine, honest-time rules, the data
model, signals, theming, floating panels, testing and packaging) is in
**[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

Issues and pull requests are welcome. Please run the test suite before opening a PR. For
visible changes, regenerate the README images with `python tools/screenshots.py --readme`.

## Roadmap

These are **ideas, not promises**. None of them exist yet:

- **Optional sync** between your computers. Opt-in, keeping the local-first design.
- **Calendar integration**, so nudges and check-ins step aside during meetings and the day plan knows your free blocks.
- **A mobile companion** for checking off habits and seeing today's plan away from the desk.
- **A signed and notarized macOS app**, and an Intel build.
- **A signed Windows installer** with an opt-in update notice.
- **Translations** of the interface.

Have another idea? [Open an issue](https://github.com/snehccurry/Madhura/issues).

## Credits & license

- Made by [Longai Industries](https://longai-industries.pages.dev/): [Abhay Gaur](https://github.com/snehccurry), founder, and [Aman Jaiswal](https://github.com/Aman-2107). Copyright © 2026 Longai Industries: Федор Глеб | Abhay/Abhi Gaur, and Aman Jaiswal. Released under the [MIT License](LICENSE).
- Notification sound: *"New Notification 041"* by **Universfield** via [Pixabay](https://pixabay.com/).
- Typeface on Linux and macOS: [Inter](https://rsms.me/inter/) by The Inter Project Authors, bundled under the [SIL Open Font License 1.1](madhura/assets/fonts/OFL.txt). Windows uses Segoe UI.
- Built with [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/). The Windows build bundles Qt and PySide6, which are available under the LGPLv3.
- The habits page is inspired by James Clear's *Atomic Habits*.
