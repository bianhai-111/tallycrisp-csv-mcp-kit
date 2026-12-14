# ChatGPT, Claude, Grok & Gemini Voice Bookkeeping Prompts (TallyCrisp Remote MCP)

Log expenses, income, and job receipts hands-free right from your truck, coffee shop, or desk using **TallyCrisp's Remote MCP Server** (`https://tallycrisp.com/api/mcp/oauth`).

- **Setup Guide & Instant Trial:** [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)
- **OAuth 2.1 + PKCE Remote MCP Endpoint:** `https://tallycrisp.com/api/mcp/oauth`
- **Glama Security & Quality Rating:** Grade A (`https://glama.ai/mcp/connectors/com.tallycrisp/tally-crisp-mcp`)
- **Pricing & Data Rights:** **15-day unlimited zero-signup free trial** -> **$39 one-time lifetime unlock** (14-day refund guarantee, no recurring SaaS subscription). **Zero data lock-in**: even after the trial ends without paying, your full history remains readable and 100% free to export forever to `.xlsx` (live Excel formulas), `.doc`, `.csv`, `.pdf`, or `.json`.

---

## 1. Quick Connection Overview

1. Open **ChatGPT (Developer / MCP Connectors)**, **Claude (Settings -> Connectors)**, **Cursor**, or **Windsurf**.
2. Add Remote MCP Server URL:
   ```text
   https://tallycrisp.com/api/mcp/oauth
   ```
3. Complete the 1-click OAuth prompt (or paste an instant 15-day zero-signup Guest MCP key from [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)).
4. Start talking! TallyCrisp exposes **18 autonomous bookkeeping & CFO tools** (plus 4 built-in CFO prompts and 4 interactive MCP App UI cards):
   - Core: `list_ledgers`, `add_transaction`, `add_transactions_batch`, `update_transaction`, `delete_transaction`, `restore_transaction`, `search_transactions`
   - Organization: `create_ledger`, `set_monthly_budget`, `manage_categories`, `bulk_recategorize`
   - CFO Analytics & CSV: `get_period_summary`, `get_cashflow_trends`, `audit_spending_and_leaks`, `get_tax_deduction_report`, `import_bank_csv`, `export_ledger_summary`, `get_shared_audit_log`.

---

## 2. Copy-Paste & Speak-Aloud Voice Prompts by Trade

### Handyman / Plumber / HVAC / Local Trades
- **Single Supply Run:**
  > *"Log $84.20 at Ferguson Supply for copper fittings in my Handyman ledger under Supplies & Materials, note: Job #204 water heater."*
- **Batch Truck-Cab Entry (Multiple Receipts at Once):**
  > *"Add three expenses to my Handyman ledger for today: $142.85 at Home Depot for drywall and screws, $64.50 at Shell for truck fuel, and $45 at Austin Transfer Station for dump fee."*
- **Client Payment Received:**
  > *"Record $850 income from Sarah Miller via Zelle for Job #204 in my Handyman ledger."*
- **End-of-Week Check:**
  > *"What is my net profit and total Supplies & Materials spend in my Handyman ledger for this month?"*

### 1099 Freelancer & Solo Studio
- **SaaS / Hosting Receipt:**
  > *"Log $20 to Anthropic for Claude Pro under Software & Cloud in my Freelance ledger."*
- **Client Retainer:**
  > *"Add $3,200 income from Acme Design Co for April retainer in my Freelance ledger."*
- **Tax-Prep Audit:**
  > *"Search my Freelance ledger for all Travel and Client Meals expenses this quarter and summarize total deductible amounts."*

### Small Cafe / Bakery / Food Truck
- **Morning Supplier Invoice:**
  > *"Log $418.60 at Restaurant Depot for dairy and espresso cups in my Cafe ledger under Food & Beverage COGS."*
- **Daily Register Close:**
  > *"Record $1,645.20 Square daily register sales in my Cafe ledger for today."*
- **Food Cost Check:**
  > *"Give me a month-to-date summary of my Cafe ledger showing gross sales versus Food & Beverage COGS."*

### Personal & Household Budget (Isolated Ledger)
- **Zero Mixing With Business:**
  > *"Switch to my Personal ledger and log $92.40 at Trader Joe's for groceries."*
- **Quick Monthly Spend Check:**
  > *"How much have I spent on Dining & Coffee in my Personal ledger so far this month?"*

---

## 3. Recommended System Instruction (Optional)

If you use a Custom GPT or Claude Project for bookkeeping, add this 4-line instruction:

```text
You are my bookkeeping assistant connected to TallyCrisp via Remote MCP (https://tallycrisp.com/api/mcp/oauth).
1. Always call list_ledgers first if you are unsure which isolated ledger (Handyman, Freelance, Cafe, Personal) to write to.
2. Never mix personal groceries into business ledgers.
3. For multiple spoken receipts, use add_transactions_batch in one call and confirm dates, amounts, and categories back to me concisely.
```
