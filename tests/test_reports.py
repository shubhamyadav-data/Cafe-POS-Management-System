"""
Tests for reports.py - the numbers the dashboard and the Telegram bot show.

Facts about the sample data in tests/fixtures (12 bills, 18 units):
  19 Sep 2026:  3 bills, 6 units,  sales 745.50
  20 Sep 2026:  9 bills, 12 units, sales 1583.42
"""
from datetime import date, timedelta

import pytest

import db
import reports
import billing
import menu_admin

D19, D20, D21 = date(2026, 9, 19), date(2026, 9, 20), date(2026, 9, 21)


def bills_and_subtotal(start, end):
    """Straight SQL over the same days, as an independent check on reports.py."""
    with db.get_connection() as conn:
        return conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(subtotal), 0) FROM orders "
            "WHERE order_date >= ? AND order_date < ?",
            (start.isoformat(), (end + timedelta(days=1)).isoformat()),
        ).fetchone()


# --------------------------------------------------------------------
# The end-date bug: item lists used to drop the last day of a range
# --------------------------------------------------------------------

def test_range_item_list_includes_the_end_date(env):
    # Regression. With end_date treated as exclusive, 19-20 Sep reported
    # only the 6 units sold on the 19th and silently dropped the 20th.
    items = reports.get_order_items(start_date=D19, end_date=D20)
    assert items.quantity_sold.sum() == 18
    assert items.quantity_sold.sum() == reports.get_order_items().quantity_sold.sum()


@pytest.mark.parametrize("start,end", [(D19, D19), (D20, D20), (D19, D20), (D19, D21)])
def test_item_lists_and_summaries_cover_the_same_days(env, start, end):
    summary = reports.get_range_summary(start, end)
    items = reports.get_order_items(start_date=start, end_date=end)
    bills, subtotal = bills_and_subtotal(start, end)

    assert summary["bills"] == bills
    assert items.revenue.sum() == pytest.approx(subtotal)  # pre-tax items = pre-tax bills


def test_one_day_matches_a_range_of_that_day(env):
    for day in (D19, D20):
        single = reports.get_order_items(order_date=day).reset_index(drop=True)
        ranged = reports.get_order_items(start_date=day, end_date=day).reset_index(drop=True)
        assert single.equals(ranged)


# --------------------------------------------------------------------
# What a lone start_date or end_date means (documented, so pinned here)
# --------------------------------------------------------------------

def test_items_with_only_a_start_date_run_onward(env):
    # The dashboard's "last 7 days" depends on this.
    assert reports.get_order_items(start_date=D19).quantity_sold.sum() == 18
    assert reports.get_order_items(start_date=D20).quantity_sold.sum() == 12
    assert reports.get_order_items(start_date=D21).empty


def test_items_with_only_an_end_date_run_up_to_and_including_it(env):
    assert reports.get_order_items(end_date=D19).quantity_sold.sum() == 6
    assert reports.get_order_items(end_date=D20).quantity_sold.sum() == 18


def test_product_revenue_excludes_gst_included_in_menu_price(env):
    product_id = menu_admin.add_product("GST Inclusive Test", "Test", 105)
    order = billing.save_order(
        {product_id: {"name": "GST Inclusive Test", "price": 105, "quantity": 1}},
        "Cash",
    )

    product = reports.get_order_items().set_index("product_name").loc["GST Inclusive Test"]
    category = reports.get_category_sales().set_index("category").loc["Test"]
    assert order["total"] == 105
    assert order["subtotal"] == 100
    assert product["revenue"] == 100
    assert category["revenue"] == 100


def test_payments_and_categories_with_only_a_start_date_mean_that_day(env):
    assert reports.get_payment_breakdown(start_date=D19)["count"].sum() == 3
    assert reports.get_payment_breakdown(start_date=D20)["count"].sum() == 9
    assert reports.get_category_sales(start_date=D19).quantity.sum() == 6


def test_payments_and_categories_cover_everything_without_dates(env):
    payments = reports.get_payment_breakdown()
    assert payments["count"].sum() == 12
    assert payments["total"].sum() == pytest.approx(reports.get_range_summary(D19, D21)["sales"])

    categories = reports.get_category_sales()
    assert categories.quantity.sum() == 18
    assert categories.revenue.sum() == pytest.approx(reports.get_order_items().revenue.sum())


def test_demo_orders_are_excluded_by_default_and_can_be_included(env, add_sale):
    order_id = add_sale("2026-09-20 12:00:00", ("Americano", 99, 1))
    with db.get_connection() as conn:
        conn.execute("UPDATE orders SET invoice_number = 'DEMO/test' WHERE id = ?", (order_id,))

    assert len(reports.get_orders()) == 12
    assert len(reports.get_orders(include_demo=True)) == 13
    assert reports.get_date_summary(D20)["bills"] == 9
    assert reports.get_date_summary(D20, include_demo=True)["bills"] == 10
    assert reports.get_order_items(D20).quantity_sold.sum() == 12
    assert reports.get_order_items(D20, include_demo=True).quantity_sold.sum() == 13
    assert reports.get_payment_breakdown(D20)["count"].sum() == 9
    assert reports.get_payment_breakdown(D20, include_demo=True)["count"].sum() == 10


# --------------------------------------------------------------------
# Summaries
# --------------------------------------------------------------------

def test_date_summary_values(env):
    summary = reports.get_date_summary(D20)
    assert summary["bills"] == 9
    assert summary["sales"] == pytest.approx(1583.42)
    assert summary["tax"] == pytest.approx(summary["cgst"] + summary["sgst"])
    assert summary["average_bill"] == round(summary["sales"] / summary["bills"], 2)


def test_summary_money_is_rounded_to_paise(env):
    # A raw SUM over REAL columns can return 480.91999999999996.
    for summary in (reports.get_date_summary(D19), reports.get_range_summary(D19, D21),
                    reports.get_month_summary(2026, 9)):
        for key in ("sales", "cgst", "sgst", "tax", "average_bill"):
            assert summary[key] == round(summary[key], 2)


def test_a_day_with_no_sales_is_all_zeros(env):
    assert reports.get_date_summary(D21) == {
        "bills": 0, "sales": 0, "cgst": 0, "sgst": 0, "tax": 0, "average_bill": 0,
    }


def test_today_summary_has_the_same_fields_as_every_other_summary(env):
    assert set(reports.get_today_summary()) == set(reports.get_date_summary(D20))


# --------------------------------------------------------------------
# Day, month and year edges
# --------------------------------------------------------------------

def test_range_includes_the_whole_of_its_last_day(env, add_sale):
    add_sale("2026-09-30 23:59:59")
    assert reports.get_range_summary(D19, date(2026, 9, 30))["bills"] == 13
    assert reports.get_range_summary(D19, date(2026, 9, 29))["bills"] == 12


def test_midnight_belongs_to_the_new_day(env, add_sale):
    add_sale("2026-09-30 23:59:59")
    add_sale("2026-10-01 00:00:00")
    assert reports.get_month_summary(2026, 9)["bills"] == 13
    assert reports.get_month_summary(2026, 10)["bills"] == 1


def test_december_rolls_into_the_next_year(env, add_sale):
    add_sale("2026-12-31 23:00:00")
    add_sale("2027-01-01 00:00:00")
    assert reports.get_month_summary(2026, 12)["bills"] == 1
    assert reports.get_month_summary(2027, 1)["bills"] == 1


def test_an_impossible_month_is_rejected(env):
    with pytest.raises(ValueError):
        reports.get_month_summary(2026, 13)


# --------------------------------------------------------------------
# Trend and hourly
# --------------------------------------------------------------------

def test_trend_lists_every_calendar_day_including_quiet_ones(env):
    trend = reports.get_daily_sales_trend(5, end_date=D21)
    assert list(trend.columns) == ["order_date", "orders_count", "sales"]
    assert list(trend.order_date) == [
        "2026-09-17", "2026-09-18", "2026-09-19", "2026-09-20", "2026-09-21",
    ]
    assert list(trend.orders_count) == [0, 0, 3, 9, 0]
    assert list(trend.sales) == pytest.approx([0, 0, 745.5, 1583.42, 0])


def test_trend_keeps_its_columns_when_there_is_no_data(env):
    trend = reports.get_daily_sales_trend(3, end_date=date(2020, 1, 3))
    assert list(trend.columns) == ["order_date", "orders_count", "sales"]
    assert len(trend) == 3 and trend.orders_count.sum() == 0


def test_trend_needs_at_least_one_day(env):
    with pytest.raises(ValueError):
        reports.get_daily_sales_trend(0)


def test_hourly_sales_add_up_to_the_day(env):
    hourly = reports.get_hourly_sales(D20)
    assert hourly.orders_count.sum() == 9
    assert hourly.sales.sum() == pytest.approx(reports.get_date_summary(D20)["sales"])
    assert list(hourly.hour) == sorted(hourly.hour)
    assert all(len(hour) == 5 and hour.endswith(":00") for hour in hourly.hour)
    assert reports.get_hourly_sales().orders_count.sum() == 12
