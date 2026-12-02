"""The forwarder that publishes a restricted Odoo on your machine.

Docker can't publish more ports of a running container, like the agent container. So a small container, which lives as
long as the restricted Odoo, publishes Odoo and its debugger on `127.0.0.1` only, from the open network, and forwards
them to the same ports of the agent container, on its network.
"""

import os
import subprocess
import tempfile
import time

from typer import Exit

from odoo_toolkit.common import print_error

from .agent import get_agent_container_name
from .runtime import DEV_NETWORK, NETWORK, ROLE_LABEL, RUN_LABEL, Role

FORWARD_ROLE: Role = "forward"
# The image of the forwarder of PostgreSQL, which the shared services have pulled already.
FORWARDER_IMAGE = "alpine/socat:1.8.1.3"
# How long the forwarder may take to start, in seconds.
FORWARDER_TIMEOUT = 30


def get_forwarder_name(version: str, port: int) -> str:
    """Get the name of the forwarder of a restricted Odoo, like `otk-19.0-forward-8069`."""
    return f"otk-{version}-{FORWARD_ROLE}-{port}"


def build_forwarder_command(version: str, *, port: int, debug_port: int | None = None) -> list[str]:
    """Build the `docker run` command of the forwarder of a restricted Odoo.

    It runs until its input closes, and is removed then.

    :param version: The Odoo version, like `19.0`.
    :param port: The port of Odoo.
    :param debug_port: The port of the debugger, if Odoo waits for one.
    :return: The command, which joins the open network only: the agent container's is joined once it runs.
    """
    target = get_agent_container_name(version)
    ports = [port, *([debug_port] if debug_port else [])]
    forwards = "".join(f"socat TCP-LISTEN:{p},fork,reuseaddr TCP:{target}:{p} & " for p in ports)
    run = ["docker", "run", "--rm", "--interactive", "--name", get_forwarder_name(version, port)]
    run += ["--label", f"{RUN_LABEL}={version}", "--label", f"{ROLE_LABEL}={FORWARD_ROLE}", "--network", NETWORK]
    for p in ports:
        run += ["--publish", f"127.0.0.1:{p}:{p}"]
    # Once its input closes, it stops every forward, and itself.
    return [*run, "--entrypoint", "sh", FORWARDER_IMAGE, "-c", f"{forwards}cat > /dev/null; kill 0"]


def start_forwarder(version: str, *, port: int, debug_port: int | None = None) -> subprocess.Popen[bytes]:
    """Start the forwarder of a restricted Odoo, which runs as long as its input is open.

    Its input is inheritable: keep the process until `otk` is replaced by the one that runs Odoo. That one then holds the
    input, so the forwarder stops once it ends, however it ends.

    :param version: The Odoo version, like `19.0`.
    :param port: The port of Odoo.
    :param debug_port: The port of the debugger, if Odoo waits for one.
    :return: The `docker run` of the forwarder, once the forwarder runs.
    :raises Exit: If it doesn't start.
    """
    name = get_forwarder_name(version, port)
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            build_forwarder_command(version, port=port, debug_port=debug_port),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            # Not in the process group of your terminal, so `Ctrl+C` only goes to Odoo, which closes its input.
            start_new_session=True,
        )
        deadline = time.monotonic() + FORWARDER_TIMEOUT
        connected = False
        problem = ""
        while True:
            # It can only join the network of the agent container once it's created, and only publishes its ports once
            # it runs.
            if not connected:
                connect = subprocess.run(
                    ["docker", "network", "connect", DEV_NETWORK, name], capture_output=True, text=True, check=False
                )
                connected, problem = not connect.returncode, connect.stderr.strip()
            if connected and _is_running(name) and process.stdin:
                os.set_inheritable(process.stdin.fileno(), True)  # noqa: FBT003
                return process
            if process.poll() is not None or time.monotonic() > deadline:
                process.kill()
                errors.seek(0)
                print_error(
                    "Publishing Odoo on your machine failed.", errors.read().decode(errors="replace").strip() or problem
                )
                raise Exit(1)
            time.sleep(0.1)


def _is_running(name: str) -> bool:
    """Check whether a container runs."""
    result = subprocess.run(
        ["docker", "container", "inspect", "--format", "{{.State.Running}}", name],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() == "true"
