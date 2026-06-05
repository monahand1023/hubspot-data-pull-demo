# Pull data from HubSpot (Python demo)

A tiny, friendly example that connects to HubSpot, pulls your **contacts** and
the **companies** each contact is linked to, prints a summary, and saves a
`contacts.csv` you can open in Excel or Google Sheets.

It only **reads** data. It never changes anything in your HubSpot account.

Example of what you'll see when it runs:

```
Pulled 2 contact(s) from HubSpot:

  - Ada Lovelace  |  ada@example.com  |  companies: Analytical Engines; Difference Co
  - Grace Hopper  |  grace@example.com  |  companies: (no companies)

Saved 2 row(s) to contacts.csv
```

## What you need

- A HubSpot account (a free one works).
- Python 3 installed. Check by running `python3 --version`. If it's missing,
  download it from [python.org](https://www.python.org/downloads/).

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
first name, last name, email, phone, number of associated companies, company
name(s), and the primary company's domain.

If your HubSpot account doesn't have any contacts yet, the script still finishes
successfully — you'll just see `Pulled 0 contact(s)` and a CSV with only its
header row. That's normal, not an error.

## Vibe-coding it further

This script is meant to be a starting point you can change with the help of an
AI assistant. Try pasting `pull_contacts.py` into your favorite AI and asking
things like:

- "Change this to pull **deals** instead of companies."
- "Also include the contact's `lifecyclestage` field."
- "Only keep contacts that have at least one company."

By default the script pulls at most 100 contacts so the first run is quick. To
pull more, change `MAX_CONTACTS = 100` near the top of `pull_contacts.py`.

HubSpot has many object types (contacts, companies, deals, tickets, and more).
See the [HubSpot CRM API docs](https://developers.hubspot.com/docs/api/crm/understanding-the-crm).

## Troubleshooting

| What you see | What it means | Fix |
|---|---|---|
| `No HUBSPOT_TOKEN found.` | The script can't find your token. | Make sure you did Step 4 and saved the file as `.env`. |
| `HubSpot rejected your token (401)` | The token is wrong or expired. | Recreate the token (Step 1) and update `.env`. |
| `Your Private App is missing a scope (403)` | The app isn't allowed to read that data. | Add both scopes in Step 1, then run again. |
| `HubSpot is rate-limiting this script (429)` | Too many requests too fast. | Wait a minute and run it again. |

## Safety notes

- **Never commit or share your `.env` file or token.** This repo already ignores
  `.env` and `contacts.csv` for you.
- This demo only reads data. It does not create, change, or delete anything.

## Running the tests (optional)

```bash
pip install pytest
python -m pytest -v
```

## License

MIT — see [LICENSE](LICENSE).
