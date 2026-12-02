import concurrent.futures as cf
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from config import settings
from database import SessionLocal
from main import app
from models import Notification, OrderReminder
from services import reminder_service as rs, scheduler
from tests.helpers import db_update_order, make_shop, place, set_status


@pytest.fixture(scope="module")
def shop_owner(client, make_account):
    o = make_account("RESTAURANT_OWNER")
    return {"owner": o, "shop": make_shop(client, o, "Reminder Diner")}


def age(order_id, minutes):
    db_update_order(order_id, paid_at=datetime.now(timezone.utc) - timedelta(minutes=minutes))


def check(now=None):
    with SessionLocal() as db:
        return rs.check_stale_orders(db, now)


def reminders_for(order_id):
    with SessionLocal() as db:
        return db.scalar(select(func.count(OrderReminder.id)).where(OrderReminder.order_id == order_id))


def owner_reminder_notes(client, owner, order_id):
    items = client.get("/notifications?page_size=100", headers=owner.headers).json()["items"]
    return [n for n in items if n["type"] == "ORDER_REMINDER" and n["order_id"] == order_id]


def test_stale_pending_order_triggers_a_complete_reminder(client, make_account, shop_owner):
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    cust = make_account("CUSTOMER")
    o = place(client, cust, shop)
    assert o["order_number"] and not owner_reminder_notes(client, owner, o["id"])
    assert o["id"] not in check()  # just paid: nothing to remind about yet
    age(o["id"], 25)
    assert o["id"] in check()
    notes = owner_reminder_notes(client, owner, o["id"])
    assert len(notes) == 1
    n = notes[0]
    assert o["order_number"] in n["title"] and n["is_read"] is False
    for part in (o["order_number"], f"ID {o['id']}", "Reminder Diner", "25 minutes", "Action required", "accept or reject"):
        assert part in n["message"], f"missing {part!r} in {n['message']!r}"
    with SessionLocal() as db:
        row = db.scalar(select(OrderReminder).where(OrderReminder.order_id == o["id"]))
        assert row.status == "PENDING" and 24 <= row.minutes_waiting <= 26


def test_same_unchanged_order_is_reminded_only_once(client, make_account, shop_owner):
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    o = place(client, make_account("CUSTOMER"), shop)
    age(o["id"], 40)
    assert o["id"] in check()
    for later in (0, 30, 600):  # repeated ticks, even hours later: still unchanged -> no new reminder
        assert o["id"] not in check(datetime.now(timezone.utc) + timedelta(minutes=later))
    assert len(owner_reminder_notes(client, owner, o["id"])) == 1 and reminders_for(o["id"]) == 1


def test_concurrent_checks_create_exactly_one_reminder(client, make_account, shop_owner):
    """Two app instances (or overlapping ticks) racing on the same stale order: the DB constraint picks one winner."""
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    o = place(client, make_account("CUSTOMER"), shop)
    age(o["id"], 30)
    with cf.ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda _: check(), range(6)))
    assert sum(o["id"] in r for r in results) == 1
    assert reminders_for(o["id"]) == 1 and len(owner_reminder_notes(client, owner, o["id"])) == 1


def test_only_orders_that_need_a_decision_are_reminded(client, make_account, shop_owner):
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    cust = make_account("CUSTOMER")
    unpaid = place(client, cust, shop, pay=False)       # not paid -> the restaurant can't even see it
    fresh = place(client, cust, shop)                   # paid a moment ago
    accepted = place(client, cust, shop)                # restaurant already reacted
    set_status(client, owner, accepted["id"], "ACCEPTED")
    cancelled = place(client, cust, shop)
    client.post(f"/orders/{cancelled['id']}/cancel", json={}, headers=cust.headers)
    rejected = place(client, cust, shop)
    set_status(client, owner, rejected["id"], "REJECTED", "no stock")
    age(accepted["id"], 60); age(cancelled["id"], 60); age(rejected["id"], 60)
    db_update_order(unpaid["id"], created_at=datetime.now(timezone.utc) - timedelta(minutes=90))
    reminded = set(check())
    for o in (unpaid, fresh, accepted, cancelled, rejected):
        assert o["id"] not in reminded and reminders_for(o["id"]) == 0


def test_reminder_goes_to_the_right_owner_only(client, make_account, shop_owner):
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    other_owner, cust = make_account("RESTAURANT_OWNER"), make_account("CUSTOMER")
    o = place(client, cust, shop)
    age(o["id"], 20)
    check()
    assert len(owner_reminder_notes(client, owner, o["id"])) == 1
    assert owner_reminder_notes(client, other_owner, o["id"]) == [] and owner_reminder_notes(client, cust, o["id"]) == []
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Notification.id)).where(Notification.order_id == o["id"], Notification.type == "ORDER_REMINDER")) == 1


def test_threshold_is_configurable(client, make_account, shop_owner, monkeypatch):
    shop = shop_owner["shop"]
    o = place(client, make_account("CUSTOMER"), shop)
    age(o["id"], 7)
    assert o["id"] not in check()  # default 10 minutes
    monkeypatch.setattr(settings, "REMINDER_AFTER_MINUTES", 5)
    assert o["id"] in check()


def test_humanized_waiting_time():
    assert rs.humanize_minutes(1) == "1 minute" and rs.humanize_minutes(12) == "12 minutes"
    assert rs.humanize_minutes(60) == "1 hour" and rs.humanize_minutes(65) == "1 hour 5 minutes" and rs.humanize_minutes(125) == "2 hours 5 minutes"


def test_scheduler_runs_the_job_and_never_duplicates(client, make_account, shop_owner):
    owner, shop = shop_owner["owner"], shop_owner["shop"]
    o = place(client, make_account("CUSTOMER"), shop)
    age(o["id"], 30)
    sched = scheduler.start_scheduler(interval_seconds=1)
    try:
        assert scheduler.is_running() and sched.get_job("stale_order_reminders") is not None
        deadline = time.time() + 8
        while time.time() < deadline and not owner_reminder_notes(client, owner, o["id"]):
            time.sleep(0.25)
        assert len(owner_reminder_notes(client, owner, o["id"])) == 1, "the scheduled job should have produced the reminder"
        time.sleep(3.2)  # at least three more ticks
        assert len(owner_reminder_notes(client, owner, o["id"])) == 1 and reminders_for(o["id"]) == 1
        assert scheduler.start_scheduler() is sched  # starting twice doesn't create a second scheduler
    finally:
        scheduler.stop_scheduler()
    assert not scheduler.is_running()


def test_a_failing_tick_does_not_kill_the_schedule(monkeypatch, caplog):
    def boom(db, now=None):
        raise RuntimeError("database exploded")
    monkeypatch.setattr(rs, "check_stale_orders", boom)
    assert scheduler.run_reminder_job() == 0  # swallowed + logged
    assert any("Reminder job failed" in r.getMessage() for r in caplog.records)


def test_scheduler_starts_and_stops_with_the_app(monkeypatch):
    monkeypatch.setattr(settings, "REMINDERS_ENABLED", True)
    with TestClient(app) as c:
        assert c.get("/health").json()["services"]["reminders_running"] is True
    assert scheduler.is_running() is False
