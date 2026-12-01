"""Pure queue logic, kept free of Discord so it can be unit tested."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date

_DURATION_PART = re.compile(r"(\d+)\s*([hms])")
_DURATION_FULL = re.compile(r"^\s*(\d+\s*[hms]\s*)+$")
_UNIT_SECONDS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    """Turn strings like "1h30m", "45m" or "90s" into seconds.

    Returns 0 for anything that is not a valid, positive duration.
    """
    text = text.strip().lower()
    if not _DURATION_FULL.match(text):
        return 0
    return sum(int(n) * _UNIT_SECONDS[u] for n, u in _DURATION_PART.findall(text))


@dataclass
class Turn:
    user_id: int
    name: str
    ends_at: float
    reminded: bool = False


@dataclass
class LogEntry:
    user_id: int
    name: str
    started_at: float


@dataclass
class State:
    queue: list[int] = field(default_factory=list)
    turn: Turn | None = None
    leaderboard: dict[str, dict] = field(default_factory=dict)
    today: str = ""
    todays_turns: list[LogEntry] = field(default_factory=list)

    # --- serialisation -------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> State:
        turn = data.get("turn")
        return cls(
            queue=[int(u) for u in data.get("queue", [])],
            turn=Turn(**turn) if turn else None,
            leaderboard=dict(data.get("leaderboard", {})),
            today=data.get("today", ""),
            todays_turns=[LogEntry(**e) for e in data.get("todays_turns", [])],
        )

    # --- queue -----------------------------------------------------------
    def join(self, user_id: int) -> bool:
        """Add a user to the back of the queue. False if already queued or on turn."""
        if user_id in self.queue or (self.turn and self.turn.user_id == user_id):
            return False
        self.queue.append(user_id)
        return True

    def leave(self, user_id: int) -> bool:
        if user_id not in self.queue:
            return False
        self.queue.remove(user_id)
        return True

    def position(self, user_id: int) -> int | None:
        """1-based position in the queue, or None."""
        return self.queue.index(user_id) + 1 if user_id in self.queue else None

    @property
    def next_up(self) -> int | None:
        return self.queue[0] if self.queue else None

    def reset_queue(self) -> None:
        self.queue.clear()

    # --- turns -----------------------------------------------------------
    def turn_active(self, now: float) -> bool:
        return self.turn is not None and now < self.turn.ends_at

    def start_turn(self, user_id: int, name: str, now: float, seconds: int) -> Turn:
        """Start a turn: remove the user from the queue, log it and count it."""
        if seconds <= 0:
            raise ValueError("turn length must be positive")
        self.leave(user_id)
        self.turn = Turn(user_id=user_id, name=name, ends_at=now + seconds)
        self.todays_turns.append(LogEntry(user_id=user_id, name=name, started_at=now))
        entry = self.leaderboard.setdefault(str(user_id), {"name": name, "count": 0})
        entry["name"] = name
        entry["count"] += 1
        return self.turn

    def end_turn(self) -> Turn | None:
        ended, self.turn = self.turn, None
        return ended

    def set_remaining(self, seconds: int, now: float) -> None:
        if self.turn is None:
            raise ValueError("no active turn")
        if seconds <= 0:
            raise ValueError("time must be positive")
        self.turn.ends_at = now + seconds
        self.turn.reminded = False

    def needs_reminder(self, now: float, remind_before: int) -> bool:
        """True once per turn, when it is close to ending and someone is waiting."""
        return (
            self.turn_active(now)
            and not self.turn.reminded
            and self.next_up is not None
            and self.turn.ends_at - now <= remind_before
        )

    # --- stats -----------------------------------------------------------
    def top(self, n: int = 10) -> list[tuple[str, int]]:
        rows = [(v["name"], v["count"]) for v in self.leaderboard.values()]
        return sorted(rows, key=lambda r: (-r[1], r[0].lower()))[:n]

    def roll_day(self, today: date) -> list[LogEntry] | None:
        """Start a new day. Returns yesterday's turns when the day changed."""
        key = today.isoformat()
        if self.today == key:
            return None
        previous, first_run = self.todays_turns, self.today == ""
        self.today, self.todays_turns = key, []
        return None if first_run else previous
