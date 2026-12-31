#!/usr/bin/env python3
"""Spaced-repetition study planner built on the SM-2 algorithm.

Reads a JSON deck of flashcards (each with SM-2 state), applies review
grades, and forecasts how many cards come due over the coming days so a
study session can be planned instead of guessed.

Zero dependencies — Python 3.10+ standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

MIN_EASE = 1.3
DEFAULT_EASE = 2.5


@dataclass
class Card:
    id: str
    front: str
    back: str = ""
    repetitions: int = 0          # successful recalls in a row
    ease: float = DEFAULT_EASE    # SM-2 easiness factor
    interval_days: int = 0        # days until next review
    due: str = ""                 # ISO date, "" means due now (new card)
    lapses: int = 0               # times forgotten after learning
    history: list = field(default_factory=list)

    @property
    def due_date(self) -> date:
        return date.fromisoformat(self.due) if self.due else date.min

    @property
    def status(self) -> str:
        if self.repetitions == 0 and not self.history:
            return "new"
        if self.interval_days >= 21:
            return "mature"
        return "learning"


def review(card: Card, grade: int, today: date | None = None) -> Card:
    """Apply one SM-2 review. Grade is 0-5 (5 = perfect recall).

    Grades below 3 are a lapse: the card restarts at a 1-day interval.
    Otherwise intervals grow 1 -> 6 -> previous * ease.
    """
    if not 0 <= grade <= 5:
        raise ValueError(f"grade must be 0-5, got {grade}")
    today = today or date.today()

    if grade < 3:
        if card.repetitions > 0:
            card.lapses += 1
        card.repetitions = 0
        card.interval_days = 1
    else:
        if card.repetitions == 0:
            card.interval_days = 1
        elif card.repetitions == 1:
            card.interval_days = 6
        else:
            card.interval_days = round(card.interval_days * card.ease)
        card.repetitions += 1

    # SM-2 easiness update, floored so intervals never collapse.
    card.ease = max(
        MIN_EASE,
        round(card.ease + (0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)), 2),
    )
    card.due = (today + timedelta(days=card.interval_days)).isoformat()
    card.history.append({"date": today.isoformat(), "grade": grade})
    return card


def load_deck(path: str | Path) -> list[Card]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cards = data["cards"] if isinstance(data, dict) else data
    return [Card(**c) for c in cards]


def save_deck(cards: list[Card], path: str | Path) -> None:
    payload = {"cards": [asdict(c) for c in cards]}
    Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")


def due_on(cards: list[Card], day: date) -> list[Card]:
    """Cards due on or before `day` (overdue cards stay due)."""
    return [c for c in cards if c.due_date <= day]


def forecast(cards: list[Card], days: int, today: date | None = None) -> list[dict]:
    """New cards becoming due each day (overdue counted on day 0)."""
    today = today or date.today()
    rows = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        if offset == 0:
            count = len(due_on(cards, day))
        else:
            count = sum(1 for c in cards if c.due_date == day)
        rows.append({"date": day.isoformat(), "due": count})
    return rows


def deck_stats(cards: list[Card], today: date | None = None) -> dict:
    today = today or date.today()
    grades = [h["grade"] for c in cards for h in c.history]
    return {
        "total": len(cards),
        "new": sum(1 for c in cards if c.status == "new"),
        "learning": sum(1 for c in cards if c.status == "learning"),
        "mature": sum(1 for c in cards if c.status == "mature"),
        "due_today": len(due_on(cards, today)),
        "overdue": sum(1 for c in cards if c.due and c.due_date < today),
        "lapses": sum(c.lapses for c in cards),
        "average_ease": round(sum(c.ease for c in cards) / len(cards), 2) if cards else 0,
        "retention": round(sum(1 for g in grades if g >= 3) / len(grades) * 100, 1)
        if grades else None,
    }


def forecast_svg(rows: list[dict], width: int = 760, height: int = 300) -> str:
    """Render the forecast as a dependency-free SVG bar chart."""
    peak = max((r["due"] for r in rows), default=0) or 1
    pad, top = 44, 34
    plot_h = height - top - 40
    slot = (width - pad * 2) / max(len(rows), 1)
    bars = []
    for i, row in enumerate(rows):
        bar_h = plot_h * row["due"] / peak
        x = pad + i * slot + slot * 0.18
        y = top + plot_h - bar_h
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{slot * 0.64:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="#4f7cff"/>'
            f'<text x="{x + slot * 0.32:.1f}" y="{y - 6:.1f}" text-anchor="middle" '
            f'font-size="12" fill="#333">{row["due"]}</text>'
            f'<text x="{x + slot * 0.32:.1f}" y="{height - 14}" text-anchor="middle" '
            f'font-size="11" fill="#666">{row["date"][5:]}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="sans-serif">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<text x="{pad}" y="22" font-size="16" font-weight="bold" fill="#111">'
        f'Cards due per day</text>' + "".join(bars) + "</svg>\n"
    )


def _print_table(rows: list[dict], columns: list[str]) -> None:
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in columns}
    print("  ".join(c.ljust(widths[c]) for c in columns))
    print("  ".join("-" * widths[c] for c in columns))
    for r in rows:
        print("  ".join(str(r[c]).ljust(widths[c]) for c in columns))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="planner.py",
        description="Plan flashcard reviews with the SM-2 spaced-repetition algorithm.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("stats", help="summarise a deck")
    p.add_argument("deck"); p.add_argument("--json", action="store_true")

    p = sub.add_parser("due", help="list cards due today (or --on DATE)")
    p.add_argument("deck"); p.add_argument("--on"); p.add_argument("--json", action="store_true")

    p = sub.add_parser("forecast", help="cards becoming due over the next N days")
    p.add_argument("deck"); p.add_argument("--days", type=int, default=14)
    p.add_argument("--json", action="store_true")
    p.add_argument("--svg", metavar="PATH", help="also write an SVG bar chart")

    p = sub.add_parser("review", help="record a grade (0-5) for one card")
    p.add_argument("deck"); p.add_argument("card_id"); p.add_argument("grade", type=int)
    p.add_argument("--out", help="write updated deck here (default: overwrite)")

    args = parser.parse_args(argv)
    try:
        cards = load_deck(args.deck)
    except (OSError, ValueError, TypeError) as exc:
        print(f"error: cannot load deck: {exc}", file=sys.stderr)
        return 1

    if args.command == "stats":
        stats = deck_stats(cards)
        if args.json:
            print(json.dumps(stats, indent=2))
        else:
            for key, value in stats.items():
                print(f"{key.replace('_', ' '):<14} {value}")
    elif args.command == "due":
        day = date.fromisoformat(args.on) if args.on else date.today()
        rows = [{"id": c.id, "front": c.front, "status": c.status,
                 "due": c.due or "now", "ease": c.ease}
                for c in sorted(due_on(cards, day), key=lambda c: c.due_date)]
        if args.json:
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        elif rows:
            _print_table(rows, ["id", "front", "status", "due", "ease"])
        else:
            print("Nothing due — deck is clear.")
    elif args.command == "forecast":
        rows = forecast(cards, args.days)
        if args.svg:
            Path(args.svg).write_text(forecast_svg(rows), encoding="utf-8")
            print(f"chart written to {args.svg}", file=sys.stderr)
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            _print_table(rows, ["date", "due"])
    elif args.command == "review":
        card = next((c for c in cards if c.id == args.card_id), None)
        if card is None:
            print(f"error: no card with id {args.card_id!r}", file=sys.stderr)
            return 1
        try:
            review(card, args.grade)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        save_deck(cards, args.out or args.deck)
        print(f"{card.id}: grade {args.grade} -> next review in "
              f"{card.interval_days} day(s), due {card.due} (ease {card.ease})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
