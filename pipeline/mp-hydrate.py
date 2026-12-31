#!/usr/bin/env python3
"""Drive a seed from the coordinator's MyPeople, including nodes without a queue yet."""
import argparse
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import tempfile
import time


def run(node, seed, record, timeout):
    # A bare node cannot spawn its own installer. Give the coordinator's worker
    # a fixed command that runs its steps inside this node, with the node's env.
    docker = shlex.split(os.environ.get("DOCKER", "docker"))
    docker[0] = shutil.which(docker[0]) or docker[0]
    if os.environ.get("DOCKER_HOST") and "--host" not in docker and "-H" not in docker:
        docker.extend(["--host", os.environ["DOCKER_HOST"]])
    target = [*docker, "exec", "-i", "-w", "/home/tester", node]
    mp = os.environ.get("MP", "mp")
    tag = "hydrate-" + secrets.token_hex(6)
    worker = "seedlab:" + tag
    marker = "/home/tester/hydrate.done"
    subprocess.run([*target, "rm", "-f", marker], check=True, timeout=30)
    with tempfile.TemporaryDirectory(prefix="seedlab-") as tmp:
        entry = Path(tmp) / "node"
        entry.write_text('#!/bin/sh\nexec ' + shlex.join(target) + ' bash -s\n')
        entry.chmod(0o700)
        task = (
            f"Build and verify {seed} in the assigned Seedlab container. Your shell is on the coordinator. "
            "Run every command in the container by piping it to ./node, for example "
            f"printf 'cat {seed}\\n' | ./node. The working directory there is /home/tester. "
            "Read the seed there, execute its steps with the supplied defaults and run its Verify. "
            "Use the node environment for its setup. Keep credentials private. "
            f"Finish by writing a single line to {marker} inside the container, "
            "DONE when Verify passes or BLOCKED:<short reason> on failure. That file ends the job."
        )
        args = [mp, "spawn", worker, "--role", "engineer", "--temporary", "--cwd", tmp]
        if record:
            args.append("--record")
            record.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(args, check=True, timeout=120, stdout=subprocess.DEVNULL)
        print("MyPeople worker", worker, flush=True)
        try:
            if record:
                casts = list((Path.home() / "recordings").glob(f"*-{tag}.cast"))
                if len(casts) != 1:
                    raise RuntimeError("MyPeople did not start the recording")
                record.unlink(missing_ok=True)
                os.link(casts[0], record)
            subprocess.run([mp, "send", worker], input=task, text=True, timeout=180, check=True,
                           stdout=subprocess.DEVNULL)
            deadline = time.monotonic() + timeout
            last = ""
            while time.monotonic() < deadline:
                result = subprocess.run([*target, "cat", marker], text=True, capture_output=True, timeout=30)
                if not result.returncode:
                    line = result.stdout.strip()
                    if line == "DONE":
                        print("SEED_RESULT=DONE", flush=True)
                        return 0
                    if line.startswith("BLOCKED:"):
                        print("BLOCKED_REASON=" + line[8:][:180], flush=True)
                        return 1
                pane = subprocess.run([mp, "peek", worker], capture_output=True, text=True, timeout=30, check=True)
                state = pane.stdout.splitlines()[0]
                if state != last:
                    print(worker, state, flush=True)
                    last = state
                time.sleep(4)
            print("BLOCKED_REASON=timeout", flush=True)
            return 1
        finally:
            subprocess.run([mp, "kill", worker, "--reason", "Seedlab run ended"], timeout=60, check=True,
                           stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("node")
    parser.add_argument("seed", choices=["mypeople.seed.md", "product.seed.md"])
    parser.add_argument("--record", type=Path)
    parser.add_argument("--timeout", type=int, default=int(os.getenv("HYDRATE_TIMEOUT", "2700")))
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", args.node):
        parser.error("invalid node name")
    def stop(*_):
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, stop)
    raise SystemExit(run(args.node, args.seed, args.record, args.timeout))
