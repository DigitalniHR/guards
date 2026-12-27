"""Trial start: start a changed web service for real, on a test database, and call it before the merge (Boss, 27 Dec
2026).

Tests import parts; this starts the service with its own command, waits for its health page, calls every GET route
that needs no input, and lists its MCP tools. A crash at the start, a missing table or a broken route is red here
and not after the deploy. The job that calls it gives a test database and no key of an outside service, so nothing
is sent and nothing is paid.

Usage: python3 trial_start.py <name> <port> [--mcp /mcp] [--header 'Name: value'] [--skip REGEX] -- <command...>
Exit 1: the service did not start, or a page answered 500 or more.
"""

import argparse
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

START_S, CALL_S = 60, 30


def call(port, path, headers, body=None):
    """(status, text, MCP session); status 0: no answer."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=CALL_S)
    try:
        c.request("POST" if body else "GET", path, json.dumps(body) if body else None, headers)
        r = c.getresponse()
        return r.status, r.read(2_000_000).decode("utf-8", "replace"), r.getheader("mcp-session-id")
    except (OSError, http.client.HTTPException) as err:
        return 0, type(err).__name__, None
    finally:
        c.close()


def routes(spec):
    """The GET paths of an OpenAPI text that need no input."""
    out = []
    for path, ways in spec.get("paths", {}).items():
        get = ways.get("get")
        if (
            get is not None
            and "{" not in path
            and not any(p.get("required") and p.get("in") == "query" for p in get.get("parameters", []))
        ):
            out.append(path)
    return sorted(out)


def wait(proc, port, headers, limit=START_S):
    """The status of /health when the service answers; 0 when it ended or gave no answer in time."""
    end = time.time() + limit
    while time.time() < end and proc.poll() is None:
        status, *_ = call(port, "/health", headers)
        if status:
            return status
        time.sleep(0.5)
    return 0


def tools(port, path, headers):
    """The number of MCP tools, or the reason why there is none."""
    h = {**headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "trial-start", "version": "1"}}
    status, text, session = call(port, path, h, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello})
    if status != 200:
        return f"answer {status}: {text[:200]}"
    if session:
        h["mcp-session-id"] = session
    call(port, path, h, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    status, text, _ = call(port, path, h, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    found = re.search(r"\{.*\"tools\".*\}", text)
    return (
        len(json.loads(found.group(0))["result"]["tools"])
        if status == 200 and found
        else f"answer {status}: {text[:200]}"
    )


def trial(proc, a, headers):
    """The faults of the running service."""
    health = wait(proc, a.port, headers)
    if health == 0 or health >= 500:
        return [f"/health: {health or 'the service did not start'}"], 0
    status, text, _ = call(a.port, "/openapi.json", headers)
    paths = [p for p in routes(json.loads(text)) if not (a.skip and re.search(a.skip, p))] if status == 200 else []
    bad = []
    for p in paths:
        status, text, _ = call(a.port, p, headers)
        if status == 0 or status >= 500:
            bad.append(f"GET {p}: {status or 'no answer'} {text[:200]}")
    if a.mcp:
        n = tools(a.port, a.mcp, headers)
        if not isinstance(n, int) or n == 0:
            bad.append(f"MCP {a.mcp}: {n}")
    if proc.poll() is not None:
        bad.append("the service ended during the calls")
    return bad, len(paths)


def main(argv):
    cut = argv.index("--")
    p = argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("port", type=int)
    p.add_argument("--mcp")
    p.add_argument("--header", action="append", default=[])
    p.add_argument("--skip")
    a = p.parse_args(argv[:cut])
    headers = dict(h.split(": ", 1) for h in a.header)
    with tempfile.TemporaryFile("w+", errors="replace") as log:
        proc = subprocess.Popen(
            argv[cut + 1 :],
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PORT": str(a.port)},
            start_new_session=True,
        )
        try:
            bad, n = trial(proc, a, headers)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                proc.kill()
        if bad:
            log.seek(0)
            print(f"::error title=Trial start::{a.name} fails in a real start: {'; '.join(bad)[:900]}")
            print(log.read()[-6000:])
            return 1
    print(f"trial start: {a.name} started, {n} pages called" + (", MCP tools listed" if a.mcp else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
