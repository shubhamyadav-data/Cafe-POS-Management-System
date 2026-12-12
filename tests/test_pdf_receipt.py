"""Tests for the bill PDF's size. (Bill contents, snapshots and reprinting are covered in test_settings_module.py.)"""
from io import BytesIO

import pytest
from PIL import Image

import billing
import pdf_receipt


def test_a_saved_bill_pdf_stays_small(env):
    # Regression: every bill used to embed the full 1024x1536 logo (~800 KB).
    saved = billing.save_order({1: {"name": "Americano", "price": 99, "quantity": 1}}, "Cash")
    pdf = env / "monthly_sales" / "e-bill" / (saved["invoice"].replace("/", "-") + ".pdf")

    assert pdf.is_file()
    assert pdf.stat().st_size < 250_000


@pytest.mark.parametrize("size,expected", [
    ((1600, 1000), (800, 500)),     # too big: shrunk, keeping its proportions
    ((1024, 1536), (533, 800)),
    ((300, 450), (300, 450)),       # already small: never enlarged
])
def test_logo_is_shrunk_but_never_enlarged(tmp_path, size, expected):
    logo = tmp_path / "logo.png"
    Image.new("RGBA", size, (0, 0, 0, 255)).save(logo)

    png = pdf_receipt._resized_logo_png(str(logo), logo.stat().st_mtime_ns)

    assert Image.open(BytesIO(png)).size == expected
