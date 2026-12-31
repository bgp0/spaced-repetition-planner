import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planner import Card, deck_stats, due_on, forecast, forecast_svg, review

TODAY = date(2026, 12, 31)


def test_first_success_schedules_tomorrow():
    card = review(Card(id="a", front="q"), 4, TODAY)
    assert card.interval_days == 1
    assert card.due == "2027-01-01"
    assert card.repetitions == 1


def test_second_success_schedules_six_days():
    card = Card(id="a", front="q", repetitions=1, interval_days=1)
    review(card, 5, TODAY)
    assert card.interval_days == 6
    assert card.due == "2027-01-06"


def test_mature_interval_multiplies_by_ease():
    card = Card(id="a", front="q", repetitions=3, interval_days=15, ease=2.5)
    review(card, 4, TODAY)
    assert card.interval_days == 38  # round(15 * 2.5)


def test_lapse_resets_and_counts():
    card = Card(id="a", front="q", repetitions=4, interval_days=30)
    review(card, 1, TODAY)
    assert card.repetitions == 0
    assert card.interval_days == 1
    assert card.lapses == 1


def test_ease_never_drops_below_floor():
    card = Card(id="a", front="q", ease=1.35)
    review(card, 0, TODAY)
    assert card.ease == 1.3


def test_invalid_grade_rejected():
    try:
        review(Card(id="a", front="q"), 6, TODAY)
    except ValueError:
        return
    raise AssertionError("grade 6 should raise")


def test_due_includes_overdue_and_new():
    cards = [
        Card(id="new", front="q"),
        Card(id="late", front="q", repetitions=2, due="2026-12-20"),
        Card(id="future", front="q", repetitions=2, due="2027-01-10"),
    ]
    assert [c.id for c in due_on(cards, TODAY)] == ["new", "late"]


def test_forecast_counts_overdue_on_day_zero():
    cards = [
        Card(id="late", front="q", repetitions=2, due="2026-12-20"),
        Card(id="soon", front="q", repetitions=2, due="2027-01-02"),
    ]
    rows = forecast(cards, 4, TODAY)
    assert [r["due"] for r in rows] == [1, 0, 1, 0]


def test_stats_and_svg():
    cards = [Card(id="a", front="q"),
             Card(id="b", front="q", repetitions=5, interval_days=40,
                  due="2027-02-01", history=[{"date": "2026-12-01", "grade": 5}])]
    stats = deck_stats(cards, TODAY)
    assert stats["total"] == 2 and stats["new"] == 1 and stats["mature"] == 1
    assert stats["retention"] == 100.0
    assert forecast_svg(forecast(cards, 3, TODAY)).startswith("<svg")
