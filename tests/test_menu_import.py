"""Tests for the menu import, tab order, icons and the accent-insensitive duplicate check."""
import sqlite3
from pathlib import Path

import pytest

import billing
import db
import menu_admin
import menu_display
import menu_import
from menu_import import MenuImportError, apply_plan, plan_import, read_menu_csv

BOARD_FILE = Path(__file__).resolve().parents[1] / "new_menu.csv"
BOARD_CATEGORIES = ["Hot Brews", "Cold Brews", "Fresh Juice", "Fruit Shakes",
                    "Crush Shakes", "Iced Tea", "Sandwiches"]
BOARD_COUNTS = [6, 6, 4, 2, 3, 3, 8]


@pytest.fixture(autouse=True)
def backups_in_tmp(env, monkeypatch):
    monkeypatch.setattr(menu_import, "BACKUP_DIR", env / "backups")


def write_csv(env, text, name="menu.csv"):
    path = env / name
    path.write_text(text, encoding="utf-8")
    return path


def kinds(actions):
    result = {}
    for action in actions:
        result[action.kind] = result.get(action.kind, 0) + 1
    return result


def orders_snapshot():
    with db.get_connection() as conn:
        return (conn.execute("SELECT * FROM orders ORDER BY id").fetchall(),
                conn.execute("SELECT * FROM order_items ORDER BY id").fetchall())


def product_rows():
    with db.get_connection() as conn:
        return conn.execute("SELECT id, name, category, price, active FROM products ORDER BY id").fetchall()


# --------------------------------------------------------------------
# Reading the file
# --------------------------------------------------------------------

def test_the_shipped_board_menu_is_complete_and_in_board_order():
    rows = read_menu_csv(BOARD_FILE)
    assert len(rows) == 32
    assert list(dict.fromkeys(r.category for r in rows)) == BOARD_CATEGORIES
    per_category = [sum(1 for r in rows if r.category == c) for c in BOARD_CATEGORIES]
    assert per_category == BOARD_COUNTS
    price = {r.name: r.price for r in rows}
    assert price["Americano"] == 99 and price["Roddy's Signature Cold Coffee"] == 189
    assert price["Pomegranate (Anar)"] == 120 and price["Apple"] == 125 and price["Fresh Lime Soda"] == 79
    assert price["Roddy's Special"] == 200 and price["Bombay Stunt Masala"] == 180


def test_every_problem_in_a_file_is_reported_together_with_its_line_number(env):
    path = write_csv(env, "category,name,price\n"
                          "Hot Brews,Americano,99\n"          # line 2: fine
                          "Hot Brews,,99\n"                   # line 3: no name
                          "Hot Brews,Latte,free\n"            # line 4: price not a number
                          "Hot Brews,Mocha,-5\n"              # line 5: negative
                          ",Chai,40\n"                        # line 6: no category
                          "Hot Brews,americano,120\n"         # line 7: same item as line 2
                          "Hot Brews,Cafe Au Lait,80\n"
                          "Hot Brews,café au lait,85\n")      # line 9: same as line 8 ignoring accents
    with pytest.raises(MenuImportError) as problem:
        read_menu_csv(path)
    message = str(problem.value)
    for line in ("line 3", "line 4", "line 5", "line 6", "line 7", "line 9"):
        assert line in message
    assert "line 2" not in message.replace("on line 2", "")


def test_the_header_must_be_exactly_category_name_price(env):
    with pytest.raises(MenuImportError, match="category,name,price"):
        read_menu_csv(write_csv(env, "item,cost\nTea,10\n"))
    with pytest.raises(MenuImportError, match="no items"):
        read_menu_csv(write_csv(env, "category,name,price\n"))


def test_blank_lines_and_an_excel_byte_order_mark_are_fine(env):
    path = env / "excel.csv"
    path.write_bytes("\ufeffcategory,name,price\r\nHot Brews,Chai,40\r\n\r\n".encode("utf-8"))
    assert [r.name for r in read_menu_csv(path)] == ["Chai"]


# --------------------------------------------------------------------
# Planning (nothing is written)
# --------------------------------------------------------------------

def test_the_board_menu_adds_20_items_and_leaves_the_12_existing_ones_alone(env):
    before = product_rows()
    plan = plan_import(read_menu_csv(BOARD_FILE))
    assert kinds(plan) == {"add": 20, "unchanged": 12}
    assert product_rows() == before                       # previewing wrote nothing


def test_items_are_matched_ignoring_accents_and_keep_their_own_spelling(env):
    plan = plan_import(read_menu_csv(write_csv(
        env, "category,name,price\nHot Brews,Cafe Latte,130\nCold Brews,ICED CAFE LATTE,120\n")))
    latte, iced = plan[0], plan[1]
    assert (latte.kind, latte.name) == ("unchanged", "Café Latte")
    assert (iced.kind, iced.name) == ("unchanged", "Iced Café Latte")
    assert "keeps its name" in latte.note


def test_a_changed_price_or_category_is_detected(env):
    plan = plan_import(read_menu_csv(write_csv(
        env, "category,name,price\nHot Brews,Cappuccino,140\nCold Brews,Flat White,130\n"
             "Hot Brews,Americano,120\n")))
    by_name = {a.name: a for a in plan if a.kind != "unchanged"}
    assert (by_name["Cappuccino"].kind, by_name["Cappuccino"].old_price) == ("price", 130.0)
    assert by_name["Flat White"].kind == "category"
    assert by_name["Americano"].kind == "price"


def test_items_missing_from_the_file_are_left_alone_unless_you_ask(env):
    rows = read_menu_csv(write_csv(env, "category,name,price\nHot Brews,Americano,99\n"))
    assert kinds(plan_import(rows)) == {"unchanged": 12}
    assert kinds(plan_import(rows, hide_missing=True)) == {"unchanged": 1, "hide": 11}


def test_a_hidden_item_that_is_on_the_list_is_shown_again(env):
    menu_admin.set_active(menu_admin.list_products()[0]["id"], False)          # hide Americano
    plan = plan_import(read_menu_csv(write_csv(env, "category,name,price\nHot Brews,Americano,99\n")))
    assert plan[0].kind == "reactivate"
    apply_plan(plan)
    assert product_rows()[0][4] == 1


def test_two_existing_items_that_differ_only_by_accent_stop_the_import(env):
    with db.get_connection() as conn:       # the situation the old duplicate check allowed
        conn.execute("INSERT INTO products (name, category, price, active) VALUES ('Cafe Latte', 'Hot Brews', 130, 1)")
    with pytest.raises(MenuImportError, match="differ only by accents"):
        plan_import(read_menu_csv(BOARD_FILE))


# --------------------------------------------------------------------
# Applying
# --------------------------------------------------------------------

def test_applying_the_board_menu_gives_seven_tabs_in_board_order_with_the_right_counts(env):
    apply_plan(plan_import(read_menu_csv(BOARD_FILE)))

    products = billing.get_products()
    assert len(products) == 32
    counter_order = list(dict.fromkeys(row[2] for row in products))
    assert counter_order == BOARD_CATEGORIES        # 'Sandwiches' stays last, not third
    assert [sum(1 for p in products if p[2] == c) for c in BOARD_CATEGORIES] == BOARD_COUNTS
    assert menu_admin.list_categories() == BOARD_CATEGORIES      # Settings shows the same order


def test_applying_twice_changes_nothing_the_second_time(env):
    apply_plan(plan_import(read_menu_csv(BOARD_FILE)))
    snapshot = product_rows()
    second = plan_import(read_menu_csv(BOARD_FILE))
    assert kinds(second) == {"unchanged": 32}
    assert apply_plan(second)["backup"] is None              # nothing to change, so no backup either
    assert product_rows() == snapshot


def test_a_new_price_applies_to_future_bills_and_never_rewrites_old_ones(env):
    before = orders_snapshot()
    apply_plan(plan_import(read_menu_csv(write_csv(env, "category,name,price\nHot Brews,Cappuccino,140\n"))))

    assert orders_snapshot() == before                       # every saved bill and line is untouched
    saved = billing.save_order({2: {"name": "Cappuccino", "price": 140, "quantity": 1}}, "Cash")
    assert saved["items"][0]["price"] == 140
    assert [p for p in billing.get_products() if p[1] == "Cappuccino"][0][3] == 140


def test_hiding_missing_items_hides_but_never_deletes_them(env):
    before = orders_snapshot()
    rows = read_menu_csv(write_csv(env, "category,name,price\nHot Brews,Americano,99\n"))
    apply_plan(plan_import(rows, hide_missing=True))

    assert [p[1] for p in billing.get_products()] == ["Americano"]
    assert len(menu_admin.list_products()) == 12             # the others are still there, just hidden
    assert orders_snapshot() == before


def test_a_failure_part_way_changes_nothing(env, monkeypatch):
    before = product_rows()
    calls = {"n": 0}
    real = menu_import._apply_action

    def fail_on_the_fifth(conn, action):
        calls["n"] += 1
        if calls["n"] == 5:
            raise RuntimeError("disk problem")
        real(conn, action)

    monkeypatch.setattr(menu_import, "_apply_action", fail_on_the_fifth)
    with pytest.raises(RuntimeError):
        apply_plan(plan_import(read_menu_csv(BOARD_FILE)))
    assert product_rows() == before                          # not even the first four stayed


def test_a_backup_of_the_old_menu_is_saved_before_anything_changes(env):
    result = apply_plan(plan_import(read_menu_csv(BOARD_FILE)))
    backup = result["backup"]
    assert backup.is_file() and backup.parent == env / "backups"
    copy = sqlite3.connect(backup)
    assert copy.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 12      # the menu as it was
    assert copy.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 12
    copy.close()
    assert len(product_rows()) == 32


# --------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------

def test_the_command_line_previews_by_default(env, capsys):
    assert menu_import.main([str(BOARD_FILE)]) == 0
    output = capsys.readouterr().out
    assert "Nothing was changed" in output
    assert "INR 99" in output
    assert len(product_rows()) == 12


def test_the_command_line_applies_only_when_asked(env, capsys):
    assert menu_import.main([str(BOARD_FILE), "--apply"]) == 0
    assert "Backup saved" in capsys.readouterr().out
    assert len(product_rows()) == 32


def test_the_command_line_explains_a_bad_file_and_changes_nothing(env, capsys):
    bad = write_csv(env, "category,name,price\nHot Brews,Tea,abc\n")
    assert menu_import.main([str(bad), "--apply"]) == 1
    assert "line 2" in capsys.readouterr().out
    assert len(product_rows()) == 12
    assert menu_import.main([str(env / "missing.csv")]) == 1


# --------------------------------------------------------------------
# Manage Menu: duplicates, categories and order
# --------------------------------------------------------------------

@pytest.mark.parametrize("typed", ["Cafe Latte", "CAFE LATTE", "  cafe   latte ", "Café Latte"])
def test_a_menu_item_cannot_be_added_twice_even_with_accents_or_capitals_changed(env, typed):
    with pytest.raises(ValueError, match="already an item called “Café Latte”"):
        menu_admin.add_product(typed, "Hot Brews", 130)


def test_curly_and_straight_apostrophes_are_the_same_item(env):
    with pytest.raises(ValueError, match="already an item"):
        menu_admin.add_product("Roddy’s Signature Coffee", "Hot Brews", 159)


def test_a_category_typed_in_a_different_style_joins_the_existing_tab(env):
    menu_admin.add_product("Test Item", "hot  BREWS", 50)
    assert menu_admin.list_categories() == ["Hot Brews", "Cold Brews"]


def test_an_item_can_still_be_renamed_to_a_different_spelling_of_itself(env):
    item = [p for p in menu_admin.list_products() if p["name"] == "Café Latte"][0]
    assert menu_admin.update_product(item["id"], "Cafe Latte", "Hot Brews", 130) is True


def test_tab_order_follows_the_menu_and_not_hard_coded_names(env):
    menu_admin.add_product("Orange", "Fresh Juice", 99)
    menu_admin.add_product("Paneer Heist", "Sandwiches", 120)       # used to jump to third place
    menu_admin.add_product("Banana", "Fruit Shakes", 110)
    assert menu_admin.list_categories() == ["Hot Brews", "Cold Brews", "Fresh Juice", "Sandwiches", "Fruit Shakes"]


def test_hiding_an_items_never_moves_its_tab(env):
    for item in menu_admin.list_products():
        if item["category"] == "Hot Brews":
            menu_admin.set_active(item["id"], False)
    assert list(dict.fromkeys(r[2] for r in billing.get_products())) == ["Cold Brews"]
    for item in menu_admin.list_products():
        menu_admin.set_active(item["id"], True)
    assert menu_admin.list_categories() == ["Hot Brews", "Cold Brews"]


# --------------------------------------------------------------------
# Icons and tab rows
# --------------------------------------------------------------------

@pytest.mark.parametrize("category,icon", [
    ("Hot Brews", "☕"), ("Cold Brews", "🥤"), ("Fresh Juice", "🍊"), ("Fruit Shakes", "🍌"),
    ("Crush Shakes", "🍓"), ("Iced Tea", "🍹"), ("Sandwiches", "🥪"), ("Sandwich", "🥪"),
    ("Desserts", "🍰"), ("Something New", menu_display.DEFAULT_ICON), ("", menu_display.DEFAULT_ICON),
])
def test_every_board_category_has_its_own_icon_and_new_ones_get_a_default(category, icon):
    assert menu_display.category_icon(category) == icon


def test_all_seven_board_categories_have_different_icons():
    icons = [menu_display.category_icon(c) for c in BOARD_CATEGORIES]
    assert len(set(icons)) == 7


@pytest.mark.parametrize("count,expected", [
    (0, []), (1, [1]), (3, [3]), (5, [5]), (6, [4, 2]), (7, [4, 3]), (8, [4, 4]), (9, [4, 4, 1]),
])
def test_tabs_stay_on_one_row_up_to_five_and_then_wrap_into_rows_of_four(count, expected):
    rows = menu_display.tab_rows([f"C{i}" for i in range(count)])
    assert [len(row) for row in rows] == expected
    assert [name for row in rows for name in row] == [f"C{i}" for i in range(count)]     # none lost, order kept
