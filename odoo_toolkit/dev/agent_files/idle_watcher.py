"""The idle watcher: the main process of an agent container, which stops it once nothing has run in it for a while.

It runs in the container, with the Python of its image, so it only uses the standard library. Its one argument is how
long, in seconds, the container keeps running once nothing runs in it anymore, and `0` keeps it running. Exiting stops
the container, and everything of yours is in mounts and volumes.
"""

import os
import sys
import time
from collections.abc import Collection
from pathlib import Path

# How often it checks what runs, at most.
CHECK_INTERVAL = 60.0
# The init process of the container, which `--init` starts and which starts the idle watcher.
INIT_PID = 1
# Where Linux shows the processes, a folder per process ID.
PROC_DIR = Path("/proc")


def check_idle(
    processes: Collection[int], *, watcher_pid: int, now: float, last_busy: float, idle_stop: float
) -> tuple[bool, float]:
    """Decide whether the container stops, from what runs in it and the time.

    Anything that runs counts, besides the init process and the idle watcher itself, like a Claude conversation that
    waits for you, or the spare Claude process the extension keeps per window.

    :param processes: The IDs of the processes running in the container.
    :param watcher_pid: The process ID of the idle watcher.
    :param now: The time now, in seconds.
    :param last_busy: The last time something ran in the container, in seconds.
    :param idle_stop: How long the container keeps running once nothing runs in it, in seconds, or `0` to keep it
        running.
    :return: Whether to stop the container, and the last time something ran in it.
    """
    if any(pid not in (INIT_PID, watcher_pid) for pid in processes):
        last_busy = now
    return bool(idle_stop) and now - last_busy >= idle_stop, last_busy


def list_processes(proc_dir: Path = PROC_DIR) -> set[int]:
    """Get the IDs of the processes running in the container, from its `/proc` folder."""
    return {int(path.name) for path in proc_dir.iterdir() if path.name.isdigit()}


def main() -> None:
    """Wait until nothing has run in the container for the time given as argument, and exit."""
    idle_stop = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
    interval = min(CHECK_INTERVAL, idle_stop) if idle_stop else CHECK_INTERVAL
    last_busy = time.monotonic()
    while True:
        time.sleep(interval)
        stop, last_busy = check_idle(
            list_processes(), watcher_pid=os.getpid(), now=time.monotonic(), last_busy=last_busy, idle_stop=idle_stop
        )
        if stop:
            return


if __name__ == "__main__":
    main()
