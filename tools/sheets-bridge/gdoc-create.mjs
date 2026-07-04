#!/usr/bin/env node
// Create a Google Doc (owned by dhiraj.pawar@jove.com) from a markdown file. Self-contained.
//   node gdoc-create.mjs <source.md> "<Doc title>"
// Strips vault frontmatter, [[wikilinks]], [Cursor: ...] markers, and the Archivist section,
// converts basic markdown -> HTML, and lets Drive convert HTML -> a formatted Google Doc.
import { google } from 'googleapis';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { homedir } from 'node:os';

const CRED = path.join(homedir(), 'Library/Application Support/jove-drive/credentials.json');
function authClient() {
  const c = JSON.parse(readFileSync(CRED, 'utf8'));
  const o = new google.auth.OAuth2(c.client_id, c.client_secret);
  o.setCredentials({ refresh_token: c.refresh_token });
  return o;
}

function esc(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function inline(s) {
  s = esc(s);
  s = s.replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2">$1</a>'); // links
  s = s.replace(/\[\[([^\]]+)\]\]/g, '$1');                                // wikilinks -> text
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');                // bold
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');                          // code
  s = s.replace(/\[Cursor:[^\]]*\]/g, '<em>(detail in progress)</em>');     // cursor markers
  return s;
}

function mdToHtml(md) {
  // strip frontmatter
  md = md.replace(/^---\n[\s\S]*?\n---\n/, '');
  // drop the Archivist notes section and any "Deep-research inputs" pointer line
  md = md.replace(/\n## Archivist notes[\s\S]*$/, '\n');
  md = md.replace(/^\*Deep-research inputs.*$/gm, '');
  const lines = md.split('\n');
  const out = [];
  let inList = false, inTable = false, para = [];
  const flushPara = () => { if (para.length) { out.push('<p>' + inline(para.join(' ')) + '</p>'); para = []; } };
  const flushList = () => { if (inList) { out.push('</ul>'); inList = false; } };
  const flushTable = () => { if (inTable) { out.push('</table>'); inTable = false; } };
  for (let raw of lines) {
    const line = raw.replace(/\s+$/, '');
    if (/^\s*$/.test(line)) { flushPara(); flushList(); flushTable(); continue; }
    let m;
    if ((m = line.match(/^(#{1,4})\s+(.*)/))) { flushPara(); flushList(); flushTable(); out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`); continue; }
    if (/^\s*>\s?/.test(line)) { flushPara(); flushList(); flushTable(); out.push('<blockquote>' + inline(line.replace(/^\s*>\s?/, '')) + '</blockquote>'); continue; }
    if (/^\s*[-*]\s+/.test(line)) { flushPara(); flushTable(); if (!inList) { out.push('<ul>'); inList = true; } out.push('<li>' + inline(line.replace(/^\s*[-*]\s+/, '')) + '</li>'); continue; }
    if (/^\s*\|/.test(line)) {
      if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue; // separator row
      flushPara(); flushList();
      if (!inTable) { out.push('<table border="1" cellpadding="4">'); inTable = true; }
      const cells = line.trim().replace(/^\||\|$/g, '').split('|').map((c) => '<td>' + inline(c.trim()) + '</td>').join('');
      out.push('<tr>' + cells + '</tr>');
      continue;
    }
    para.push(line.replace(/^\s+/, ''));
  }
  flushPara(); flushList(); flushTable();
  return '<html><body>' + out.join('\n') + '</body></html>';
}

const [src, title] = process.argv.slice(2);
async function main() {
  if (!src || !title) throw new Error('usage: node gdoc-create.mjs <source.md> "<Doc title>"');
  const html = mdToHtml(readFileSync(src, 'utf8'));
  const drive = google.drive({ version: 'v3', auth: authClient() });
  const res = await drive.files.create({
    requestBody: { name: title, mimeType: 'application/vnd.google-apps.document' },
    media: { mimeType: 'text/html', body: html },
    fields: 'id,webViewLink,owners(emailAddress)',
    supportsAllDrives: true,
  });
  console.log(JSON.stringify({ id: res.data.id, url: res.data.webViewLink, owner: res.data.owners?.[0]?.emailAddress }, null, 2));
}
main().catch((e) => { console.error(e.message || e); process.exit(1); });
