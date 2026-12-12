"""
Shared test setup: every test runs against a throw-away copy of the project data.

Developer notes
  * Run from the project folder:  python -m pip install pytest  then  python -m pytest tests
  * The tests use the sample data in tests/fixtures (12 sample bills and their
    e-bill PDFs). They never read or modify the live roddy_cafe.db or the live
    monthly_sales folder, so they are safe to run in the shop folder.
  * Windows printing is tested with stand-ins for pywin32, so a real printer still
    needs a manual Test Print on the billing computer.
"""
import shutil
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PROJECT))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """A temp copy of the database + e-bill PDFs, with every module pointed at it."""
    import business, db, excel_export, pdf_receipt

    shutil.copy(FIXTURES / "roddy_cafe.db", tmp_path / "roddy_cafe.db")
    ebill = tmp_path / "monthly_sales" / "e-bill"
    shutil.copytree(FIXTURES / "e-bill", ebill)
    monkeypatch.setattr(db, "DATABASE_PATH", str(tmp_path / "roddy_cafe.db"))
    monkeypatch.setattr(pdf_receipt, "EBILL_DIR", ebill)
    monkeypatch.setattr(excel_export, "EXPORT_DIR", tmp_path / "monthly_sales")
    monkeypatch.setattr(business, "BASE_DIR", tmp_path)
    monkeypatch.setattr(business, "LOGO_DIR", tmp_path / "assets" / "logos")
    db.init_db()
    return tmp_path


@pytest.fixture()
def add_sale(env):
    """
    Factory: insert one finished bill on an exact date, with GST worked out
    the same way billing.py does it. Used to test day, month and year edges.

        add_sale("2026-09-30 23:59:59", ("Americano", 99.0, 2))
    """
    import billing, db

    def _add(order_date, *lines, payment="Cash", order_type="Takeaway"):
        lines = lines or (("Americano", 99.0, 1),)
        subtotal = sum(billing.money(price * qty) for _, price, qty in lines)
        cgst_rate, sgst_rate = billing.get_gst_rates()
        cgst = billing.money(subtotal * cgst_rate / 100)
        sgst = billing.money(subtotal * sgst_rate / 100)
        total = subtotal + cgst + sgst
        with db.get_connection() as conn:
            number = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM orders").fetchone()[0]
            order_id = conn.execute(
                "INSERT INTO orders (invoice_number, order_date, order_type, subtotal, discount,"
                " cgst, sgst, round_off, total, payment_method) VALUES (?,?,?,?,0,?,?,0,?,?)",
                (f"TEST/{number}", order_date, order_type, float(subtotal), float(cgst),
                 float(sgst), float(total), payment),
            ).lastrowid
            for name, price, qty in lines:
                product = conn.execute("SELECT id FROM products WHERE name = ?", (name,)).fetchone()
                conn.execute(
                    "INSERT INTO order_items (order_id, product_id, product_name, quantity, price, total)"
                    " VALUES (?,?,?,?,?,?)",
                    (order_id, product[0] if product else 1, name, qty, price, float(billing.money(price * qty))),
                )
        return order_id

    return _add
