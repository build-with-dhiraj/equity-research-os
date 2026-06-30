# Google Sheets / Drive bridge (`tools/sheets-bridge`)

Repo-owned MCP server + helper scripts for Google Sheets/Drive read/write. This is the **single
source of truth** for the bridge — re-homed into the invest repo from the old (now deleted)
`~/.cursor/mcp-servers/google-drive/` location. **Claude is the sole bridge** to the
"Paise se Paisa" sheet; nothing depends on `~/.cursor` anymore.

Source mirror: <https://github.com/build-with-dhiraj/google-drive-mcp-helpers> (the repo this code
was originally published to). The copy here is canonical for the invest workflow.

## Capabilities

- Search / read / export Drive files; create folders; upload text/CSV/Markdown/JSON/XLSX/PDF; replace
  file contents; trash files on explicit request (MCP server, `server.js`).
- Dashboard publishers used by `data/scripts/*` (`write_col_n.mjs`, `multi_insert_*.js`,
  `sync_dashboard_extras.js`, `publish_refresh_log.mjs`, `introspect-dashboard.js`, …).

## Setup

`npm install` is already run here (rebuilds `node_modules/` from `package-lock.json`). To restore on
a fresh machine:

```bash
cd /Users/Dhiraj/dev/invest/tools/sheets-bridge
npm install
```

## Credentials

The two secret files are **not** committed. To restore live connectivity, follow
[`RESTORE-CREDENTIALS.md`](./RESTORE-CREDENTIALS.md). In short:

```bash
# 1. Put your Google Cloud Desktop-app OAuth client here:
#    tools/sheets-bridge/gcp-oauth.keys.json   (see gcp-oauth.keys.json.EXAMPLE)
# 2. Mint the token (opens browser consent, writes credentials.json):
cd /Users/Dhiraj/dev/invest/tools/sheets-bridge && node auth.js
```

## OAuth scopes

```text
https://www.googleapis.com/auth/drive
https://www.googleapis.com/auth/spreadsheets
```

Full Drive + Sheets read/write for the signed-in (sheet-owning) account.

## MCP wiring (Claude)

The `google-drive` MCP server is registered in `~/.claude.json` and launched as:

```bash
npm --prefix /Users/Dhiraj/dev/invest/tools/sheets-bridge start   # -> node server.js
```

with `GDRIVE_CREDENTIALS_PATH=/Users/Dhiraj/dev/invest/tools/sheets-bridge/credentials.json`.
Restart Claude Code after restoring credentials.

## Self-tests (no live sheet / no creds required)

```bash
node write_col_n.mjs --self-test          # single-column + checksum guards
node --test test/phase5.test.mjs          # helper unit tests
```
