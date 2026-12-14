from decimal import Decimal
from pathlib import Path
import csv

from splitwise_csv_migrator import (
    neutralize_csv_cell,
    parse_splitwise_csv_text,
    write_normalized_csv,
)
from bank_pdf_to_csv_local import (
    extract_lines_from_pdf,
    parse_statement_lines,
    write_csv,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_splitwise_migrator_skips_payment_and_total_balance(tmp_path: Path) -> None:
    sample = (REPO_ROOT / "samples" / "sample_splitwise_apartment.csv").read_text(encoding="utf-8")
    summary = parse_splitwise_csv_text(sample)

    assert summary.currency == "USD"
    assert summary.members == ["Alex", "Maya", "Sam"]
    # 4 real expenses kept, 1 Payment settlement skipped, Total balance footer ignored
    assert len(summary.expenses) == 4
    assert len(summary.settlements) == 1
    assert summary.total_real_spend == Decimal("2730.00")
    assert summary.total_settlements_skipped == Decimal("750.00")

    # Exact net balances match Splitwise footer
    assert summary.member_net_balances["Alex"] == Decimal("815.00")
    assert summary.member_net_balances["Maya"] == Decimal("-25.00")
    assert summary.member_net_balances["Sam"] == Decimal("-790.00")

    # Minimum settle-up plan: 2 transfers summing to 815.00
    assert len(summary.transfers) == 2
    assert sum(t.amount for t in summary.transfers) == Decimal("815.00")

    out_csv = tmp_path / "cleaned_splitwise.csv"
    write_normalized_csv(summary, out_csv)
    rows = list(csv.reader(out_csv.open(encoding="utf-8")))
    assert len(rows) == 5  # header + 4 real expenses
    assert rows[1][3] == "-2400.00"


def test_csv_formula_injection_guard() -> None:
    assert neutralize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert neutralize_csv_cell("   +SUM(A1:A5)").startswith("'")
    assert neutralize_csv_cell("Trader Joe's") == "Trader Joe's"


def test_bank_pdf_local_parser_chase_sections_and_formula_guard(tmp_path: Path) -> None:
    lines = extract_lines_from_pdf(REPO_ROOT / "samples" / "sample_chase_pdf_text.txt")
    txs = parse_statement_lines(lines, date_order="MDY", default_year=2026)

    assert len(txs) == 5
    incomes = [t for t in txs if t.tx_type == "income"]
    expenses = [t for t in txs if t.tx_type == "expense"]
    assert len(incomes) == 2
    assert len(expenses) == 3
    assert sum(t.signed_amount for t in incomes) == Decimal("4050.00")
    assert sum(t.signed_amount for t in expenses) == Decimal("-295.15")

    out_csv = tmp_path / "chase_local.csv"
    write_csv(txs, out_csv)
    rows = list(csv.reader(out_csv.open(encoding="utf-8")))
    assert len(rows) == 6
    # Verify leading '=' in vendor description is neutralized against Excel formula injection
    assert rows[-1][1].startswith("'=SUM(A1:A2)")


def test_bank_pdf_local_uk_dmy_and_cr_flag() -> None:
    uk_lines = [
        "14/11/2026 Tesco Superstore £48.20 1,200.00",
        "18/11/2026 Client BACS Transfer £1,500.00CR 2,700.00",
    ]
    txs = parse_statement_lines(uk_lines, date_order="DMY", default_year=2026)
    assert len(txs) == 2
    assert txs[0].date == "2026-11-14"
    assert txs[0].signed_amount == Decimal("-48.20")
    assert txs[1].date == "2026-11-18"
    assert txs[1].signed_amount == Decimal("1500.00")
