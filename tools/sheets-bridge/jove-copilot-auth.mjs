#!/usr/bin/env node
// JoVE Copilot Google OAuth — self-contained (scopes inlined so a git-clean of loose files can't half-break it).
// OAuth client + token live in ~/Library/Application Support/jove-drive/ (durable, outside any repo).
// Usage:
//   node jove-copilot-auth.mjs           run consent (sign in as dhiraj.pawar@jove.com, approve everything)
//   node jove-copilot-auth.mjs verify    show granted vs missing scopes for the current token
import { google } from 'googleapis';
import { promises as fs, readFileSync } from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { homedir } from 'node:os';

// Curated JoVE-copilot scope superset — deliberately NOT all 281 enabled APIs.
// Add a scope here only when the MCP will actually call it, then re-run this script to re-consent.
const SCOPES = [
  'https://www.googleapis.com/auth/drive',          // Drive files (incl. Docs/Sheets/Slides as files)
  'https://www.googleapis.com/auth/spreadsheets',   // Sheets — structured read/write
  'https://www.googleapis.com/auth/documents',      // Docs — structured read/write (edit the deck directly)
  'https://www.googleapis.com/auth/presentations',  // Slides
  'https://www.googleapis.com/auth/forms.body',     // Forms — create/edit
  'https://www.googleapis.com/auth/gmail.readonly', // Gmail — read (sweep)
  'https://www.googleapis.com/auth/gmail.send',     // Gmail — send
  'https://www.googleapis.com/auth/calendar',       // Calendar — read + write events
  'https://www.googleapis.com/auth/tasks',          // Tasks
];

const SUPPORT = path.join(homedir(), 'Library/Application Support/jove-drive');
const OAUTH_PATH = path.join(SUPPORT, 'gcp-oauth.keys.json');
const CREDENTIALS_PATH = path.join(SUPPORT, 'credentials.json');
const REDIRECT_URI = 'http://localhost:3001/oauth2callback';

function oauthClient() {
  const raw = JSON.parse(readFileSync(OAUTH_PATH, 'utf8'));
  const c = raw.installed || raw.web || raw;
  if (!c.client_id || !c.client_secret) throw new Error(`Invalid OAuth config at ${OAUTH_PATH}`);
  return c;
}

async function verify() {
  const cred = JSON.parse(readFileSync(CREDENTIALS_PATH, 'utf8'));
  const auth = new google.auth.OAuth2(cred.client_id, cred.client_secret);
  auth.setCredentials({ refresh_token: cred.refresh_token });
  const { token } = await auth.getAccessToken();
  const info = await fetch(`https://oauth2.googleapis.com/tokeninfo?access_token=${token}`).then((r) => r.json());
  const granted = new Set(String(info.scope || '').split(' ').filter(Boolean));
  const missing = SCOPES.filter((s) => !granted.has(s));
  const about = await google.drive({ version: 'v3', auth }).about.get({ fields: 'user(emailAddress)' });
  console.log(JSON.stringify({ email: about.data.user?.emailAddress, grantedScopes: [...granted].sort(), missingScopes: missing }, null, 2));
  if (missing.length) { console.error('\nMissing scopes — run:  node jove-copilot-auth.mjs   (approve ALL on the consent screen)'); process.exit(1); }
  console.log('\nAll curated scopes granted.');
}

function waitForCode() {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const url = new URL(req.url, REDIRECT_URI);
        if (url.pathname !== '/oauth2callback') { res.writeHead(404); res.end('Not found'); return; }
        const error = url.searchParams.get('error');
        if (error) { reject(new Error(error)); res.writeHead(400); res.end('Authentication failed.'); server.close(); return; }
        res.writeHead(200, { 'Content-Type': 'text/plain' });
        res.end('JoVE Copilot Google auth complete. Close this tab and return to your terminal.');
        server.close();
        resolve(url.searchParams.get('code'));
      } catch (err) { reject(err); server.close(); }
    });
    server.listen(3001, 'localhost');
  });
}

function openBrowser(url) {
  const cmd = process.platform === 'darwin' ? 'open' : process.platform === 'win32' ? 'cmd' : 'xdg-open';
  const args = process.platform === 'win32' ? ['/c', 'start', url] : [url];
  spawn(cmd, args, { stdio: 'ignore', detached: true }).unref();
}

async function consent() {
  await fs.mkdir(SUPPORT, { recursive: true });
  const o = oauthClient();
  const client = new google.auth.OAuth2(o.client_id, o.client_secret, REDIRECT_URI);
  const authUrl = client.generateAuthUrl({ access_type: 'offline', prompt: 'consent', scope: SCOPES });
  console.log('Sign in as dhiraj.pawar@jove.com and approve ALL requested access.');
  console.log('Scopes:\n  ' + SCOPES.join('\n  '));
  console.log('\nIf the browser does not open, paste this URL:\n' + authUrl + '\n');
  const code = await (openBrowser(authUrl), waitForCode());
  const { tokens } = await client.getToken(code);
  if (!tokens.refresh_token) throw new Error('No refresh_token returned. Revoke prior access at https://myaccount.google.com/permissions and retry.');
  await fs.writeFile(CREDENTIALS_PATH, JSON.stringify({ type: 'authorized_user', client_id: o.client_id, client_secret: o.client_secret, refresh_token: tokens.refresh_token }, null, 2), { mode: 0o600 });
  console.log(`\nSaved JoVE Copilot credentials to ${CREDENTIALS_PATH}`);
}

const mode = process.argv[2];
(mode === 'verify' ? verify() : consent()).catch((e) => { console.error(e.message || e); process.exit(1); });
