import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { google } from "googleapis";
import { createReadStream } from "node:fs";
import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");

const EXPORT_MIME = {
  "application/vnd.google-apps.document": "text/markdown",
  "application/vnd.google-apps.spreadsheet": "text/csv",
  "application/vnd.google-apps.presentation": "text/plain",
  "application/vnd.google-apps.drawing": "image/png",
};

async function getAuthAndDrive() {
  const raw = await fs.readFile(CREDENTIALS_PATH, "utf8");
  const credentials = JSON.parse(raw);
  const auth = new google.auth.OAuth2(credentials.client_id, credentials.client_secret);
  auth.setCredentials({ refresh_token: credentials.refresh_token });
  const drive = google.drive({ version: "v3", auth });
  const sheets = google.sheets({ version: "v4", auth });
  return { auth, drive, sheets };
}

function text(value) {
  return { content: [{ type: "text", text: typeof value === "string" ? value : JSON.stringify(value, null, 2) }] };
}

function pickFile(file) {
  return {
    id: file.id,
    name: file.name,
    mimeType: file.mimeType,
    webViewLink: file.webViewLink,
    parents: file.parents,
    size: file.size,
    modifiedTime: file.modifiedTime,
  };
}

function requireArg(args, key) {
  if (!args || args[key] === undefined || args[key] === null || args[key] === "") {
    throw new Error(`Missing required argument: ${key}`);
  }
  return args[key];
}

function guessMimeType(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const map = {
    ".csv": "text/csv",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  };
  return map[ext] || "application/octet-stream";
}

async function readFileContent(drive, auth, fileId, mimeType, gid) {
  const meta = await drive.files.get({
    fileId,
    fields: "id,name,mimeType,size,webViewLink,modifiedTime",
    supportsAllDrives: true,
  });
  const file = meta.data;
  const gidStr = gid === undefined || gid === null ? "" : String(gid).trim();
  if (file.mimeType === "application/vnd.google-apps.spreadsheet" && gidStr !== "") {
    const { token } = await auth.getAccessToken();
    if (!token) {
      throw new Error("No access token available for spreadsheet export");
    }
    const url = `https://docs.google.com/spreadsheets/d/${encodeURIComponent(
      fileId,
    )}/export?format=csv&gid=${encodeURIComponent(gidStr)}`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) {
      const snippet = (await res.text()).slice(0, 400);
      throw new Error(`Spreadsheet export failed (gid=${gidStr}): HTTP ${res.status} ${snippet}`);
    }
    const csv = await res.text();
    return { metadata: pickFile(file), mimeType: "text/csv", content: csv };
  }
  const targetMime = mimeType || EXPORT_MIME[file.mimeType];
  if (file.mimeType?.startsWith("application/vnd.google-apps.")) {
    if (!targetMime) {
      throw new Error(`No export MIME configured for Google file type ${file.mimeType}`);
    }
    const res = await drive.files.export({ fileId, mimeType: targetMime }, { responseType: "text" });
    return { metadata: pickFile(file), mimeType: targetMime, content: res.data };
  }
  const res = await drive.files.get({ fileId, alt: "media", supportsAllDrives: true }, { responseType: "text" });
  return { metadata: pickFile(file), mimeType: file.mimeType, content: res.data };
}

const tools = [
  {
    name: "search_files",
    description: "Search Google Drive files using a Drive query or full-text search.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Drive query. Example: name contains 'tracker' or fullText contains 'Physics Wallah'." },
        pageSize: { type: "number", default: 20 },
      },
      required: ["query"],
    },
  },
  {
    name: "get_file_metadata",
    description: "Get metadata for a Google Drive file.",
    inputSchema: {
      type: "object",
      properties: { fileId: { type: "string" } },
      required: ["fileId"],
    },
  },
  {
    name: "read_file",
    description:
      "Read or export a Google Drive file. Google Docs export to Markdown; Sheets to CSV by default. For Google Sheets, pass optional `gid` (sheet id from the URL) to export a single tab as CSV.",
    inputSchema: {
      type: "object",
      properties: {
        fileId: { type: "string" },
        mimeType: { type: "string", description: "Optional export MIME type for Google Workspace files." },
        gid: {
          type: "string",
          description:
            "For Google Sheets only: numeric sheet id from the URL (…#gid=123). Exports that tab as CSV via the authenticated export endpoint.",
        },
      },
      required: ["fileId"],
    },
  },
  {
    name: "create_folder",
    description: "Create a folder in Google Drive.",
    inputSchema: {
      type: "object",
      properties: {
        name: { type: "string" },
        parentId: { type: "string" },
      },
      required: ["name"],
    },
  },
  {
    name: "upload_text_file",
    description: "Create a text/CSV/Markdown/JSON file in Google Drive.",
    inputSchema: {
      type: "object",
      properties: {
        name: { type: "string" },
        content: { type: "string" },
        mimeType: { type: "string", default: "text/plain" },
        parentId: { type: "string" },
      },
      required: ["name", "content"],
    },
  },
  {
    name: "upload_local_file",
    description: "Upload a local file from this machine to Google Drive. Useful for XLSX/PDF/CSV outputs.",
    inputSchema: {
      type: "object",
      properties: {
        localPath: { type: "string" },
        name: { type: "string", description: "Optional Drive filename. Defaults to the local basename." },
        mimeType: { type: "string", description: "Optional MIME type. Guessed from extension if omitted." },
        parentId: { type: "string" },
      },
      required: ["localPath"],
    },
  },
  {
    name: "update_text_file",
    description: "Replace the content of an existing non-Google text-like Drive file.",
    inputSchema: {
      type: "object",
      properties: {
        fileId: { type: "string" },
        content: { type: "string" },
        mimeType: { type: "string", default: "text/plain" },
      },
      required: ["fileId", "content"],
    },
  },
  {
    name: "trash_file",
    description: "Move a Google Drive file to trash. Use only when explicitly requested.",
    inputSchema: {
      type: "object",
      properties: { fileId: { type: "string" } },
      required: ["fileId"],
    },
  },
  {
    name: "sheets_list_tabs",
    description: "List the tabs (sheets) in a Google Spreadsheet, with each tab's title, sheetId (gid), rowCount, and columnCount.",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
      },
      required: ["spreadsheetId"],
    },
  },
  {
    name: "sheets_read_range",
    description: "Read a range of cells from a Google Spreadsheet and return the 2D array of values.",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
        range: { type: "string", description: "A1 notation range. Example: 'Final Ranking'!A1:J46" },
      },
      required: ["spreadsheetId", "range"],
    },
  },
  {
    name: "sheets_update_cells",
    description: "Write a 2D array of values into a range of a Google Spreadsheet (USER_ENTERED, so formulas/dates parse).",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
        range: { type: "string", description: "A1 notation range to write into. Example: 'Sheet1'!A1:C3" },
        values: {
          type: "array",
          description: "2D array of rows. Each inner array is one row of cell values.",
          items: { type: "array", items: {} },
        },
      },
      required: ["spreadsheetId", "range", "values"],
    },
  },
  {
    name: "sheets_append_rows",
    description: "Append rows of values to a table in a Google Spreadsheet (USER_ENTERED, INSERT_ROWS).",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
        range: { type: "string", description: "A1 notation of the table/range to append after. Example: 'Sheet1'!A1" },
        values: {
          type: "array",
          description: "2D array of rows to append. Each inner array is one row of cell values.",
          items: { type: "array", items: {} },
        },
      },
      required: ["spreadsheetId", "range", "values"],
    },
  },
  {
    name: "sheets_clear_range",
    description: "Clear the values from a range in a Google Spreadsheet (formatting is preserved).",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
        range: { type: "string", description: "A1 notation range to clear. Example: 'Sheet1'!A1:J46" },
      },
      required: ["spreadsheetId", "range"],
    },
  },
  {
    name: "sheets_batch_update",
    description: "Apply low-level Sheets API requests (formatting, add/delete sheet, merge cells, etc.) via spreadsheets.batchUpdate.",
    inputSchema: {
      type: "object",
      properties: {
        spreadsheetId: { type: "string", description: "The spreadsheet file id." },
        requests: {
          type: "array",
          description: "Array of Sheets API Request objects. Example: [{ repeatCell: {...} }, { addSheet: {...} }]",
          items: { type: "object" },
        },
      },
      required: ["spreadsheetId", "requests"],
    },
  },
];

const server = new Server(
  { name: "cursor-google-drive-mcp", version: "1.0.0" },
  { capabilities: { tools: {} } },
);

server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools }));

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { auth, drive, sheets } = await getAuthAndDrive();
  const args = request.params.arguments || {};
  switch (request.params.name) {
    case "search_files": {
      const query = requireArg(args, "query");
      const pageSize = Math.min(Number(args.pageSize || 20), 100);
      const res = await drive.files.list({
        q: query,
        pageSize,
        fields: "files(id,name,mimeType,webViewLink,parents,size,modifiedTime)",
        includeItemsFromAllDrives: true,
        supportsAllDrives: true,
      });
      return text((res.data.files || []).map(pickFile));
    }
    case "get_file_metadata": {
      const fileId = requireArg(args, "fileId");
      const res = await drive.files.get({
        fileId,
        fields: "id,name,mimeType,webViewLink,parents,size,modifiedTime,owners(emailAddress,displayName),capabilities",
        supportsAllDrives: true,
      });
      return text(res.data);
    }
    case "read_file": {
      const fileId = requireArg(args, "fileId");
      return text(await readFileContent(drive, auth, fileId, args.mimeType, args.gid));
    }
    case "create_folder": {
      const name = requireArg(args, "name");
      const res = await drive.files.create({
        requestBody: {
          name,
          mimeType: "application/vnd.google-apps.folder",
          ...(args.parentId ? { parents: [args.parentId] } : {}),
        },
        fields: "id,name,mimeType,webViewLink,parents,modifiedTime",
        supportsAllDrives: true,
      });
      return text(pickFile(res.data));
    }
    case "upload_text_file": {
      const name = requireArg(args, "name");
      const content = requireArg(args, "content");
      const mimeType = args.mimeType || "text/plain";
      const res = await drive.files.create({
        requestBody: {
          name,
          mimeType,
          ...(args.parentId ? { parents: [args.parentId] } : {}),
        },
        media: { mimeType, body: content },
        fields: "id,name,mimeType,webViewLink,parents,size,modifiedTime",
        supportsAllDrives: true,
      });
      return text(pickFile(res.data));
    }
    case "upload_local_file": {
      const localPath = requireArg(args, "localPath");
      const name = args.name || path.basename(localPath);
      const mimeType = args.mimeType || guessMimeType(localPath);
      const res = await drive.files.create({
        requestBody: {
          name,
          mimeType,
          ...(args.parentId ? { parents: [args.parentId] } : {}),
        },
        media: { mimeType, body: createReadStream(localPath) },
        fields: "id,name,mimeType,webViewLink,parents,size,modifiedTime",
        supportsAllDrives: true,
      });
      return text(pickFile(res.data));
    }
    case "update_text_file": {
      const fileId = requireArg(args, "fileId");
      const content = requireArg(args, "content");
      const mimeType = args.mimeType || "text/plain";
      const res = await drive.files.update({
        fileId,
        media: { mimeType, body: content },
        fields: "id,name,mimeType,webViewLink,parents,size,modifiedTime",
        supportsAllDrives: true,
      });
      return text(pickFile(res.data));
    }
    case "trash_file": {
      const fileId = requireArg(args, "fileId");
      const res = await drive.files.update({
        fileId,
        requestBody: { trashed: true },
        fields: "id,name,mimeType,webViewLink,trashed,modifiedTime",
        supportsAllDrives: true,
      });
      return text(res.data);
    }
    case "sheets_list_tabs": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const res = await sheets.spreadsheets.get({
        spreadsheetId,
        fields: "spreadsheetId,properties.title,sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))",
      });
      const tabs = (res.data.sheets || []).map((s) => ({
        title: s.properties?.title,
        sheetId: s.properties?.sheetId,
        rowCount: s.properties?.gridProperties?.rowCount,
        columnCount: s.properties?.gridProperties?.columnCount,
      }));
      return text({ spreadsheetId: res.data.spreadsheetId, title: res.data.properties?.title, tabs });
    }
    case "sheets_read_range": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const range = requireArg(args, "range");
      const res = await sheets.spreadsheets.values.get({ spreadsheetId, range });
      return text({ range: res.data.range, values: res.data.values || [] });
    }
    case "sheets_update_cells": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const range = requireArg(args, "range");
      const values = requireArg(args, "values");
      const res = await sheets.spreadsheets.values.update({
        spreadsheetId,
        range,
        valueInputOption: "USER_ENTERED",
        requestBody: { values },
      });
      return text({
        updatedRange: res.data.updatedRange,
        updatedRows: res.data.updatedRows,
        updatedColumns: res.data.updatedColumns,
        updatedCells: res.data.updatedCells,
      });
    }
    case "sheets_append_rows": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const range = requireArg(args, "range");
      const values = requireArg(args, "values");
      const res = await sheets.spreadsheets.values.append({
        spreadsheetId,
        range,
        valueInputOption: "USER_ENTERED",
        insertDataOption: "INSERT_ROWS",
        requestBody: { values },
      });
      return text({
        spreadsheetId: res.data.spreadsheetId,
        tableRange: res.data.tableRange,
        updates: res.data.updates,
      });
    }
    case "sheets_clear_range": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const range = requireArg(args, "range");
      const res = await sheets.spreadsheets.values.clear({ spreadsheetId, range });
      return text({ spreadsheetId: res.data.spreadsheetId, clearedRange: res.data.clearedRange });
    }
    case "sheets_batch_update": {
      const spreadsheetId = requireArg(args, "spreadsheetId");
      const requests = requireArg(args, "requests");
      const res = await sheets.spreadsheets.batchUpdate({
        spreadsheetId,
        requestBody: { requests },
      });
      return text({ spreadsheetId: res.data.spreadsheetId, replies: res.data.replies || [] });
    }
    default:
      throw new Error(`Unknown tool: ${request.params.name}`);
  }
});

const transport = new StdioServerTransport();
await server.connect(transport);
