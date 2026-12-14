#!/usr/bin/env node
/**
 * TallyCrisp MCP CLI & Zero-Dependency Stdio-to-Streamable-HTTP Bridge (v3.4.0)
 *
 * Connects Cursor, Claude Desktop, Claude Code, Windsurf, VS Code, Goose, and
 * any local stdio MCP client to TallyCrisp's 18-tool autonomous bookkeeping MCP
 * server (including MCP Apps interactive financial widgets).
 *
 * Usage:
 *   npx -y @tallycrisp/mcp                # Run stdio MCP bridge
 *   npx -y @tallycrisp/mcp login          # 1-click browser OAuth 2.1 + PKCE login (15-day zero-signup trial)
 *   npx -y @tallycrisp/mcp status         # Check active local credentials
 *   npx -y @tallycrisp/mcp logout         # Delete local saved credentials
 *   npx -y @tallycrisp/mcp setup          # Print copy-paste configs for Claude Desktop / Cursor / Windsurf / VS Code
 */

import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { spawn } from "node:child_process";

const VERSION = "3.4.0";
const DEFAULT_BASE_URL = "https://tallycrisp.com";
const CONFIG_DIR = path.join(os.homedir(), ".config", "tallycrisp-mcp");
const CREDS_PATH = path.join(CONFIG_DIR, "credentials.json");

const PUBLIC_DISCOVERY_METHODS = new Set([
  "initialize",
  "notifications/initialized",
  "notifications/cancelled",
  "ping",
  "tools/list",
  "prompts/list",
  "prompts/get",
  "resources/list",
]);

function parseArgs(argv) {
  const out = {
    command: "serve",
    token: "",
    baseUrl: process.env.TALLYCRISP_BASE_URL || DEFAULT_BASE_URL,
    noOpen: false,
  };
  const positional = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--version" || a === "-v") {
      out.command = "version";
    } else if (a === "--help" || a === "-h") {
      out.command = "help";
    } else if (a === "--no-open") {
      out.noOpen = true;
    } else if (a === "--token" && argv[i + 1]) {
      out.token = argv[++i];
    } else if (a.startsWith("--token=")) {
      out.token = a.slice("--token=".length);
    } else if (a === "--base-url" && argv[i + 1]) {
      out.baseUrl = argv[++i];
    } else if (a.startsWith("--base-url=")) {
      out.baseUrl = a.slice("--base-url=".length);
    } else if (!a.startsWith("-")) {
      positional.push(a);
    }
  }
  if (positional[0]) {
    const cmd = positional[0].toLowerCase();
    if (["login", "logout", "status", "setup", "serve", "help", "version"].includes(cmd)) {
      out.command = cmd;
    }
  }
  return out;
}

function normalizeBaseUrl(raw) {
  let u;
  try {
    u = new URL(String(raw || DEFAULT_BASE_URL).trim());
  } catch {
    throw new Error(`Invalid TallyCrisp base URL: ${raw}`);
  }
  const isLoopback = u.hostname === "127.0.0.1" || u.hostname === "localhost" || u.hostname === "::1";
  if (u.protocol !== "https:" && !(u.protocol === "http:" && isLoopback)) {
    throw new Error(`Refusing insecure non-HTTPS remote URL: ${u.origin}`);
  }
  return u.origin;
}

function readSavedCreds() {
  try {
    if (!fs.existsSync(CREDS_PATH)) return null;
    const raw = fs.readFileSync(CREDS_PATH, "utf8");
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || typeof parsed.accessToken !== "string") return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeSavedCreds(data) {
  fs.mkdirSync(CONFIG_DIR, { recursive: true, mode: 0o700 });
  fs.writeFileSync(CREDS_PATH, `${JSON.stringify(data, null, 2)}\n`, { mode: 0o600 });
  try {
    fs.chmodSync(CREDS_PATH, 0o600);
  } catch {
    // Windows ignores POSIX chmod
  }
}

function deleteSavedCreds() {
  try {
    if (fs.existsSync(CREDS_PATH)) fs.unlinkSync(CREDS_PATH);
  } catch {
    // ignore
  }
}

function openBrowser(url) {
  const plat = process.platform;
  try {
    if (plat === "darwin") {
      spawn("open", [url], { stdio: "ignore", detached: true }).unref();
    } else if (plat === "win32") {
      spawn("cmd", ["/c", "start", "", url], { stdio: "ignore", detached: true }).unref();
    } else {
      spawn("xdg-open", [url], { stdio: "ignore", detached: true }).unref();
    }
  } catch {
    // Fallback: URL is already printed to stderr
  }
}

function base64Url(buf) {
  return buf.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

async function runLogin(baseUrl, noOpen) {
  const state = base64Url(crypto.randomBytes(24));
  const codeVerifier = base64Url(crypto.randomBytes(32));
  const codeChallenge = base64Url(crypto.createHash("sha256").update(codeVerifier).digest());
  const resource = `${baseUrl}/api/mcp/oauth`;

  const server = http.createServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });

  const addr = server.address();
  const port = typeof addr === "object" && addr ? addr.port : 0;
  const redirectUri = `http://127.0.0.1:${port}/callback`;

  try {
    // RFC 7591 Dynamic Client Registration
    const regRes = await fetch(`${baseUrl}/api/oauth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        client_name: "TallyCrisp Local MCP CLI",
        redirect_uris: [redirectUri],
        grant_types: ["authorization_code"],
        response_types: ["code"],
        token_endpoint_auth_method: "none",
        scope: "mcp:tools",
      }),
    });
    const regJson = await regRes.json().catch(() => ({}));
    if (!regRes.ok || !regJson.client_id) {
      throw new Error(`OAuth client registration failed (${regRes.status}): ${regJson.error_description || regJson.error || "unknown error"}`);
    }
    const clientId = String(regJson.client_id);

    const authUrl = new URL(`${baseUrl}/oauth/authorize`);
    authUrl.searchParams.set("response_type", "code");
    authUrl.searchParams.set("client_id", clientId);
    authUrl.searchParams.set("redirect_uri", redirectUri);
    authUrl.searchParams.set("scope", "mcp:tools");
    authUrl.searchParams.set("state", state);
    authUrl.searchParams.set("code_challenge", codeChallenge);
    authUrl.searchParams.set("code_challenge_method", "S256");
    authUrl.searchParams.set("resource", resource);

    process.stderr.write(`\nTallyCrisp MCP OAuth 2.1 Login\n`);
    process.stderr.write(`Open this URL to connect (15-day zero-signup trial or existing account):\n${authUrl.toString()}\n\n`);
    if (!noOpen) openBrowser(authUrl.toString());

    const authCode = await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("Timed out waiting 5 minutes for browser authorization.")), 5 * 60 * 1000);
      server.on("request", (req, res) => {
        const reqUrl = new URL(req.url || "/", `http://127.0.0.1:${port}`);
        if (reqUrl.pathname !== "/callback") {
          res.writeHead(404, { "Content-Type": "text/plain" });
          res.end("Not found");
          return;
        }
        const err = reqUrl.searchParams.get("error");
        const gotState = reqUrl.searchParams.get("state");
        const code = reqUrl.searchParams.get("code");
        if (err) {
          clearTimeout(timeout);
          res.writeHead(400, { "Content-Type": "text/html; charset=utf-8" });
          res.end("<!doctype html><html><body style='font-family:sans-serif;padding:40px'><h2>Authorization cancelled</h2><p>You can close this window and retry in your terminal.</p></body></html>");
          reject(new Error(`Authorization failed: ${err}`));
          return;
        }
        if (!code || gotState !== state) {
          clearTimeout(timeout);
          res.writeHead(400, { "Content-Type": "text/html; charset=utf-8" });
          res.end("<!doctype html><html><body style='font-family:sans-serif;padding:40px'><h2>State mismatch</h2><p>Please re-run login from your terminal.</p></body></html>");
          reject(new Error("OAuth state verification failed."));
          return;
        }
        clearTimeout(timeout);
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
        res.end(
          "<!doctype html><html><body style='font-family:-apple-system,sans-serif;background:#FAF9F6;color:#171717;padding:48px;max-width:520px;margin:0 auto'>" +
            "<div style='border:1px solid #E4E0D8;background:#fff;border-radius:12px;padding:28px'>" +
            "<p style='color:#C25934;font-weight:700;font-size:12px;letter-spacing:.08em;text-transform:uppercase;margin:0 0 8px'>TallyCrisp MCP Connected</p>" +
            "<h2 style='margin:0 0 10px'>You're all set!</h2>" +
            "<p style='color:#67645E;line-height:1.5'>Your local AI editor is now connected to TallyCrisp's 18 autonomous bookkeeping & CFO tools. You can close this tab and return to Claude Desktop, Cursor, Windsurf, or VS Code.</p>" +
            "</div></body></html>"
        );
        resolve(code);
      });
    });

    const tokForm = new URLSearchParams({
      grant_type: "authorization_code",
      code: authCode,
      redirect_uri: redirectUri,
      client_id: clientId,
      code_verifier: codeVerifier,
      resource,
    });
    const tokRes = await fetch(`${baseUrl}/api/oauth/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
      body: tokForm.toString(),
    });
    const tokJson = await tokRes.json().catch(() => ({}));
    if (!tokRes.ok || !tokJson.access_token) {
      throw new Error(`Token exchange failed (${tokRes.status}): ${tokJson.error_description || tokJson.error || "unknown error"}`);
    }

    const expiresInSec = Number(tokJson.expires_in) || 30 * 24 * 3600;
    writeSavedCreds({
      accessToken: String(tokJson.access_token),
      clientId,
      baseUrl,
      endpoint: resource,
      savedAt: new Date().toISOString(),
      expiresAt: new Date(Date.now() + expiresInSec * 1000).toISOString(),
    });
    process.stderr.write(`✓ Saved TallyCrisp OAuth credentials (0600) at ${CREDS_PATH}\n`);
    process.stderr.write(`  Run 'npx -y @tallycrisp/mcp setup' for Claude Desktop / Cursor / Windsurf / VS Code config.\n`);
  } finally {
    server.close();
  }
}

function printSetup() {
  const snippet = {
    mcpServers: {
      tallycrisp: {
        command: "npx",
        args: ["-y", "@tallycrisp/mcp"],
      },
    },
  };
  const ghSnippet = {
    mcpServers: {
      tallycrisp: {
        command: "npx",
        args: ["-y", "github:bianhai-111/tallycrisp-csv-mcp-kit"],
      },
    },
  };
  process.stdout.write(
    [
      `TallyCrisp Autonomous Bookkeeping MCP v${VERSION}`,
      `18 Tools · 4 CFO Prompts · 4 Interactive MCP App Widgets · 52-Bank CSV Engine`,
      ``,
      `Step 1 — 1-Click Browser Login (15-day zero-signup trial or existing account):`,
      `  npx -y @tallycrisp/mcp login`,
      `  # Or directly from GitHub without npm:`,
      `  npx -y github:bianhai-111/tallycrisp-csv-mcp-kit login`,
      ``,
      `Step 2 — Paste into Claude Desktop / Cursor / Windsurf / VS Code MCP config:`,
      JSON.stringify(snippet, null, 2),
      ``,
      `GitHub Direct Alternative (zero npm dependency):`,
      JSON.stringify(ghSnippet, null, 2),
      ``,
      `Native Remote Streamable HTTP URL (ChatGPT / Claude Web / Gemini / Grok / Cursor):`,
      `  https://tallycrisp.com/api/mcp/oauth`,
      ``,
      `Or pass a static API key from https://tallycrisp.com/app (Settings → AI / MCP Connect):`,
      `  TALLYCRISP_TOKEN="tcmcp_..." npx -y @tallycrisp/mcp`,
      ``,
    ].join("\n")
  );
}

function printHelp() {
  process.stdout.write(
    [
      `tallycrisp-mcp v${VERSION} — TallyCrisp Autonomous Bookkeeping MCP Bridge`,
      ``,
      `Commands:`,
      `  (default)    Start stdio JSON-RPC 2.0 MCP server bridge`,
      `  login        Connect via 1-click OAuth 2.1 + PKCE in your browser`,
      `  status       Inspect saved local credentials`,
      `  logout       Delete saved local credentials`,
      `  setup        Print copy-paste configs for Claude Desktop, Cursor, Windsurf & VS Code`,
      ``,
      `Options:`,
      `  --token <key>       Use a static TallyCrisp MCP token (or env TALLYCRISP_TOKEN)`,
      `  --base-url <url>    Override endpoint origin (default: https://tallycrisp.com)`,
      `  --no-open           Print OAuth login URL without auto-opening browser`,
      `  -v, --version       Print version`,
      `  -h, --help          Print help`,
      ``,
    ].join("\n")
  );
}

function resolveEndpointAndAuth(opts, baseUrl, method, params) {
  const staticToken = (opts.token || process.env.TALLYCRISP_TOKEN || process.env.TALLYCRISP_API_KEY || "").trim();
  if (staticToken) {
    return {
      url: `${baseUrl}/api/mcp`,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        Authorization: `Bearer ${staticToken}`,
      },
      isAuthenticated: true,
      mode: "static",
    };
  }
  const saved = readSavedCreds();
  if (saved && saved.accessToken && (!saved.baseUrl || saved.baseUrl === baseUrl)) {
    return {
      url: saved.endpoint || `${baseUrl}/api/mcp/oauth`,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        Authorization: `Bearer ${saved.accessToken}`,
      },
      isAuthenticated: true,
      mode: "oauth",
    };
  }
  const isUiStaticRead =
    method === "resources/read" && typeof params?.uri === "string" && params.uri.trim().startsWith("ui://");
  if (PUBLIC_DISCOVERY_METHODS.has(method) || isUiStaticRead) {
    return {
      url: `${baseUrl}/api/mcp`,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      isAuthenticated: false,
      mode: "discovery",
    };
  }
  return {
    url: `${baseUrl}/api/mcp`,
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    isAuthenticated: false,
    mode: "unauthenticated",
  };
}

async function runStdioBridge(opts, baseUrl) {
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  let chain = Promise.resolve();

  const writeOut = (obj) => {
    process.stdout.write(`${JSON.stringify(obj)}\n`);
  };

  const handleLine = async (rawLine) => {
    const trimmed = rawLine.trim();
    if (!trimmed) return;
    let msg;
    try {
      msg = JSON.parse(trimmed);
    } catch {
      writeOut({
        jsonrpc: "2.0",
        id: null,
        error: { code: -32700, message: "Parse error: invalid JSON on stdin" },
      });
      return;
    }
    const id = msg?.id;
    const method = typeof msg?.method === "string" ? msg.method : "";
    const isNotification = id === undefined || id === null && method.startsWith("notifications/");

    const target = resolveEndpointAndAuth(opts, baseUrl, method, msg?.params);
    if (target.mode === "unauthenticated" && !isNotification) {
      const helpText =
        `TallyCrisp MCP is not connected yet. Run \`npx -y @tallycrisp/mcp login\` in your terminal (15-day zero-signup trial via OAuth 2.1) or set \`TALLYCRISP_TOKEN\` from https://tallycrisp.com/app → Settings → AI / MCP Connect.`;
      if (method === "tools/call") {
        writeOut({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: helpText }] },
        });
      } else {
        writeOut({
          jsonrpc: "2.0",
          id,
          error: { code: -32001, message: helpText },
        });
      }
      return;
    }

    try {
      const res = await fetch(target.url, {
        method: "POST",
        headers: target.headers,
        body: JSON.stringify(msg),
      });
      if (res.status === 202 || res.status === 204 || isNotification) {
        return;
      }
      if (res.status === 401) {
        const expiredMsg =
          target.mode === "oauth"
            ? "Your TallyCrisp OAuth session expired or was revoked. Run `npx -y @tallycrisp/mcp login` to reconnect in 5 seconds."
            : "Invalid or revoked TallyCrisp MCP token. Generate a fresh token at https://tallycrisp.com/app → Settings → AI / MCP Connect.";
        if (method === "tools/call") {
          writeOut({ jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: expiredMsg }] } });
        } else {
          writeOut({ jsonrpc: "2.0", id, error: { code: -32001, message: expiredMsg } });
        }
        return;
      }
      const text = await res.text();
      if (!text.trim()) return;
      try {
        const parsed = JSON.parse(text);
        writeOut(parsed);
      } catch {
        writeOut({
          jsonrpc: "2.0",
          id: id ?? null,
          error: { code: -32603, message: `Upstream HTTP ${res.status}: unexpected non-JSON response` },
        });
      }
    } catch (err) {
      if (!isNotification) {
        writeOut({
          jsonrpc: "2.0",
          id: id ?? null,
          error: { code: -32603, message: `TallyCrisp bridge network error: ${err instanceof Error ? err.message : String(err)}` },
        });
      }
    }
  };

  rl.on("line", (line) => {
    chain = chain.then(() => handleLine(line));
  });
  rl.on("close", () => {
    chain.finally(() => process.exit(0));
  });
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.command === "version") {
    process.stdout.write(`${VERSION}\n`);
    return;
  }
  if (opts.command === "help") {
    printHelp();
    return;
  }
  if (opts.command === "setup") {
    printSetup();
    return;
  }
  const baseUrl = normalizeBaseUrl(opts.baseUrl);
  if (opts.command === "logout") {
    deleteSavedCreds();
    process.stdout.write(`Removed saved TallyCrisp MCP credentials (${CREDS_PATH}).\n`);
    return;
  }
  if (opts.command === "status") {
    const envTok = (process.env.TALLYCRISP_TOKEN || process.env.TALLYCRISP_API_KEY || "").trim();
    const saved = readSavedCreds();
    if (envTok) {
      process.stdout.write(`Authenticated via environment variable TALLYCRISP_TOKEN (${baseUrl}/api/mcp).\n`);
    } else if (saved) {
      const expired = saved.expiresAt && Date.parse(saved.expiresAt) < Date.now();
      process.stdout.write(
        `Saved OAuth session at ${CREDS_PATH}\n` +
          `- Endpoint: ${saved.endpoint || `${baseUrl}/api/mcp/oauth`}\n` +
          `- Saved At: ${saved.savedAt || "unknown"}\n` +
          `- Expires At: ${saved.expiresAt || "unknown"}${expired ? " (EXPIRED — run 'login')" : " (active)"}\n`
      );
    } else {
      process.stdout.write(`Not connected. Run 'npx -y @tallycrisp/mcp login' or set TALLYCRISP_TOKEN.\n`);
    }
    return;
  }
  if (opts.command === "login") {
    await runLogin(baseUrl, opts.noOpen);
    return;
  }
  await runStdioBridge(opts, baseUrl);
}

main().catch((err) => {
  process.stderr.write(`Error: ${err instanceof Error ? err.message : String(err)}\n`);
  process.exit(1);
});
