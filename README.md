# TallyCrisp Local Bank CSV / PDF Converter, Splitwise Migrator & Autonomous AI MCP Kit (`v1.4.0`)

**100% offline, zero-upload Python tools & zero-dependency Node MCP CLI bridge for private bookkeeping without Plaid or monthly subscriptions:**

1. **`npx -y github:bianhai-111/tallycrisp-csv-mcp-kit`** *(New in `v1.4.0`)* — Zero-dependency local **MCP stdio bridge & 1-click OAuth 2.1 CLI** (`mcp-bridge/bin/tallycrisp-mcp.mjs`) connecting **Claude Desktop, Cursor, Windsurf, Claude Code & VS Code** to TallyCrisp's **18 autonomous bookkeeping & CFO tools + 4 interactive MCP App UI cards** (`ui://tallycrisp/*.html`).
2. **`bank_csv_cleaner.py`** — Clean **Chase, Bank of America (skips summary preamble), Amex (auto-flips reversed positive charges), Wells Fargo (headerless 5-col)** & generic Debit/Credit CSVs locally and map rows to **IRS Form 1040 Schedule C** categories (0 external dependencies).
3. **`bank_pdf_to_csv_local.py`** — Convert **digital bank statement PDFs** (Chase, BofA, Barclays, Amex, HSBC) to formula-safe CSV/Excel locally with **0 bytes uploaded** (supports US `MM/DD` & UK/AU `DD/MM`, section polarity detection, trailing `CR`, and `--flip-signs`).
4. **`splitwise_csv_migrator.py`** — Parse **Splitwise group CSV exports** locally, automatically strip `Category = Payment` settlement rows (preventing double-counting), compute minimum settle-up transfers, and export clean Excel/TallyCrisp CSVs.
5. **`mcp-configs/`** — Ready-to-use **OAuth 2.1 Remote MCP** autonomous bookkeeping templates for **ChatGPT, Claude, Google Gemini, Cursor, Codex CLI, Grok & iPhone Siri Shortcuts**.

- **Zero Bank Passwords / Zero Plaid:** Everything runs strictly offline on your own computer.
- **Need a zero-install browser UI?**
  - **Free Browser-Local Bank PDF → Live-Formula Excel (.xlsx) Converter (0 Bytes Uploaded):** [https://tallycrisp.com/tools/bank-pdf-to-excel-converter](https://tallycrisp.com/tools/bank-pdf-to-excel-converter)
  - **Free Quick Group Expense Splitter (No Daily Limit · Zero Signup · Shareable URL):** [https://tallycrisp.com/tools/quick-expense-splitter](https://tallycrisp.com/tools/quick-expense-splitter)
  - **Companion Offline Bookkeeping PWA + 6-Person Shared Ledgers + 52-Bank CSV Format Memory:** [TallyCrisp (`tallycrisp.com`)](https://tallycrisp.com) — 15-day zero-signup trial, **$39 one-time lifetime unlock** (up to 5 roommates/partners/CPAs join your Shared Ledger **$0 free forever**; 14-day refund guarantee; free Excel/Word/CSV/PDF/JSON exports forever).

---

## Quick Start (30 Seconds)

### 1. Clean a Bank CSV & Generate an IRS Schedule C Summary
```bash
python3 bank_csv_cleaner.py samples/sample_chase_handyman.csv \
  --profile handyman \
  --out-csv cleaned_handyman.csv \
  --out-md schedule_c_summary.md
```

### 2. Convert a Bank Statement PDF (or Extracted Text) Offline (0 Bytes Uploaded)
```bash
# Works with .pdf (via local pypdf / pdfplumber / pdftotext) or .txt (zero dependencies):
python3 bank_pdf_to_csv_local.py samples/sample_chase_pdf_text.txt \
  --date-order MDY \
  --out-csv chase_cleaned.csv
```
*(Add `--date-order DMY` for UK/AU/EU statements or `--flip-signs` for Amex/credit card statements. Prefer drag-and-drop in Chrome/Safari with live `=SUMIF()` Excel output? Use the free zero-upload web tool at [tallycrisp.com/tools/bank-pdf-to-excel-converter](https://tallycrisp.com/tools/bank-pdf-to-excel-converter).)*

### 3. Migrate a Splitwise Group CSV Without Double-Counting `Payment` Settlements
```bash
python3 splitwise_csv_migrator.py samples/sample_splitwise_apartment.csv \
  --out-csv apartment_clean.csv \
  --out-md settlement_plan.md
```
- Automatically strips Splitwise's `Category = Payment` settle-up transfers and `Total balance` footer row.
- Computes exact member net balances and minimum settle-up transfers.
- Ready to import into Excel or [TallyCrisp Shared Ledgers](https://tallycrisp.com/guides/export-splitwise-csv-and-move-to-free-alternative).

---

## Supported Bank Quirks & Detailed Engineering Guides

| Bank / Format Quirk | Handled Here (CLI) | Handled in TallyCrisp Web PWA (52 US/UK/CA/AU/NZ/IE Banks) | Deep Reference Guide |
| :--- | :---: | :---: | :--- |
| **Headerless CSVs (Wells Fargo 5-col, TD Canada Trust 5-col, CommBank AU 4-col)** | Wells Fargo CLI + generic | Content-driven running-balance detector (preserves Row 1) | [Headerless Bank CSV Guide](https://tallycrisp.com/guides/wells-fargo-td-commbank-headerless-csv-import) |
| **Reversed Credit Card Signs (Amex, Discover, Citi, Apple Card)** | Auto-flip Amex + `--flip-signs` | Auto-polarity + per-bank local header-fingerprint memory (32 banks) | [Fix Amex/Citi Reversed Signs](https://tallycrisp.com/guides/fix-amex-citi-discover-reversed-csv-signs) |
| **Bank of America 5-Line Preamble & Split Debit/Credit (Barclays/Lloyds/USAA/CIBC)** | Auto preamble skip + split cols | Full 52-bank verified matrix (US 21 / UK 13 / CA 6 / AU 7 / NZ 4 / IE 1) | [Import 52 Bank CSVs Without Plaid](https://tallycrisp.com/guides/import-bank-csv-without-plaid) |
| **Digital Bank Statement PDF → Excel (Zero Cloud Upload)** | `bank_pdf_to_csv_local.py` | Mozilla PDF.js + ExcelJS 2-tab live `=SUMIF()` `.xlsx` in browser | [Convert Bank PDF Offline Guide](https://tallycrisp.com/guides/convert-chase-bofa-barclays-pdf-statement-to-excel-offline) |
| **Splitwise Group CSV (`Payment` Settlement Dedup)** | `splitwise_csv_migrator.py` | Native Splitwise CSV import + 6-seat Shared Ledger (5 join $0 free) | [Export Splitwise CSV Guide](https://tallycrisp.com/guides/export-splitwise-csv-and-move-to-free-alternative) |

---

## Autonomous AI Bookkeeping MCP & Zero-Dependency CLI Bridge (`v1.4.0`)

Speak receipts, audit recurring subscription leaks, import 52-bank CSVs, manage budgets, and render **interactive MCP App financial cards** directly inside **ChatGPT**, **Claude**, **Google Gemini**, **Cursor**, **Windsurf**, **VS Code**, **Grok**, **OpenAI Codex CLI**, or **iPhone Siri Back Tap** — no Docker self-hosting and no $35–$99/month QuickBooks subscription.

```bash
# 1-Click OAuth 2.1 + PKCE login (15-day zero-signup trial or existing account)
npx -y github:bianhai-111/tallycrisp-csv-mcp-kit login

# Print copy-paste MCP config for Claude Desktop, Cursor, Windsurf & VS Code
npx -y github:bianhai-111/tallycrisp-csv-mcp-kit setup
```

- **Remote MCP OAuth 2.1 URL:** `https://tallycrisp.com/api/mcp/oauth` (18 autonomous tools + 4 CFO prompts + 4 interactive `ui://tallycrisp/*.html` MCP App widgets)
- **Verified Directory Listings:** [Official MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/com.tallycrisp%2Ftallycrisp-mcp/versions/latest) · [Glama (Grade A)](https://glama.ai/mcp/connectors/com.tallycrisp/tally-crisp-mcp) · [mcpservers.org](https://mcpservers.org/servers/tallycrisp-com-mcp)
- **Setup Docs & 15-Day Zero-Signup Guest Trial:** [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)
- **2026 Live Benchmark (`~9s` Native OAuth MCP vs. `2m 53s` Browser Agents):** [https://tallycrisp.com/guides/best-ai-bookkeeping-mcp-servers-2026](https://tallycrisp.com/guides/best-ai-bookkeeping-mcp-servers-2026)

| File | Target Client | Purpose |
| :--- | :--- | :--- |
| [`mcp-bridge/bin/tallycrisp-mcp.mjs`](mcp-bridge/bin/tallycrisp-mcp.mjs) | Claude Desktop / Cursor / Windsurf / VS Code | Zero-dependency stdio MCP bridge & OAuth 2.1 CLI (`npx`) |
| [`mcp-configs/claude_desktop_config.json`](mcp-configs/claude_desktop_config.json) | Claude Desktop | 1-click OAuth 2.1 MCP config |
| [`mcp-configs/cursor_mcp.json`](mcp-configs/cursor_mcp.json) | Cursor IDE | Direct Streamable HTTP / OAuth MCP config |
| [`mcp-configs/chatgpt_voice_prompts.md`](mcp-configs/chatgpt_voice_prompts.md) | ChatGPT / Claude / Grok / Gemini | Copy-paste & speak-aloud CFO & bookkeeping prompts |
| [`mcp-configs/siri_shortcuts_guide.md`](mcp-configs/siri_shortcuts_guide.md) | iOS Siri Shortcuts & Back Tap | 3-second hands-free phone receipt logging |

---

## Running the Unit Tests

```bash
pytest -v
```

Covers all 4 major U.S. bank CSV parsers (`bank_csv_cleaner.py`), Splitwise settlement deduplication & minimum-transfer math (`splitwise_csv_migrator.py`), offline bank PDF text parsing + UK `DD/MM`/`CR` + CSV formula injection protection (`bank_pdf_to_csv_local.py`), and MCP JSON config validation.

---

## Disclaimer & License

These tools assist with local bookkeeping preparation and IRS Schedule C draft categorization; they do not constitute legal or tax advice. Always review final filings with a qualified CPA or tax professional.

Released under the [MIT License](LICENSE) — Copyright (c) 2026 `bianhai-111` / TallyCrisp.
