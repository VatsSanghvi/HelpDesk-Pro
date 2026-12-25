# The Power BI report

Six pages about the help desk, made for people who never open the app. Each page starts with one sentence that says what is going on, then shows the figures behind it.

| Page | The question it answers |
|---|---|
| **Overview** | Do we finish on time, and if not, why? |
| **Today** | What needs attention right now? |
| **Deadlines** | Where do we finish late, and by how much? |
| **Demand** | What do people ask for, and when? |
| **Team** | Who is doing what, and who has too much? |
| **Satisfaction** | Are people happy with the help they get? |

## Open and refresh it

1. Start the website with `python manage.py runserver`.
2. Open `Ticketing Project Power BI File.pbip` in Power BI Desktop.
3. Click **Refresh**. If Power BI asks how to connect, choose **Web API** and paste the `POWERBI_API_KEY` from your `.env` file.

If the refresh says access was denied, Power BI is still using an old key. Go to **File → Options and settings → Data source settings**, select the website's address, choose **Clear Permissions**, then refresh and paste the current key.

If the files changed while the report was open (after a `git pull`, for example), close Power BI without saving and open the report again. Power BI only reads the files when it starts.

If a page still looks wrong after that, close Power BI, delete `Ticketing Project Power BI File.SemanticModel/.pbi/cache.abf` if it is there, then open and refresh. That file is only a saved copy of the data.

## Change the usual things

| To change | Do this |
|---|---|
| The website's address | **Home → Transform data → Edit parameters → Feed address** |
| The 90% target | Edit the measure **On-time target** |
| The name in the top corner | Click the text on each page and type over it |
| The colours | Edit `StaticResources/RegisteredResources/HelpDeskProRunway.json` |

## How it works

The website sends one row for each ticket (`/api/v1/powerbi/tickets/`). Power BI loads that into a **Tickets** table, builds a **Calendar** and a **Period** table next to it, and does all the counting in measures. The measures sit in folders named after what they are for.

- **The app decides, Power BI counts.** Whether a ticket is open, on time or late is worked out once, by the app, so the website and the report can never disagree.
- **A period counts back from the date of the data,** not from today's date. "Was" always means the period of the same length just before it.
- **Times are typical times.** Time to fix and first reply are medians in working hours, so one ticket that waited three weeks does not distort them.
- **The monthly charts always show 12 months,** whatever period you choose.
- **Three colours.** Dark ink for the main thing, stone for the rest, and orange only for late or under target.

The report is saved as a Power BI Project (`.pbip`): plain text files, so every change shows up in Git.
