# InsightHub AI

By Yuvraj Thorat

Eight AI agents make a daily news briefing and answer questions, in a pixel-art office where you can watch them work. Six specialists collect news and data, a source checker compares every sentence with the source it cites, and a main agent writes the report. Every sentence is labeled fact, analysis or forecast and links to where it came from.

**[Watch the demo](https://thoratyuvraj06-dev.github.io/InsightHub/)** in your browser. It plays a recorded briefing with invented news.

[![The office on a computer and on a phone, with invented sample news](docs/office.png)](https://thoratyuvraj06-dev.github.io/InsightHub/)

## Start

**Windows with Anaconda:** double-click `Start InsightHub.bat`. The first time it installs the packages and tests the program, which takes several minutes. After that it opens the office in your browser within seconds. It uses an Anaconda environment named `py312`. If you don't have one, open Anaconda Prompt and run `conda create -n py312 python=3.12`.

**By hand, on any system with Python 3.11 or newer** (check with `python --version`), from this folder:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m insighthub office
```

On macOS or Linux, the second line is `source .venv/bin/activate`. If OneDrive or a similar service syncs this folder, make the environment somewhere else: it holds thousands of files.

In the office, open **Settings** and add your OpenAI key. Then press **Make today's briefing**. To look around first, press **See an example first**: it plays a recorded run with invented news and needs no key.

InsightHub works only while its black window is open. If the page can't be opened, or says that InsightHub isn't running, double-click `Start InsightHub.bat` again.

## Keys

All keys are optional. Add them in the office under **Settings**.

| Key | What it turns on | Cost |
|---|---|---|
| OpenAI | Analysis, forecasts, AI checking, better answers | Pay per use |
| FRED | US interest rates, inflation, jobs | Free |
| football-data.org | Football scores and league tables | Free plan |
| CricketData | Cricket scores | Free plan, 100 requests a day |

Without an OpenAI key you still get real headlines, prices and federal rules. Stories then appear in the publisher's own words, with no analysis.

On Windows, keys are saved in `AppData\Local\InsightHub` in your user folder, not in this folder. So this folder can go on GitHub without them.

A full briefing sends roughly 130 requests to OpenAI. With the default models that should stay well under one dollar at December 2026 list prices. That is an estimate from test prompts, not a measured bill. The office shows the estimated cost of each report, and your real bill is on OpenAI's site. To spend less, lower `MAX_STORIES_PER_AGENT` or `OPENAI_REASONING_EFFORT` (see `.env.example`).

## Put the code on GitHub

You need this only to put InsightHub or its demo online. With [GitHub Desktop](https://desktop.github.com):

1. Sign in, choose **File > Add local repository**, pick this folder and press **Add repository**.
2. It says that the folder is not a Git repository yet. Click **create a repository** in that message, then **Create repository**.
3. Press **Publish repository**. Untick **Keep this code private** if others may see the code. The demo on GitHub Pages needs that on a free account.

Your keys, reports and database are not uploaded (see `.gitignore`). After a later change, type a short summary in GitHub Desktop, press **Commit to main** and then **Push origin**.

## On your phone

### At home, on the same Wi-Fi

1. In the office on your computer, open **Settings** and save a password under **On your phone**.
2. Close the black InsightHub window and start InsightHub again. If Windows asks whether Python may use your network, allow it on private networks.
3. **Settings** now shows an address such as `http://192.168.1.23:8000`. Open it on your phone and sign in.

This works while your computer is on. Many campus and office networks don't let devices reach each other. There, put it online instead.

### Put it online

Then it works anywhere, also when your computer is off. You need three accounts. All three have a free plan that asks for no credit card (checked in December 2026).

1. **GitHub** keeps the code: see [Put the code on GitHub](#put-the-code-on-github). For this, the repository can be private.
2. **[Neon](https://neon.com)** keeps the reports. Create a project, press **Connect** and copy the connection string. It starts with `postgresql://`.
3. **[Render](https://render.com)** runs InsightHub. Sign up with your GitHub account, choose **New > Blueprint** and connect the repository. Render reads `render.yaml` and asks for three values:
   - `APP_PASSWORD`: choose one with at least 8 characters
   - `OPENAI_API_KEY`: your OpenAI key
   - `DATABASE_URL`: the connection string from Neon
4. Press **Deploy Blueprint**. After some minutes Render shows your address, for example `https://insighthub-ab12.onrender.com`. Open it on your phone and sign in.

To add InsightHub to your home screen, open **About** in the office. It says how for iPhone and Android.

Good to know:

- Render's free plan sleeps after 15 minutes without visitors and takes about a minute to wake up. It is also slower than your computer. The paid plan stays awake.
- Anyone with the address can watch the example. Only someone with your password can read your reports or spend your OpenAI credit. Set a monthly limit in your OpenAI account as well.
- To add more settings later, use **Environment** in Render. `DAILY_BRIEFING` set to `on` makes the briefing by itself every day, on the free plan as soon as someone opens the page that day.
- After you change the code, send it to GitHub again. Render then updates by itself.

## Show it to others

The folder `demo` is a page anyone can open to watch the example. It plays a recording with invented news. It holds no keys and none of your reports, and it needs no server. A double-click on `demo/index.html` opens it on your own computer. To give it an address:

- **With GitHub Pages:** put the code on GitHub, in a public repository. On github.com, open the repository's **Settings > Pages**, choose the branch `main` and the folder `/ (root)`, and press **Save**. After some minutes the demo is at `https://YOUR-NAME.github.io/YOUR-REPOSITORY/`. Add that address to the repository's **About** box too, so that visitors find it.
- **Without GitHub:** sign in at [Netlify Drop](https://app.netlify.com/drop) and drag the `demo` folder onto the page. If others can't open the address, look for **Who can see it** in the project's settings.

A shared link shows a picture if the demo knows its own address. If yours differs, change `ADDRESS` in `office/make_demo.py`, run `python -m office.make_demo` and upload the change.

## Commands

With Anaconda, open Anaconda Prompt, run `conda activate py312` and go to this folder first.

| Command | What it does |
|---|---|
| `python -m insighthub office` | Opens the office |
| `python -m insighthub briefing` | Makes the briefing for yesterday (`--day 2026-12-18` for another day) |
| `python -m insighthub ask "What are the latest H-1B updates?"` | Answers one question |
| `python -m insighthub schedule` | Makes the briefing every day at `BRIEFING_TIME`, while it stays open |
| `python -m insighthub check` | Tests keys, services and feeds |
| `python -m insighthub dashboard` | Opens the detailed dashboard, with charts and a page per topic. Needs `requirements-dashboard.txt`. On Windows, double-click `Open dashboard.bat`. |

Reports are also saved in `reports/` as a web page and as Markdown.

![The detailed dashboard, with invented sample data](docs/dashboard.png)

To run the briefing daily without keeping a window open, let Windows start it (use your own path):

```
schtasks /Create /SC DAILY /ST 06:30 /TN "InsightHub briefing" /TR "'C:\path\to\InsightHub\run_daily_briefing.bat'"
```

## How it works

```
question or daily briefing
        |
   Main agent: plan                 picks the specialists and the period
        |
   +---------+-----------+-----------+-------------+------------+------------+
 Sports   Politics    Markets    Immigration   Daily news   Tech and more   at the same time
   +---------+-----------+-----------+-------------+------------+------------+
        |
   Main agent: merge                joins the same story from several agents
        |
   Source checker                   checks every sentence, removes what fails
        |
   Main agent: report               summary, connections, what to watch
        |
   database -> web server -> the office on your screen
```

Each specialist is a LangGraph of its own: collect, choose, read, write, hand over. After each step it tells the web server what it is doing, and the page asks the web server about once a second. So what you see in the office is what is really happening.

| Part | File |
|---|---|
| The six specialists | `insighthub/agents/sports.py`, `political.py`, `financial.py`, `immigration.py`, `daily_news.py`, `additional.py` |
| What they share | `insighthub/agents/base.py` |
| Main agent | `insighthub/agents/main_agent.py` |
| Source checker | `insighthub/agents/verification.py` |
| How they connect (LangGraph) | `insighthub/graph.py` |
| Report format (Pydantic) | `insighthub/schemas.py` |
| Feeds and data sources | `config/sources.yaml`, `insighthub/collectors/` |
| Database (SQLite or PostgreSQL) | `insighthub/storage.py` |
| Web server (FastAPI) | `office/server.py`, `office/runner.py`, `office/password.py` |
| What the page shows of a report | `office/view.py` |
| The page and the pixel office | `office/page/` (plain HTML, CSS and JavaScript) |
| Detailed dashboard (Streamlit) | `dashboard/` |

### How a sentence is checked

The AI model never gets to write a web address, publisher or publication date. It can only point at a source by number, and the code fills in the rest from the page that was really collected. Then:

1. **Rules, in code.** The source must exist and belong to the named publisher. Every number and quotation must appear in it. A stated cause must be in the source. A forecast must be worded as a possibility. Investment advice is removed.
2. **A second AI call** that did not write the sentence compares it with the source. It must copy the words that support it, and code confirms those words are really there.
3. **Confidence** is worked out from the evidence, not chosen by AI: official source or data provider, number of independent outlets, or headline only. Outlets with the same owner, or with the same agency text, count once.

Sentences that fail are removed and listed with the reason at the end of the report.

Some facts skip AI completely. Prices, percentage changes and scores come from the data providers. A federal rule's status (proposed, final, in effect) comes from the Federal Register's own record.

### Dates

The event date and the publication date are stored separately. The daily news section leaves out articles about older events. An event date is shown only if the source's wording supports it. Days follow `America/New_York`.

## Change it

- **Add or remove a feed, market or search:** edit `config/sources.yaml`, then run `check`.
- **Change what an agent looks for or how it writes:** edit `brief` in that agent's file.
- **Change how strict the checks are:** `rule_problem` and `rate_confidence` in `insighthub/agents/verification.py`.
- **Change how the office looks:** colors in `office/page/app.css`, names and faces in `office/page/js/agents.js`, furniture in `office/page/js/room.js`. Afterwards run `python -m office.make_demo`, so that the demo looks the same.
- **Change the report or the agents' steps:** afterwards run `python -m office.make_example` and `python -m office.make_demo`, so that the example shows the same.
- **Move the database:** set `DATABASE_URL` (see `.env.example`). The tables are created on first use.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

The tests use no keys and no internet. They include an AI stand-in that invents sources, numbers, quotes and legal status, to show that none of it reaches a report.

## Limits

- Checking a sentence against its source shows that the source says it. It does not prove the source is right.
- Feeds move and close. `Start InsightHub.bat` tests the whole list on the first start and again whenever `config/sources.yaml` changes. The result is in `data/check.txt`.
- Some sites refuse programs like this one. In December 2026 those were The Guardian, Euronews and travel.state.gov, so they are not in the list. The State Department's visa rules still arrive through the Federal Register.
- Zero results for an Indian state means nothing was found in the sources searched, not that nothing happened.
- There is no cricket rankings table or player statistics database. Those appear only when a news story reports them.
- Yahoo Finance prices come through the unofficial `yfinance` library, are meant for personal use and can be delayed. Yahoo and some news sites may refuse requests from hosting services.
- Article pages are read only where the site's robots.txt allows it, and only short quotations are stored. Reports are for your own use. Check a publisher's terms before you share its material or open your reports to the public.
- Nothing here is investment, legal or medical advice.

## Credits

Created by Yuvraj Thorat.

The office art and characters come from [Pixel Agents](https://github.com/pixel-agents-hq/pixel-agents) by Pablo De Lucca (MIT license), whose characters are based on [Metro City](https://jik-a-4.itch.io/metrocity-free-topdown-character-pack) by JIK-A-4 (CC0). The license texts are in `office/page/CREDITS.txt`. The typefaces Figtree, Pixelify Sans and Libre Franklin are under the SIL Open Font License.
