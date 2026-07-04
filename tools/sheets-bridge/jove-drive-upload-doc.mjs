#!/usr/bin/env node
import { google } from 'googleapis';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { homedir } from 'node:os';

const CRED = process.env.JOVE_GDRIVE_CREDENTIALS_PATH || path.join(homedir(), 'Library/Application Support/jove-drive/credentials.json');
const [src, nameArg, parentArg] = process.argv.slice(2);
if (!src) {
  console.error('Usage: node jove-drive-upload-doc.mjs <markdown-file> [name] [parentFolderId]');
  process.exit(1);
}

const cred = JSON.parse(readFileSync(CRED, 'utf8'));
const auth = new google.auth.OAuth2(cred.client_id, cred.client_secret);
auth.setCredentials({ refresh_token: cred.refresh_token });
const drive = google.drive({ version: 'v3', auth });

const about = await drive.about.get({ fields: 'user(emailAddress)' });
console.log('JoVE Drive account:', about.data.user?.emailAddress);

const content = readFileSync(src, 'utf8');
const name = nameArg || path.basename(src, path.extname(src));
const parents = parentArg ? [parentArg] : undefined;

const res = await drive.files.create({
  requestBody: {
    name,
    mimeType: 'application/vnd.google-apps.document',
    ...(parents ? { parents } : {}),
  },
  media: { mimeType: 'text/markdown', body: content },
  fields: 'id,name,mimeType,webViewLink,owners(emailAddress),modifiedTime',
  supportsAllDrives: true,
});

console.log(JSON.stringify(res.data, null, 2));
