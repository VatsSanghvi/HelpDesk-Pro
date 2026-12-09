# /brag plan: HelpDesk Pro (v4, the framed triage board)

**Cut:** 30.6s · 1920×1080 · 30fps · H.264 + stereo AAC (-14 LUFS target). Scene changes sit on a 100 BPM grid (beat = 0.6s).

**Story:** problem → raise → triage → the board → dashboard → Power BI → architecture → capabilities → one real insight → brand. One ticket runs through the first half: James Wilson raises TKT000033, Alex Thompson triages it to High and assigns it to Priya Nair, and it appears on the board and the dashboard with its clock running.

**Look:** the product's own design system (`DESIGN.md`). The stage is the app's deep theatre-green frame, the same surface as the band and the sign-in side panel, with white type and a light mint for the phrase that matters. The app window floats on it as lit paper, the way the sample tickets do on the sign-in page. Atkinson Hyperlegible Next is the only typeface, headings are sentences, and nothing is set in capitals. Red, amber and green appear only where the app uses them for urgency (priority squares, clocks, breaches). Surfaces are flat, and the app window is the one thing that floats. Motion is restrained (ease-out / ease-in-out, no elastic) with 2–5% micro-scale on holds. The cursor appears only for the two clicks that prove the workflow: raising the ticket and approving it.

## Shot list

| Time | Scene | On screen | Copy |
|---|---|---|---|
| 0.0–1.2 | Cold open | 4 micro-shots cut on 8th notes: the dashboard headline "2 tickets are past their SLA deadline" → the clocks column → Power BI Overview → the employee's progress lines. Frame 0 is the poster. | HelpDesk Pro / *Every IT ticket, on the clock.* |
| 1.2–4.2 | Raise | The real "Raise a ticket" form, typed in from 33 captures; "Raise ticket" click | *Something broke? Raise a ticket.* / *Or just email the support mailbox.* |
| 4.2–7.2 | Triage | Approve and assign: priority set to High, assigned to Priya Nair, ring on "What each priority commits to"; "Approve and assign" click | *Set the priority. The clock starts.* + 1 High 4h · 2 Moderate 24h · 3 Low 72h |
| 7.2–10.2 | Board | Ticket list → push into the SLA State column, spotlight, ring on TKT000033 "3h 59m remaining" | *Every open ticket carries a clock.* / *It fills as time runs out: amber near the deadline, red once it passes.* |
| 10.2–13.2 | Dashboard | Headline sentence and open tickets → push to Team workload (open, resolved, avg TAT) | *The worst news, first.* |
| 13.2–18.0 | Power BI | All 4 report pages, match cuts, step list of page purposes | *From tickets to decisions.* |
| 18.0–21.0 | Architecture | Window shrinks into node 04: Django → REST API → Power Query → Power BI | *Flat JSON feed · key-authenticated · refreshed by Power BI* |
| 21.0–24.0 | Capabilities | Crops of the real app: a ticket raised by email, the employee's progress view, the transfer form, CSV/Excel buttons | *Built for real operations.* |
| 24.0–27.0 | Insight | Count-up to 93.9% beside the SLA & Aging page; ring on the KPI cards, then spotlight on "SLA Breaches by Assignee" | *93.9% SLA compliance. Both breached tickets sit in one agent's queue.* |
| 27.0–30.6 | End card | Brand mark, HelpDesk Pro, stack, GitHub | Django · REST API · Power BI · SLA tracking |

## Honesty rules applied
- **Real screens and real data.** Every app screen is a capture of the running app on its seeded demo data (`seed_data` then `seed_data --retime`, so clocks are dated from capture time). TKT000033 was really raised and triaged through the forms. The emailed ticket (TKT000032) and the held outside email were created by running two messages through `vats/inbound.py`'s `process_message`, the same function the mailbox poller calls.
- **Insight numbers.** 93.9% compliance and "both breaches in one queue" are 31 of 33 tickets on time from the Power BI feed, using the semantic model's DAX logic. The dashboard shows the same thing ("Michael Ross · 2 late").
- **Power BI is a rebuild, not a recording.** Power BI Desktop can't run on Linux, so the report pages are redrawn from the PBIP visual definitions and registered theme, using the same feed Power BI refreshes from. A ticket with no category yet shows as (Blank), as Power BI does.

## Sound
100 BPM in F major: stabs on each cold-open cut → airy half-time groove → lift at Power BI → breakdown under the insight → resolves on Fmaj9 under the end card. Two soft UI clicks (Submit, Approve) and soft whooshes on the major transitions only. No booms.
