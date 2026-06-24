// publish_refresh_log.mjs — headless writer for the "🔄 Refresh Log" tab.
//
// CONTRACT
//   node publish_refresh_log.mjs <payload.json>
//   payload.json: { spreadsheetId, tabTitle, columns, rows, dashboardGid, backupDir }
//     spreadsheetId : the workbook id
//     tabTitle      : the 🔄 Refresh Log tab title (resolved BY TITLE, not gid)
//     columns       : header row (array of strings)
//     rows          : data rows (array of arrays of strings) — already rendered by python
//     dashboardGid  : the LOCKED 🎯 Action Dashboard gid — FORBIDDEN write target
//     backupDir     : a dir to dump backups + before/after dashboard checksums into
//
// SAFETY (the whole point)
//   * Auth is HEADLESS via credentials.json (authorized_user refresh_token) — no browser,
//     works unattended (LaunchAgent). Same pattern as sheet-exec.js / introspect-dashboard.js.
//   * HARD gid-guard: the resolved 🔄 tab gid is asserted ≠ dashboardGid BEFORE any write.
//     If the tab must be created, its NEW gid is re-guarded after creation.
//   * Backstop: a sha256 checksum of the LOCKED dashboard's A1:S2000 is snapshotted BEFORE
//     and AFTER the whole operation. The checksum EXCLUDES the live/auto-recomputing columns
//     G/I/K/L/S (price + everything derived from it) so a GOOGLEFINANCE price tick between the
//     two reads can't spuriously trip it; it still detects any real write to decision content.
//     If they differ → throw loudly (the dashboard was
//     touched, which must never happen). Both checksums are written to backupDir.
//   * Auto-backup: the 🔄 tab's existing full values are dumped to backupDir before writing.
//   * NEVER targets the dashboard gid for any write op.
//
// Prints a JSON result to stdout: {wrote, targetGid, rows, dashboardUnchanged}.

import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const ROOT = path.dirname(new URL(import.meta.url).pathname);

function fail(msg) {
  console.error(`[publish_refresh_log] FATAL: ${msg}`);
  process.exit(1);
}

async function getSheets() {
  const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

// sha256 of the LOCKED dashboard's value grid — the dashboard-untouched backstop.
async function dashboardChecksum(sheets, spreadsheetId, dashboardTitle) {
  const res = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${dashboardTitle}'!A1:S2000`,
    valueRenderOption: "FORMULA", // catch formula edits too, not just displayed values
  });
  const values = res.data.values || [];
  // Drop the LIVE/auto-recomputing columns (0-indexed G=6, I=8, K=10, L=11, S=18) before
  // hashing — GOOGLEFINANCE price ticks between the before/after reads would otherwise make
  // the checksum differ and spuriously abort the publish during market hours.
  const liveCols = new Set([6, 8, 10, 11, 18]);
  const stable = values.map((row) => row.filter((_, i) => !liveCols.has(i)));
  const json = JSON.stringify(stable);
  return { sha256: crypto.createHash("sha256").update(json).digest("hex"), json };
}

async function main() {
  const payloadPath = process.argv[2];
  if (!payloadPath) fail("usage: node publish_refresh_log.mjs <payload.json>");
  const spec = JSON.parse(await fs.readFile(payloadPath, "utf8"));
  const { spreadsheetId, tabTitle, columns, rows, dashboardGid, backupDir } = spec;

  if (!spreadsheetId || !tabTitle || !columns || !dashboardGid || !backupDir) {
    fail("payload missing one of: spreadsheetId, tabTitle, columns, dashboardGid, backupDir");
  }
  const dashGid = String(dashboardGid);
  await fs.mkdir(backupDir, { recursive: true });

  const sheets = await getSheets();

  // ---- resolve all sheets (sheetId + title); find the dashboard title + the 🔄 tab ----
  const meta = await sheets.spreadsheets.get({
    spreadsheetId,
    fields: "sheets.properties(sheetId,title)",
  });
  const allSheets = (meta.data.sheets || []).map((s) => s.properties);
  const dashSheet = allSheets.find((p) => String(p.sheetId) === dashGid);
  if (!dashSheet) fail(`dashboard gid ${dashGid} not found in workbook — refusing to proceed`);
  const dashboardTitle = dashSheet.title;

  // ---- BEFORE checksum of the LOCKED dashboard (backstop snapshot) ----
  const before = await dashboardChecksum(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "dashboard_checksum_before.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: before.sha256 }, null, 2),
  );

  // ---- resolve the 🔄 tab BY TITLE; create it if missing ----
  let refreshTab = allSheets.find((p) => p.title === tabTitle);
  let created = false;
  if (refreshTab) {
    // auto-backup: dump the tab's current full values BEFORE writing.
    const cur = await sheets.spreadsheets.values.get({
      spreadsheetId,
      range: `'${tabTitle}'`,
    });
    await fs.writeFile(
      path.join(backupDir, "refreshlog_tab_before.json"),
      JSON.stringify({ gid: String(refreshTab.sheetId), values: cur.data.values || [] }, null, 2),
    );
  } else {
    // create a plain new tab.
    const add = await sheets.spreadsheets.batchUpdate({
      spreadsheetId,
      requestBody: { requests: [{ addSheet: { properties: { title: tabTitle } } }] },
    });
    const newProps = add.data.replies[0].addSheet.properties;
    refreshTab = { sheetId: newProps.sheetId, title: newProps.title };
    created = true;
    await fs.writeFile(
      path.join(backupDir, "refreshlog_tab_before.json"),
      JSON.stringify({ created: true, gid: String(refreshTab.sheetId), values: [] }, null, 2),
    );
  }

  // ---- HARD gid-guard: the 🔄 tab gid must NEVER equal the dashboard gid ----
  const targetGid = String(refreshTab.sheetId);
  if (targetGid === dashGid) {
    fail(
      `gid-guard TRIPPED: resolved 🔄 tab gid (${targetGid}) IS the LOCKED dashboard gid ` +
        `(${dashGid}). Refusing ALL writes.`,
    );
  }

  // ---- write rows: clear then update header+data (USER_ENTERED) ----
  const data = Array.isArray(rows) ? rows : [];
  const values = [columns, ...data];
  // clear a generous range (old tab may have had more rows than this run).
  await sheets.spreadsheets.values.clear({
    spreadsheetId,
    range: `'${tabTitle}'!A1:Z2000`,
  });
  await sheets.spreadsheets.values.update({
    spreadsheetId,
    range: `'${tabTitle}'!A1`,
    valueInputOption: "USER_ENTERED",
    requestBody: { values },
  });

  // ---- AFTER checksum of the LOCKED dashboard; must equal BEFORE ----
  const after = await dashboardChecksum(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "dashboard_checksum_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: after.sha256 }, null, 2),
  );
  const dashboardUnchanged = before.sha256 === after.sha256;
  if (!dashboardUnchanged) {
    fail(
      `dashboard checksum CHANGED (before=${before.sha256} after=${after.sha256}). ` +
        `The LOCKED dashboard was modified — this must NEVER happen. Investigate immediately.`,
    );
  }

  process.stdout.write(
    JSON.stringify({
      wrote: true,
      targetGid,
      tabTitle,
      created,
      rows: data.length,
      dashboardUnchanged: true,
      dashboardChecksumBefore: before.sha256,
      dashboardChecksumAfter: after.sha256,
      backupDir,
    }) + "\n",
  );
}

main().catch((e) => fail(e && e.stack ? e.stack : String(e)));
