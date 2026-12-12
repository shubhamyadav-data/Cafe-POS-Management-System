import hashlib
from decimal import Decimal
import sqlite3
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

import app_settings, bills, billing, business, db, menu_admin, pdf_receipt, printing


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(tables=("orders", "order_items")):
    with db.get_connection() as conn:
        return {t: conn.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in tables}


def png_bytes(size=(300, 200), color=(200, 30, 30, 255)):
    buf = BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return buf.getvalue()


def all_pdf_hashes(env):
    return {p.name: sha(p) for p in (env / "monthly_sales" / "e-bill").glob("RC-*.pdf")}


# ---------------------------------------------------------------- database
def test_init_db_is_additive_and_keeps_existing_data(env):
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 12
        assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 12
        assert conn.execute("SELECT COUNT(*) FROM app_settings").fetchone()[0] == 0
    db.init_db()  # running twice is harmless


def test_demo_orders_do_not_appear_in_bill_search_or_details(env):
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE orders SET invoice_number = 'DEMO/test' WHERE id = "
            "(SELECT MAX(id) FROM orders)"
        )

    rows, total = bills.search_bills()
    assert total == 11
    assert len(rows) == 11
    assert all(not row["invoice"].startswith("DEMO/") for row in rows)
    assert bills.get_bill("DEMO/test") is None


# ---------------------------------------------------------------- business
def test_profile_defaults_come_from_config(env):
    import config
    p = business.get_business_profile()
    assert p["name"] == config.SHOP_NAME and p["gstin"] == config.GSTIN
    assert p["address_lines"] == config.SHOP_ADDRESS_LINES
    assert p["logo_is_default"] and Path(p["logo_path"]) == Path(config.LOGO_PATH)
    assert p["show_name_on_receipt"] is False


def test_profile_falls_back_when_table_missing(env, monkeypatch):
    monkeypatch.setattr(app_settings, "get_all", lambda: (_ for _ in ()).throw(sqlite3.OperationalError("no table")))
    assert business.get_business_profile()["name"]  # must not raise: billing has to keep working


def test_save_profile_and_validation(env):
    business.save_business_profile("Roddy & Co <Cafe>", "Line 1\n\n  Line 2  ", " 27abcde1234f1z5 ", True)
    p = business.get_business_profile()
    assert p["name"] == "Roddy & Co <Cafe>" and p["address_lines"] == ["Line 1", "Line 2"]
    assert p["gstin"] == "27ABCDE1234F1Z5" and p["show_name_on_receipt"] is True
    for bad in [dict(name="  "), dict(name="x" * 61), dict(gstin="123"), dict(address="a\n" * 6),
                dict(address="x" * 81)]:
        args = dict(name="Ok", address="A", gstin="", show=False); args.update(bad)
        with pytest.raises(ValueError):
            business.save_business_profile(args["name"], args["address"], args["gstin"], args["show"])
    business.save_business_profile("Ok", "", "", False)  # blank address / GSTIN allowed
    assert business.get_business_profile()["gstin"] == ""
    assert business.get_business_profile()["name"] == "Ok"  # failed saves changed nothing


def test_logo_upload_is_new_file_original_untouched_and_validated(env):
    import config
    before = sha(config.LOGO_PATH)
    business.save_business_profile("N", "A", "", False, logo_bytes=png_bytes((3000, 1000)))
    p = business.get_business_profile()
    assert not p["logo_is_default"] and Path(p["logo_path"]).is_file()
    assert max(Image.open(p["logo_path"]).size) <= business.MAX_LOGO_SIDE_PX
    assert sha(config.LOGO_PATH) == before
    first = p["logo_path"]
    business.save_business_profile("N", "A", "", False, logo_bytes=png_bytes())
    assert business.get_business_profile()["logo_path"] != first and Path(first).is_file()
    with pytest.raises(ValueError):
        business.save_business_profile("N", "A", "", False, logo_bytes=b"not an image")
    with pytest.raises(ValueError):
        business.save_business_profile("N", "A", "", False, logo_bytes=b"x" * (2 * 1024 * 1024))
    business.reset_logo_to_original()
    assert business.get_business_profile()["logo_is_default"]


# ---------------------------------------------------------------- receipts / old bills
def _order(profile=None):
    from decimal import Decimal
    o = dict(invoice="RC/26-27/0099", date="2026-09-21 10:00:00", order_type="Takeaway", payment="Cash",
             items=[dict(product_name="Americano", quantity=1, price=Decimal("99"), total=Decimal("99"))],
             subtotal=99, cgst_rate=Decimal("2.5"), sgst_rate=Decimal("2.5"), cgst=2.48, sgst=2.48, total=103.96)
    if profile is not None:
        o["business"] = profile
    return o


def test_new_receipts_use_new_details_but_snapshot_is_stable(env):
    import pypdfium2 as pdfium
    old_profile = business.get_business_profile()
    order = _order(old_profile)
    before = pdf_receipt.create_receipt_pdf(order)
    business.save_business_profile("New Name", "New Road\nNew City", "29ABCDE1234F1Z6", True, png_bytes())
    # the same order (snapshot) still renders exactly as before...
    from PIL import ImageChops
    render = lambda b: pdfium.PdfDocument(b)[0].render(scale=2).to_pil().convert("RGB")
    assert ImageChops.difference(render(before), render(pdf_receipt.create_receipt_pdf(order))).getbbox() is None
    # ...while an order without a snapshot picks up the new details
    fresh = render(pdf_receipt.create_receipt_pdf(_order()))
    assert ImageChops.difference(render(before), fresh).getbbox() is not None


def test_many_address_lines_and_name_still_fit_on_the_page(env):
    import pypdfium2 as pdfium
    business.save_business_profile("A Rather Long Business Name Pvt Ltd Trading As Cafe", "\n".join(f"Address line number {i} that is quite long indeed" for i in range(5)), "", True)
    pdf = pdf_receipt.create_receipt_pdf(_order())
    text = pdfium.PdfDocument(pdf)[0].get_textpage().get_text_range()
    assert "Visit Again" in text and "GRAND TOTAL" in text  # bottom of the receipt not cut off


def test_saved_pdfs_never_change_when_settings_or_menu_change(env):
    hashes = all_pdf_hashes(env)
    assert len(hashes) == 12
    business.save_business_profile("Changed", "Elsewhere", "", True, png_bytes())
    pid = menu_admin.list_products()[0]["id"]
    menu_admin.update_product(pid, "Renamed", "Other", 500)
    menu_admin.set_active(pid, False)
    assert all_pdf_hashes(env) == hashes


def test_save_order_snapshots_business_and_writes_pdf_with_it(env):
    business.save_business_profile("Snap Cafe", "Snap Street", "", False)
    cart = {1: {"name": "Americano", "price": 99.0, "quantity": 2}}
    saved = billing.save_order(cart, "Cash")
    assert saved["business"]["name"] == "Snap Cafe"
    assert saved["excel_exported"] is True
    assert saved["ebill_saved"] is True
    assert pdf_receipt.receipt_pdf_path(saved["invoice"]).is_file()
    business.save_business_profile("Later Name", "Later", "", False)
    assert saved["business"]["name"] == "Snap Cafe"


# ---------------------------------------------------------------- menu
def test_menu_edits_do_not_touch_orders_or_old_bill_lines(env):
    snapshot = dump()
    products = menu_admin.list_products()
    americano = next(p for p in products if p["name"] == "Americano")
    assert menu_admin.update_product(americano["id"], "Black Americano", "hot brews", 149.999) is True
    menu_admin.set_active(americano["id"], False)
    menu_admin.add_product("Veg Club Sandwich", "Sandwiches", 180)
    assert dump() == snapshot
    row = next(p for p in menu_admin.list_products() if p["id"] == americano["id"])
    assert row["name"] == "Black Americano" and row["category"] == "Hot Brews"  # case normalised
    assert row["price"] == 150.0 and row["active"] is False


def test_menu_price_change_affects_only_future_orders(env):
    p = next(x for x in menu_admin.list_products() if x["name"] == "Cappuccino")
    cart = lambda price: {p["id"]: {"name": "Cappuccino", "price": price, "quantity": 1}}
    before = dump()
    menu_admin.update_product(p["id"], "Cappuccino", "Hot Brews", 999)
    assert dump() == before
    new = billing.save_order(cart(next(x["price"] for x in menu_admin.list_products() if x["id"] == p["id"])), "Card")
    assert new["subtotal"] == Decimal("951.43")
    with db.get_connection() as conn:  # earlier Cappuccino sales keep their historical price
        prices = {r[0] for r in conn.execute(
            "SELECT price FROM order_items WHERE product_name='Cappuccino' AND order_id <= 12")}
    assert prices == {130.0}


def test_disabled_items_leave_the_counter_but_stay_in_settings(env):
    p = menu_admin.list_products()[0]
    menu_admin.set_active(p["id"], False)
    assert p["id"] not in [row[0] for row in billing.get_products()]
    assert p["id"] in [x["id"] for x in menu_admin.list_products()]
    menu_admin.set_active(p["id"], True)
    assert p["id"] in [row[0] for row in billing.get_products()]


@pytest.mark.parametrize("name,cat,price", [("", "Hot Brews", 10), ("X", "", 10), ("X", "Hot Brews", 0),
                                            ("X", "Hot Brews", -5), ("X", "Hot Brews", "abc"),
                                            ("X", "Hot Brews", 1e7), ("café latte", "Hot Brews", 10)])
def test_menu_validation(env, name, cat, price):
    with pytest.raises(ValueError):
        menu_admin.add_product(name, cat, price)  # "café latte" duplicates "Café Latte"


def test_menu_order_matches_counter_and_new_category(env):
    menu_admin.add_product("Brownie", "Desserts", 90)
    groups = [c for c, _ in menu_admin.group_by_category(menu_admin.list_products())]
    assert groups == ["Hot Brews", "Cold Brews", "Desserts"]
    counter = list(dict.fromkeys(r[2] for r in billing.get_products()))
    assert counter == groups
    assert menu_admin.update_product(menu_admin.list_products()[0]["id"], "Americano", "Hot Brews", 99) is False


# ---------------------------------------------------------------- bills
def test_bill_search_and_dates(env):
    rows, total = bills.search_bills()
    assert total == 12 and rows[0]["invoice"] == "RC/26-27/0012"
    assert bills.search_bills("0004")[1] == 1
    assert bills.search_bills("cash")[1] == 4
    assert bills.search_bills("delivery")[1] == 2
    assert bills.search_bills("cappuccino")[1] >= 1
    assert bills.search_bills("cash iced")[1] >= 1
    assert bills.search_bills("%")[1] == 0 and bills.search_bills("_")[1] == 0  # wildcards are literal
    assert bills.search_bills("'; DROP TABLE orders; --")[1] == 0
    from datetime import date
    assert bills.search_bills(start=date(2026, 9, 19), end=date(2026, 9, 19))[1] == 3
    assert bills.search_bills(start=date(2026, 9, 20), end=date(2026, 9, 20))[1] == 9
    assert bills.search_bills(start=date(2026, 9, 21))[1] == 0
    assert dump()["orders"]  # table intact


def test_period_bounds():
    from datetime import date
    t = date(2026, 9, 21)
    assert bills.period_bounds("All dates", t) == (None, None)
    assert bills.period_bounds("Today", t) == (t, t)
    assert bills.period_bounds("Yesterday", t) == (date(2026, 9, 20),) * 2
    assert bills.period_bounds("Last 7 days", t) == (date(2026, 9, 15), t)
    assert bills.period_bounds("This month", t) == (date(2026, 9, 1), t)
    assert bills.period_bounds("Pick dates", t, (t,)) == (t, t)
    assert bills.period_bounds("Pick dates", t, (t, date(2026, 9, 1))) == (date(2026, 9, 1), t)


def test_get_bill_matches_saved_record_and_pdf_lookup(env):
    b = bills.get_bill("RC/26-27/0002")
    assert b["total"] == 388.5 and [i["name"] for i in b["items"]] == ["Iced Café Latte", "Iced Cappuccino", "Cappuccino"]
    assert b["gst_inclusive"] is False
    assert bills.get_bill("nope") is None
    assert bills.bill_pdf_path("RC/26-27/0002").name == "RC-26-27-0002.pdf"
    assert bills.bill_pdf_path("RC/26-27/0999") is None


def test_bills_module_has_no_write_statements():
    src = Path(bills.__file__).read_text()
    for word in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER"):
        assert word not in src.upper().replace("UPDATED", "")


def test_reprint_uses_stored_pdf_bytes_and_reports_problems(env, monkeypatch):
    seen = {}
    monkeypatch.setattr(printing, "print_pdf", lambda src, printer, paper, job_name="": seen.update(src=src, printer=printer, paper=paper))
    printing.save_printer_settings("EPSON", "80 mm receipt roll")
    business.save_business_profile("Different Now", "Elsewhere", "", True)
    assert bills.reprint_bill("RC/26-27/0003") == "EPSON"
    assert sha(seen["src"]) == all_pdf_hashes(env)["RC-26-27-0003.pdf"]  # the saved file itself, not a rebuild
    with pytest.raises(printing.PrinterError, match="could not be found"):
        bills.reprint_bill("RC/26-27/0999")


# ---------------------------------------------------------------- printing
def test_printer_settings_roundtrip(env):
    assert printing.get_printer_settings() == {"printer": "", "paper": printing.DEFAULT_PAPER}
    printing.save_printer_settings("HP LaserJet", "A4 sheet (receipt centred at top)")
    assert printing.get_printer_settings()["printer"] == "HP LaserJet"
    with pytest.raises(ValueError):
        printing.save_printer_settings("", "A4 sheet (receipt centred at top)")
    with pytest.raises(ValueError):
        printing.save_printer_settings("X", "Legal")


def test_layout_trim_and_paging():
    assert printing.layout_width("80 mm receipt roll", 576, 203) == (576, 0)          # driver narrower than 72mm
    w, left = printing.layout_width("80 mm receipt roll", 800, 203)
    assert w == round(72 / 25.4 * 203) and left == (800 - w) // 2                     # centred
    assert printing.layout_width("58 mm receipt roll (small print)", 576, 203)[0] < 400
    img = Image.new("RGB", (100, 500), "white")
    img.paste((0, 0, 0), (10, 10, 60, 100))
    assert printing.trim_bottom(img, 20).height == 120
    assert printing.trim_bottom(Image.new("RGB", (10, 10), "white"), 5).height == 10
    parts = printing.split_rows(Image.new("RGB", (10, 250)), 100)
    assert [p.height for p in parts] == [100, 100, 50]


def test_render_and_test_page(env):
    pages = printing.render_pdf_pages(bills.bill_pdf_path("RC/26-27/0001"), 400)
    assert len(pages) == 1 and pages[0].width == 400
    assert printing.render_pdf_pages(printing.build_test_pdf("My Printer", printing.DEFAULT_PAPER), 300)
    with pytest.raises(printing.PrinterError):
        printing.render_pdf_pages(b"garbage", 300)


def test_windows_absent_gives_readable_messages(env, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "win32print", None)  # forces ImportError
    monkeypatch.setitem(sys.modules, "win32ui", None)
    assert printing.list_printers()[0] == [] and printing.list_printers()[1]
    with pytest.raises(printing.PrinterError, match="install.bat"):
        printing.print_pdf(b"x", "P", printing.DEFAULT_PAPER)
    with pytest.raises(printing.PrinterError, match="No printer"):
        printing.print_pdf(b"x", "", printing.DEFAULT_PAPER)


class _FakeDC:
    def __init__(self, log): self.log = log
    def CreatePrinterDC(self, name): self.log.append(("dc", name))
    def GetDeviceCaps(self, cap): return {8: 576, 10: 400, 88: 203}[cap]
    def StartDoc(self, name): self.log.append(("start", name))
    def StartPage(self): self.log.append(("page",))
    def EndPage(self): pass
    def EndDoc(self): self.log.append(("end",))
    def AbortDoc(self): self.log.append(("abort",))
    def DeleteDC(self): self.log.append(("delete",))
    def GetHandleOutput(self): return 1234


def _fake_windows(monkeypatch, log, fail_on_draw=False):
    import sys, types
    con = types.SimpleNamespace(HORZRES=8, VERTRES=10, LOGPIXELSX=88)
    ui = types.SimpleNamespace(CreateDC=lambda: _FakeDC(log))
    def draw(self, handle, box):
        if fail_on_draw: raise OSError("spooler down")
        log.append(("draw", box))
    dib = type("Dib", (), {"__init__": lambda self, im: None, "draw": draw})
    monkeypatch.setitem(sys.modules, "win32con", con)
    monkeypatch.setitem(sys.modules, "win32ui", ui)
    monkeypatch.setitem(sys.modules, "PIL.ImageWin", types.SimpleNamespace(Dib=dib))
    import PIL; monkeypatch.setattr(PIL, "ImageWin", sys.modules["PIL.ImageWin"], raising=False)


def test_print_flow_with_fake_windows(env, monkeypatch):
    log = []; _fake_windows(monkeypatch, log)
    printing.print_pdf(bills.bill_pdf_path("RC/26-27/0002"), "EPSON TM", "80 mm receipt roll", "job1")
    kinds = [e[0] for e in log]
    assert kinds[:2] == ["dc", "start"] and kinds[-2:] == ["end", "delete"]
    draws = [e[1] for e in log if e[0] == "draw"]
    assert len(draws) == kinds.count("page") >= 1
    assert all(b[2] - b[0] == 576 and b[3] <= 400 for b in draws)   # fits printable width; pages <= printable height


def test_print_failure_is_reported_and_job_aborted(env, monkeypatch):
    log = []; _fake_windows(monkeypatch, log, fail_on_draw=True)
    with pytest.raises(printing.PrinterError, match="Could not print"):
        printing.print_test_page("EPSON TM", "80 mm receipt roll")
    assert ("abort",) in log and ("delete",) in log


def test_list_printers_with_fake_pywin32(monkeypatch):
    import sys, types
    fake = types.SimpleNamespace(PRINTER_ENUM_LOCAL=2, PRINTER_ENUM_CONNECTIONS=4,
                                 EnumPrinters=lambda f, n, l: [(0, "d", "Zebra", ""), (0, "d", "epson", ""), (0, "d", "Zebra", "")],
                                 GetDefaultPrinter=lambda: "epson")
    monkeypatch.setitem(sys.modules, "win32print", fake)
    assert printing.list_printers() == ([{"name": "epson", "is_default": True}, {"name": "Zebra", "is_default": False}], None)


# ---------------------------------------------------------------- printer status
def _fake_status_module(monkeypatch, status=0, attributes=0, error=None, hang=False):
    import sys, time, types

    class WinError(Exception):
        def __init__(self, code): super().__init__(code, "x"); self.winerror = code

    def open_printer(name):
        if hang: time.sleep(5)
        if error: raise WinError(error) if isinstance(error, int) else error
        return 1

    fake = types.SimpleNamespace(OpenPrinter=open_printer, ClosePrinter=lambda h: None,
                                 GetPrinter=lambda h, level: {"Status": status, "Attributes": attributes})
    monkeypatch.setitem(sys.modules, "win32print", fake)


def test_printer_status_states(monkeypatch):
    _fake_status_module(monkeypatch, status=0)
    assert printing.get_printer_status("P")["level"] == "ok"
    _fake_status_module(monkeypatch, status=0x80)                       # offline flag
    s = printing.get_printer_status("P"); assert s["level"] == "bad" and "not connected" in s["title"]
    _fake_status_module(monkeypatch, status=0, attributes=0x400)         # "use printer offline"
    assert printing.get_printer_status("P")["level"] == "bad"
    _fake_status_module(monkeypatch, status=0x1000)                      # not available
    assert printing.get_printer_status("P")["level"] == "bad"
    _fake_status_module(monkeypatch, status=0x10)                        # out of paper
    s = printing.get_printer_status("P"); assert s["level"] == "warn" and "is out of paper" in s["detail"]
    _fake_status_module(monkeypatch, status=0x10 | 0x400000)             # paper out + cover open
    d = printing.get_printer_status("P")["detail"]; assert "is out of paper" in d and "has its cover open" in d and " and " in d
    _fake_status_module(monkeypatch, status=0x200 | 0x400)               # busy / printing is NOT a problem
    assert printing.get_printer_status("P")["level"] == "ok"
    _fake_status_module(monkeypatch, error=1801)                         # printer removed
    s = printing.get_printer_status("Gone"); assert s["level"] == "bad" and "Gone" in s["detail"]
    _fake_status_module(monkeypatch, error=RuntimeError("boom"))
    assert printing.get_printer_status("P")["level"] == "off"


def test_printer_status_no_printer_no_windows_and_timeout(monkeypatch):
    import sys, time
    assert printing.get_printer_status("")["level"] == "off"
    monkeypatch.setitem(sys.modules, "win32print", None)                # not Windows
    assert printing.get_printer_status("P")["level"] == "off"
    _fake_status_module(monkeypatch, hang=True)                          # printer never answers
    t = time.time(); s = printing.get_printer_status("P", timeout=0.3)
    assert time.time() - t < 1.5 and s["level"] == "off" and "did not answer" in s["detail"]


# ---------------------------------------------------------------- GST rate
def test_gst_defaults_match_config(env):
    import config
    rates = business.get_gst_rates()
    assert rates == {"cgst": config.DEFAULT_CGST_RATE, "sgst": config.DEFAULT_SGST_RATE}


def test_gst_save_changes_future_orders_only(env):
    old_hashes = all_pdf_hashes(env)
    before = billing.save_order({1: {"name": "Americano", "price": 99.0, "quantity": 1}}, "Cash")
    assert before["cgst_rate"] == Decimal("2.5") and before["sgst_rate"] == Decimal("2.5")

    business.save_gst_rates(9, 9)
    assert business.get_gst_rates() == {"cgst": 9.0, "sgst": 9.0}

    after = billing.save_order({1: {"name": "Americano", "price": 99.0, "quantity": 1}}, "Cash")
    assert after["cgst_rate"] == Decimal("9") and after["sgst_rate"] == Decimal("9")
    assert after["cgst"] == Decimal("7.55") and after["sgst"] == Decimal("7.55")

    # nothing about the earlier bill's stored numbers, or any existing PDF, changed
    with db.get_connection() as conn:
        stored = conn.execute("SELECT cgst, sgst FROM orders WHERE invoice_number=?", (before["invoice"],)).fetchone()
    assert stored == (2.36, 2.35)
    assert all_pdf_hashes(env) == {**old_hashes,
                                   Path(before["invoice"].replace("/", "-") + ".pdf").name: sha(pdf_receipt.receipt_pdf_path(before["invoice"])),
                                   Path(after["invoice"].replace("/", "-") + ".pdf").name: sha(pdf_receipt.receipt_pdf_path(after["invoice"]))}


@pytest.mark.parametrize("cgst,sgst", [(-1, 2.5), (2.5, 25), ("abc", 2.5), (2.5, "x"), (21, 21)])
def test_gst_validation_rejects_bad_rates_and_changes_nothing(env, cgst, sgst):
    before = business.get_gst_rates()
    with pytest.raises(ValueError):
        business.save_gst_rates(cgst, sgst)
    assert business.get_gst_rates() == before


def test_gst_zero_rate_allowed(env):
    business.save_gst_rates(0, 0)
    assert business.get_gst_rates() == {"cgst": 0.0, "sgst": 0.0}
    order = billing.save_order({1: {"name": "Americano", "price": 99.0, "quantity": 1}}, "Cash")
    assert order["cgst"] == 0 and order["total"] == 99
