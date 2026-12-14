from datetime import date

from agent.book import OrderFact, build_book, make_tag, parse_tag


def fact(tag, side, qty, price, t, status="filled"):
    return OrderFact(tag, side, status, qty, price, t)


def test_tag_roundtrip():
    t = make_tag("buy", 7, "AMD", 95.5, 120.25, date(2026, 12, 15))
    p = parse_tag(t)
    assert (p.kind, p.plan_id, p.symbol, p.stop, p.target, p.day) == ("buy", 7, "AMD", 95.5, 120.25, date(2026, 12, 15))
    assert len(t) <= 128
    assert parse_tag("some-other-order") is None


def test_book_ignores_untagged_and_tracks_cash_partial_and_stop():
    d = date(2026, 12, 15)
    orders = [
        fact("manual-aapl", "buy", 5, 180.0, "2026-06-05T08:00:00"),
        fact(make_tag("buy", 1, "AMD", 95.0, 110.0, d), "buy", 0.1, 100.0, "2026-12-15T14:31:00"),
        fact(make_tag("stop", 1, "AMD", 96.0, 110.0, d), "sell", 0, None, "2026-12-16T13:00:00", "expired"),
        fact(make_tag("tp", 1, "AMD", 100.0, 110.0, d), "sell", 0.05, 110.0, "2026-12-17T15:00:00"),
    ]
    b = build_book(orders, 50.0)
    assert set(b.positions) == {"AMD"}
    p = b.positions["AMD"]
    assert abs(p.qty - 0.05) < 1e-9 and p.partial_done and p.stop == 100.0
    assert abs(b.cash - (50 - 10 + 5.5)) < 1e-9
    assert abs(b.realized_pnl - 0.5) < 1e-9
    assert abs(b.unsettled(date(2026, 12, 17)) - 5.5) < 1e-9


def test_stop_fill_closes_position():
    d = date(2026, 12, 15)
    orders = [
        fact(make_tag("buy", 1, "AMD", 95.0, 110.0, d), "buy", 0.1, 100.0, "2026-12-15T14:31:00"),
        fact(make_tag("stop", 1, "AMD", 95.0, 110.0, d), "sell", 0.1, 94.0, "2026-12-16T13:00:00"),
    ]
    b = build_book(orders, 50.0)
    assert b.positions == {} and abs(b.cash - 49.4) < 1e-9 and abs(b.realized_pnl + 0.6) < 1e-9
