// send_digest_email.mjs — email the daily Value Digest (DIGEST.md) as plain text (PW-11).
//
// The value-digest's delivery surface (founder decision, locked): a plain-text EMAIL to
// dhiraj.defi@gmail.com, sent at the end of the digest stage. The digest stays READ-ONLY and
// ZERO-consult; this file just DELIVERS the already-built DIGEST.md. It NEVER grades, never
// touches a sheet, never writes the dashboard. It is the sibling of write_col_n.mjs /
// publish_refresh_log.mjs and reuses their headless-OAuth pattern (credentials.json refresh_token),
// but instead of the Sheets API it uses the Gmail API (users.messages.send).
//
// CONTRACT
//   node send_digest_email.mjs [DIGEST.md] [--dry-run]   # send (or, with --dry-run, build+print only)
//   node send_digest_email.mjs --self-test               # build the RFC-2822 payload from a fixture,
//                                                         # assert its structure — NO network, NO
//                                                         # googleapis import, NO credentials needed.
//   Default DIGEST path: ../../DIGEST.md (repo root).
//
// AUTH / SCOPE (the whole subtlety)
//   Gmail send needs the `gmail.send` OAuth scope. auth.js's SCOPES has been extended to include it,
//   but the LIVE credentials.json was minted BEFORE that (Drive+Sheets only), so its refresh_token
//   cannot send yet. This sender therefore:
//     1. refreshes an access token from credentials.json,
//     2. asks Google which scopes that token actually carries (tokeninfo),
//     3. if `gmail.send` is ABSENT → exits with a DISTINCT code (EXIT_SCOPE_MISSING) and the exact
//        message "GMAIL SCOPE MISSING — run: cd tools/sheets-bridge && node auth.js" so the founder
//        knows the ONE consent command to run. It also catches a 403 scope error at send time as a
//        belt-and-braces fallback.
//   The wrapper (build_value_digest.sh) treats email as BEST-EFFORT: a scope-missing / send failure
//   is LOGGED but never fails the digest build (the DIGEST.md file always lands).
//
// EXIT CODES
//   0  sent OK (or --dry-run built the payload OK, or --self-test passed)
//   3  GMAIL SCOPE MISSING — consent not yet run for gmail.send (distinct, actionable)
//   4  send failed for another reason (network / auth / API error) — best-effort, wrapper continues
//   1  usage / fixture / unexpected error

import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const REPO_ROOT = path.resolve(ROOT, "..", "..");
const DEFAULT_DIGEST = path.join(REPO_ROOT, "DIGEST.md");
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");

const TO_ADDR = process.env.DIGEST_EMAIL_TO || "dhiraj.defi@gmail.com";
const GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send";
const CONSENT_HINT = "GMAIL SCOPE MISSING — run: cd tools/sheets-bridge && node auth.js";

const EXIT_OK = 0;
const EXIT_USAGE = 1;
const EXIT_SCOPE_MISSING = 3;
const EXIT_SEND_FAILED = 4;

function log(msg) {
  console.log(`[send_digest_email] ${msg}`);
}
function fail(code, msg) {
  console.error(`[send_digest_email] ${msg}`);
  process.exit(code);
}

// ---------------------------------------------------------------------------
// PURE payload builders (no network / no googleapis — the --self-test exercises these).
// ---------------------------------------------------------------------------

// A stable subject line: "Paise se Paisa — Daily Value Digest YYYY-MM-DD".
export function buildSubject(dateIso) {
  return `Paise se Paisa — Daily Value Digest ${dateIso}`;
}

// Today's date as YYYY-MM-DD (local), or derive from a DIGEST.md "Generated <iso>" line if present.
export function digestDate(markdown, now = new Date()) {
  const m = (markdown || "").match(/Generated\s+(\d{4}-\d{2}-\d{2})/);
  if (m) return m[1];
  // local YYYY-MM-DD
  const y = now.getFullYear();
  const mo = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${mo}-${d}`;
}

// Build a complete RFC-2822 message as a UTF-8 string. Plain text (the digest is Markdown, sent
// as text/plain; readers see the raw Markdown, which is human-legible). Base64url is applied at
// send time (Gmail's `raw` field). Kept PURE + header-injection-safe (CR/LF stripped from headers).
export function buildRfc2822({ from, to, subject, body }) {
  const clean = (s) => String(s == null ? "" : s).replace(/[\r\n]+/g, " ").trim();
  // The live token carries gmail.send but NO identity scope, so tokeninfo returns no email and we
  // have no real sender address. `From: me` is not a valid RFC-2822 address — OMIT the header
  // instead and let Gmail stamp the authenticated account as sender.
  const headers = [
    ...(clean(from) && clean(from) !== "me" ? [`From: ${clean(from)}`] : []),
    `To: ${clean(to)}`,
    `Subject: ${clean(subject)}`,
    "MIME-Version: 1.0",
    'Content-Type: text/plain; charset="UTF-8"',
    "Content-Transfer-Encoding: 8bit",
  ];
  // Body is NOT header-sanitised (newlines are meant to survive); just guarantee it's a string.
  return headers.join("\r\n") + "\r\n\r\n" + String(body == null ? "" : body);
}

// URL-safe base64 of a UTF-8 string, per Gmail's `raw` requirement.
export function toBase64Url(str) {
  return Buffer.from(str, "utf8")
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

// ---------------------------------------------------------------------------
// I/O + send (impure). googleapis is imported LAZILY so --self-test never needs node_modules.
// ---------------------------------------------------------------------------
async function readCredentials() {
  let raw;
  try {
    raw = await fs.readFile(CREDENTIALS_PATH, "utf8");
  } catch {
    fail(EXIT_SCOPE_MISSING, `credentials.json not found at ${CREDENTIALS_PATH}. ${CONSENT_HINT}`);
  }
  const c = JSON.parse(raw);
  if (!c.client_id || !c.client_secret || !c.refresh_token) {
    fail(EXIT_SCOPE_MISSING, `credentials.json missing client_id/client_secret/refresh_token. ${CONSENT_HINT}`);
  }
  return c;
}

// Does the live refresh_token carry the gmail.send scope? Ask Google's tokeninfo. Returns
// { ok:true, from } when it can send, or { ok:false, reason } otherwise. Never throws.
async function ensureGmailScope(googleClient, oauth2Client) {
  try {
    const at = await oauth2Client.getAccessToken(); // refreshes using the refresh_token
    const accessToken = typeof at === "string" ? at : at && at.token;
    if (!accessToken) return { ok: false, reason: "could not obtain an access token from the refresh_token" };
    const info = await oauth2Client.getTokenInfo(accessToken);
    const scopes = info && Array.isArray(info.scopes) ? info.scopes : [];
    if (!scopes.includes(GMAIL_SEND_SCOPE)) {
      return { ok: false, reason: "token does not carry gmail.send scope" };
    }
    // the authorized account's own address is a fine, always-valid From.
    return { ok: true, from: (info && info.email) || "me" };
  } catch (e) {
    return { ok: false, reason: `tokeninfo check failed: ${e && e.message ? e.message : e}` };
  }
}

async function sendLive(markdown, { dryRun }) {
  const c = await readCredentials();

  const { google } = await import("googleapis"); // lazy — only the real send path needs it
  const oauth2Client = new google.auth.OAuth2(c.client_id, c.client_secret);
  oauth2Client.setCredentials({ refresh_token: c.refresh_token });

  const dateIso = digestDate(markdown);
  const subject = buildSubject(dateIso);

  const scopeCheck = await ensureGmailScope(google, oauth2Client);
  const from = scopeCheck.ok ? scopeCheck.from : "me";
  const rfc = buildRfc2822({ from, to: TO_ADDR, subject, body: markdown });
  const raw = toBase64Url(rfc);

  if (!scopeCheck.ok) {
    // proactively refuse with the distinct, actionable code + message.
    fail(EXIT_SCOPE_MISSING, `${CONSENT_HINT}  (reason: ${scopeCheck.reason})`);
  }

  if (dryRun) {
    log(`DRY-RUN: would send "${subject}" to ${TO_ADDR} from ${from} (${rfc.length} bytes, ` +
        `raw ${raw.length} b64url chars). No network call made.`);
    return EXIT_OK;
  }

  try {
    const gmail = google.gmail({ version: "v1", auth: oauth2Client });
    const res = await gmail.users.messages.send({ userId: "me", requestBody: { raw } });
    log(`sent "${subject}" to ${TO_ADDR} (gmail id ${res && res.data && res.data.id}).`);
    return EXIT_OK;
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    // belt-and-braces: a scope error can also surface here (403 / insufficient scope).
    if (/insufficient|scope|ACCESS_TOKEN_SCOPE_INSUFFICIENT|PERMISSION_DENIED/i.test(msg)) {
      fail(EXIT_SCOPE_MISSING, `${CONSENT_HINT}  (send-time scope error: ${msg})`);
    }
    fail(EXIT_SEND_FAILED, `Gmail send failed (best-effort; digest already written): ${msg}`);
  }
}

// ---------------------------------------------------------------------------
// --self-test — build the RFC-2822 payload from a FIXTURE digest, assert its structure. Pure:
// no network, no googleapis import, no credentials. Returns 0/1.
// ---------------------------------------------------------------------------
function selfTest() {
  let ok = true;
  const check = (cond, name) => {
    console.log(`${cond ? "PASS" : "FAIL"}  ${name}`);
    if (!cond) ok = false;
  };

  const fixture = [
    "# 📡 Value Digest — the inverted-loudness smoke alarm",
    "",
    "*Generated 2026-07-04T03:41:56+00:00 · 242 names swept · read-only.*",
    "",
    "## 🔀 What the loop changed today",
    "",
    "*2026-07-04:* **No grade changes today.**",
    "",
    "## 🟩 1 — Wonderful business, now cheap",
    "- **Deploy up to ₹294,000** (conv-3 ceiling · 12% of ₹2,450,000 deployable base).",
    "",
  ].join("\n");

  // digestDate prefers the "Generated <iso>" line.
  const dateIso = digestDate(fixture);
  check(dateIso === "2026-07-04", `digestDate reads the Generated line → ${dateIso}`);
  // …and falls back to a local date when no such line exists.
  const fbDate = digestDate("no generated line here", new Date(2026, 0, 2, 12));
  check(fbDate === "2026-01-02", `digestDate falls back to local date → ${fbDate}`);

  const subject = buildSubject(dateIso);
  check(subject === "Paise se Paisa — Daily Value Digest 2026-07-04",
        `subject is stable and dated → "${subject}"`);

  const rfc = buildRfc2822({ from: "me@example.com", to: TO_ADDR, subject, body: fixture });
  // required headers present, in a valid header/body split.
  check(rfc.includes(`To: ${TO_ADDR}`), "RFC-2822 carries the To: dhiraj.defi@gmail.com header");
  check(rfc.includes(`Subject: ${subject}`), "RFC-2822 carries the dated Subject header");
  check(/^From: me@example\.com/m.test(rfc), "RFC-2822 carries a From header");
  check(rfc.includes('Content-Type: text/plain; charset="UTF-8"'), "plain-text MIME content-type");
  // …but the placeholder "me" (what we get when the token has no identity scope) is NOT a valid
  // RFC-2822 address, so the header is omitted and Gmail stamps the authenticated sender.
  const noFrom = buildRfc2822({ from: "me", to: TO_ADDR, subject, body: "x" });
  check(!/^From:/m.test(noFrom.slice(0, noFrom.indexOf("\r\n\r\n"))),
        "placeholder 'me' sender is OMITTED, not emitted as an invalid From address");
  const split = rfc.indexOf("\r\n\r\n");
  check(split > 0, "headers and body are separated by a blank line (CRLFCRLF)");
  const body = rfc.slice(split + 4);
  check(body.startsWith("# 📡 Value Digest"), "the DIGEST.md body is carried verbatim after headers");
  check(body.includes("Deploy up to ₹294,000"), "the rupee tranche line survives into the body");

  // header-injection safety: a subject with CR/LF must be FLATTENED so the "Bcc:" can never begin
  // its own header line. The real property is "no injected header line", i.e. Bcc: never appears at
  // the start of a line in the header block (it may survive as inline text on the Subject line).
  const evil = buildRfc2822({ from: "a", to: "b", subject: "hi\r\nBcc: evil@x.com", body: "x" });
  const headPart = evil.slice(0, evil.indexOf("\r\n\r\n"));
  check(!/^Bcc:/im.test(headPart), "CR/LF in a header value is flattened (no injected header line)");
  check(/^Subject: hi Bcc: evil@x\.com$/m.test(headPart),
        "the injected text is neutralised onto the Subject line, not a new header");

  // base64url is URL-safe (no + / =) and round-trips.
  const b64 = toBase64Url("Paise se Paisa — ₹294,000 ✅");
  check(!/[+/=]/.test(b64), "base64url output has no +, /, or = padding");
  const back = Buffer.from(b64.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString("utf8");
  check(back === "Paise se Paisa — ₹294,000 ✅", "base64url round-trips UTF-8 exactly");

  console.log(ok ? "\nALL SELF-TESTS PASSED\n" : "\nSELF-TESTS FAILED\n");
  return ok ? 0 : 1;
}

// ---------------------------------------------------------------------------
async function main() {
  const args = process.argv.slice(2);
  if (args.includes("--self-test")) {
    process.exit(selfTest());
  }
  const dryRun = args.includes("--dry-run");
  const digestPath = args.find((a) => !a.startsWith("--")) || DEFAULT_DIGEST;

  let markdown;
  try {
    markdown = await fs.readFile(digestPath, "utf8");
  } catch (e) {
    fail(EXIT_USAGE, `cannot read digest at ${digestPath}: ${e && e.message ? e.message : e}`);
  }
  if (!markdown.trim()) {
    fail(EXIT_USAGE, `digest at ${digestPath} is empty — refusing to send a blank email.`);
  }
  const code = await sendLive(markdown, { dryRun });
  process.exit(code);
}

main().catch((e) => fail(EXIT_USAGE, e && e.stack ? e.stack : String(e)));
