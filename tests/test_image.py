"""The Docker image. Run with: pytest -m docker. It builds one, unless DECIDER_IMAGE names a finished one."""

import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from conftest import BODY, SESSION
from examples import IMAGES
from fake_basalt import OURS, FakeBasalt, serve

pytestmark = pytest.mark.docker
ROOT = Path(__file__).parents[1]

LIST_FILES = """
import json, os
skip = ("/proc", "/sys", "/dev")
print(json.dumps([os.path.join(d, f) for d, _, fs in os.walk("/") if not d.startswith(skip) for f in fs]))
"""


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip()


@pytest.fixture(scope="module")
def image() -> str:
    name = os.environ.get("DECIDER_IMAGE")
    if not name:
        name = "decider:test"
        docker("build", "-t", name, str(ROOT))
    return name


def test_holds_only_the_service(image):
    files = json.loads(docker("run", "--rm", "--entrypoint", "python", image, "-c", LIST_FILES))
    app = [f for f in files if f.startswith("/app/")]
    package = [f for f in app if "/site-packages/decider/" in f and f.endswith(".py")]
    assert {Path(f).name for f in package} == {f.name for f in (ROOT / "src/decider").glob("*.py")}
    assert all(f.startswith("/app/.venv/") for f in app)
    # nothing else of this repository, wherever it might have landed
    others = [
        p
        for d in ("tests", "deploy", "benchmark", "results")
        for p in (ROOT / d).rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(ROOT).parts)
    ]
    names = {p.name for p in others if p.suffix != ".pyc"} | {"README.md", "Dockerfile", "uv.lock"}
    names -= {"__init__.py"}
    ours = [f for f in files if Path(f).name in names and "/site-packages/" not in f and "/usr/" not in f]
    assert not ours


def test_runs_locked_down_in_front_of_a_fake_basalt(image):
    fake = FakeBasalt()
    with serve(fake.app(), host="0.0.0.0") as basalt:
        port = basalt.rsplit(":", 1)[1]
        container = docker(
            *("run", "-d", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges"),
            *(
                "--memory",
                "256m",
                "--add-host",
                "host.docker.internal:host-gateway",
                "-p",
                "127.0.0.1::47850",
            ),
            *("-e", f"BASALT_URL=http://host.docker.internal:{port}", "-e", f"BASALT_MODEL={OURS}", image),
        )
        try:
            url = "http://" + docker("port", container, "47850").splitlines()[0]
            for _ in range(100):
                try:
                    httpx.get(url + "/health").raise_for_status()
                    break
                except httpx.HTTPError:
                    time.sleep(0.1)
            for body in (BODY, IMAGES["one picture"]):
                reply = httpx.post(url + "/v1/systemone", json=body, timeout=30)
                assert reply.status_code == 200, reply.text
            assert fake.posts and all(h.get(k) == v for _, h, _ in fake.posts for k, v in SESSION.items())
            began = time.monotonic()
            docker("stop", container)
            assert time.monotonic() - began < 8  # it leaves by itself, Docker need not kill it
            log = docker("logs", container)
            assert docker("inspect", "-f", "{{.State.ExitCode}}", container) == "0", log
        finally:
            docker("rm", "-f", container)
