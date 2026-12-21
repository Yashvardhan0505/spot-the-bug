"""Runs code and its tests, and says how it went.

With sandbox=True (always for AI-written code) the program runs in a fresh
Docker container: no network, read-only files, no privileges, 256 MB of
memory, 64 processes, one CPU and a hard time limit. Without it, it runs
directly on this machine; only the hand-written snippets in snippets/ may
do that.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

# Errors that mean the code is broken as written (a typo, a name that
# doesn't exist), not that it gives a wrong answer. Any other error, such as
# IndexError on an empty list, is a real bug the player can find.
TYPO = re.compile(r"^(SyntaxError|IndentationError|TabError|NameError|ReferenceError)\b", re.MULTILINE)

LANGUAGES = {  # language -> (command, file extension, Docker image)
    # -I ignores any Python setup; -X utf8 makes errors UTF-8 on Windows too,
    # or an accented character would hide which error it was.
    "python": (["python", "-I", "-X", "utf8"], ".py", "python:3.14-slim"),
    # .cjs is always CommonJS (require works), whatever package.json is around.
    "javascript": (["node"], ".cjs", "node:24-slim"),
}
TIMED_OUT = 124  # `timeout`'s exit code; an out-of-memory kill is 137, a different failure
DOCKER_FAILED = {125, 126, 127}  # docker or `timeout` couldn't start the program at all


class SandboxError(Exception):
    """The sandbox itself failed (e.g. Docker stopped). Not a RuntimeError, so a run stops instead of
    blaming the model or logging a fake wrong answer."""


def run(language, lines, *, sandbox, timeout=10):
    """Runs lines as one program. Returns (result, output): result is "pass",
    "wrong" (a failed check or any runtime error), "typo" (see TYPO) or
    "timeout"; output is the program's error output."""
    command, ext, image = LANGUAGES[language]
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / f"main{ext}"
        main.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if sandbox:
            # The container runs as "nobody", which can't read a private temp folder.
            os.chmod(tmp, 0o755)
            os.chmod(main, 0o644)
            name = f"spot-the-bug-{uuid.uuid4().hex[:12]}"
            argv = [docker(), "run", "--rm", "--name", name, "--network", "none",
                    "--memory", "256m", "--memory-swap", "256m", "--cpus", "1", "--pids-limit", "64",
                    "--read-only", "--tmpfs", "/tmp:size=16m", "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges", "--user", "65534:65534",
                    "--mount", f"type=bind,src={tmp},dst=/work,readonly", "--workdir", "/work",
                    image, "timeout", "-k", "2", str(timeout)] + command + [f"main{ext}"]
            limit = timeout + 60  # container start-up; the real limit is `timeout` inside
        else:
            argv = [sys.executable if language == "python" else command[0]] + command[1:] + [f"main{ext}"]
            limit, name = timeout, None
        try:
            # stdin closed: code that reads input gets nothing instead of waiting for a keyboard.
            done = subprocess.run(argv, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=limit)
        except subprocess.TimeoutExpired:
            if name:
                subprocess.run([docker(), "kill", name], capture_output=True)
            return "timeout", f"timed out after {timeout} s"
    output = (done.stderr or done.stdout).strip()
    if done.returncode == 0:
        return "pass", output
    if sandbox and done.returncode in DOCKER_FAILED:
        raise SandboxError(f"Docker couldn't run the code (exit {done.returncode}): {output[-300:]}")
    if sandbox and done.returncode == TIMED_OUT:
        return "timeout", f"timed out after {timeout} s"
    return ("typo" if TYPO.search(output) else "wrong"), output


def docker():
    path = shutil.which("docker")
    if path is None:
        raise RuntimeError("AI-written code only runs in a Docker container, and Docker isn't installed "
                           "or isn't running. See README, 'Run the pipeline'.")
    return path


def pull_images(languages):
    """Downloads the Docker images once, so the first run isn't slowed by it."""
    for language in languages:
        subprocess.run([docker(), "pull", "-q", LANGUAGES[language][2]], check=True, capture_output=True)
