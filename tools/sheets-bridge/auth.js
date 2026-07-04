import { google } from "googleapis";
import { promises as fs } from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn } from "node:child_process";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const OAUTH_PATH = process.env.GDRIVE_OAUTH_PATH || path.join(ROOT, "gcp-oauth.keys.json");
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");
// gmail.send is added (PW-11) so the NEXT consent run mints a token that can send the daily Value
// Digest email (send_digest_email.mjs). Existing Drive+Sheets writers are unaffected. Re-running
// `node auth.js` re-consents ALL scopes and rewrites credentials.json with the superset token.
const SCOPES = [
  "https://www.googleapis.com/auth/drive",
  "https://www.googleapis.com/auth/spreadsheets",
  "https://www.googleapis.com/auth/gmail.send",
];
const REDIRECT_URI = "http://localhost:3000/oauth2callback";

async function readOAuthClient() {
  const raw = JSON.parse(await fs.readFile(OAUTH_PATH, "utf8"));
  const config = raw.installed || raw.web || raw;
  if (!config.client_id || !config.client_secret) {
    throw new Error(`OAuth file at ${OAUTH_PATH} must contain client_id and client_secret`);
  }
  return config;
}

function waitForCode() {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const url = new URL(req.url, REDIRECT_URI);
        if (url.pathname !== "/oauth2callback") {
          res.writeHead(404);
          res.end("Not found");
          return;
        }
        const error = url.searchParams.get("error");
        if (error) {
          reject(new Error(error));
          res.writeHead(400);
          res.end("Authentication failed. You can close this tab.");
          server.close();
          return;
        }
        const code = url.searchParams.get("code");
        res.writeHead(200, { "Content-Type": "text/plain" });
        res.end("Google Drive MCP authentication complete. You can close this tab.");
        server.close();
        resolve(code);
      } catch (error) {
        reject(error);
        server.close();
      }
    });
    server.listen(3000, "localhost", () => {});
  });
}

function openBrowser(url) {
  const command = process.platform === "darwin" ? "open" : process.platform === "win32" ? "cmd" : "xdg-open";
  const args = process.platform === "win32" ? ["/c", "start", url] : [url];
  const child = spawn(command, args, { stdio: "ignore", detached: true });
  child.unref();
}

async function main() {
  const oauth = await readOAuthClient();
  const client = new google.auth.OAuth2(oauth.client_id, oauth.client_secret, REDIRECT_URI);
  const authUrl = client.generateAuthUrl({
    access_type: "offline",
    prompt: "consent",
    scope: SCOPES,
  });

  console.log("Opening Google OAuth consent in your browser...");
  console.log(authUrl);
  const codePromise = waitForCode();
  openBrowser(authUrl);
  const code = await codePromise;
  const { tokens } = await client.getToken(code);

  if (!tokens.refresh_token) {
    throw new Error("No refresh_token returned. Revoke prior app consent and retry, or ensure prompt=consent is used.");
  }

  const payload = {
    type: "authorized_user",
    client_id: oauth.client_id,
    client_secret: oauth.client_secret,
    refresh_token: tokens.refresh_token,
  };

  await fs.writeFile(CREDENTIALS_PATH, JSON.stringify(payload, null, 2), { mode: 0o600 });
  console.log(`Saved Google Drive MCP credentials to ${CREDENTIALS_PATH}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
