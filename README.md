# Pull data from HubSpot (Python demo)

[![CI](https://github.com/monahand1023/hubspot-data-pull-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/monahand1023/hubspot-data-pull-demo/actions/workflows/ci.yml) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)](https://www.python.org/downloads/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A tiny, friendly example that connects to HubSpot, pulls your **contacts** and
the **companies** each contact is linked to, prints a summary, and saves your
data two ways: a `contacts.csv` you can open in Excel or Google Sheets, and a
`contacts.db` database that grows a little with every run.

The core script, `pull_contacts.py`, only **reads** data — it never changes
anything in your HubSpot account. The repo also includes a few optional
bonus scripts (tickets instead of contacts, and one that writes) — see
[Bonus scripts: tickets](#bonus-scripts-tickets) below. Each one says clearly
whether it reads or writes.

> **Who this is for:** anyone — no coding experience required. If you're building
> with an AI assistant ("vibe coding"), this is a clean, safe starting point you
> can copy, run, and change.

```mermaid
flowchart LR
    you(["👤 You run the script"]) --> script["pull_contacts.py"]
    script -->|"asks for your contacts<br/>and their companies"| hub[("Your HubSpot<br/>account")]
    hub -->|"sends the data back"| script
    script --> csv[/"contacts.csv"/]
    script --> db[("contacts.db")]
    csv --> sheet(["📊 Open in Excel<br/>or Google Sheets"])
```

<details>
<summary><strong>New here? The words you'll see, in plain English</strong></summary>

- **Token** — a long secret password that lets this script read your HubSpot
  data. Treat it like a password: never share it or post it online.
- **Scope** — a permission switch inside HubSpot. "Read contacts" and "read
  companies" are the two scopes this script needs.
- **Terminal** — the text window where you type commands (Terminal on a Mac,
  PowerShell on Windows).
- **Virtual environment (`venv`)** — a private folder that holds this project's
  Python packages, so they don't clash with anything else on your computer.
- **CSV** — a plain spreadsheet file. Excel and Google Sheets open it directly.
- **Database / SQLite** — a single file (`contacts.db`) that stores your data in
  tables, like a tidier spreadsheet that remembers more. It grows a little each
  time you run the script, and free apps like DB Browser for SQLite open it.

</details>

Example of what you'll see when it runs:

```
Fetching up to 100 contacts from HubSpot...
Found 2 contact(s). Fetching their companies...

Pulled 2 contact(s) from HubSpot:

  - Ada Lovelace  |  ada@example.com  |  companies: Analytical Engines; Difference Co
  - Grace Hopper  |  grace@example.com  |  companies: (no companies)

Saved 2 row(s) to contacts.csv.
contacts.db now holds 2 contact(s) total (2 pulled this run).
```

## What you need

- A HubSpot account (a free one works).
- Python 3 installed. Check by running `python3 --version`. If it's missing,
  download it from [python.org](https://www.python.org/downloads/).

## Setup — five quick steps

Here's the whole journey before we dig into the details:

```mermaid
flowchart LR
    A["1. Get a<br/>HubSpot token"] --> B["2. Download<br/>this code"] --> C["3. Install<br/>packages"] --> D["4. Add your<br/>token"] --> E["5. Run it 🎉"]
```

## Step 1 — Get a HubSpot token

1. In HubSpot, click the **gear icon** (Settings).
2. Go to **Account Management → Integrations → Private Apps**.
3. Click **Create a private app**. Give it any name (e.g. "Data pull demo").
4. Open the **Scopes** tab and turn on these two checkboxes:
   - `crm.objects.contacts.read`
   - `crm.objects.companies.read`
5. Click **Create app**, then **Continue creating**.
6. Copy the **access token** it shows you. Keep it secret — it's like a password.

## Step 2 — Get this code

Click the green **Code** button on this page and choose **Download ZIP**, then
unzip it. (Or, if you know git: `git clone <this repo url>`.)

Open a terminal **inside** the unzipped folder.

*On Windows: open the folder in File Explorer, click the address bar, type
`powershell`, and press Enter — that opens a terminal already in the folder.*

## Step 3 — Install Python packages

This creates an isolated "virtual environment" (a folder named `venv`) and
installs the two small packages the script needs.

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell):**

If this is your first time running a Python script in PowerShell, run this once
to allow activation scripts (it's the standard, safe setting):

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

Then:

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> **Heads-up:** activating the environment only lasts for the current terminal
> window. Each time you open a new terminal, re-run the `activate` line above
> before running the script. Once the environment is active, `python` already
> points to the right version (no need to type `python3`).

## Step 4 — Add your token

Make a copy of the example settings file and name it `.env`:

**macOS / Linux:** `cp .env.example .env`
**Windows:** `copy .env.example .env`

Open `.env` in any text editor and paste your token after the `=`:

```text
HUBSPOT_TOKEN=your-real-token-goes-here
```

## Step 5 — Run it

Make sure the environment is active (Step 3), then:

```bash
python pull_contacts.py
```

You'll see a summary printed on screen, and a new `contacts.csv` file in the
folder. Open it in Excel or Google Sheets. The CSV has a column for each of:
the HubSpot contact id, first name, last name, email, phone, number of
associated companies, company name(s), and the primary company's domain.

The screen shows the first 10 contacts as a preview; the CSV always has everyone.

If your HubSpot account doesn't have any contacts yet, the script still finishes
successfully — you'll just see `Pulled 0 contact(s)` and a CSV with only its
header row. That's normal, not an error.

### You also get a database file

Each run writes `contacts.db` next to the CSV — a tiny [SQLite](https://www.sqlite.org/)
database (SQLite is built into Python, so there's nothing extra to install). Unlike
the CSV, which is rewritten as a fresh snapshot every run, the database **accumulates**:
contacts are matched on their HubSpot id, so re-running updates the people it already
knows and adds new ones, without ever dropping data.

Each row also records `last_pulled_at`, the time (UTC) that contact was last seen
in a pull. `python report.py` shows how many contacts weren't touched by the most
recent pull — but that number isn't the same as "left HubSpot": it also includes
anyone outside your current `MAX_CONTACTS` limit, and any older rows from before
this column existed. Treat it as a starting point for investigation, not a
confirmed list of departures.

Peek at it from the terminal:

```bash
sqlite3 contacts.db "SELECT first_name, last_name, email FROM contacts;"
```

> The `sqlite3` command comes preinstalled on macOS and Linux. On Windows, the easiest way to look inside is the DB Browser app below.

…or open `contacts.db` in the free [DB Browser for SQLite](https://sqlitebrowser.org/)
app to click around.

> **If you change the CSV columns** (e.g. add a field by editing `FIELDNAMES`):
> the existing `contacts.db` keeps its old shape. Delete `contacts.db` and run the
> script again to rebuild it with the new columns.

**See insights from the data:** once you've run the pull at least once, run

```bash
python report.py
```

to print a few example summaries (how many contacts, top company domains, the
most-connected people). Open `report.py` and edit the queries — or ask your AI
assistant to add your own.

## How it works

You don't need to understand the code to use it — but if you're curious, here's
what the script does behind the scenes:

```mermaid
flowchart TD
    A["1. List your contacts<br/><i>name, email, phone, and which<br/>companies each one is linked to</i>"] --> C["2. Look up all those companies<br/>in one batch <i>(name + website)</i>"]
    C --> D["3. Combine everything into clean rows"]
    D --> E[/"contacts.csv"/]
    D --> F[("contacts.db")]
```

To read the code itself, open `pull_contacts.py` and start at `main()` near the
bottom — each section is commented in plain English.

## Vibe-coding it further

This script is meant to be a starting point you can change with the help of an
AI assistant. Try pasting `pull_contacts.py` into your favorite AI and asking
things like:

- "Change this to pull **deals** instead of companies."
- "Also include the contact's `lifecyclestage` field."
- "Only keep contacts that have at least one company."

By default the script pulls at most 100 contacts so the first run is quick. To
pull more, add a line like `MAX_CONTACTS=500` to your `.env` file (there is a
commented-out example in `.env.example`).

HubSpot has many object types (contacts, companies, deals, tickets, and more).
See the [HubSpot CRM API docs](https://developers.hubspot.com/docs/api/crm/understanding-the-crm).

## Bonus scripts: tickets

The repo also includes three small scripts that work with HubSpot **tickets**
instead of contacts. They follow the same style as `pull_contacts.py` (plain
English comments, `main()` at the bottom, one pure function that's unit
tested), but two of them write to your HubSpot account, so read the "what it
does" line for each before you run it.

| Script | Reads or writes? | What it does |
|---|---|---|
| `pull_tickets.py` | Reads | Pages through your tickets and saves them to `tickets.csv` and `tickets.db`, the same way `pull_contacts.py` does for contacts. |
| `create_demo_ticket.py` | **Writes** | Creates exactly **one** test ticket, and only when you pass `--confirm`. It never updates or deletes anything else in your account. |
| `classify_ticket.py` | Reads, or **writes** with `--ticket-id` | Asks an AI model to suggest a priority and category for a ticket's text. By default it just prints the suggestion. Pass `--ticket-id <id>` to also save that suggestion back onto the ticket. |

**Extra setup for these scripts:**

1. **Ticket scopes.** Your Private App (Step 1) needs `crm.objects.tickets.read`
   to run `pull_tickets.py` or `classify_ticket.py`, and `crm.objects.tickets.write`
   to run `create_demo_ticket.py` or `classify_ticket.py --ticket-id`. Add
   whichever ones you need under Scopes, then click **Update** at the top of
   the Private App page (this re-issues the token — copy the new value into
   `.env` if it changed).
2. **An Anthropic API key**, if you want to run `classify_ticket.py`. Get one
   at [console.anthropic.com](https://console.anthropic.com/), then add it to
   `.env` as `ANTHROPIC_API_KEY=sk-ant-...` (see the commented-out example in
   `.env.example`).
3. **A custom `ai_category` property**, only if you want `classify_ticket.py
   --ticket-id` to save the suggested *category* (priority alone works
   without this step, since HubSpot ships a `hs_ticket_priority` field by
   default). In HubSpot, go to **Settings → Properties**, pick the **Ticket**
   object, click **Create property**, name it `ai_category`, give it type
   **Single-line text**, and save. Private App tokens can't create properties
   through the API, so this one step has to happen in the UI.

Each of these scripts has its own `--help` text and its own tests
(`test_pull_tickets.py`, `test_create_demo_ticket.py`,
`test_classify_ticket.py`) if you want to see exactly how they behave before
running them against real data.

## Troubleshooting

| What you see | What it means | Fix |
|---|---|---|
| `No HUBSPOT_TOKEN found.` | The script can't find your token. | Make sure you did Step 4 and saved the file as `.env`. |
| `HubSpot rejected your token (401)` | The token is wrong or expired. | Recreate the token (Step 1) and update `.env`. |
| `Your Private App is missing a scope (403)` | The app isn't allowed to read that data. | Add both scopes in Step 1, then run again. |
| `HubSpot is rate-limiting this script (429)` | Too many requests too fast. The script already made five attempts, waiting longer each time. | Wait a minute and run it again. |

## Safety notes

- **Never commit or share your `.env` file or token.** This repo already ignores
  `.env`, `contacts.csv`, and `contacts.db` for you.
- `pull_contacts.py` and `pull_tickets.py` only read data. They never create,
  change, or delete anything in your HubSpot account.
- `create_demo_ticket.py` writes, but narrowly: it creates exactly one new
  ticket, only when you pass `--confirm`, and never touches any existing
  record.
- `classify_ticket.py` only writes if you pass `--ticket-id`, and even then it
  only updates that one ticket's priority/category fields — it never creates
  or deletes tickets.
- None of the scripts in this repo update or delete contacts, companies, or
  any object other than the one ticket you explicitly asked to create or
  update.

## What's tested (and what isn't yet)

This is a proof-of-concept. The automated tests (`python -m pytest`) cover:

- **`map_contact`** — turning raw HubSpot data into clean rows.
- **`write_csv`** — the CSV encoding (Excel-safe accented names) and column layout.
- **`write_sqlite`** — creating the table and upserting/accumulating rows.
- **The HubSpot API helpers** — paging, associations, batch reads, and the
  401 / 403 / 429 error handling — using *faked* HTTP responses, so no account
  is needed.
- **The `.env` settings** (`load_token`, `load_max_contacts`) — including
  rejecting a bad `MAX_CONTACTS` value.
- **`report.py`** — the summary queries.
- **`pull_tickets.py`** — the same style of coverage as `pull_contacts.py`:
  the pure mapping function, CSV/SQLite output, and the paging/error-handling
  helpers, all against faked HTTP responses.
- **`create_demo_ticket.py`** — the `--confirm` gate, and that it builds and
  sends exactly one ticket-creation request.
- **`classify_ticket.py`** — the prompt-building and response-parsing logic,
  using a faked LLM response (so no Anthropic account is needed to run the
  tests), plus the HubSpot read/write calls against faked HTTP responses.

`pull_contacts.py`, `pull_tickets.py`, and `create_demo_ticket.py --confirm`
have also been run live against a real HubSpot account, end-to-end, so treat
those as proven. `classify_ticket.py` has only been exercised with the faked
tests above — its
`--ticket-id` write-back path additionally needs the `ai_category` custom
property to exist first (see "Bonus scripts: tickets"), which is a one-time
manual step, so try that one live before trusting it on an account that
doesn't have the property yet.

## Running the tests (optional)

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

The same tests run automatically on every push (see the CI badge at the top).

## License

MIT — see [LICENSE](LICENSE).
