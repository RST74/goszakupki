"""Автопроверка пилотного APK на чистом эмуляторе Android."""
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import re
import os
import socket
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def adb(*args, check=True):
    return subprocess.run(["adb", *args], check=check, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=40)


def wait_for(label):
    until = time.monotonic() + 40
    labels = []
    while time.monotonic() < until:
        adb("shell", "uiautomator", "dump", "/sdcard/pilot-screen.xml", check=False)
        document = adb("exec-out", "cat", "/sdcard/pilot-screen.xml", check=False).stdout
        try:
            nodes = list(ET.fromstring(document).iter("node"))
        except ET.ParseError:
            time.sleep(0.5)
            continue
        labels = [node.get("text", "") for node in nodes]
        for node in nodes:
            if label.casefold() in node.get("text", "").casefold() and node.get("enabled") == "true":
                return node
        time.sleep(0.5)
    raise AssertionError(f"Элемент {label!r} не найден: {labels}")


def tap(node):
    left, top, right, bottom = map(int, re.findall(r"\d+", node.attrib["bounds"]))
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))


def main(apk):
    package = "by.monitor.cabinet"
    adb("install", "-r", str(apk))
    probe, = Path("android/build/outputs/apk/androidTest/debug").glob("*.apk")
    adb("install", "-r", str(probe))
    adb("shell", "pm", "clear", package)
    result = adb("shell", "am", "instrument", "-w",
                 package + ".test/by.monitor.cabinet.ImportProbe").stdout
    assert "IMPORT_OK" in result, result
    adb("shell", "am", "start", "-n", package + "/.CabinetActivity")
    wait_for("Демонстрационный снимок")
    wait_for("Сетевое оборудование")
    tap(wait_for("Поиск по номеру"))
    adb("shell", "input", "text", "017")
    adb("shell", "input", "keyevent", "KEYCODE_ENTER")
    tap(wait_for("ДЕМО-017"))
    history = wait_for("Подача документов/сведений")
    assert "Подача предложений" in history.get("text", "")
    assert "68 000 BYN" in history.get("text", "")
    assert "16.12.2026" in history.get("text", "")
    adb("shell", "am", "force-stop", package)
    adb("shell", "run-as", package, "rm", "cache/mobile.json")
    adb("shell", "svc", "wifi", "disable")
    adb("shell", "svc", "data", "disable")
    adb("shell", "am", "start", "-n", package + "/.CabinetActivity")
    wait_for("ДЕМО-017")
    wait_for("ДЕМО-024")
    print("Android: импорт, поиск, история и повторное открытие без сети прошли.")
    verify_sync(package)


def verify_sync(package):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from status_history import record

    adb("shell", "svc", "wifi", "enable")
    adb("shell", "svc", "data", "enable")
    adb("reverse", "tcp:18766", "tcp:18766")
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "history.sqlite3"
        env = dict(os.environ, MOBILE_API_TOKEN="offline-pilot-test-key-only-for-emulator")
        server = subprocess.Popen([sys.executable, "mobile_api.py", "--db", str(db),
            "--port", "18766", "--cert", "android/src/androidTest/assets/pilot.crt",
            "--key", str(Path(env["RUNNER_TEMP"]) / "pilot.key")], env=env)
        try:
            for attempt in range(50):
                try:
                    with socket.create_connection(("localhost", 18766), timeout=1):
                        break
                except OSError:
                    if server.poll() is not None or attempt == 49:
                        raise
                    time.sleep(.2)
            for status in ("First", "Updated"):
                with closing(sqlite3.connect(db)) as conn:
                    record(conn, "PILOT-01", status, details={"subject": "Pilot subject"})
                result = adb("shell", "am", "instrument", "-w", "-e", "expectStatus", status,
                             package + ".test/by.monitor.cabinet.ImportProbe").stdout
                assert "SYNC_OK" in result, result
        finally:
            server.terminate()
            server.wait(timeout=10)
    adb("shell", "am", "start", "-n", package + "/.CabinetActivity")
    wait_for("Updated")
    wait_for("Pilot subject")
    print("Android: автоматическая загрузка двух версий через HTTPS и кеш после остановки сервера прошли.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
