#!/usr/bin/env python3
"""
TallyCrisp Local Bank CSV -> IRS Schedule C Cleaner & Categorizer.

100% local, zero-dependency (Python standard library only) bank statement CSV parser.
Never asks for Plaid credentials or bank passwords.

Features:
- Auto-detects Chase (Checking & Credit Card), Bank of America (Checking & Credit Card,
  including multi-line summary preambles), American Express (with automatic positive-charge
  sign inversion), Wells Fargo (including headerless 5-column exports), and Generic CSVs
  (single Amount or split Debit/Credit columns).
- Deterministic sign normalization (expenses negative, income positive) with explicit
  --flip-signs override for custom statement formats.
- Duplicate transaction detection (DUP flagging & deduplication) for overlapping exports.
- Industry-aware IRS Form 1040 Schedule C rule mapping (handyman, freelance, cafe, personal),
  including 50% deductible business meals tracking and non-taxable credit card payment /
  internal transfer exclusion.
- Exports clean TallyCrisp-ready CSV and a structured Schedule C Markdown summary table.

License: MIT (Copyright 2026 bianhai-111 / TallyCrisp)
Homepage: https://tallycrisp.com
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import io
import json
from pathlib import Path
import re
import sys
from typing import Iterable, Sequence

SUPPORTED_BANKS = ("auto", "chase", "bofa", "amex", "wells_fargo", "generic")
SUPPORTED_PROFILES = ("handyman", "freelance", "personal", "cafe")

DATE_FORMATS = (
    "%m/%d/%Y",
    "%Y-%m-%d",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%d %b %Y",
)

TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class CategoryRule:
    """Keyword/regex rule mapping transaction descriptions to a Schedule C category."""

    category: str
    schedule_c_line: str
    pattern: re.Pattern[str]
    deductible_rate: Decimal = Decimal("1.0")
    tx_type_hint: str = "expense"  # "expense" | "income" | "transfer"


@dataclass(frozen=True)
class Transaction:
    """Normalized bank transaction."""

    date: str  # ISO YYYY-MM-DD
    description: str
    amount: Decimal  # Always non-negative absolute amount
    signed_amount: Decimal  # Negative for outflow/expense, positive for inflow/income
    tx_type: str  # "expense" | "income" | "transfer"
    category: str
    schedule_c_line: str
    deductible_amount: Decimal
    bank: str
    raw_category: str = ""
    is_duplicate: bool = False
    dup_key: str = ""
    row_number: int = 0


@dataclass
class CleanResult:
    """Complete output of parsing, normalizing, deduplicating, and categorizing a bank CSV."""

    bank_detected: str
    profile: str
    sign_flipped: bool
    total_rows_parsed: int
    transactions: list[Transaction]
    duplicates: list[Transaction]

    @property
    def total_income(self) -> Decimal:
        return sum(
            (tx.amount for tx in self.transactions if tx.tx_type == "income"),
            Decimal("0.00"),
        ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @property
    def total_expenses(self) -> Decimal:
        return sum(
            (tx.amount for tx in self.transactions if tx.tx_type == "expense"),
            Decimal("0.00"),
        ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @property
    def total_deductible(self) -> Decimal:
        return sum(
            (tx.deductible_amount for tx in self.transactions if tx.tx_type == "expense"),
            Decimal("0.00"),
        ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @property
    def total_transfers(self) -> Decimal:
        return sum(
            (tx.amount for tx in self.transactions if tx.tx_type == "transfer"),
            Decimal("0.00"),
        ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @property
    def net_profit(self) -> Decimal:
        return (self.total_income - self.total_expenses).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )

    def schedule_c_summary(self) -> list[dict[str, str | int]]:
        """Group active (non-duplicate) expense transactions by Schedule C line & category."""
        buckets: dict[tuple[str, str], dict[str, object]] = {}
        for tx in self.transactions:
            if tx.tx_type != "expense":
                continue
            key = (tx.schedule_c_line, tx.category)
            if key not in buckets:
                buckets[key] = {
                    "schedule_c_line": tx.schedule_c_line,
                    "category": tx.category,
                    "count": 0,
                    "gross_amount": Decimal("0.00"),
                    "deductible_amount": Decimal("0.00"),
                }
            bucket = buckets[key]
            bucket["count"] = int(bucket["count"]) + 1
            bucket["gross_amount"] = Decimal(bucket["gross_amount"]) + tx.amount
            bucket["deductible_amount"] = (
                Decimal(bucket["deductible_amount"]) + tx.deductible_amount
            )

        sorted_rows = sorted(
            buckets.values(),
            key=lambda item: (-Decimal(item["gross_amount"]), str(item["category"])),
        )
        return [
            {
                "schedule_c_line": str(row["schedule_c_line"]),
                "category": str(row["category"]),
                "count": int(row["count"]),
                "gross_amount": f"{Decimal(row['gross_amount']).quantize(TWO_PLACES, rounding=ROUND_HALF_UP):.2f}",
                "deductible_amount": f"{Decimal(row['deductible_amount']).quantize(TWO_PLACES, rounding=ROUND_HALF_UP):.2f}",
            }
            for row in sorted_rows
        ]


def _compile_rules(
    entries: Sequence[tuple[str, str, str, str, str]],
) -> tuple[CategoryRule, ...]:
    return tuple(
        CategoryRule(
            category=cat,
            schedule_c_line=line,
            pattern=re.compile(regex, re.IGNORECASE),
            deductible_rate=Decimal(rate),
            tx_type_hint=tx_hint,
        )
        for cat, line, regex, rate, tx_hint in entries
    )


TRANSFER_PATTERNS = re.compile(
    r"\b("
    r"autopay|payment thank you|automatic payment|online payment|"
    r"credit crd epay|amex epayment|cardmember serv|internal transfer|"
    r"online transfer|transfer to sav|transfer from sav|transfer to chk|"
    r"transfer from chk|chase card services|citi autopay|bofa card pmt"
    r")\b",
    re.IGNORECASE,
)

INCOME_HINT_PATTERNS = re.compile(
    r"\b("
    r"zelle payment from|venmo cashout|stripe transfer|square deposit|"
    r"toast deposit|clover settlement|ach credit|direct dep|payroll|"
    r"client payment|invoice|retainer|mobile check deposit|check deposit|"
    r"wise transfer|deel inc|paypal transfer|doordash payout|ubereats payout"
    r")\b",
    re.IGNORECASE,
)

PROFILE_RULES: dict[str, tuple[CategoryRule, ...]] = {
    "handyman": _compile_rules(
        [
            (
                "Supplies & Materials",
                "Schedule C - Line 22 (Supplies)",
                r"home depot|lowe'?s|ace hardware|ferguson|menards|harbor freight|"
                r"sherwin[\s-]?williams|fastenal|supplyhouse|tractor supply|true value|"
                r"84 lumber|builders first|floor & decor|grainger",
                "1.0",
                "expense",
            ),
            (
                "Tools & Equipment",
                "Schedule C - Line 22 / Sec 179 (Tools)",
                r"milwaukee tool|dewalt|makita|northern tool|acme tools|hilti|"
                r"snap-?on|sunbelt rentals|united rentals",
                "1.0",
                "expense",
            ),
            (
                "Car, Truck & Fuel",
                "Schedule C - Line 9 (Car and truck expenses)",
                r"\b(shell|chevron|exxon|mobil|bp|sunoco|valero|circle k|pilot|loves|"
                r"quiktrip|wawa|autozone|o'?reilly|advance auto|napa auto|jiffy lube|"
                r"discount tire|ez[\s-]?pass|toll)\b",
                "1.0",
                "expense",
            ),
            (
                "Business Insurance",
                "Schedule C - Line 15 (Insurance)",
                r"next insurance|hiscox|thimble|biberk|progressive comm|"
                r"state farm comm|hartford|simply business|liability ins",
                "1.0",
                "expense",
            ),
            (
                "Advertising & Leads",
                "Schedule C - Line 8 (Advertising)",
                r"thumbtack|angi\b|homeadvisor|yelp|google ads|meta ads|"
                r"facebook ads|vistaprint|nextdoor|yard sign",
                "1.0",
                "expense",
            ),
            (
                "Contract Labor",
                "Schedule C - Line 11 (Contract labor)",
                r"subcontractor|helper pay|day labor|crew pay|1099 labor",
                "1.0",
                "expense",
            ),
            (
                "Software & Phone",
                "Schedule C - Line 18 (Office expense)",
                r"tallycrisp|quickbooks|jobber|housecall pro|joist|google workspace|"
                r"verizon|at&t|t-mobile|adobe|dropbox|docusign|intuit",
                "1.0",
                "expense",
            ),
            (
                "Dump & Disposal Fees",
                "Schedule C - Line 27a (Other expenses)",
                r"landfill|transfer station|waste management|republic services|dump fee",
                "1.0",
                "expense",
            ),
            (
                "Business Meals (50%)",
                "Schedule C - Line 24b (Meals - 50% limit)",
                r"starbucks|dunkin|subway|chipotle|panera|diner|lunch|cafe|coffee",
                "0.5",
                "expense",
            ),
        ]
    ),
    "freelance": _compile_rules(
        [
            (
                "Software & Cloud Hosting",
                "Schedule C - Line 18 (Office expense)",
                r"tallycrisp|github|figma|vercel|cloudflare|amazon web services|\baws\b|"
                r"openai|anthropic|claude|cursor|notion|linear|slack|zoom|adobe|"
                r"google workspace|microsoft 365|1password|loom|webflow|framer",
                "1.0",
                "expense",
            ),
            (
                "Domains & Marketing",
                "Schedule C - Line 8 (Advertising)",
                r"namecheap|porkbun|godaddy|mailchimp|convertkit|kit\.com|beehiiv|"
                r"linkedin ads|google ads|x corp|buffer|typefully",
                "1.0",
                "expense",
            ),
            (
                "Equipment & Office Supplies",
                "Schedule C - Line 22 (Supplies)",
                r"apple store|apple\.com|b&h photo|best buy|staples|office depot|"
                r"logitech|keychron|amazon mktp|amzn mktp|ikea",
                "1.0",
                "expense",
            ),
            (
                "Business Travel",
                "Schedule C - Line 24a (Travel)",
                r"delta air|united air|american air|southwest air|amtrak|uber\b|"
                r"lyft\b|airbnb|marriott|hilton|hyatt|hertz|enterprise rent",
                "1.0",
                "expense",
            ),
            (
                "Client Meals (50%)",
                "Schedule C - Line 24b (Meals - 50% limit)",
                r"starbucks|blue bottle|sweetgreen|chipotle|restaurant|bistro|"
                r"cafe|coffee|steakhouse|sushi",
                "0.5",
                "expense",
            ),
            (
                "Legal & Accounting",
                "Schedule C - Line 17 (Legal and professional)",
                r"\bcpa\b|accounting|tax prep|legalzoom|stripe atlas|registered agent|"
                r"northwest reg|attorney|law office",
                "1.0",
                "expense",
            ),
            (
                "Coworking & Internet",
                "Schedule C - Line 25 (Utilities)",
                r"wework|regus|industrious|comcast|xfinity|verizon fios|starlink|at&t fiber",
                "1.0",
                "expense",
            ),
        ]
    ),
    "cafe": _compile_rules(
        [
            (
                "Food & Beverage COGS",
                "Schedule C - Part III (Cost of Goods Sold)",
                r"sysco|us foods|restaurant depot|costco business|chef'?s warehouse|"
                r"coffee roaster|dairy|oatly|bakery supply|produce|whole foods|"
                r"freshdirect|baldor|gordon food",
                "1.0",
                "expense",
            ),
            (
                "Packaging & Disposables",
                "Schedule C - Line 22 (Supplies)",
                r"webstaurant|uline|eco-products|cup supply|napkin|paper supply|box supply",
                "1.0",
                "expense",
            ),
            (
                "Commercial Rent",
                "Schedule C - Line 20b (Rent - business property)",
                r"commercial lease|property mgmt|landlord|retail rent|suite rent|rent payment",
                "1.0",
                "expense",
            ),
            (
                "Utilities & Internet",
                "Schedule C - Line 25 (Utilities)",
                r"con ed|pg&e|national grid|duke energy|water dept|municipal water|"
                r"comcast business|spectrum business|gas & electric",
                "1.0",
                "expense",
            ),
            (
                "POS & Merchant Fees",
                "Schedule C - Line 27a (Merchant & POS fees)",
                r"toast pos|square fee|clover fee|stripe fee|merchant fee|tallycrisp",
                "1.0",
                "expense",
            ),
            (
                "Equipment Repairs & Maintenance",
                "Schedule C - Line 21 (Repairs and maintenance)",
                r"espresso tech|la marzocco|refrigeration|hvac repair|pest control|"
                r"ecolab|hood cleaning|grease trap|linen service|cintas",
                "1.0",
                "expense",
            ),
            (
                "Business Insurance",
                "Schedule C - Line 15 (Insurance)",
                r"insurance|workers comp|hiscox|hartford|next insurance",
                "1.0",
                "expense",
            ),
        ]
    ),
    "personal": _compile_rules(
        [
            (
                "Groceries",
                "Personal - Groceries (Non-Deductible)",
                r"trader joe|whole foods|kroger|safeway|aldi|publix|wegmans|costco|"
                r"sprouts|heb\b|target grocery|walmart supercenter",
                "0.0",
                "expense",
            ),
            (
                "Dining & Coffee",
                "Personal - Dining (Non-Deductible)",
                r"starbucks|chipotle|doordash|ubereats|grubhub|pizza|restaurant|"
                r"cafe|coffee|bakery|sweetgreen|mcdonald",
                "0.0",
                "expense",
            ),
            (
                "Housing & Utilities",
                "Personal - Housing (Non-Deductible)",
                r"rent|mortgage|hoa\b|con ed|pg&e|electric|water bill|xfinity|verizon fios",
                "0.0",
                "expense",
            ),
            (
                "Transport & Auto",
                "Personal - Transport (Non-Deductible)",
                r"shell|chevron|exxon|uber\b|lyft\b|mta\b|metro|geico|progressive|parking",
                "0.0",
                "expense",
            ),
            (
                "Subscriptions & Media",
                "Personal - Subscriptions (Non-Deductible)",
                r"netflix|spotify|hulu|disney\+|youtube premium|apple\.com/bill|"
                r"amazon prime|icloud|nytimes|tallycrisp",
                "0.0",
                "expense",
            ),
            (
                "Healthcare & Pharmacy",
                "Personal - Healthcare (Non-Deductible)",
                r"\bcvs\b|walgreens|rite aid|pharmacy|dental|clinic|hospital|quest diag",
                "0.0",
                "expense",
            ),
        ]
    ),
}


def normalize_description(text: str) -> str:
    """Collapse repeated whitespace and trim bank noise for reliable matching & DUP keys."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    return cleaned


def parse_date(raw: str) -> str:
    """Parse common US bank date formats into ISO-8601 YYYY-MM-DD."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("Empty date value")
    # Strip trailing time component if present (e.g. "2026-03-04 14:22:00")
    value_no_time = value.split(" ")[0] if re.match(r"^\d{2,4}[-/]\d{1,2}[-/]\d{2,4}\s+", value) else value
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value_no_time, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {raw!r}")


def parse_amount(raw: str) -> Decimal:
    """Parse currency strings like '$1,234.50', '-$84.20', or '(45.00)' into Decimal."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("Empty amount value")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    text = text.replace("$", "").replace(",", "").replace(" ", "")
    if text.startswith("+"):
        text = text[1:]
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid currency amount: {raw!r}") from exc
    if negative:
        value = -abs(value)
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _looks_like_date(value: str) -> bool:
    try:
        parse_date(value)
        return True
    except ValueError:
        return False


def _looks_like_amount(value: str) -> bool:
    try:
        parse_amount(value)
        return True
    except ValueError:
        return False


def _is_wells_fargo_headerless(rows: Sequence[Sequence[str]]) -> bool:
    """Detect Wells Fargo's classic 5-column headerless CSV format."""
    for row in rows:
        if not any(cell.strip() for cell in row):
            continue
        if len(row) == 5 and _looks_like_date(row[0]) and _looks_like_amount(row[1]):
            return True
        return False
    return False


def _find_header_row_index(rows: Sequence[Sequence[str]]) -> int:
    """Locate the true CSV header row (skipping Bank of America summary preambles)."""
    for idx, row in enumerate(rows[:15]):
        normalized = [cell.strip().lower() for cell in row]
        if not any(normalized):
            continue
        has_date = any("date" in col for col in normalized)
        has_amount_or_dc = any(
            col in ("amount", "debit", "credit", "withdrawals", "deposits", "value")
            or "amount" in col
            for col in normalized
        )
        has_desc = any(
            any(tok in col for tok in ("description", "payee", "merchant", "memo", "name", "details"))
            for col in normalized
        )
        if has_date and (has_amount_or_dc or has_desc):
            return idx
    return 0


def detect_bank_format(rows: Sequence[Sequence[str]]) -> tuple[str, int]:
    """Return (bank_id, header_row_index). header_row_index = -1 for headerless Wells Fargo."""
    if _is_wells_fargo_headerless(rows):
        return "wells_fargo", -1

    header_idx = _find_header_row_index(rows)
    header = [cell.strip().lower() for cell in rows[header_idx]]
    header_set = set(header)

    # Chase Checking: Details, Posting Date, Description, Amount, Type, Balance, Check or Slip #
    # Chase Card: Transaction Date, Post Date, Description, Category, Type, Amount, Memo
    if {"details", "posting date", "description", "amount"}.issubset(header_set):
        return "chase", header_idx
    if {"transaction date", "post date", "description", "amount"}.issubset(header_set):
        return "chase", header_idx

    # Bank of America Checking: Date, Description, Amount, Running Bal.
    # Bank of America Card: Posted Date, Reference Number, Payee, Address, Amount
    if {"date", "description", "amount", "running bal."}.issubset(header_set):
        return "bofa", header_idx
    if {"posted date", "reference number", "payee", "amount"}.issubset(header_set):
        return "bofa", header_idx

    # American Express: Date, Description, Amount (+ optional Card Member / Account # / Extended Details)
    if {"date", "description", "card member", "amount"}.issubset(header_set):
        return "amex", header_idx
    if header == ["date", "description", "amount"]:
        return "amex", header_idx
    if {"date", "description", "extended details", "amount"}.issubset(header_set):
        return "amex", header_idx

    # Wells Fargo with headers (some business/card exports)
    if len(header) >= 5 and header[0] == "date" and header[1] == "amount" and header[4] == "description":
        return "wells_fargo", header_idx

    return "generic", header_idx


def _pick_column(header_map: dict[str, int], candidates: Sequence[str]) -> int | None:
    for name in candidates:
        if name in header_map:
            return header_map[name]
    for col_name, idx in header_map.items():
        for name in candidates:
            if name in col_name:
                return idx
    return None


def categorize_transaction(
    description: str,
    signed_amount: Decimal,
    profile: str,
    raw_type: str = "",
) -> tuple[str, str, str, Decimal]:
    """
    Classify a normalized transaction into (tx_type, category, schedule_c_line, deductible_amount).
    """
    if profile not in PROFILE_RULES:
        raise ValueError(f"Unsupported profile {profile!r}. Choose from: {', '.join(SUPPORTED_PROFILES)}")

    abs_amount = abs(signed_amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    combined_text = f"{description} {raw_type}".strip()

    # 1. Detect internal transfers & credit card autopayments first
    if TRANSFER_PATTERNS.search(combined_text):
        return (
            "transfer",
            "Transfer / Credit Card Payment",
            "Non-Taxable Transfer (Excluded from Schedule C)",
            Decimal("0.00"),
        )

    # 2. Inflows (positive signed_amount)
    if signed_amount > 0:
        if profile == "personal":
            return ("income", "Personal Income / Refund", "Personal - Income", Decimal("0.00"))
        if re.search(r"\b(refund|return|credit|rebate|cashback)\b", combined_text, re.IGNORECASE):
            return (
                "income",
                "Vendor Refund / Rebate",
                "Schedule C - Returns/Refunds Offset",
                Decimal("0.00"),
            )
        return (
            "income",
            "Client Revenue / Sales",
            "Schedule C - Line 1 (Gross receipts or sales)",
            Decimal("0.00"),
        )

    # 3. Outflows (negative signed_amount): match profile rules
    for rule in PROFILE_RULES[profile]:
        if rule.pattern.search(description):
            deductible = (abs_amount * rule.deductible_rate).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            return ("expense", rule.category, rule.schedule_c_line, deductible)

    # 4. Fallback for unmatched expenses
    if profile == "personal":
        return (
            "expense",
            "Uncategorized Personal",
            "Personal - Uncategorized (Non-Deductible)",
            Decimal("0.00"),
        )
    return (
        "expense",
        "Uncategorized Business Expense",
        "Schedule C - Line 27a (Other expenses - review)",
        abs_amount,
    )


def clean_bank_csv_text(
    csv_text: str,
    *,
    bank: str = "auto",
    profile: str = "handyman",
    flip_signs: bool = False,
    keep_duplicates: bool = False,
) -> CleanResult:
    """
    Parse, normalize, deduplicate, and categorize raw bank CSV text in memory.
    """
    if bank not in SUPPORTED_BANKS:
        raise ValueError(f"Unsupported bank {bank!r}. Choose from: {', '.join(SUPPORTED_BANKS)}")
    if profile not in SUPPORTED_PROFILES:
        raise ValueError(f"Unsupported profile {profile!r}. Choose from: {', '.join(SUPPORTED_PROFILES)}")

    # Remove UTF-8 BOM if present
    cleaned_text = csv_text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned_text))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return CleanResult(
            bank_detected=bank if bank != "auto" else "generic",
            profile=profile,
            sign_flipped=flip_signs,
            total_rows_parsed=0,
            transactions=[],
            duplicates=[],
        )

    detected_bank, header_idx = detect_bank_format(rows)
    effective_bank = detected_bank if bank == "auto" else bank

    # Handle manual bank override when file is headerless Wells Fargo
    if effective_bank == "wells_fargo" and _is_wells_fargo_headerless(rows):
        header_idx = -1

    # Amex natively exports charges as positive numbers and credits as negative.
    # Flipping once converts Amex to canonical accounting sign (expenses < 0).
    # Passing flip_signs=True XORs with the native bank convention.
    effective_flip = (effective_bank == "amex") ^ bool(flip_signs)

    parsed_rows: list[tuple[int, str, str, Decimal, str, str]] = []

    if header_idx == -1:
        # Wells Fargo headerless: [date, amount, "*", "", description]
        for idx, row in enumerate(rows, start=1):
            if len(row) < 5:
                continue
            date_iso = parse_date(row[0])
            signed_amt = parse_amount(row[1])
            desc = normalize_description(row[4])
            parsed_rows.append((idx, date_iso, desc, signed_amt, "", ""))
    else:
        header = [cell.strip().lower() for cell in rows[header_idx]]
        header_map = {col: i for i, col in enumerate(header)}

        date_col = _pick_column(
            header_map,
            ("transaction date", "posting date", "posted date", "trans date", "date"),
        )
        desc_col = _pick_column(
            header_map,
            ("description", "payee", "merchant", "name", "memo", "details"),
        )
        amt_col = _pick_column(header_map, ("amount", "value", "total"))
        debit_col = _pick_column(header_map, ("debit", "withdrawal", "withdrawals", "outflow"))
        credit_col = _pick_column(header_map, ("credit", "deposit", "deposits", "inflow"))
        cat_col = _pick_column(header_map, ("category",))
        type_col = _pick_column(header_map, ("type", "details"))

        if date_col is None or desc_col is None or (amt_col is None and debit_col is None and credit_col is None):
            raise ValueError(
                f"Could not map required columns (date, description, amount/debit/credit) from header: {rows[header_idx]}"
            )

        for offset, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
            if len(row) <= max(date_col, desc_col):
                continue
            raw_date = row[date_col].strip()
            raw_desc = row[desc_col].strip()
            if not raw_date or not raw_desc:
                continue
            # Skip Bank of America "Beginning balance" summary line inside data table
            if "beginning balance" in raw_desc.lower():
                continue

            date_iso = parse_date(raw_date)
            desc = normalize_description(raw_desc)
            raw_cat = row[cat_col].strip() if cat_col is not None and cat_col < len(row) else ""
            raw_type = row[type_col].strip() if type_col is not None and type_col < len(row) else ""

            if amt_col is not None and amt_col < len(row) and row[amt_col].strip():
                signed_amt = parse_amount(row[amt_col])
            else:
                debit_str = row[debit_col].strip() if debit_col is not None and debit_col < len(row) else ""
                credit_str = row[credit_col].strip() if credit_col is not None and credit_col < len(row) else ""
                if debit_str and credit_str:
                    signed_amt = abs(parse_amount(credit_str)) - abs(parse_amount(debit_str))
                elif debit_str:
                    signed_amt = -abs(parse_amount(debit_str))
                elif credit_str:
                    signed_amt = abs(parse_amount(credit_str))
                else:
                    continue

            parsed_rows.append((offset, date_iso, desc, signed_amt, raw_cat, raw_type))

    seen_keys: set[str] = set()
    active_transactions: list[Transaction] = []
    duplicate_transactions: list[Transaction] = []

    for row_num, date_iso, desc, raw_signed_amt, raw_cat, raw_type in parsed_rows:
        signed_amt = (-raw_signed_amt if effective_flip else raw_signed_amt).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        abs_amt = abs(signed_amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        dup_key = f"{date_iso}|{desc.lower()}|{signed_amt:.2f}"
        is_dup = dup_key in seen_keys
        seen_keys.add(dup_key)

        tx_type, category, schedule_c_line, deductible_amt = categorize_transaction(
            desc, signed_amt, profile, raw_type=raw_type
        )

        tx = Transaction(
            date=date_iso,
            description=desc,
            amount=abs_amt,
            signed_amount=signed_amt,
            tx_type=tx_type,
            category=category,
            schedule_c_line=schedule_c_line,
            deductible_amount=deductible_amt,
            bank=effective_bank,
            raw_category=raw_cat,
            is_duplicate=is_dup,
            dup_key=dup_key,
            row_number=row_num,
        )

        if is_dup:
            duplicate_transactions.append(tx)
            if keep_duplicates:
                active_transactions.append(tx)
        else:
            active_transactions.append(tx)

    return CleanResult(
        bank_detected=effective_bank,
        profile=profile,
        sign_flipped=effective_flip,
        total_rows_parsed=len(parsed_rows),
        transactions=active_transactions,
        duplicates=duplicate_transactions,
    )


def clean_bank_csv_file(
    csv_path: str | Path,
    *,
    bank: str = "auto",
    profile: str = "handyman",
    flip_signs: bool = False,
    keep_duplicates: bool = False,
) -> CleanResult:
    """Read a local bank CSV file and return a CleanResult."""
    text = Path(csv_path).read_text(encoding="utf-8-sig")
    return clean_bank_csv_text(
        text,
        bank=bank,
        profile=profile,
        flip_signs=flip_signs,
        keep_duplicates=keep_duplicates,
    )


def export_clean_csv(result: CleanResult, output_path: str | Path) -> Path:
    """Write normalized, deduplicated transactions to a TallyCrisp-ready clean CSV."""
    path = Path(output_path)
    fieldnames = [
        "date",
        "description",
        "category",
        "schedule_c_line",
        "tx_type",
        "amount",
        "signed_amount",
        "deductible_amount",
        "bank",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for tx in result.transactions:
            writer.writerow(
                {
                    "date": tx.date,
                    "description": tx.description,
                    "category": tx.category,
                    "schedule_c_line": tx.schedule_c_line,
                    "tx_type": tx.tx_type,
                    "amount": f"{tx.amount:.2f}",
                    "signed_amount": f"{tx.signed_amount:.2f}",
                    "deductible_amount": f"{tx.deductible_amount:.2f}",
                    "bank": tx.bank,
                    "status": "DUP_KEPT" if tx.is_duplicate else "CLEAN",
                }
            )
    return path


def render_markdown_summary(result: CleanResult) -> str:
    """Generate an IRS Schedule C & Cashflow Markdown report."""
    lines = [
        f"# Local Bank CSV -> Schedule C Summary ({result.profile.title()} Profile)",
        "",
        f"- **Detected Bank Format:** `{result.bank_detected}`",
        f"- **Signs Inverted:** `{'Yes' if result.sign_flipped else 'No'}`",
        f"- **Rows Parsed:** `{result.total_rows_parsed}` | **Clean Active:** `{len(result.transactions)}` | **Duplicates Flagged (DUP):** `{len(result.duplicates)}`",
        "",
        "## Cashflow Overview",
        "",
        "| Metric | Amount (USD) |",
        "| :--- | ---: |",
        f"| Gross Income / Deposits | ${result.total_income:,.2f} |",
        f"| Total Expenses | ${result.total_expenses:,.2f} |",
        f"| Estimated Schedule C Deductible | ${result.total_deductible:,.2f} |",
        f"| Net Profit (Income - Expenses) | ${result.net_profit:,.2f} |",
        f"| Excluded Transfers / CC Payments | ${result.total_transfers:,.2f} |",
        "",
        "## Expense Breakdown by IRS Schedule C Line",
        "",
        "| Schedule C Line | Category | Txns | Gross (USD) | Est. Deductible (USD) |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]

    summary_rows = result.schedule_c_summary()
    if summary_rows:
        for row in summary_rows:
            lines.append(
                f"| {row['schedule_c_line']} | {row['category']} | {row['count']} | "
                f"${Decimal(str(row['gross_amount'])):,.2f} | ${Decimal(str(row['deductible_amount'])):,.2f} |"
            )
    else:
        lines.append("| *(None)* | No expenses detected | 0 | $0.00 | $0.00 |")

    if result.duplicates:
        lines.extend(
            [
                "",
                "## Flagged Duplicate Transactions (DUP)",
                "",
                "| Row | Date | Description | Signed Amount |",
                "| ---: | :--- | :--- | ---: |",
            ]
        )
        for dup in result.duplicates:
            lines.append(
                f"| {dup.row_number} | {dup.date} | {dup.description} | ${dup.signed_amount:,.2f} |"
            )

    lines.extend(
        [
            "",
            "> **Note:** Estimates are for bookkeeping preparation only and are not formal tax advice. "
            "Need an offline mobile PWA + AI voice MCP ledger to import this clean CSV? "
            "See [TallyCrisp](https://tallycrisp.com) (15-day zero-signup trial, $39 one-time).",
        ]
    )
    return "\n".join(lines) + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bank_csv_cleaner.py",
        description=(
            "100% local, zero-bank-password Bank CSV cleaner & IRS Schedule C categorizer "
            "(Chase, Bank of America, Amex, Wells Fargo, and generic CSVs)."
        ),
    )
    parser.add_argument("input_csv", help="Path to the raw bank statement CSV file.")
    parser.add_argument(
        "--bank",
        choices=SUPPORTED_BANKS,
        default="auto",
        help="Bank CSV format (default: auto-detect).",
    )
    parser.add_argument(
        "--profile",
        choices=SUPPORTED_PROFILES,
        default="handyman",
        help="Industry categorization rule profile (default: handyman).",
    )
    parser.add_argument(
        "--flip-signs",
        action="store_true",
        help="Invert positive/negative signs (XOR with native Amex auto-inversion).",
    )
    parser.add_argument(
        "--keep-duplicates",
        action="store_true",
        help="Keep flagged DUP rows in exported CSV instead of removing them.",
    )
    parser.add_argument(
        "--out-csv",
        help="Optional output path for the cleaned TallyCrisp-ready CSV file.",
    )
    parser.add_argument(
        "--out-md",
        help="Optional output path for the Markdown Schedule C summary report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="output_json",
        help="Print structured JSON output to stdout instead of Markdown.",
    )
    return parser


def _result_to_json(result: CleanResult) -> str:
    payload = {
        "bank_detected": result.bank_detected,
        "profile": result.profile,
        "sign_flipped": result.sign_flipped,
        "total_rows_parsed": result.total_rows_parsed,
        "clean_count": len(result.transactions),
        "duplicate_count": len(result.duplicates),
        "totals": {
            "income": f"{result.total_income:.2f}",
            "expenses": f"{result.total_expenses:.2f}",
            "deductible": f"{result.total_deductible:.2f}",
            "transfers": f"{result.total_transfers:.2f}",
            "net_profit": f"{result.net_profit:.2f}",
        },
        "schedule_c_summary": result.schedule_c_summary(),
        "transactions": [
            {
                **asdict(tx),
                "amount": f"{tx.amount:.2f}",
                "signed_amount": f"{tx.signed_amount:.2f}",
                "deductible_amount": f"{tx.deductible_amount:.2f}",
            }
            for tx in result.transactions
        ],
    }
    return json.dumps(payload, indent=2)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    result = clean_bank_csv_file(
        args.input_csv,
        bank=args.bank,
        profile=args.profile,
        flip_signs=args.flip_signs,
        keep_duplicates=args.keep_duplicates,
    )

    if args.out_csv:
        export_clean_csv(result, args.out_csv)

    markdown = render_markdown_summary(result)
    if args.out_md:
        Path(args.out_md).write_text(markdown, encoding="utf-8")

    if args.output_json:
        print(_result_to_json(result))
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
