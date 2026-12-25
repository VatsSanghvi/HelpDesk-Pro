---
name: HelpDesk Pro
description: A control tower for IT work, where every open ticket is counted down against its SLA and placed on one deadline runway.
colors:
  ink: "#1c1f25"
  ink-2: "#3d424b"
  ink-3: "#5d626b"
  theatre: "#1c1f25"
  theatre-hi: "#2f333b"
  theatre-edge: "#101216"
  theatre-ink-2: "#b9bcc3"
  on-ink: "#fcfbf9"
  room: "#e9e5de"
  room-deep: "#dcd6cc"
  room-edge: "#c9c2b6"
  room-ink: "#1c1f25"
  room-ink-2: "#4a4e57"
  ground: "#f4f2ee"
  head: "#f8f6f2"
  paper: "#fcfbf9"
  rule: "#e3dfd7"
  rule-strong: "#cfc8bd"
  panel-edge: "#d8d2c7"
  field-edge: "#767a83"
  green: "#1c1f25"
  green-deep: "#343842"
  green-wash: "#ece8e1"
  signal: "#ec5a2c"
  signal-text: "#b8401a"
  signal-wash: "#fbe7dd"
  signal-edge: "#f0b69c"
  p1: "#b8401a"
  p1-wash: "#fbe7dd"
  p1-edge: "#f0b69c"
  p2: "#ec5a2c"
  p2-ink: "#b8401a"
  p2-wash: "#fdf0e6"
  p2-edge: "#f2c9ab"
  p3: "#3d424b"
  zone-warn: "#fbe7dd"
  zone-over: "#dedad3"
  zone-used: "#a7abb2"
  zone-warn-used: "#ec5a2c"
  zone-over-used: "#1c1f25"
typography:
  display:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "clamp(2.75rem, 4vw, 4.5rem)"
    fontWeight: 700
    fontStretch: "82%"
    lineHeight: 1
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "2.75rem"
    fontWeight: 700
    fontStretch: "82%"
    lineHeight: 1.02
    letterSpacing: "-0.015em"
  countdown:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 700
    fontStretch: "72%"
    lineHeight: 1.2
    fontFeature: "'tnum'"
  figure:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "2.5rem"
    fontWeight: 700
    fontStretch: "72%"
    lineHeight: 1.05
    fontFeature: "'tnum'"
  title:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 700
    lineHeight: 1.3
  body:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  body-sm:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.4
  label:
    fontFamily: "'Archivo', 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.4
rounded:
  track: "2px"
  sm: "4px"
  md: "6px"
  lg: "12px"
  pill: "999px"
spacing:
  cell: "0.875rem"
  panel-inset: "1.5rem"
  gutter-small: "1.25rem"
  stack: "1.5rem"
  column-gap: "2rem"
  gutter: "clamp(1.5rem, 2.5vw, 3rem)"
  section: "2rem"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    rounded: "{rounded.md}"
    height: "2.5rem"
    padding: "0 1rem"
  button-primary-hover:
    backgroundColor: "{colors.green-deep}"
    textColor: "{colors.on-ink}"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    borderColor: "{colors.field-edge}"
    rounded: "{rounded.md}"
    height: "2.5rem"
    padding: "0 1rem"
  button-secondary-hover:
    backgroundColor: "{colors.green-wash}"
    borderColor: "{colors.ink}"
  button-quiet:
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "2.5rem"
    padding: "0 0.625rem"
  button-danger:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.p1}"
    rounded: "{rounded.md}"
  band:
    backgroundColor: "{colors.theatre}"
    textColor: "{colors.on-ink}"
    height: "3.75rem"
  nav-link:
    textColor: "{colors.theatre-ink-2}"
    padding: "0 1rem"
  nav-link-current:
    textColor: "{colors.on-ink}"
    underline: "3px {colors.signal}"
  panel:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    borderColor: "{colors.field-edge}"
    rounded: "{rounded.md}"
    height: "2.75rem"
  priority-square-p1:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    rounded: "{rounded.sm}"
    size: "1.75rem"
  priority-square-p2:
    backgroundColor: "{colors.room-deep}"
    textColor: "{colors.ink}"
    border: "1.5px {colors.ink}"
  priority-square-p3:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    border: "1.5px {colors.ink}"
  priority-square-p4:
    backgroundColor: "{colors.room}"
    textColor: "{colors.ink-2}"
  status-pill:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.pill}"
  clock-track:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.track}"
    height: "0.875rem"
    width: "10rem"
  clock-label-late:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    typography: "{typography.countdown}"
    rounded: "{rounded.sm}"
  runway-chip-late:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    rounded: "{rounded.sm}"
    height: "1.625rem"
  runway-chip-soon:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.ink}"
  runway-chip-ok:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    border: "1.5px {colors.ink}"
  tooltip:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
---

# Design System: HelpDesk Pro

## Overview

**Creative North Star: "Runway"**

HelpDesk Pro is a control tower for IT work. The idea that runs the whole product is that the deadline is the interface: on the dashboard every open ticket sits on one runway that runs from overdue, through a vermilion "now" line, to three days out, and everywhere else a ticket is listed it carries a countdown set in condensed figures. Graphite ink on warm paper keeps the screens calm; one vermilion signal means "time is running out", and overdue is solid ink, the heaviest mark on the page, never a second alarm colour.

The system was chosen by the owner from two Hallmark-led mockups (a dark "Dusk" theme and this custom direction). It replaces the earlier "Triage Board" look. The owner's standing rejections still hold: no stock admin template (dark sidebar, white KPI cards, coloured icon tiles), nothing playful, nothing that needs training, and no resemblance to Zendesk or Jira. Navigation stays in a top band.

**Key Characteristics:**
- Urgency by fill, so every screen still reads in greyscale: solid ink is overdue, vermilion is the last quarter of a ticket's time, an ink outline is on track.
- The deadline runway on the Admin and Manager dashboards: one lane per priority, each open ticket a chip at its deadline.
- A countdown on every open, triaged ticket: the waiting clock's gauge and a condensed label ("15m left", "Breached (+2h 56m)").
- Priority as a numbered square weighted by fill: P1 solid ink, P2 stone with an ink edge, P3 an outline, P4 a pale chip, Untriaged dashed.
- Status in ink only: a pill whose dot fills in quarters.
- One self-hosted family, Archivo, whose width axis sets the countdowns and headings.
- Flat surfaces; one shadow, for things that float.

## Colors

### Ink and paper
- **Ink** (`ink`): body text, primary buttons, the band, the tooltip, overdue fills, the P1 square, table head rules. `ink-2` and `ink-3` are secondary text and metadata; `ink-3` is also the dashed outline of anything Untriaged.
- **Ground** (`ground`): the page, a warm paper. **Paper** (`paper`): panels, fields, menus, near white. **Head** (`head`): row hover.
- **Room** (`room`, `room-deep`, `room-edge`): warm stone for chips, the segmented control, the P2 and P4 squares, the runway's overdue hatching.
- **Hairlines** (`rule`, `rule-strong`), **Panel Edge** and **Field Edge**: structure. Field Edge is at least 3:1 against paper so a field reads as a field.

The token names `green`, `green-deep`, `green-wash` and `theatre*` are kept from the first design so templates did not need to change; they now hold ink and stone values.

### The signal
- **Signal** (`signal`, vermilion): the "now" line, the clock's last-quarter zone and fill, "soon" runway chips, the deadline notch, the unread count, the brand tile and the current page's underline in the band.
- **Signal Text** (`signal-text`, also `p1` and `p2-ink`): vermilion words on paper (soon countdowns, errors, required marks, missed verdicts, the danger button, the alert figure), dark enough for 4.5:1.
- **Signal Wash / Edge**: alert and danger-hover surfaces, the clock's pale last-quarter zone.

### Named Rules
**The One Signal Rule.** Vermilion means time is short or something is wrong. It is never used for categories, charts of neutral data, avatars or decoration. In an email it marks the one thing that changed, or the deadline the email warns about.

**The Weight Not Hue Rule.** Urgency is drawn by how much ink a mark carries. No state depends on colour alone: squares hold a digit, clocks have words, status has a dot fill or icon, and Untriaged is dashed.

**The Ink Status Rule.** A ticket in progress shows its status in ink on paper. Only an end state changes the pill.

## Typography

**Family:** Archivo, self-hosted variable woff2 (weight 100 to 900, width 62% to 125%, OFL), with Segoe UI, Roboto, Helvetica Neue and Arial as fallbacks. One family does every job; hierarchy comes from width and weight.

### Hierarchy
- **Display** (700, 82% width, clamp 2.75 to 4.5rem, line-height 1): the sign-in pitch.
- **Headline** (700, 82% width, 2.75rem, 1.02): one per page, written as a sentence. 1.625rem below 44rem.
- **Countdown** (700, 72% width, 1.125rem, tabular): the waiting clock's label everywhere.
- **Figure** (700, 72% width, 2.5rem, tabular): numbers in a figures row.
- **Title** (700, 1.1875rem): panel headings. The brand is 800 at 108% width.
- **Body** (400, 1rem, 1.5), **Body small** (0.875rem) and **Label** (600, 0.8125rem): everything else, sentence case, no letter-spacing.

### Named Rules
**The Narrow Numbers Rule.** Anything that counts time or tickets is set condensed and tabular; running text is set at normal width.

**The Sentence Head Rule.** Headings state what is true ("6 tickets are past their SLA deadline"). Nothing is set in capitals or tracked.

## Layout

A sticky ink band (3.75rem) holds brand, navigation, the role's main action, notifications and the account menu; the current page is underlined in vermilion. The brand is the vermilion tile with the help desk's name. A company's own logo replaces the tile and sits on a paper plate, because most logos are drawn for white; its colours are its own and nothing else takes them on. On a phone the logo stands alone. Pages run the full window width with a 1.5rem to 3rem gutter; the root font steps up on wide monitors.

The Admin and Manager dashboards open with the headline, then the runway across the full width, then the board of open tickets beside the triage and team aside, then the figures row and the charts panel. Other pages keep their earlier structure: a heading row, then panels in a main column with an aside (22rem to 31rem) or an uneven pair.

Responsive behaviour is unchanged from the first design (one column below 72rem, folded navigation below 60rem, stacked tables by container width), plus: below 44rem the runway keeps only each lane's numbered square and scrolls sideways inside its panel.

## Elevation & Depth

Flat. Depth is tonal (ground, then paper, with a 1px Panel Edge). A shadow means the thing floats: menus, the notification panel, the tooltip, and a runway chip lifted under the pointer.

## Shapes

4px corners for squares, chips and tags; 6px for buttons, fields and alerts; 12px for panels and menus; 2px for the clock track. Full rounding only for things round by nature (status pills, avatars, dots, the unread count). Table heads sit on a 2px ink rule; everything else is a 1px hairline. Icons are Lucide outlines at 2px stroke.

## Components

### Deadline runway (signature)
A panel titled "Every open ticket, by its deadline" with a key (Overdue, In its last quarter, On track). Four lanes, one per priority, each labelled with its priority square. The horizontal scale is piecewise so the next hour gets as much room as the next two days: overdue occupies the first 12% on a hatched stone ground, then "now" (a 2px vermilion line), then 1 hour, 4 hours, 24 hours and 3 days. Each open ticket is a chip at its deadline showing its number and the assignee's initials; it is solid ink when overdue, vermilion in its last quarter, and outlined in ink when on track. Chips closer than 7% in one lane drop to a new row. A chip links to the ticket, and its tooltip (pointer and keyboard focus) gives the title, whether the response or the resolution clock is running, and the time left. Positions are computed on the server (`vats/dashboard.py`); the runway reads tickets and never changes them. Viewers do not see it; Managers see only their own tickets.

### Waiting clock
Shown for every open, triaged ticket. A 0.875rem track spanning the SLA window plus a third of overtime: clear for the first 56.25%, vermilion wash to the deadline at 75%, stone beyond. Time used fills in stone, then vermilion, then ink. A vermilion notch marks the deadline, an ink marker the present. The label is a countdown: ink while there is time, Signal Text when soon, and a solid ink tag with paper text once breached. Closed tickets get a verdict; untriaged ones say "Starts at triage".

### Buttons
6px corners, 2.5rem tall, 600 weight. Primary is ink with paper text (one per view); secondary is paper with a Field Edge border; quiet is underlined ink text; danger is paper with vermilion text. Press moves 1px; focus is a 2px Signal Text outline.

### Priority square
1.75rem, 4px corners, bold "P1" to "P4" followed by the name: P1 solid ink, P2 stone with an ink edge, P3 paper with an ink edge, P4 pale stone. Untriaged is dashed and unfilled. Priority bars follow the same order of weight.

### Chips, tables, inputs, navigation, alerts
As in the first design, recoloured: count chips are stone; table heads are 600 labels in Ink 3 over a 2px ink rule; fields are paper with a Field Edge border and an ink border plus vermilion ring on focus; tabs underline the current one in ink; alerts are washed in stone (success), vermilion wash (warning and error).

### Ticket history
Newest first: a round icon, who and when, then a sentence for a change or a Ground box for a note. A note only IT can see has the lock icon, the words "Only IT" and a Room box with a Room Edge border. It never uses the signal, because nothing is wrong or urgent.

### Files
Under the description, and under the note they came with. A picture shows itself 9rem high on Ground, with its name and size on a line below; anything else is one line: icon, name, size. Both are paper with a 1px edge and 6px corners, and the name underlines in vermilion on hover, like a link in a table. The remove button is a quiet cross that turns to the danger colours under the pointer, and it asks first. In a form, the browser's own "Choose files" button is drawn as a secondary button, and what was chosen is listed the same way before it is sent. A file that will be refused gets a vermilion edge and a sentence that names it.

### When something goes wrong
One panel alone on Ground, like the password pages: the company's mark, a heading that says what happened, one or two sentences on why and what to do, and one ink button to the dashboard. No status codes and no apology. The page for a fault in the program leaves the mark out, because it may not ask the database for anything.

### Emails
Every email shares one frame (`templates/emails/layout.html`): an ink band with the help desk's name and the ticket number, then a paper sheet up to 600px wide. The heading says what happened ("Your ticket is now In Progress"), the ticket's title follows, then the change itself.

What changed stands in a Signal Wash panel with a Signal Edge border: the field, its new value large and bold, and "was ..." for the old one. It is the only colour in the email, and the one place the signal means "look here" instead of "time is short", because an email has no clock to compete with. A note and the names of its files are shown in the same panel. Below it, the ticket's steps are drawn as five bars, filled in ink up to the current one, then the facts in hairline rows and one ink button.

A warning has its deadline in that panel: "Due" or "Late since", the moment large and bold, the time left under it. It names the moment and never only a countdown, which is wrong by the time somebody reads it. Several deadlines at once are one email with a list. The most urgent group stands in the panel; when others are only due soon, they follow in a plain box with a hairline border.

Emails are built from tables with inline styles and use no pictures or web fonts, because many inboxes ignore or block them. Each one also has a plain text version with the same words in the same order.

## Do's and Don'ts

### Do:
- **Do** put a countdown on every open, triaged ticket wherever it is listed, and a verdict on every closed one.
- **Do** draw urgency by weight of fill, and pair it with a digit, word or icon.
- **Do** keep vermilion for time running out and for errors.
- **Do** set times and counts condensed and tabular.
- **Do** write headings as sentences that state the situation.
- **Do** keep assets self-hosted: the font, Chart.js and the icon sprite ship with the app.
- **Do** give every hover explanation a keyboard-focus equivalent, and honour reduced motion.

### Don't:
- **Don't** add a second alarm colour (red, amber) for overdue; overdue is ink.
- **Don't** build a dark sidebar, separate white KPI cards or coloured icon tiles.
- **Don't** make it playful: no illustration, mascots or celebratory motion.
- **Don't** colour the status of a ticket in progress.
- **Don't** add shadows to panels, tables or figures.
- **Don't** highlight anything in an email except what changed or what is running out.
- **Don't** add a second typeface, capitals or letter-spaced labels.
- **Don't** animate anything on load beyond the clock fill, the runway chips fading in and the meters, and never animate layout properties.
