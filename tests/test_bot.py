"""
Tests for telegram_bot.py. No Telegram connection is made: the handlers are
called directly with stand-in update objects, against the sample database.

Skipped automatically if the bot's packages are not installed.
"""
import asyncio
import re
from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip("telegram")
pytest.importorskip("apscheduler")
pytest.importorskip("dotenv")

import telegram_bot as bot  # noqa: E402  (must come after the importorskip lines)

OWNER = 111


class FakeMessage:
    def __init__(self):
        self.replies = []

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)


def run(handler, user_id, *args):
    """Call a command handler like Telegram would; return everything it replied."""
    message = FakeMessage()
    update = SimpleNamespace(effective_user=SimpleNamespace(id=user_id), message=message)
    asyncio.run(handler(update, SimpleNamespace(args=list(args))))
    return "\n".join(message.replies)


def units_sold(text):
    """{'Cappuccino': 4, ...} from the '• Name × N' lines of a report."""
    return {name: int(qty) for name, qty in re.findall(r"• (.+?) × (\d+)", text)}


@pytest.fixture()
def owner(monkeypatch):
    monkeypatch.setattr(bot, "ALLOWED_USER_IDS", {OWNER})


# --------------------------------------------------------------------
# Start-up and settings
# --------------------------------------------------------------------

def test_the_module_can_be_imported_without_a_token():
    # It used to raise at import time, which made the helpers untestable.
    assert hasattr(bot, "main") and hasattr(bot, "parse_date_text")


def test_main_refuses_to_start_without_a_token(monkeypatch):
    monkeypatch.setattr(bot, "BOT_TOKEN", None)
    monkeypatch.setattr(bot, "configure_logging", lambda: None)
    with pytest.raises(SystemExit) as stopped:
        bot.main()
    assert ".env" in str(stopped.value)


@pytest.mark.parametrize("text,expected", [
    ("20/09/26", date(2026, 9, 20)),
    ("20/09/2026", date(2026, 9, 20)),
    ("1/2/26", date(2026, 2, 1)),
    (" 05/11/2026 ", date(2026, 11, 5)),
])
def test_dates_are_read_as_day_month_year(text, expected):
    assert bot.parse_date_text(text) == expected


@pytest.mark.parametrize("text", ["31/02/26", "99/99/99", "abc", "1/2", "2026-09-20", ""])
def test_bad_dates_are_refused(text):
    with pytest.raises(ValueError):
        bot.parse_date_text(text)


@pytest.mark.parametrize("text,expected", [
    ("22:00", (22, 0)), ("7:05", (7, 5)), (" 23:59 ", (23, 59)), ("00:00", (0, 0)),
])
def test_report_time_is_read_as_24_hour_hh_mm(text, expected):
    assert bot.parse_report_time(text) == expected


@pytest.mark.parametrize("text", ["24:00", "12:60", "noon", "10pm", "10", "", None])
def test_bad_report_times_are_refused(text):
    with pytest.raises(ValueError):
        bot.parse_report_time(text)


def scheduled_trigger(monkeypatch, setting):
    """Start the scheduler the way the bot does and return the daily job's schedule."""
    if setting is None:
        monkeypatch.delenv("DAILY_REPORT_TIME", raising=False)
    else:
        monkeypatch.setenv("DAILY_REPORT_TIME", setting)

    async def start():
        application = SimpleNamespace(bot_data={})
        await bot.post_init(application)
        scheduler = application.bot_data["daily_report_scheduler"]
        try:
            return str(scheduler.get_job("daily_report").trigger)
        finally:
            scheduler.shutdown(wait=False)

    return asyncio.run(start())


def test_daily_report_defaults_to_10pm_as_its_name_and_messages_say(monkeypatch):
    # It was actually firing at 20:17 while logging "10:00 PM".
    trigger = scheduled_trigger(monkeypatch, None)
    assert "hour='22'" in trigger and "minute='0'" in trigger


def test_daily_report_time_can_be_set_in_the_env_file(monkeypatch):
    trigger = scheduled_trigger(monkeypatch, "21:45")
    assert "hour='21'" in trigger and "minute='45'" in trigger


def test_a_mistyped_report_time_falls_back_instead_of_stopping_the_bot(monkeypatch):
    trigger = scheduled_trigger(monkeypatch, "ten pm")
    assert "hour='22'" in trigger


# --------------------------------------------------------------------
# Who may use it
# --------------------------------------------------------------------

def test_strangers_get_nothing_but_a_refusal(env, owner):
    reply = run(bot.range_command, 999, "19/09/26", "to", "20/09/26")
    assert "Access denied" in reply
    assert "₹" not in reply and "Bills" not in reply


def test_nobody_is_allowed_when_no_ids_are_configured(env, monkeypatch):
    monkeypatch.setattr(bot, "ALLOWED_USER_IDS", set())
    assert "Access denied" in run(bot.date_command, OWNER, "20/09/26")


def test_pos_start_notice_is_sent_to_each_authorized_user(monkeypatch):
    monkeypatch.setattr(bot, "ALLOWED_USER_IDS", {OWNER, 222})
    sent = []

    async def send_message(**kwargs):
        sent.append(kwargs)

    application = SimpleNamespace(bot=SimpleNamespace(send_message=send_message))
    asyncio.run(bot.send_pos_started_notice(application))

    assert {message["chat_id"] for message in sent} == {OWNER, 222}
    for message in sent:
        assert "POS app started on this PC" in message["text"]
        assert re.search(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2} (AM|PM)", message["text"])


# --------------------------------------------------------------------
# The reports themselves
# --------------------------------------------------------------------

def test_a_range_report_lists_every_item_sold_including_the_last_day(env, owner):
    # Regression for the end-date bug, through the real /range command:
    # the bills said 12 but the item list used to stop at the 19th (6 units).
    reply = run(bot.range_command, OWNER, "19/09/26", "to", "20/09/26")

    assert "Bills: 12" in reply and "2,328.92" in reply
    assert sum(units_sold(reply).values()) == 18


def test_a_month_report_includes_the_last_day_of_the_month(env, owner, add_sale):
    add_sale("2026-09-30 12:00:00", ("Americano", 99.0, 5))   # the 30th is the end of the month

    reply = run(bot.month_command, OWNER, "09/2026")

    assert "Bills: 13" in reply
    assert units_sold(reply)["Americano"] == 6                # 1 earlier + 5 on the 30th


def test_a_day_report_matches_its_summary(env, owner):
    reply = run(bot.date_command, OWNER, "20/09/26")
    assert "Bills: 9" in reply
    assert sum(units_sold(reply).values()) == 12


def test_a_day_with_no_sales_says_so(env, owner):
    assert "No sales recorded" in run(bot.date_command, OWNER, "21/09/26")


# --------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------

def test_bad_input_gets_a_helpful_usage_message(env, owner):
    assert "Invalid date" in run(bot.date_command, OWNER, "99/99/99")
    assert "Invalid month" in run(bot.month_command, OWNER, "13/2026")
    assert "Invalid range" in run(bot.range_command, OWNER, "20/09/26", "to", "19/09/26")  # backwards


def test_a_database_failure_is_logged_not_sent_to_telegram(env, owner, monkeypatch, caplog):
    def explode(*args, **kwargs):
        raise RuntimeError(r"C:\shop\secret_path exploded")
    monkeypatch.setattr(bot, "get_date_summary", explode)

    reply = run(bot.date_command, OWNER, "20/09/26")

    assert "secret_path" not in reply                 # nothing internal leaks into the chat
    assert "Invalid date" not in reply                # and it is not blamed on the user
    assert "bot.log" in reply
    assert any(
        record.exc_info and "secret_path" in str(record.exc_info[1]) for record in caplog.records
    )                                                 # the real cause is kept for the owner
