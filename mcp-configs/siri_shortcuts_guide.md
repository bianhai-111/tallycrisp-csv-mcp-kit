# iOS Siri Shortcuts & Back-Tap Voice Expense Logging Guide

Hands-free 3-second expense capture on iPhone (even while wearing work gloves or walking out of Home Depot) using **Apple Shortcuts + TallyCrisp Remote MCP**.

- **Official MCP Docs & 15-Day Zero-Signup Guest Key:** [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp)
- **OAuth 2.1 Endpoint (for ChatGPT / Claude / Cursor):** `https://tallycrisp.com/api/mcp/oauth`
- **Direct Streamable HTTP JSON-RPC Endpoint (for Shortcuts / curl / n8n):** `https://tallycrisp.com/api/mcp`
- **Pricing & Ownership:** **15-day unlimited zero-signup free trial** -> **$39 one-time lifetime unlock** (no monthly fee, 14-day money-back guarantee, **zero data lock-in** — export live `.xlsx`, `.doc`, `.csv`, `.pdf`, or `.json` free forever).

---

## Option A (Fastest · 60 Seconds): Siri -> ChatGPT or Claude Voice + OAuth MCP

If you already connected TallyCrisp (`https://tallycrisp.com/api/mcp/oauth`) inside the **ChatGPT** or **Claude** iOS app:

1. Open the Apple **Shortcuts** app -> tap **+** -> name it **`Log Expense`**.
2. Add action: **Start Voice Conversation** (ChatGPT) or **Ask Claude**.
3. Go to iPhone **Settings -> Accessibility -> Touch -> Back Tap -> Double Tap** -> select **`Log Expense`**.
4. Double-tap the back of your iPhone and say:
   > *"Log $64.50 at Shell for truck fuel in my Handyman ledger."*

---

## Option B (Direct JSON-RPC · Zero AI App Needed): Apple Shortcut -> TallyCrisp Remote MCP

Call TallyCrisp's MCP Streamable HTTP endpoint directly from Apple Shortcuts using a personal or **15-day zero-signup Guest MCP key** generated at [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp).

### Step 1: Generate Your MCP Token
1. Visit [https://tallycrisp.com/mcp](https://tallycrisp.com/mcp).
2. Tap **Create 15-Day Free Guest Key** (no email or credit card required) or copy your signed-in token (`tcmcp_...`).

### Step 2: Build the Shortcut Actions
1. **Ask for Input** (Number) -> Prompt: `Amount ($)?` -> save as `Amount`.
2. **Ask for Input** (Text) -> Prompt: `Vendor & note?` -> save as `Vendor`.
3. **Choose from Menu** -> `Supplies & Materials`, `Car, Truck & Fuel`, `Tools & Equipment`, `Business Meals (50%)` -> save choice as `Category`.
4. **Get Contents of URL**:
   - **URL:** `https://tallycrisp.com/api/mcp`
   - **Method:** `POST`
   - **Headers:**
     - `Content-Type`: `application/json`
     - `Authorization`: `Bearer tcmcp_YOUR_TOKEN_HERE`
   - **Request Body:** `File` / raw JSON template:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "add_transaction",
    "arguments": {
      "type": "expense",
      "amount": 84.20,
      "description": "Ferguson Supply - copper fittings",
      "category": "Supplies & Materials"
    }
  }
}
```

5. **Show Notification** -> `"Logged $[Amount] at [Vendor] to TallyCrisp"`.

### Step 3: Verify via `curl` From Terminal First (Optional)

```bash
curl -sS https://tallycrisp.com/api/mcp \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer tcmcp_YOUR_TOKEN_HERE" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {}
  }'
```

When your 15-day trial finishes, you can unlock unlimited isolated ledgers & all 13 industry templates for **$39 once**, or export every single transaction free to Excel (`.xlsx`) / CSV with **zero data lock-in**.
