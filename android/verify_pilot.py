"""Автопроверка пилотного APK на чистом эмуляторе Android."""
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import re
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


def main(apk, snapshot):
    package = "by.monitor.cabinet"
    adb("install", "-r", str(apk))
    probe, = Path("android/build/outputs/apk/androidTest/debug").glob("*.apk")
    adb("install", "-r", str(probe))
    adb("shell", "pm", "clear", package)
    adb("shell", "run-as", package, "mkdir", "-p", "cache")
    with snapshot.open("rb") as stream:
        subprocess.run(["adb", "exec-in", "run-as", package, "sh", "-c",
                        "'cat > cache/mobile.json'"], stdin=stream, check=True, timeout=20)
    result = adb("shell", "am", "instrument", "-w",
                 package + ".test/by.monitor.cabinet.ImportProbe").stdout
    assert "IMPORT_OK" in result, result
    adb("shell", "am", "start", "-n", package + "/.CabinetActivity")
    wait_for("Демонстрационный снимок")
    tap(wait_for("Поиск по номеру"))
    adb("shell", "input", "text", "017")
    adb("shell", "input", "keyevent", "KEYCODE_ENTER")
    tap(wait_for("ДЕМО-017"))
    history = wait_for("Подача документов/сведений")
    assert "Подача предложений" in history.get("text", "")
    adb("shell", "am", "force-stop", package)
    adb("shell", "run-as", package, "rm", "cache/mobile.json")
    adb("shell", "svc", "wifi", "disable")
    adb("shell", "svc", "data", "disable")
    adb("shell", "am", "start", "-n", package + "/.CabinetActivity")
    wait_for("ДЕМО-017")
    wait_for("ДЕМО-024")
    print("Android: импорт, поиск, история и повторное открытие без сети прошли.")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
