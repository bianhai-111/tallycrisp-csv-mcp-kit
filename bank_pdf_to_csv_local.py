#!/usr/bin/env python3
"""
TallyCrisp 100% Offline Local Bank Statement PDF -> CSV Converter (MIT License).

Zero cloud uploads, zero Plaid passwords, zero paid PDF SaaS required.
Supports:
  - Digital text-based bank PDFs via local `pypdf` or `pdfplumber` or system `pdftotext`
    (or plain extracted `.txt` lines with zero third-party dependencies).
  - Chase, Bank of America, Amex, Wells Fargo, Capital One, Barclays & HSBC text layouts.
  - Checking section polarity detection ("Deposits & Additions" vs. "Withdrawals & Debits"),
    trailing `CR` credits, accounting parentheses `(45.00)`, and `--flip-signs` for Amex/cards.
  - US `MM/DD` and UK/AU/EU `DD/MM` date order selection.
  - Formula-safe CSV export ready for Microsoft Excel, Google Sheets, or TallyCrisp.

Prefer zero-install browser conversion (0 bytes uploaded via Mozilla PDF.js + ExcelJS)?
  -> https://tallycrisp.com/tools/bank-pdf-to-excel-converter
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

TWO_PLACES = Decimal("0.01")
FORMULA_PREFIX_RX = re.compile(r"^[\s\u0000-\u001F]*[=+\-@\t\r]")

DATE_PREFIX_RX = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\s+(?P<rest>.+)$"
)
AMOUNT_TOKEN_RX = re.compile(
    r"(?P<sign>[-+−])?\s*(?P<paren_open>\()?\s*[£$€]?\s*(?P<num>\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})\s*(?P<paren_close>\))?\s*(?P<cr>CR|DR)?$",
    re.IGNORECASE,
)

DEPOSIT_SECTION_RX = re.compile(
    r"\b(deposits?\s+and\s+additions?|credits?\s+and\s+deposits?|money\s+in|payments?\s+and\s+credits?)\b",
    re.IGNORECASE,
)
WITHDRAWAL_SECTION_RX = re.compile(
    r"\b(withdrawals?\s+and\s+debits?|atm\s*&\s*debit|checks?\s+paid|electronic\s+withdrawals?|purchases?|charges?|money\s+out)\b",
    re.IGNORECASE,
)
SKIP_LINE_RX = re.compile(
    r"\b(beginning\s+balance|ending\s+balance|opening\s+balance|closing\s+balance|total\s+deposits|total\s+withdrawals|page\s+\d+\s+of\s+\d+)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PdfTransaction:
    date: str
    description: str
    signed_amount: Decimal
    tx_type: str  # "income" | "expense"


def neutralize_csv_cell(value: str) -> str:
    if FORMULA_PREFIX_RX.match(value):
        return f"'{value}"
    return value


def extract_lines_from_pdf(pdf_path: Path) -> list[str]:
    """Extract text lines locally without uploading bytes anywhere."""
    if pdf_path.suffix.lower() == ".txt":
        return pdf_path.read_text(encoding="utf-8-sig").splitlines()

    # 1. Try pdfplumber if installed locally
    try:
        import pdfplumber  # type: ignore

        lines: list[str] = []
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                lines.extend(text.splitlines())
        if any(l.strip() for l in lines):
            return lines
    except ImportError:
        pass

    # 2. Try pypdf if installed locally
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        lines = []
        for page in reader.pages:
            text = page.extract_text() or ""
            lines.extend(text.splitlines())
        if any(l.strip() for l in lines):
            return lines
    except ImportError:
        pass

    # 3. Try local poppler `pdftotext -layout`
    if shutil.which("pdftotext"):
        proc = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.splitlines()

    raise RuntimeError(
        "No local PDF text extractor found. Install `pip install pypdf` (or `pdfplumber` / poppler `pdftotext`), "
        "or use the zero-install browser converter at https://tallycrisp.com/tools/bank-pdf-to-excel-converter."
    )


def _normalize_date(raw_date: str, date_order: str, default_year: int) -> str | None:
    raw = raw_date.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return raw
    parts = re.split(r"[/-]", raw)
    if len(parts) not in (2, 3):
        return None
    a, b = int(parts[0]), int(parts[1])
    year = default_year
    if len(parts) == 3:
        y = int(parts[2])
        year = 2000 + y if y < 100 else y

    if date_order.upper() == "DMY":
        day, month = a, b
    else:
        month, day = a, b

    try:
        return datetime(year, month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_statement_lines(
    lines: list[str],
    date_order: str = "MDY",
    default_year: int = 2026,
    flip_signs: bool = False,
) -> list[PdfTransaction]:
    """Parse extracted bank statement lines into signed transactions."""
    section_sign: int | None = None  # +1 for deposits, -1 for withdrawals
    txs: list[PdfTransaction] = []

    for raw_line in lines:
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        if DEPOSIT_SECTION_RX.search(line) and not DATE_PREFIX_RX.match(line):
            section_sign = 1
            continue
        if WITHDRAWAL_SECTION_RX.search(line) and not DATE_PREFIX_RX.match(line):
            section_sign = -1
            continue
        if SKIP_LINE_RX.search(line):
            continue

        dm = DATE_PREFIX_RX.match(line)
        if not dm:
            continue
        iso_date = _normalize_date(dm.group("date"), date_order=date_order, default_year=default_year)
        if not iso_date:
            continue

        rest = dm.group("rest").strip()
        # Strip trailing running balance if two currency amounts appear at the end of a row
        two_amt = re.match(
            r"^(?P<head>.+?)\s+(?P<tx>[-+−(]?[£$€]?\d{1,3}(?:,\d{3})*\.\d{2}\)?(?:CR|DR)?)\s+[-+−(]?[£$€]?\d{1,3}(?:,\d{3})*\.\d{2}\)?$",
            rest,
            re.IGNORECASE,
        )
        candidate = f"{two_amt.group('head')} {two_amt.group('tx')}" if two_amt else rest

        am = AMOUNT_TOKEN_RX.search(candidate)
        if not am:
            continue

        desc = candidate[: am.start()].strip(" -|:\t")
        if not desc:
            continue

        try:
            abs_val = Decimal(am.group("num").replace(",", "")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            continue
        if abs_val == Decimal("0.00"):
            continue

        sign_char = am.group("sign") or ""
        is_paren_neg = bool(am.group("paren_open") and am.group("paren_close"))
        cr_flag = (am.group("cr") or "").upper()

        if cr_flag == "CR":
            signed = abs_val
        elif cr_flag == "DR" or sign_char in ("-", "−") or is_paren_neg:
            signed = -abs_val
        elif sign_char == "+":
            signed = abs_val
        elif section_sign is not None:
            signed = abs_val if section_sign > 0 else -abs_val
        else:
            # Default unsigned statement rows to expense unless flipped
            signed = -abs_val

        if flip_signs:
            signed = -signed

        txs.append(
            PdfTransaction(
                date=iso_date,
                description=desc,
                signed_amount=signed,
                tx_type="income" if signed > 0 else "expense",
            )
        )
    return txs


def write_csv(txs: list[PdfTransaction], out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Description", "Category", "Amount"])
        for t in txs:
            w.writerow(
                [
                    neutralize_csv_cell(t.date),
                    neutralize_csv_cell(t.description),
                    "Uncategorized",
                    f"{t.signed_amount:.2f}",
                ]
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert digital bank statement PDFs (or extracted text) to CSV 100% locally with 0 cloud uploads."
    )
    parser.add_argument("input_file", type=Path, help="Path to local bank statement .pdf or .txt file")
    parser.add_argument("--date-order", choices=("MDY", "DMY"), default="MDY", help="Date order: MDY (US) or DMY (UK/AU/EU)")
    parser.add_argument("--year", type=int, default=2026, help="Default year for MM/DD rows lacking a year (default: 2026)")
    parser.add_argument("--flip-signs", action="store_true", help="Invert all +/- signs (useful for Amex/credit card statements)")
    parser.add_argument("--out-csv", type=Path, help="Write clean formula-safe CSV to this path")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output JSON to stdout")
    args = parser.parse_args(argv)

    lines = extract_lines_from_pdf(args.input_file)
    txs = parse_statement_lines(lines, date_order=args.date_order, default_year=args.year, flip_signs=args.flip_signs)
    if args.out_csv:
        write_csv(txs, args.out_csv)

    if args.as_json:
        print(
            json.dumps(
                [
                    {"date": t.date, "description": t.description, "amount": str(t.signed_amount), "type": t.tx_type}
                    for t in txs
                ],
                indent=2,
            )
        )
    else:
        inc = sum((t.signed_amount for t in txs if t.signed_amount > 0), Decimal("0.00"))
        exp = sum((abs(t.signed_amount) for t in txs if t.signed_amount < 0), Decimal("0.00"))
        print(f"Extracted {len(txs)} transactions locally (0 bytes uploaded) | Income: +{inc:.2f} | Expenses: -{exp:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
