import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from odoo_toolkit.dev.agent_files import idle_watcher
from odoo_toolkit.dev.agent_files.idle_watcher import check_idle, list_processes

# What runs in an agent container: the init process, the idle watcher itself, and what was started in it.
INIT = {1: "/sbin/docker-init -- bash -c ..."}
WATCHER = 7
IDLE = {**INIT, WATCHER: "python3 /opt/otk/idle_watcher.py 900"}
CONVERSATION = {**IDLE, 42: "/opt/claude-code/latest --input-format stream-json"}


def test_a_waiting_conversation_keeps_the_container_running() -> None:
    # Nothing happened in the conversation for hours, but Claude still runs.
    assert check_idle(CONVERSATION, watcher_pid=WATCHER, now=10_000.0, last_busy=0.0, idle_stop=900) == (
        False,
        10_000.0,
    )


def test_the_container_stops_once_nothing_ran_in_it_for_idle_stop() -> None:
    assert check_idle(IDLE, watcher_pid=WATCHER, now=1_000.0, last_busy=200.0, idle_stop=900) == (False, 200.0)
    assert check_idle(IDLE, watcher_pid=WATCHER, now=1_100.0, last_busy=200.0, idle_stop=900) == (True, 200.0)


def test_idle_stop_0_keeps_the_container_running() -> None:
    assert check_idle(IDLE, watcher_pid=WATCHER, now=1e9, last_busy=0.0, idle_stop=0) == (False, 0.0)


def test_the_processes_are_the_numbered_folders_of_proc(tmp_path: Path) -> None:
    for name in ("1", "7", "42", "self", "sys"):
        (tmp_path / name).mkdir()

    assert list_processes(tmp_path) == {1, 7, 42}


class FakeClock:
    """Stand in for the `time` module, where sleeping moves the time forward right away."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def run_watcher(monkeypatch: pytest.MonkeyPatch, *args: str, processes: Iterator[dict[int, str]]) -> FakeClock:
    """Run the idle watcher until it exits, with what runs in the container at each check."""
    clock = FakeClock()
    monkeypatch.setattr(idle_watcher, "time", clock)
    monkeypatch.setattr(idle_watcher.os, "getpid", lambda: WATCHER)
    monkeypatch.setattr(idle_watcher, "list_processes", lambda: set(next(processes)))
    monkeypatch.setattr(sys, "argv", ["idle_watcher.py", *args])
    idle_watcher.main()
    return clock


def test_the_watcher_exits_once_nothing_ran_for_idle_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    # A conversation runs for the first two checks, then nothing does.
    clock = run_watcher(monkeypatch, "120", processes=iter([CONVERSATION, CONVERSATION, IDLE, IDLE, IDLE]))

    # It checks every minute, and exits two minutes after the conversation was last seen.
    assert clock.sleeps == [60.0] * 4
    assert clock.now == 240.0


def test_the_watcher_checks_more_often_for_a_short_idle_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = run_watcher(monkeypatch, "20", processes=iter([IDLE]))

    assert clock.sleeps == [20.0]


def test_the_watcher_keeps_running_without_idle_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    # It runs until it asks for what runs after the last of these, which ends the test.
    with pytest.raises(StopIteration):
        run_watcher(monkeypatch, processes=iter([IDLE] * 100))
