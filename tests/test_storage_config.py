import pytest

from turnqueue.config import ConfigError, Settings
from turnqueue.logic import State
from turnqueue.storage import JsonStore


def test_store_round_trip(tmp_path):
    store = JsonStore(tmp_path / "sub" / "state.json")
    assert store.load() == State()
    s = State(queue=[1, 2])
    s.start_turn(1, "Alex", now=0, seconds=60)
    store.save(s)
    assert store.load() == s
    assert not list((tmp_path / "sub").glob("*.tmp"))


def test_store_recovers_from_corrupt_file(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json")
    assert JsonStore(path).load() == State()
    assert (tmp_path / "state.corrupt.json").exists()


BASE = {"DISCORD_TOKEN": "x", "GUILD_ID": "1", "ANNOUNCE_CHANNEL_ID": "2"}


def test_settings_defaults():
    s = Settings.from_env(BASE)
    assert s.turn_minutes == 60 and s.remind_before_minutes == 10
    assert s.next_role_id is None and str(s.timezone) == "Europe/Stockholm"


@pytest.mark.parametrize(
    "override",
    [
        {"DISCORD_TOKEN": ""},
        {"GUILD_ID": ""},
        {"GUILD_ID": "abc"},
        {"TIMEZONE": "Mars/Base"},
        {"TURN_MINUTES": "0"},
    ],
)
def test_settings_errors(override):
    with pytest.raises(ConfigError):
        Settings.from_env({**BASE, **override})
