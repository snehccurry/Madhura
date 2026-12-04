// Madhura mockup scenes (1600x1000 CSS px, rendered at 2x by generate.mjs).
//
// Screens are docs/screenshots/<name>.png, referenced by name without ".png". Every scene
// becomes docs/mockups/<NN>-<id>.webp, numbered in the order below.
import { place } from './frames.mjs';
import { backdrop, copy } from './layout.mjs';

export const APP = {
  name: 'Madhura',
  icon: 'madhura/assets/icon.png',
  fonts: 'madhura/assets/fonts',
  css: '.copy{--accent:#9aa3ff}',
};

const T = APP.name;

// Floating panels, cut out of their screenshots (fractions of the image, and its pixel size).
const panel = (src, size, clip, radius = 3.5) => ({ src, size, clip, radius, ring: false });
const NUDGE = panel('nudge-dark', [856, 518], [0.104, 0.172, 0.896, 0.828]);
const HABIT = panel('habit-reminder-dark', [856, 480], [0.104, 0.185, 0.896, 0.815]);
const REASONS = panel('checkin-reasons-dark', [856, 522], [0.104, 0.170, 0.896, 0.830]);
const CHECKIN = panel('checkin-popup-pill-dark', [824, 590], [0.0874, 0.122, 0.9126, 0.7356]);

const night = (glows) => backdrop({ base: 'linear-gradient(140deg,#090a16 0%,#15173a 55%,#0d0e22 100%)', glows });

export const scenes = [
  {
    id: 'hero', w: 1600, h: 1000,
    html: night([[1220, 240, 760, '#7A86FF', 0.4], [260, 930, 620, '#c084fc', 0.26], [1540, 960, 420, '#f0a36b', 0.16]])
      + copy({ app: T, title: 'Plan the hour. <em>Stay with it.</em>', lead: 'A calm, intentional focus companion for Windows, macOS and Linux. Decide what the next block of time is for, then let Madhura quietly help you stay with it.', align: 'left' })
      + place('laptop', { src: 'hero-dark', x: 1050, y: 500, width: 1040, shadow: 'deep' }),
  },
  {
    id: 'plan-your-next-hour', w: 1600, h: 1000,
    html: night([[300, 220, 600, '#7A86FF', 0.32], [1380, 860, 640, '#a78bfa', 0.26]])
      + copy({ title: 'Decide what the next hour <em>is for</em>', lead: 'Name the task, pick a length and Lock in. When the block ends, a short summary shows how focused you were.' })
      + place('windows', { src: 'focus-planning-dark', title: T, x: 600, y: 300, width: 900, anchor: 'top', shadow: 'soft', z: 1 })
      + place('windows', { src: 'session-complete-dark', title: T, x: 1020, y: 410, width: 900, anchor: 'top', shadow: 'deep', z: 2 }),
  },
  {
    id: 'check-ins', w: 1600, h: 1000,
    html: night([[1300, 240, 700, '#7A86FF', 0.34], [240, 900, 560, '#c084fc', 0.22]])
      + copy({ title: '"Still on it?" <em>Check-ins keep you honest</em>', lead: 'A quiet question while you focus, in a panel that never takes the keyboard. Only time you actually focused counts.' })
      + place('windows', { src: 'focus-active-dark', title: T, x: 680, y: 296, width: 1000, anchor: 'top', shadow: 'soft', z: 1 })
      + place('card', { ...CHECKIN, x: 1290, y: 590, width: 380, shadow: 'deep', z: 2 })
      + place('card', { ...REASONS, x: 1250, y: 820, width: 400, shadow: 'deep', z: 3 }),
  },
  {
    id: 'habits', w: 1600, h: 1000,
    html: night([[260, 260, 560, '#f0a36b', 0.16], [1420, 860, 680, '#7A86FF', 0.3]])
      + copy({ title: 'Small habits, <em>big results</em>', lead: 'Cues, forgiving streaks and reminders at the right moment. A habit like deep work can even check itself off after 60 focused minutes.' })
      + place('windows', { src: 'habits-dark', title: T, x: 700, y: 296, width: 1040, anchor: 'top', shadow: 'soft', z: 1 })
      + place('card', { ...HABIT, x: 1300, y: 800, width: 420, shadow: 'deep', z: 2 }),
  },
  {
    id: 'insights', w: 1600, h: 1000,
    html: night([[300, 860, 600, '#7A86FF', 0.28], [1380, 260, 620, '#a78bfa', 0.28]])
      + copy({ title: 'See your focus add up, <em>in light or dark</em>', lead: 'Focus time, sessions, focus score and habits for 7 days, 30 days or 12 weeks, with a heatmap of when you focus best. Stored only on your computer.' })
      + place('windows', { src: 'insights-30d-light', theme: 'light', title: T, x: 600, y: 300, width: 900, anchor: 'top', shadow: 'soft', z: 1 })
      + place('windows', { src: 'insights-30d-dark', title: T, x: 1010, y: 410, width: 900, anchor: 'top', shadow: 'deep', z: 2 }),
  },
  {
    id: 'accountability', w: 1600, h: 1000,
    html: night([[1400, 220, 620, '#7A86FF', 0.3], [220, 860, 600, '#f472b6', 0.16]])
      + copy({ title: 'Choose how firm: <em>Gentle, Firm or Strict</em>', lead: 'Nudges follow your work days and hours. Strict mode covers the screen between blocks until you plan the next one, with a daily rest budget.' })
      + place('windows', { src: 'settings-accountability-dark', title: T, x: 700, y: 296, width: 1040, anchor: 'top', shadow: 'soft', z: 1 })
      + place('card', { ...NUDGE, x: 1310, y: 800, width: 400, shadow: 'deep', z: 2 }),
  },
  {
    id: 'windows-macos-linux', w: 1600, h: 1000,
    html: night([[800, 620, 900, '#7A86FF', 0.3], [200, 200, 420, '#c084fc', 0.2], [1420, 220, 420, '#38bdf8', 0.16]])
      + copy({ title: 'On Windows, <em>macOS and Linux</em>', lead: 'The same calm app on every desktop, with launch at login and a tray icon that shows your session\'s progress.' })
      + place('linux', { src: 'insights-30d-light', theme: 'light', title: T, x: 390, y: 610, width: 680, rotate: -4, shadow: 'soft', z: 1 })
      + place('mac', { src: 'habits-dark', title: T, x: 1210, y: 610, width: 680, rotate: 4, shadow: 'soft', z: 1 })
      + place('windows', { src: 'focus-planning-light', theme: 'light', title: T, x: 800, y: 650, width: 700, shadow: 'deep', z: 2 }),
  },
];
