from datetime import date

import pytest

from turnqueue.logic import State, parse_duration


@pytest.mark.parametrize(
    "text,expected",
    [("45m", 2700), ("1h30m", 5400), ("1h 30m", 5400), ("90s", 90), (" 2H ", 7200), ("1h0m", 3600)],
)
def test_parse_duration_valid(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "10", "5x", "-5m", "1h abc", "0m"])
def test_parse_duration_invalid(text):
    assert parse_duration(text) == 0


def test_join_leave_and_positions():
    s = State()
    assert s.join(1) and s.join(2) and s.join(3)
    assert not s.join(2)  # no duplicates
    assert s.position(3) == 3 and s.next_up == 1
    assert s.leave(1) and not s.leave(1)
    assert s.next_up == 2 and s.position(99) is None


def test_start_turn_removes_from_queue_and_counts():
    s = State(queue=[1, 2])
    turn = s.start_turn(1, "Alex", now=1000, seconds=600)
    assert turn.ends_at == 1600
    assert s.queue == [2]
    assert s.top() == [("Alex", 1)]
    assert [e.name for e in s.todays_turns] == ["Alex"]
    assert not s.join(1)  # can't queue while on your turn


def test_turn_active_and_end():
    s = State()
    s.start_turn(1, "Alex", now=0, seconds=60)
    assert s.turn_active(59) and not s.turn_active(60)
    assert s.end_turn().user_id == 1 and s.turn is None


def test_start_turn_rejects_zero_length():
    with pytest.raises(ValueError):
        State().start_turn(1, "Alex", now=0, seconds=0)


def test_set_remaining_resets_reminder():
    s = State(queue=[2])
    s.start_turn(1, "Alex", now=0, seconds=600)
    s.turn.reminded = True
    s.set_remaining(1200, now=100)
    assert s.turn.ends_at == 1300 and not s.turn.reminded
    with pytest.raises(ValueError):
        State().set_remaining(60, now=0)


def test_needs_reminder_only_once_and_only_if_someone_waits():
    s = State()
    s.start_turn(1, "Alex", now=0, seconds=3600)
    assert not s.needs_reminder(now=3500, remind_before=600)  # nobody waiting
    s.join(2)
    assert not s.needs_reminder(now=100, remind_before=600)  # too early
    assert s.needs_reminder(now=3100, remind_before=600)
    s.turn.reminded = True
    assert not s.needs_reminder(now=3200, remind_before=600)


def test_leaderboard_sorting_and_name_updates():
    s = State()
    for uid, name in [(1, "bo"), (2, "Al"), (2, "Al"), (3, "cy"), (1, "Bo")]:
        s.start_turn(uid, name, now=0, seconds=1)
    assert s.top() == [("Al", 2), ("Bo", 2), ("cy", 1)]
    assert s.top(1) == [("Al", 2)]


def test_roll_day():
    s = State()
    assert s.roll_day(date(2026, 1, 1)) is None  # first run, nothing to report
    s.start_turn(1, "Alex", now=0, seconds=1)
    assert s.roll_day(date(2026, 1, 1)) is None  # same day
    yesterday = s.roll_day(date(2026, 1, 2))
    assert [e.name for e in yesterday] == ["Alex"] and s.todays_turns == []


def test_round_trip_dict():
    s = State(queue=[3, 4])
    s.start_turn(1, "Alex", now=10, seconds=50)
    s.roll_day(date(2026, 1, 1))
    assert State.from_dict(s.to_dict()) == s
