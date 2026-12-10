"""Offline checks of packaged MS2 entrypoints/assets; no model/provider calls."""

import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request


def main() -> None:
    getuid = getattr(os, "getuid", None)
    assert callable(getuid), "Container check requires a POSIX runtime"
    assert getuid() == 10001, "Runtime must use the unprivileged service user"
    assert not Path("/app/interface/tests").exists()
    assert not Path("/app/.git").exists()
    for role, port, path in [("agent", 18101, "/healthz"), ("ui", 18102, "/")]:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.container_runtime"],
            env={
                **os.environ,
                "SERVICE_ROLE": role,
                "PORT": str(port),
                "MS2_LOCAL_PREVIEW": "1",
            },
        )
        try:
            deadline = time.monotonic() + 15
            while True:
                assert process.poll() is None, f"{role} exited before readiness"
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}{path}", timeout=1
                    ) as response:
                        body = response.read()
                        assert response.status == 200
                    break
                except urllib.error.URLError:
                    if time.monotonic() >= deadline:
                        raise AssertionError(f"{role} did not become ready") from None
                    time.sleep(0.1)
            if role == "ui":
                assert b"Kickoff Handoff" in body
                assert b'id="welcome"' in body
                assert b'id="manual"' not in body
                assert list(Path("/app/interface/templates").glob("*.html"))
                for name in ("style.css", "progress.js", "account.js", "workspace.js"):
                    assert Path("/app/interface/static", name).is_file()
                for asset in Path("/app/interface/static").iterdir():
                    if asset.is_file():
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/static/{asset.name}", timeout=2
                        ) as response:
                            assert response.read() == asset.read_bytes()
        finally:
            process.terminate()
            process.wait(timeout=10)
    print(
        "PASS: packaged agent/UI entrypoints, rendered templates and served assets; no live acceptance claimed"
    )


if __name__ == "__main__":
    main()
