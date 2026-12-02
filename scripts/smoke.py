"""Exercise the packaged CLI and its embedded web assets."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.request import urlopen

exe = str(Path(sys.argv[1]).resolve())
version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
assert (
    subprocess.check_output([exe, "--version"], text=True).strip() == f"sift {version}"
)
args = [exe, "--root", "examples/fastapi-orders", "orders/routes.py::get_order"]
result = json.loads(subprocess.check_output([*args, "--format", "json"]))
assert any(s["name"] == "GET /api/orders/{order_id}" for s in result["symbols"])
with subprocess.Popen(
    [*args, "--no-open"], stdout=subprocess.PIPE, text=True
) as server:
    try:
        url = server.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:")
        for resource in ("", "ui.js", "ui.css"):
            with urlopen(url + resource, timeout=10) as response:
                assert response.read()
        with urlopen(url + "data", timeout=10) as response:
            assert json.load(response)["focus"] == result["focus"]
    finally:
        server.terminate()
