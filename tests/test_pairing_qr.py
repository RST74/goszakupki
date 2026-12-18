import base64
import json
import subprocess
import sys
from pathlib import Path

from pairing_qr import pairing_png


def test_windows_pipe_generates_png_without_printing_credentials():
    fields = {"url": "https://192.168.10.20:8766", "token": "test-key-" * 5,
              "fingerprint": "AB" * 32}
    script = Path(__file__).resolve().parents[1] / "pairing_qr.py"
    result = subprocess.run([sys.executable, script], input=json.dumps(fields) + "\r\n",
                            capture_output=True, check=True, text=True)
    assert fields["token"] not in result.stdout + result.stderr
    data = base64.b64decode(result.stdout.strip(), validate=True)
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
