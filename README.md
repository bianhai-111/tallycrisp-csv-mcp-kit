# TallyCrisp Local Bank CSV Cleaner & Remote MCP Voice Kit

**Clean Chase, Bank of America, Amex, and Wells Fargo CSV bank statements 100% locally (zero Plaid, zero bank passwords) and auto-map transactions to IRS Form 1040 Schedule C categories — plus ready-to-use Remote MCP voice bookkeeping configs for ChatGPT, Claude, Cursor, Grok, Gemini, and Siri Shortcuts.**

- **Zero External Dependencies:** Pure Python 3 standard library (`csv`, `decimal`, `re`, `argparse`).
- **Zero Bank Passwords:** Runs completely offline on your machine; nothing is uploaded anywhere.
- **Built for Real Solo Operators:** Handymen, plumbers, HVAC techs, 1099 freelancers, small cafes, and private household budgets.
- **Companion Offline PWA & AI Voice Ledger:** [TallyCrisp (`tallycrisp.com`)](https://tallycrisp.com) — **15-day zero-signup free trial**, **$39 one-time lifetime unlock** (14-day refund guarantee), and **zero data lock-in** (export `.xlsx` with live formulas, `.doc`, `.csv`, `.pdf`, or `.json` free forever).

---

## Quick Start (30 Seconds)

Run the cleaner directly on the included Chase handyman sample CSV:

```bash
python3 bank_csv_cleaner.py samples/sample_chase_handyman.csv \
  --profile handyman \
  --out-csv cleaned_handyman.csv \
  --out-md schedule_c_summary.md
```

### Common CLI Options

| Flag | Values / Default | What It Does |
| :--- | :--- | :--- |
| `--bank` | `auto` (default), `chase`, `bofa`, `amex`, `wells_fargo`, `generic` | Auto-detects header schema or forces a specific bank parser |
| `--profile` | `handyman` (default), `freelance`, `cafe`, `personal` | Selects IRS Schedule C / household categorization rules |
| `--flip-signs` | flag (`False` by default) | Inverts positive/negative amounts (XORs with Amex auto-inversion) |
| `--keep-duplicates` | flag (`False` by default) | Retains flagged `DUP` rows in the output CSV instead of stripping them |
| `--out-csv` | file path | Exports normalized, deduplicated CSV ready for Excel or [TallyCrisp](https://tallycrisp.com/app) |
| `--out-md` | file path | Writes an IRS Schedule C Markdown report with gross vs. deductible totals |
| `--json` | flag | Emits machine-readable JSON to stdout |

---

## Supported Bank CSV Formats

Real U.S. bank exports have notorious formatting quirks. `bank_csv_cleaner.py` handles them deterministically without third-party scrapers:

| Bank / Format | Auto-Detected Columns | Special Quirks Handled Automatically |
| :--- | :--- | :--- |
| **Chase Checking & Card** | `Details, Posting Date, Description, Amount, ...` or `Transaction Date, Post Date, Description, ...` | Distinguishes purchases, returns, and credit card autopay transfers |
| **Bank of America** | `Date, Description, Amount, Running Bal.` or `Posted Date, Reference Number, Payee, Amount` | Automatically skips BofA's 5–6 line statement summary preamble & `Beginning balance` rows |
| **American Express** | `Date, Description, [Card Member, Account #,] Amount` | Automatically inverts Amex's positive-charge convention so expenses are negative and credits are positive |
| **Wells Fargo** | Headerless 5-column `"MM/DD/YYYY","amount","*","","description"` (and headed exports) | Detects headerless rows cleanly without dropping transaction #1 |
| **Generic CSV** | Any `Date` + `Description/Payee/Merchant` + `Amount` or split `Debit`/`Credit` | Strips `$`, commas, UTF-8 BOMs, and accounting parentheses `(45.00)` |

### Built-In Accounting Safeguards

1. **Duplicate Transaction Detection (`DUP`):** Flags and removes identical `(date, normalized_description, exact_amount)` rows caused by overlapping monthly CSV downloads.
2. **Transfer & Credit Card Autopay Exclusion:** Detects `AUTOPAY`, `PAYMENT THANK YOU`, `CHASE CREDIT CRD EPAY`, `AMEX EPAYMENT`, and internal transfers so paying off your card is never double-counted as a Schedule C expense.
3. **50% IRS Business Meals Tracking:** Automatically tracks `Schedule C - Line 24b (Meals)` at a 50% estimated deductible rate alongside gross spend.

---

## Remote MCP AI Voice Bookkeeping Kit (`mcp-configs/`)

Want to speak expenses straight into an offline-capable multi-ledger app from **ChatGPT Web/Mobile**, **Google Gemini Web (`gemini.google.com/customize/connectors`)**, **Claude Web/Desktop/Mobile**, **Cursor**, **Grok**, **OpenAI Codex CLI**, or **iPhone Siri Back Tap** without self-hosting Docker or paying $35–$99/month for QuickBooks?

TallyCrisp includes a built-in **OAuth 2.1 + PKCE Remote MCP Server** (rated **Grade A** on [Glama](https://glama.ai/mcp/connectors/com.tallycrisp/tally-crisp-mcp) and active in the [Official MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/com.tallycrisp%2Ftallycrisp-mcp/versions/latest)):

- **Remote MCP OAuth URL:** `https://tallycrisp.com/api/mcp/oauth`
- **Setup Docs & Instant 15-Day Free Guest Trial:** [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)
- **2026 Live Benchmark (`~9s` Native OAuth MCP vs. `2m 53s` Browser Agents & 7-Tool Matrix):** [https://tallycrisp.com/guides/best-ai-bookkeeping-mcp-servers-2026](https://tallycrisp.com/guides/best-ai-bookkeeping-mcp-servers-2026)
- **Engineering Postmortem (DEV.to)**: [Building a Zero-Signup OAuth 2.1 Remote MCP Server on Cloudflare Workers (ChatGPT, Claude & Gemini)](https://dev.to/bianhai/building-a-zero-signup-oauth-21-remote-mcp-server-on-cloudflare-workers-and-what-broke-in-5bib)
- **Zero-Connector 1-Tap Import Deep Link (Any Unconnected AI):** `https://tallycrisp.com/app?batch=YYYY-MM-DD,Coffee,Dining,-12.50;YYYY-MM-DD,Client%20Payment,Income,%2B100.00`
- **Pricing:** 15-day zero-signup free trial -> **$39 one-time lifetime unlock** (14-day money-back guarantee, **zero data lock-in** — free `.xlsx`, `.doc`, `.csv`, `.pdf`, `.json` exports forever).

### Live-Verified Native Client Paths (December 2026)

| AI Client | Auth Protocol | Exact Setup Path | Verified Latency |
| :--- | :--- | :--- | :--- |
| **ChatGPT Web / Mobile** | OAuth 2.1 + PKCE CIMD | Settings -> Connectors / Apps -> Create -> `https://tallycrisp.com/api/mcp/oauth` | **~9s** (logs 3 items + renders interactive monthly card) |
| **Google Gemini Web** | OAuth 2.1 DCR + Google Account Linking | Open [`gemini.google.com/customize/connectors`](https://gemini.google.com/customize/connectors) -> Add custom connector -> `https://tallycrisp.com/api/mcp/oauth` | **~6–10s** (native in Gemini Web, zero CLI needed) |
| **Claude Web / Desktop / Mobile** | OAuth 2.1 + PKCE CIMD | Settings -> Connectors -> Add custom connector -> `https://tallycrisp.com/api/mcp/oauth` | **~5–9s** |
| **OpenAI Codex CLI / Cursor / Windsurf** | Streamable HTTP MCP | Add `https://tallycrisp.com/api/mcp/oauth` (or personal keyed `/api/mcp?token=...`) | **~3–5s** |
| **Unconnected Free Chat (Gemini / Grok / Perplexity)** | Zero-Connector `?batch=` Deep Link | Ask AI for a TallyCrisp `/app?batch=...` link or paste CSV into `Import CSV -> Paste AI Text` | **1 tap** |

| File | Target Client | Purpose |
| :--- | :--- | :--- |
| [`mcp-configs/claude_desktop_config.json`](mcp-configs/claude_desktop_config.json) | Claude Desktop (`mcp-remote`) | 1-click OAuth 2.1 Remote MCP connection |
| [`mcp-configs/cursor_mcp.json`](mcp-configs/cursor_mcp.json) | Cursor IDE | Direct streamable HTTP / OAuth MCP config |
| [`mcp-configs/chatgpt_voice_prompts.md`](mcp-configs/chatgpt_voice_prompts.md) | ChatGPT / Claude / Grok / Gemini | Copy-paste & speak-aloud prompts for Handyman, Freelance, Cafe & Personal ledgers |
| [`mcp-configs/siri_shortcuts_guide.md`](mcp-configs/siri_shortcuts_guide.md) | iOS Siri Shortcuts & Back Tap | 3-second hands-free receipt logging from your phone |

### Example Voice Commands Once Connected

- *"Log $84.20 at Ferguson Supply for copper fittings in my Handyman ledger under Supplies & Materials, Job #204."*
- *"Record $850 Zelle income from Sarah Miller in my Handyman ledger."*
- *"What is my month-to-date net profit and total deductible supplies spend?"*

---

## Running the Unit Tests

```bash
pytest -v
```

Tests cover all four major U.S. banks (Chase Checking/Card, BofA preamble skipping, Amex auto sign inversion, Wells Fargo headerless 5-column CSV), generic split Debit/Credit parsing, `--flip-signs`, `DUP` deduplication, all four industry profiles (`handyman`, `freelance`, `cafe`, `personal`), CLI export integrity, and MCP config JSON validation.

---

## Useful Free Web Tools & Links

- **TallyCrisp Homepage & Offline PWA:** [https://tallycrisp.com](https://tallycrisp.com)
- **AI Voice MCP Server Docs:** [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)
- **Free Profit Margin & Markup Calculator:** [https://tallycrisp.com/tools/profit-margin-markup-calculator](https://tallycrisp.com/tools/profit-margin-markup-calculator)
- **Free Freelance Billable Rate Calculator:** [https://tallycrisp.com/tools/billable-rate-calculator](https://tallycrisp.com/tools/billable-rate-calculator)
- **Honest QuickBooks vs. TallyCrisp 3-Year Cost Comparison:** [https://tallycrisp.com/compare/quickbooks-alternative-no-subscription](https://tallycrisp.com/compare/quickbooks-alternative-no-subscription)

---

## Disclaimer & License

This tool assists with bookkeeping preparation and IRS Schedule C draft categorization; it does not constitute legal or tax advice. Always review categorized transactions with a qualified CPA or tax professional before filing.

Released under the [MIT License](LICENSE) — Copyright (c) 2026 `bianhai-111` / TallyCrisp.
