#!/usr/bin/env python3
"""
TallyCrisp Local Splitwise CSV Migrator & Minimum-Transfer Settler (MIT License).

100% offline, zero-dependency (Python 3 standard library only) utility to:
  1. Parse a Splitwise group CSV export (`Date, Description, Category, Cost, Currency, <Members...>`).
  2. Automatically separate real shared expenses from `Category = Payment` settle-up transfers
     (preventing double-counting when importing into Excel or TallyCrisp).
  3. Skip Splitwise's trailing `Total balance` summary row.
  4. Compute each member's net balance and the minimum number of settle-up transfers.
  5. Export a formula-safe normalized CSV ready for Excel or TallyCrisp Shared Ledgers.

Companion free web tools (zero signup, 0 bytes uploaded):
  - Free Quick Expense Splitter (No Daily Limit): https://tallycrisp.com/tools/quick-expense-splitter
  - Splitwise CSV Migration Guide: https://tallycrisp.com/guides/export-splitwise-csv-and-move-to-free-alternative
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import io
import json
from pathlib import Path
import re
import sys

TWO_PLACES = Decimal("0.01")
FORMULA_PREFIX_RX = re.compile(r"^[\s\u0000-\u001F]*[=+\-@\t\r]")


@dataclass(frozen=True)
class SplitwiseRow:
    date: str
    description: str
    category: str
    cost: Decimal
    currency: str
    is_settlement_payment: bool
    member_shares: dict[str, Decimal]


@dataclass(frozen=True)
class TransferPlan:
    payer: str
    payee: str
    amount: Decimal


@dataclass
class MigrationSummary:
    currency: str
    members: list[str]
    expenses: list[SplitwiseRow]
    settlements: list[SplitwiseRow]
    member_net_balances: dict[str, Decimal]
    transfers: list[TransferPlan]

    @property
    def total_real_spend(self) -> Decimal:
        return sum((r.cost for r in self.expenses), Decimal("0.00")).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )

    @property
    def total_settlements_skipped(self) -> Decimal:
        return sum((r.cost for r in self.settlements), Decimal("0.00")).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )


def neutralize_csv_cell(value: str) -> str:
    """Prevent Excel/Sheets CSV formula injection (=, +, -, @ with optional leading whitespace)."""
    if FORMULA_PREFIX_RX.match(value):
        return f"'{value}"
    return value


def _parse_decimal(raw: str) -> Decimal:
    cleaned = (raw or "").strip().replace(",", "").replace("$", "").replace("£", "").replace("€", "")
    if not cleaned:
        return Decimal("0.00")
    try:
        return Decimal(cleaned).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return Decimal("0.00")


def compute_min_transfers(balances: dict[str, Decimal]) -> list[TransferPlan]:
    """Compute minimum-transfer settle-up plan from exact net balances (cents precision)."""
    debtors: list[list[object]] = []
    creditors: list[list[object]] = []
    for name, bal in sorted(balances.items()):
        cents = int((bal * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if cents < 0:
            debtors.append([name, -cents])
        elif cents > 0:
            creditors.append([name, cents])

    debtors.sort(key=lambda x: (-int(x[1]), str(x[0])))
    creditors.sort(key=lambda x: (-int(x[1]), str(x[0])))

    plan: list[TransferPlan] = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        d_name, d_amt = str(debtors[i][0]), int(debtors[i][1])
        c_name, c_amt = str(creditors[j][0]), int(creditors[j][1])
        settled = min(d_amt, c_amt)
        if settled > 0:
            plan.append(
                TransferPlan(
                    payer=d_name,
                    payee=c_name,
                    amount=(Decimal(settled) / Decimal(100)).quantize(TWO_PLACES),
                )
            )
        debtors[i][1] = d_amt - settled
        creditors[j][1] = c_amt - settled
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return plan


def parse_splitwise_csv_text(csv_text: str) -> MigrationSummary:
    """Parse a Splitwise group CSV export into real expenses, skipped settlements, and balances."""
    reader = csv.reader(io.StringIO(csv_text.lstrip("\ufeff")))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise ValueError("CSV file is empty.")

    headers = [h.strip() for h in rows[0]]
    lower_headers = [h.lower() for h in headers]
    required = {"date", "description", "category", "cost"}
    if not required.issubset(set(lower_headers)):
        raise ValueError(
            "Not a standard Splitwise CSV export (expected Date, Description, Category, Cost headers)."
        )

    idx_date = lower_headers.index("date")
    idx_desc = lower_headers.index("description")
    idx_cat = lower_headers.index("category")
    idx_cost = lower_headers.index("cost")
    idx_cur = lower_headers.index("currency") if "currency" in lower_headers else -1

    fixed_indices = {idx_date, idx_desc, idx_cat, idx_cost}
    if idx_cur >= 0:
        fixed_indices.add(idx_cur)
    member_cols = [(i, headers[i]) for i in range(len(headers)) if i not in fixed_indices and headers[i]]
    members = [name for _, name in member_cols]

    expenses: list[SplitwiseRow] = []
    settlements: list[SplitwiseRow] = []
    net_balances: dict[str, Decimal] = {m: Decimal("0.00") for m in members}
    detected_currency = "USD"

    for raw in rows[1:]:
        if len(raw) <= idx_cost:
            continue
        date_val = raw[idx_date].strip()
        desc_val = raw[idx_desc].strip()
        cat_val = raw[idx_cat].strip()

        # Skip Splitwise footer summary rows ("Total balance" or empty date)
        if not date_val or desc_val.lower().startswith("total balance"):
            continue

        cost_val = abs(_parse_decimal(raw[idx_cost]))
        cur_val = raw[idx_cur].strip().upper() if (idx_cur >= 0 and idx_cur < len(raw) and raw[idx_cur].strip()) else detected_currency
        if cur_val:
            detected_currency = cur_val

        shares: dict[str, Decimal] = {}
        for col_i, member_name in member_cols:
            val = _parse_decimal(raw[col_i]) if col_i < len(raw) else Decimal("0.00")
            shares[member_name] = val
            net_balances[member_name] = (net_balances[member_name] + val).quantize(TWO_PLACES)

        is_payment = cat_val.lower() == "payment" or bool(
            re.search(r"\bpaid\b", desc_val, re.I) and cat_val.lower() in ("payment", "settlement", "")
        )
        item = SplitwiseRow(
            date=date_val,
            description=desc_val,
            category=cat_val or "General",
            cost=cost_val,
            currency=cur_val,
            is_settlement_payment=is_payment,
            member_shares=shares,
        )
        if is_payment:
            settlements.append(item)
        else:
            expenses.append(item)

    transfers = compute_min_transfers(net_balances)
    return MigrationSummary(
        currency=detected_currency,
        members=members,
        expenses=expenses,
        settlements=settlements,
        member_net_balances=net_balances,
        transfers=transfers,
    )


def write_normalized_csv(summary: MigrationSummary, out_path: Path, include_settlements: bool = False) -> None:
    rows_to_write = list(summary.expenses) + (list(summary.settlements) if include_settlements else [])
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Date", "Description", "Category", "Amount", "Currency", "Note"])
        for r in rows_to_write:
            payers = [f"{m} ({v:+})" for m, v in r.member_shares.items() if v != Decimal("0.00")]
            note = " | ".join(payers)
            signed = f"-{r.cost:.2f}" if not r.is_settlement_payment else f"{r.cost:.2f}"
            writer.writerow(
                [
                    neutralize_csv_cell(r.date),
                    neutralize_csv_cell(r.description),
                    neutralize_csv_cell(r.category),
                    signed,
                    r.currency,
                    neutralize_csv_cell(note),
                ]
            )


def render_markdown(summary: MigrationSummary) -> str:
    lines = [
        "# Splitwise CSV Migration Summary",
        "",
        f"- **Currency:** `{summary.currency}`",
        f"- **Real Shared Expenses Kept:** `{len(summary.expenses)}` rows (**{summary.currency} {summary.total_real_spend:.2f}**)",
        f"- **Settlement `Payment` Rows Skipped (Anti-Double-Count):** `{len(summary.settlements)}` rows (**{summary.currency} {summary.total_settlements_skipped:.2f}**)",
        "",
        "## Member Net Balances",
        "",
        "| Member | Net Balance |",
        "| :--- | ---: |",
    ]
    for m, bal in summary.member_net_balances.items():
        lines.append(f"| {m} | {bal:+.2f} {summary.currency} |")

    lines.extend(["", "## Minimum Transfers to Settle Up", ""])
    if not summary.transfers:
        lines.append("- Everyone is settled up (`0.00`).")
    else:
        for t in summary.transfers:
            lines.append(f"- **{t.payer}** pays **{t.payee}** `{t.amount:.2f} {summary.currency}`")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Parse a Splitwise group CSV export locally, strip settlement double-counting, and export clean CSV."
    )
    parser.add_argument("input_csv", type=Path, help="Path to exported Splitwise CSV file")
    parser.add_argument("--out-csv", type=Path, help="Output normalized CSV path (ready for Excel or TallyCrisp)")
    parser.add_argument("--out-md", type=Path, help="Optional Markdown migration summary path")
    parser.add_argument("--include-settlements", action="store_true", help="Include Category=Payment rows in output CSV")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON summary to stdout")
    args = parser.parse_args(argv)

    summary = parse_splitwise_csv_text(args.input_csv.read_text(encoding="utf-8-sig"))
    if args.out_csv:
        write_normalized_csv(summary, args.out_csv, include_settlements=args.include_settlements)
    if args.out_md:
        args.out_md.write_text(render_markdown(summary), encoding="utf-8")

    if args.as_json:
        print(
            json.dumps(
                {
                    "currency": summary.currency,
                    "members": summary.members,
                    "expense_count": len(summary.expenses),
                    "settlements_skipped": len(summary.settlements),
                    "total_real_spend": str(summary.total_real_spend),
                    "member_net_balances": {k: str(v) for k, v in summary.member_net_balances.items()},
                    "transfers": [
                        {"payer": t.payer, "payee": t.payee, "amount": str(t.amount)}
                        for t in summary.transfers
                    ],
                },
                indent=2,
            )
        )
    else:
        print(render_markdown(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
