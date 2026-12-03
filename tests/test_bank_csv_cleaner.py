"""Comprehensive pytest suite for TallyCrisp Local Bank CSV -> IRS Schedule C Cleaner."""

from __future__ import annotations

import csv
from decimal import Decimal
import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bank_csv_cleaner as cleaner


SAMPLE_CHASE_CSV = REPO_ROOT / "samples" / "sample_chase_handyman.csv"


class TestChaseParsingAndDeduplication:
    def test_sample_chase_handyman_end_to_end(self) -> None:
        result = cleaner.clean_bank_csv_file(SAMPLE_CHASE_CSV, profile="handyman")

        assert result.bank_detected == "chase"
        assert result.sign_flipped is False
        assert result.total_rows_parsed == 14
        # One intentional duplicate Home Depot row is flagged and excluded by default
        assert len(result.duplicates) == 1
        assert result.duplicates[0].description == "THE HOME DEPOT #0614 AUSTIN TX"
        assert result.duplicates[0].is_duplicate is True
        assert len(result.transactions) == 13

        # Income: 850.00 + 1240.00 + 26.40 (Home Depot return credit) = 2116.40
        assert result.total_income == Decimal("2116.40")
        # Expenses (excluding 1 duplicate 142.85 and 500.00 CC autopay transfer):
        # 142.85 + 84.20 + 64.50 + 79.00 + 38.00 + 199.00 + 14.60 + 39.00 + 45.00 = 706.15
        assert result.total_expenses == Decimal("706.15")
        # Deductible: Starbucks 14.60 is 50% (7.30) -> 706.15 - 7.30 = 698.85
        assert result.total_deductible == Decimal("698.85")
        # Excluded credit card autopay transfer
        assert result.total_transfers == Decimal("500.00")
        assert result.net_profit == Decimal("1410.25")

        summary = {row["category"]: row for row in result.schedule_c_summary()}
        assert summary["Supplies & Materials"]["schedule_c_line"] == "Schedule C - Line 22 (Supplies)"
        assert summary["Supplies & Materials"]["gross_amount"] == "227.05"
        assert summary["Business Meals (50%)"]["gross_amount"] == "14.60"
        assert summary["Business Meals (50%)"]["deductible_amount"] == "7.30"
        assert summary["Tools & Equipment"]["gross_amount"] == "199.00"
        assert summary["Software & Phone"]["gross_amount"] == "39.00"

    def test_keep_duplicates_flag_retains_dup_row(self) -> None:
        result = cleaner.clean_bank_csv_file(
            SAMPLE_CHASE_CSV,
            profile="handyman",
            keep_duplicates=True,
        )
        assert len(result.duplicates) == 1
        assert len(result.transactions) == 14
        # Duplicate 142.85 is kept in active list when requested
        assert result.total_expenses == Decimal("849.00")

    def test_chase_credit_card_format(self) -> None:
        csv_text = (
            "Transaction Date,Post Date,Description,Category,Type,Amount,Memo\n"
            "04/01/2026,04/02/2026,LOWES #1842 HARDWARE,Home,Sale,-112.40,\n"
            "04/03/2026,04/04/2026,PAYMENT THANK YOU - WEB,,Payment,500.00,\n"
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="handyman")
        assert result.bank_detected == "chase"
        assert result.total_expenses == Decimal("112.40")
        assert result.total_transfers == Decimal("500.00")
        assert result.total_income == Decimal("0.00")


class TestBankOfAmericaAmexWellsFargoGeneric:
    def test_bofa_checking_with_summary_preamble(self) -> None:
        csv_text = (
            "Description,,Summary Amt.\n"
            "Beginning balance as of 04/01/2026,,\"2,500.00\"\n"
            "Total credits,,\"1,200.00\"\n"
            "Total debits,,\"-310.00\"\n"
            "Ending balance as of 04/30/2026,,\"3,390.00\"\n"
            "\n"
            "Date,Description,Amount,Running Bal.\n"
            "04/01/2026,Beginning balance as of 04/01/2026,,\"2,500.00\"\n"
            "04/05/2026,GITHUB INC SAN FRANCISCO,-20.00,\"2,480.00\"\n"
            "04/06/2026,VERCEL INC HOSTING,-40.00,\"2,440.00\"\n"
            "04/10/2026,STRIPE TRANSFER CLIENT RETAINER,\"1,200.00\",\"3,640.00\"\n"
            "04/12/2026,DELTA AIR LINES CONFERENCE,-250.00,\"3,390.00\"\n"
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="freelance")
        assert result.bank_detected == "bofa"
        assert result.total_rows_parsed == 4
        assert result.total_income == Decimal("1200.00")
        assert result.total_expenses == Decimal("310.00")
        categories = {tx.category for tx in result.transactions if tx.tx_type == "expense"}
        assert "Software & Cloud Hosting" in categories
        assert "Business Travel" in categories

    def test_bofa_credit_card_format(self) -> None:
        csv_text = (
            "Posted Date,Reference Number,Payee,Address,Amount\n"
            "04/05/2026,24692166,HOME DEPOT #0412,NEWARK NJ,-156.25\n"
            "04/08/2026,24692199,ONLINE PAYMENT THANK YOU,,156.25\n"
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="handyman")
        assert result.bank_detected == "bofa"
        assert result.total_expenses == Decimal("156.25")
        assert result.total_transfers == Decimal("156.25")
        assert result.transactions[0].schedule_c_line == "Schedule C - Line 22 (Supplies)"

    def test_amex_auto_sign_inversion_and_flip_override(self) -> None:
        # Amex natively exports charges as positive numbers and refunds/payments as negative!
        csv_text = (
            "Date,Description,Card Member,Account #,Amount\n"
            "04/02/2026,SYSCO FOOD SERVICES,JANE DOE,-10001,420.50\n"
            "04/04/2026,WEBSTAURANT STORE CUPS,JANE DOE,-10001,89.50\n"
            "04/06/2026,AMEX EPAYMENT ACH PMT,JANE DOE,-10001,-510.00\n"
            "04/07/2026,SYSCO RETURN CREDIT,JANE DOE,-10001,-30.00\n"
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="cafe")
        assert result.bank_detected == "amex"
        assert result.sign_flipped is True
        assert result.total_expenses == Decimal("510.00")
        assert result.total_income == Decimal("30.00")
        assert result.total_transfers == Decimal("510.00")

        by_desc = {tx.description: tx for tx in result.transactions}
        assert by_desc["SYSCO FOOD SERVICES"].signed_amount == Decimal("-420.50")
        assert by_desc["SYSCO FOOD SERVICES"].schedule_c_line == "Schedule C - Part III (Cost of Goods Sold)"
        assert by_desc["WEBSTAURANT STORE CUPS"].schedule_c_line == "Schedule C - Line 22 (Supplies)"

        # Passing flip_signs=True XORs the native Amex inversion back off
        unflipped = cleaner.clean_bank_csv_text(csv_text, profile="cafe", flip_signs=True)
        assert unflipped.sign_flipped is False
        assert unflipped.transactions[0].signed_amount == Decimal("420.50")

    def test_wells_fargo_headerless_5_column_csv(self) -> None:
        csv_text = (
            '"04/01/2026","-92.40","*","","TRADER JOES #104"\n'
            '"04/02/2026","-15.99","*","","SPOTIFY USA"\n'
            '"04/02/2026","-15.99","*","","SPOTIFY USA"\n'
            '"04/05/2026","3200.00","*","","DIRECT DEP ACME PAYROLL"\n'
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="personal")
        assert result.bank_detected == "wells_fargo"
        assert len(result.duplicates) == 1
        assert result.total_income == Decimal("3200.00")
        assert result.total_expenses == Decimal("108.39")
        # Personal ledger entries are non-deductible on Schedule C
        assert result.total_deductible == Decimal("0.00")
        cats = {tx.category for tx in result.transactions if tx.tx_type == "expense"}
        assert cats == {"Groceries", "Subscriptions & Media"}

    def test_generic_split_debit_credit_and_explicit_flip_signs(self) -> None:
        csv_text = (
            "\ufeffTrans Date,Merchant,Debit,Credit\n"
            "2026-04-01,CLOUDFLARE WORKERS,$25.00,\n"
            "2026-04-03,NAMECHEAP DOMAIN,(14.98),\n"
            '2026-04-08,WISE TRANSFER CLIENT INVOICE,,"$1,500.00"\n'
        )
        result = cleaner.clean_bank_csv_text(csv_text, profile="freelance")
        assert result.bank_detected == "generic"
        assert result.total_expenses == Decimal("39.98")
        assert result.total_income == Decimal("1500.00")

        # Generic single-amount CSV where a custom card exports charges as positive
        positive_card_csv = (
            "Date,Merchant,Total\n"
            "2026-04-10,HOME DEPOT #99,120.00\n"
            "2026-04-11,SHELL STATION,55.00\n"
        )
        flipped = cleaner.clean_bank_csv_text(
            positive_card_csv,
            bank="generic",
            profile="handyman",
            flip_signs=True,
        )
        assert flipped.sign_flipped is True
        assert flipped.total_expenses == Decimal("175.00")
        assert all(tx.signed_amount < 0 for tx in flipped.transactions)


class TestCliAndExportsAndMcpConfigs:
    def test_cli_writes_clean_csv_and_markdown_summary(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        out_csv = tmp_path / "cleaned.csv"
        out_md = tmp_path / "summary.md"

        exit_code = cleaner.main(
            [
                str(SAMPLE_CHASE_CSV),
                "--profile",
                "handyman",
                "--out-csv",
                str(out_csv),
                "--out-md",
                str(out_md),
            ]
        )
        assert exit_code == 0
        assert out_csv.exists()
        assert out_md.exists()

        with out_csv.open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 13
        assert rows[0]["bank"] == "chase"
        assert all(row["status"] == "CLEAN" for row in rows)

        md_text = out_md.read_text(encoding="utf-8")
        assert "Schedule C - Line 22 (Supplies)" in md_text
        assert "Flagged Duplicate Transactions (DUP)" in md_text
        assert "https://tallycrisp.com" in md_text

        captured = capsys.readouterr().out
        assert "Local Bank CSV -> Schedule C Summary" in captured

    def test_cli_json_output_valid(self, capsys: pytest.CaptureFixture[str]) -> None:
        exit_code = cleaner.main([str(SAMPLE_CHASE_CSV), "--profile", "handyman", "--json"])
        assert exit_code == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["bank_detected"] == "chase"
        assert payload["duplicate_count"] == 1
        assert payload["totals"]["deductible"] == "698.85"

    def test_mcp_config_json_files_valid_and_point_to_tallycrisp_oauth(self) -> None:
        claude_cfg = json.loads(
            (REPO_ROOT / "mcp-configs" / "claude_desktop_config.json").read_text(encoding="utf-8")
        )
        cursor_cfg = json.loads(
            (REPO_ROOT / "mcp-configs" / "cursor_mcp.json").read_text(encoding="utf-8")
        )

        assert "https://tallycrisp.com/api/mcp/oauth" in claude_cfg["mcpServers"]["tallycrisp"]["args"]
        assert cursor_cfg["mcpServers"]["tallycrisp"]["url"] == "https://tallycrisp.com/api/mcp/oauth"
