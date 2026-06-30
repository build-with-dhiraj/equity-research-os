# Restore live credentials — Google Sheets bridge + Azure LLM

This bridge (`tools/sheets-bridge/`) is the **single, repo-owned** path Claude + the invest
scripts use to talk to Google Sheets/Drive and Azure OpenAI. The old `~/.cursor/` location is
gone. All **code** is restored here and `npm install` is done. Two **secret** files could not be
recovered and must be re-supplied by you. Until then, code self-tests pass but any *live* sheet
read/write or Azure call fails with a clean "missing credentials" error that points at the paths
below (no more dangling `~/.cursor` references).

You must supply **two things**:

1. **Google OAuth** → produces `tools/sheets-bridge/credentials.json`
2. **Azure OpenAI** → `/Users/Dhiraj/dev/invest/.secrets/azure-openai.env`

Neither file is committed (both are gitignored). Redacted templates sit next to each real path
(`*.EXAMPLE`).

---

## 1. Google OAuth (Sheets + Drive read/write)

Two files are involved:

| File | What it is | How you get it |
|------|------------|----------------|
| `tools/sheets-bridge/gcp-oauth.keys.json` | OAuth **client** (app identity) | Downloaded from Google Cloud Console — see step A |
| `tools/sheets-bridge/credentials.json`    | OAuth **token** (your authorized session, holds the long-lived `refresh_token`) | **Generated** by `node auth.js` — see step B. Never hand-written. |

### A. Get the OAuth client file (`gcp-oauth.keys.json`)

You need the Desktop-app OAuth client for the Google account that owns the
"Paise se Paisa" sheet (fileId `1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY`).

1. Go to <https://console.cloud.google.com/apis/credentials> (same Google account that owns the sheet).
2. Ensure the **Google Drive API** and **Google Sheets API** are enabled for the project
   (APIs & Services → Library → search → Enable). The bridge requests both scopes:
   `https://www.googleapis.com/auth/drive` and `.../auth/spreadsheets`.
3. If you still have the original OAuth client: open it under **OAuth 2.0 Client IDs**,
   click the download (⬇) icon → **Download JSON**.
   If not: **Create Credentials → OAuth client ID → Application type: `Desktop app`** → Create → Download JSON.
4. Save that download as **exactly** this path (drop any browser-added suffix):

   ```text
   /Users/Dhiraj/dev/invest/tools/sheets-bridge/gcp-oauth.keys.json
   ```

   The shape must contain `client_id` + `client_secret` (Desktop-app clients wrap these in an
   `"installed": { ... }` object). See `gcp-oauth.keys.json.EXAMPLE` in this folder.
   `auth.js` accepts `installed`, `web`, or a bare object.

### B. Mint the token (`credentials.json`) via the consent flow

With `gcp-oauth.keys.json` in place:

```bash
cd /Users/Dhiraj/dev/invest/tools/sheets-bridge
node auth.js          # (equivalently: npm run auth)
```

What happens:

- `auth.js` reads `gcp-oauth.keys.json`, starts a tiny local server on
  `http://localhost:3000/oauth2callback`, and opens your browser to the Google consent screen.
- Sign in with the sheet-owning account and approve Drive + Sheets access.
  (It requests `access_type=offline` + `prompt=consent` so Google returns a **refresh_token** —
  required for unattended use.)
- On success it writes, with `chmod 600`:

  ```text
  /Users/Dhiraj/dev/invest/tools/sheets-bridge/credentials.json
  ```

  containing `{ "type": "authorized_user", "client_id", "client_secret", "refresh_token" }`.

> Troubleshooting:
> - **"No refresh_token returned"** — Google only returns one on first consent. Revoke the app at
>   <https://myaccount.google.com/permissions> and re-run `node auth.js`. (`prompt=consent` already
>   forces this in normal cases.)
> - **Port 3000 in use** — free it (`lsof -ti :3000 | xargs kill`) and re-run.
> - **`redirect_uri_mismatch`** — the client is fine for Desktop apps; the redirect
>   `http://localhost:3000/oauth2callback` is handled locally by `auth.js`, not configured in console.

### C. Confirm it works

```bash
# Self-tests (no live sheet — should already pass even before creds):
cd /Users/Dhiraj/dev/invest/tools/sheets-bridge
node write_col_n.mjs --self-test

# Live smoke test (needs credentials.json from step B). This dry-run reads the dashboard:
python3 /Users/Dhiraj/dev/invest/data/scripts/79_publish_col_n.py --dry-run
```

If `credentials.json` is present and valid, the dry-run reads the live sheet. If it is missing,
you'll get an `ENOENT ... tools/sheets-bridge/credentials.json` error — that's the expected
"creds not restored yet" signal, now pointing at the correct in-repo path.

---

## 2. Azure OpenAI (vault ingestion / LLM helpers)

`data/scripts/azure_llm.py` loads env from, in order:
`/Users/Dhiraj/dev/invest/.secrets/azure-openai.env` then `/Users/Dhiraj/dev/invest/.env`
(via `os.environ.setdefault`, so anything already exported in your shell wins).

1. Copy the template and fill in real values:

   ```bash
   cp /Users/Dhiraj/dev/invest/.secrets/azure-openai.env.EXAMPLE \
      /Users/Dhiraj/dev/invest/.secrets/azure-openai.env
   ```

2. Edit `/Users/Dhiraj/dev/invest/.secrets/azure-openai.env` and set (from Azure Portal →
   your Azure OpenAI resource → Keys and Endpoint, and Deployments):

   ```dotenv
   AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com
   AZURE_OPENAI_API_KEY=<key1-or-key2>
   AZURE_OPENAI_API_VERSION=2024-10-21        # optional; this is the default
   AZURE_OPENAI_DEPLOYMENT=gpt-4.1            # optional; must match your deployment name
   ```

   `azure_config()` raises `RuntimeError("Azure OpenAI not configured...")` if endpoint, key,
   **or** deployment is empty. That error now names `/Users/Dhiraj/dev/invest/.secrets/azure-openai.env`
   (not `~/.cursor`).

3. Confirm:

   ```bash
   python3 -c "import sys; sys.path.insert(0,'/Users/Dhiraj/dev/invest/data/scripts'); \
import azure_llm; print(azure_llm.azure_config()[0])"
   ```

   Prints your endpoint on success; raises the config error (pointing at the right path) if not set.

---

## File / location summary

| Purpose | Path | Committed? | Restore via |
|--------|------|-----------|-------------|
| OAuth client | `tools/sheets-bridge/gcp-oauth.keys.json` | No (gitignored) | Download from Google Cloud Console (§1A) |
| OAuth token  | `tools/sheets-bridge/credentials.json`    | No (gitignored) | `node auth.js` (§1B) |
| Azure secrets | `/Users/Dhiraj/dev/invest/.secrets/azure-openai.env` | No (gitignored) | Copy `.EXAMPLE`, fill in (§2) |
| Templates (`*.EXAMPLE`) | next to each real path | **Yes** | — |

## Known non-secret gap

`data/scripts/fetch_dashboard_multiples.py` expects an optional symbol map at
`tools/sheets-bridge/lib/nse-symbol-map.json`. That file was a **local-only** file in the old
`~/.cursor` dir and was never in the helpers repo, so it did not come across. The script handles
its absence gracefully — it falls back to the built-in `NSE_OVERRIDES` (ZOMATO→ETERNAL.NS,
M&M→M&M.NS) and derives `<TICKER>.NS` for the rest. If you later want the richer mapping back,
recreate `lib/nse-symbol-map.json` as `{ "<TICKER>": "<NSE-symbol-or-BSE-numeric-code>" }`.
