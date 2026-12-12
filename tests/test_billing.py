"""
Tests for billing.py - GST maths, invoice numbers and saving a bill safely.

These cover the money path, which had no tests: a wrong rupee here is a
wrong tax return.
"""
import random
import re
import sqlite3
from datetime import datetime
from decimal import Decimal

import pytest

import billing
import db
import excel_export


def line(product_id, name, price, quantity):
    return {product_id: {"name": name, "price": price, "quantity": quantity}}


def cart(*lines):
    merged = {}
    for item in lines:
        merged.update(item)
    return merged


def table_counts():
    with db.get_connection() as conn:
        return tuple(
            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("orders", "order_items")
        ) + (tuple(conn.execute("SELECT * FROM invoice_counters ORDER BY financial_year").fetchall()),)


def sequence_of(invoice):
    return int(invoice.rsplit("/", 1)[1])


# --------------------------------------------------------------------
# Money and GST
# --------------------------------------------------------------------

def test_money_rounds_half_up_not_to_even():
    assert billing.money(0.125) == Decimal("0.13")   # banker's rounding would give 0.12
    assert billing.money("2.675") == Decimal("2.68")
    assert billing.money(1) == Decimal("1.00")


def test_gst_matches_the_sample_bills(env):
    # Menu prices are MRP inclusive of GST; tax is extracted rather than added.
    two_coffees = billing.price_cart(cart(line(2, "Cappuccino", 130, 2), line(1, "Americano", 99, 1)))
    assert (two_coffees["subtotal"], two_coffees["cgst"], two_coffees["sgst"], two_coffees["total"]) == (
        Decimal("341.91"), Decimal("8.55"), Decimal("8.54"), Decimal("359.00"))

    signature = billing.price_cart(cart(line(6, "Roddy's Signature Coffee", 159, 1)))
    assert (signature["cgst"], signature["sgst"], signature["total"]) == (
        Decimal("3.79"), Decimal("3.78"), Decimal("159.00"))


def test_gst_is_split_evenly_and_the_total_always_adds_up(env):
    rng = random.Random(7)
    for _ in range(200):
        items = cart(*[
            line(i, f"Item {i}", rng.choice([45, 99, 119.5, 130, 149, 159, 189]), rng.randint(1, 9))
            for i in range(1, rng.randint(2, 6))
        ])
        priced = billing.price_cart(items)
        assert priced["total"] == priced["subtotal"] + priced["cgst"] + priced["sgst"]
        assert priced["subtotal"] == sum(item["taxable_total"] for item in priced["items"])
        assert priced["total"] == sum(item["total"] for item in priced["items"])


# --------------------------------------------------------------------
# Saving a bill
# --------------------------------------------------------------------

def test_every_saved_bill_adds_up_in_the_database(env, monkeypatch):
    # Keep this fast: PDFs and Excel are tested elsewhere.
    monkeypatch.setattr(billing, "export_order", lambda order: None)
    monkeypatch.setattr(billing, "save_receipt_pdf", lambda order: None)

    products = billing.get_products()
    rng = random.Random(11)
    for _ in range(25):
        chosen = rng.sample(products, rng.randint(1, 4))
        items = cart(*[line(p[0], p[1], p[3], rng.randint(1, 5)) for p in chosen])
        billing.save_order(items, rng.choice(["Cash", "UPI", "Card"]), rng.choice(["Takeaway", "Delivery"]))

    with db.get_connection() as conn:
        orders = conn.execute(
            "SELECT id, subtotal, discount, cgst, sgst, round_off, total FROM orders").fetchall()
        assert len(orders) == 12 + 25
        assert conn.execute("SELECT COUNT(*) FROM orders WHERE gst_inclusive = 1").fetchone()[0] == 25
        for order_id, subtotal, discount, cgst, sgst, round_off, total in orders:
            assert total == pytest.approx(subtotal - discount + cgst + sgst + round_off, abs=0.005)
            item_rows = conn.execute(
                "SELECT quantity, price, total, taxable_total FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
            assert item_rows, f"order {order_id} has no items"
            assert subtotal == pytest.approx(sum(r[3] if r[3] is not None else r[2] for r in item_rows), abs=0.005)
            assert all(r[2] == pytest.approx(r[0] * r[1], abs=0.005) for r in item_rows)
        assert conn.execute(
            "SELECT COUNT(*) FROM order_items oi LEFT JOIN orders o ON o.id = oi.order_id "
            "WHERE o.id IS NULL").fetchone()[0] == 0


def test_a_failed_save_leaves_nothing_behind(env):
    before = table_counts()
    with pytest.raises(sqlite3.IntegrityError):
        billing.save_order(cart(line(1, "Americano", 99, 1), line(9999, "Ghost item", 50, 1)), "Cash")
    assert table_counts() == before   # no half-bill, and the invoice number was not used up


@pytest.mark.parametrize("items,payment,order_type", [
    ({}, "Cash", "Takeaway"),
    (line(1, "Americano", 99, 1), "Cheque", "Takeaway"),
    (line(1, "Americano", 99, 1), "Cash", "Dine-in"),
])
def test_bad_input_is_refused_before_anything_is_written(env, items, payment, order_type):
    before = table_counts()
    with pytest.raises(ValueError):
        billing.save_order(items, payment, order_type)
    assert table_counts() == before


def test_a_problem_with_the_pdf_or_excel_never_undoes_a_saved_bill(env, monkeypatch):
    def boom(order):
        raise OSError("disk full")
    monkeypatch.setattr(billing, "export_order", boom)
    monkeypatch.setattr(billing, "save_receipt_pdf", boom)

    saved = billing.save_order(line(1, "Americano", 99, 1), "UPI")
    assert saved["excel_exported"] is False
    assert saved["ebill_saved"] is False
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders WHERE invoice_number = ?",
                            (saved["invoice"],)).fetchone()[0] == 1


# --------------------------------------------------------------------
# Invoice numbers
# --------------------------------------------------------------------

def test_invoice_numbers_count_up_by_one_in_the_right_format(env):
    first = billing.save_order(line(1, "Americano", 99, 1), "Cash")["invoice"]
    second = billing.save_order(line(1, "Americano", 99, 1), "Cash")["invoice"]

    pattern = rf"^{billing.INVOICE_PREFIX}/\d\d-\d\d/\d{{4}}$"
    assert re.match(pattern, first) and re.match(pattern, second)
    assert first.rsplit("/", 1)[0] == second.rsplit("/", 1)[0]
    assert sequence_of(second) == sequence_of(first) + 1


def test_a_deleted_bill_number_is_never_handed_out_again(env):
    first = billing.save_order(line(1, "Americano", 99, 1), "Cash")["invoice"]
    with db.get_connection() as conn:
        conn.execute("DELETE FROM order_items WHERE order_id IN "
                     "(SELECT id FROM orders WHERE invoice_number = ?)", (first,))
        conn.execute("DELETE FROM orders WHERE invoice_number = ?", (first,))

    second = billing.save_order(line(1, "Americano", 99, 1), "Cash")["invoice"]
    assert sequence_of(second) == sequence_of(first) + 1   # counting rows would reuse the number


def test_the_invoice_series_restarts_each_financial_year(env):
    with db.get_connection() as conn:
        cursor = conn.cursor()
        last_of_year = billing._next_invoice_number(cursor, datetime(2027, 3, 31, 23, 59))
        first_of_next = billing._next_invoice_number(cursor, datetime(2027, 4, 1, 0, 0))
        second_of_next = billing._next_invoice_number(cursor, datetime(2027, 4, 1, 9, 30))

    assert last_of_year.startswith(f"{billing.INVOICE_PREFIX}/26-27/")
    assert first_of_next == f"{billing.INVOICE_PREFIX}/27-28/0001"
    assert second_of_next == f"{billing.INVOICE_PREFIX}/27-28/0002"


@pytest.mark.parametrize("moment,expected", [
    (datetime(2026, 3, 31, 23, 59), "25-26"),
    (datetime(2026, 4, 1, 0, 0), "26-27"),
    (datetime(2026, 12, 31), "26-27"),
    (datetime(2027, 1, 1), "26-27"),
    (datetime(2099, 4, 1), "99-00"),
])
def test_financial_year_runs_april_to_march(moment, expected):
    assert billing.financial_year(moment) == expected


# --------------------------------------------------------------------
# Excel export
# --------------------------------------------------------------------

def sample_order(invoice, when):
    return {
        "invoice": invoice, "date": when, "order_type": "Takeaway", "payment": "Cash",
        "subtotal": Decimal("99.00"), "cgst": Decimal("2.48"), "sgst": Decimal("2.48"),
        "total": Decimal("103.96"),
        "items": [{"product_name": "Americano", "quantity": 1,
                   "price": Decimal("99.00"), "total": Decimal("99.00")}],
    }


def test_each_order_goes_into_the_workbook_for_its_own_year(env):
    # Regression: the file name was hard-coded to sales_2026.xlsx, so a
    # 2027 order would have been filed under 2026.
    path_2026 = excel_export.export_order(sample_order("RC/26-27/0100", "2026-12-31 20:00:00"))
    path_2027 = excel_export.export_order(sample_order("RC/26-27/0101", "2027-01-02 10:00:00"))

    assert path_2026.name == "sales_2026.xlsx"
    assert path_2027.name == "sales_2027.xlsx"


def test_exporting_the_same_bill_twice_does_not_duplicate_it(env):
    from openpyxl import load_workbook

    order = sample_order("RC/26-27/0100", "2026-10-05 12:00:00")
    path = excel_export.export_order(order)
    excel_export.export_order(order)

    workbook = load_workbook(path)
    assert workbook["Orders"].max_row == 2        # header + one bill
    assert workbook["Order Items"].max_row == 2   # header + one line
