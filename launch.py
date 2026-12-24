"""Start.cmd entry point. Desktop-only imports stay out of mobile_api and Android CI."""
import base64
import errno
import hashlib
import http.client
import importlib.metadata
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

from cabinet import CabinetHandler
from mobile_api import https_server

ROOT = Path(__file__).resolve().parent
DB = ROOT / "history.sqlite3"
DEFAULT_PORT = 8766


def dependencies():
    requirements = ROOT / "requirements.txt"
    print("[2/3] Проверяем зависимости...", flush=True)
    for line in requirements.read_text(encoding="ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        name, version = line.split("==")
        try:
            if importlib.metadata.version(name) != version:
                break
        except importlib.metadata.PackageNotFoundError:
            break
    else:
        if not subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True).returncode:
            return
    print("Устанавливаем библиотеки из requirements.txt. Дождитесь окончания.", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements)], check=True)
    subprocess.run([sys.executable, "-m", "pip", "check"], check=True)


def windows_env():
    # Let Windows PowerShell locate its own modules even when started from pwsh 7.
    return {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}


def ensure_task(script, *args):
    """Wait for registration, never elevate or change the Windows script policy."""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(ROOT / script), *args],
            env=windows_env(), capture_output=True, timeout=45, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        if script == "install_schedule.ps1" and isinstance(exc, subprocess.CalledProcessError):
            output = exc.stderr or exc.stdout or b""
            try:
                reason = output.decode("utf-8-sig")
            except UnicodeDecodeError:
                reason = output.decode("oem" if os.name == "nt" else "cp866", errors="replace")
            if reason.strip():
                print("Ошибка Планировщика Windows:", reason.strip()[:1600], flush=True)
        print(f"Не удалось подтвердить задачу {script}: {exc}. "
              "Проверьте права, политику PowerShell и Планировщик заданий. См. README.", flush=True)
        return "failed"
    state = result.stdout.decode("ascii", errors="replace").strip()
    if state not in {"installed", "existing", "started", "disabled"}:
        print(f"Нет подтверждения от {script}. Проверьте Планировщик заданий.", flush=True)
        return "failed"
    if state == "disabled":
        print(f"Задача {script} отключена пользователем. Настройки сохранены.", flush=True)
    return state


def powershell(command, data=""):
    # Never include credentials in a command line, log or exception.
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                             "$ErrorActionPreference='Stop';" + command],
                            input=data.encode("ascii"), capture_output=True, timeout=30, env=windows_env())
    if result.returncode:
        raise RuntimeError("Проверьте доступ к Windows PowerShell, сети и профилю Windows.")
    return result.stdout.decode("ascii").strip()


def local_addresses():
    rows = powershell(
        "$physical=@(Get-NetAdapter -Physical | Where-Object Status -eq Up | "
        "Select-Object -ExpandProperty ifIndex);"
        "Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | "
        "Where-Object {$_.InterfaceIndex -in $physical -and !$_.SkipAsSource} | "
        "Select-Object -ExpandProperty IPAddress")
    networks = [ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    return sorted({ip for ip in rows.splitlines() if any(ipaddress.ip_address(ip) in net for net in networks)})


def choose_ip(addresses, previous=None):
    if previous in addresses:
        return previous
    if not addresses:
        raise RuntimeError("Нет частного IPv4. Подключите Wi-Fi или Ethernet и повторите запуск.")
    if len(addresses) == 1 and not previous:
        return addresses[0]
    if previous:
        print(f"Прежний адрес {previous} недоступен. При смене адреса подключите телефон заново.")
    print("Выберите адрес ПК в сети телефона. Enter — только кабинет.")
    for i, address in enumerate(addresses, 1):
        print(f"  {i}. {address}")
    choice = input("Номер: ").strip()
    if choice not in {str(i) for i in range(1, len(addresses) + 1)}:
        raise RuntimeError("Адрес для телефона не выбран.")
    return addresses[int(choice) - 1]


def issue_certificate(folder, address):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    now = datetime.now(timezone.utc)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Goszakupki")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256()))
    identity = Path(tempfile.mkdtemp(dir=folder))
    pem, private = identity / "server.pem", identity / "server-key.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                          serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    return str(pem), str(private)


def configure(path):
    from cryptography import x509

    saved = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else None
    if saved:
        token = powershell("$s=ConvertTo-SecureString ([Console]::In.ReadToEnd());"
                           "[Net.NetworkCredential]::new('', $s).Password", saved["token"])
        if not saved.get("autoCertificate") or urlsplit(saved["url"]).hostname != saved["bind"]:
            # Respect a manually configured DNS name, VPN or external certificate.
            return saved, token
    else:
        token = secrets.token_urlsafe(32)
    address = choose_ip(local_addresses(), saved and saved["bind"])
    port = saved["port"] if saved else DEFAULT_PORT
    if saved and saved["bind"] == address and all(Path(saved[k]).is_file() for k in ("cert", "key")):
        cert = x509.load_pem_x509_certificate(Path(saved["cert"]).read_bytes())
        if cert.not_valid_after_utc > datetime.now(timezone.utc):
            return saved, token
    if not saved or saved["bind"] != address:
        with socket.socket() as test:
            test.bind((address, port))
    path.parent.mkdir(parents=True, exist_ok=True)
    sealed = saved["token"] if saved else powershell(
        "ConvertTo-SecureString ([Console]::In.ReadToEnd()) -AsPlainText -Force | ConvertFrom-SecureString",
        token)
    if not sealed:
        raise RuntimeError("Windows не сохранила ключ доступа.")
    cert, key = issue_certificate(path.parent, address)
    config = dict(url=f"https://{address}:{port}", bind=address, port=port, cert=cert,
                  key=key, token=sealed, autoCertificate=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as temp:
        json.dump(config, temp)
    Path(temp.name).replace(path)
    return config, token


def serve(stack, server):
    stack.enter_context(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stack.callback(server.shutdown)


def mobile(stack, path, *, autostart=False):
    old_profile = path.read_bytes() if path.exists() else None
    config, token = configure(path)
    address, port = config["bind"], config["port"]
    host = urlsplit(config["url"]).hostname
    trust = ssl.create_default_context(cafile=config["cert"])
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    leaf = x509.load_pem_x509_certificate(Path(config["cert"]).read_bytes())
    pin = leaf.fingerprint(hashes.SHA256()).hex().upper()
    if autostart:
        extra = ["-RestartServer"] if old_profile != path.read_bytes() else []
        state = ensure_task("mobile_autostart.ps1", "Ensure", *extra)
        if state in ("installed", "existing", "started"):
            # Start-ScheduledTask returns before the listener is ready.
            deadline = time.monotonic() + 15
            while True:
                try:
                    check_https(address, port, host, trust, pin, token)
                except (ConnectionError, socket.timeout):
                    if time.monotonic() >= deadline:
                        print("Автозапуск не ответил вовремя. Проверяем локальный запуск.")
                        break
                    time.sleep(.3)
                else:
                    print("HTTPS: задача входа в Windows настроена, сервер отвечает.", flush=True)
                    return config["url"], token, pin
    print("Резервный режим HTTPS. Оставьте окно запуска открытым.", flush=True)
    try:
        server = https_server(address, port, DB, config["cert"], config["key"], token)
    except OSError as exc:
        # Windows autostart may already own the port. Never assume a listener is ours.
        if exc.errno not in (errno.EADDRINUSE, errno.EACCES, 10048, 10013):
            raise
    else:
        serve(stack, server)
    check_https(address, port, host, trust, pin, token)
    return config["url"], token, pin


def check_https(address, port, host, trust, pin, token):
    with socket.create_connection((address, port), timeout=5) as raw:
        with trust.wrap_socket(raw, server_hostname=host) as connection:
            if hashlib.sha256(connection.getpeercert(binary_form=True)).hexdigest().upper() != pin:
                raise RuntimeError("Сертификат сервера на выбранном порту не совпадает.")
            connection.sendall(f"GET /v1/history HTTP/1.0\r\nAuthorization: Bearer {token}\r\n\r\n".encode("ascii"))
            with http.client.HTTPResponse(connection) as response:
                response.begin()
                if response.status not in (200, 503):
                    raise RuntimeError("Сервер не подтвердил подключение. Проверьте порт и профиль.")
                if response.status == 503:
                    print("Нет доступного снимка. Добавьте номер, нажмите «Проверить», затем «Обновить» на телефоне.")
                response.read()


def show_qr(url, token, pin):
    import tkinter as tk
    from pairing_qr import pairing_png

    window = tk.Tk()
    window.title("Мои закупки · Подключение Android")
    window.configure(bg="white")
    window.attributes("-topmost", True)
    window.after(2500, lambda: window.attributes("-topmost", False))
    window.after(180000, window.destroy)

    def label(text, size, color):
        tk.Label(window, text=text, font=("Segoe UI", size), bg="white", fg=color).pack(padx=16, pady=4)

    label("Подключить телефон", 16, "#182440")
    label("Сначала добавьте закупку и нажмите «Проверить» на ПК.", 10, "#182440")
    label("Мои закупки → Сервер обновлений → Сканировать QR-код", 10, "#3848c5")
    image = tk.PhotoImage(data=base64.b64encode(pairing_png(url, token, pin)))
    tk.Label(window, image=image, bg="white").pack()
    label(url, 11, "#182440")
    label("Код даёт доступ к данным. Не пересылайте его.", 10, "#963d33")
    tk.Button(window, text="Закрыть QR и оставить сервер включённым",
              command=window.destroy, padx=10, pady=5).pack(pady=12)
    window.mainloop()


def wait_for_exit(pairing):
    if pairing and sys.stdin.isatty():
        while True:
            answer = input("Enter — показать QR повторно, 0 — завершить работу: ")
            if answer.strip() == "0":
                return
            show_qr(*pairing)
    else:
        stop = threading.Event()
        while not stop.wait(1):
            pass  # finite wait keeps Ctrl+C responsive on Windows


def main():
    dependencies()
    print("[3/3] Запускаем кабинет и проверяем HTTPS...", flush=True)
    with ExitStack() as stack:
        web = ThreadingHTTPServer(("127.0.0.1", 0), partial(CabinetHandler, db_path=DB, demo=False))
        serve(stack, web)
        url = f"http://127.0.0.1:{web.server_port}/"
        print(f"Кабинет: {url}\nОставьте это окно открытым. Для остановки нажмите Ctrl+C.", flush=True)
        webbrowser.open(url)
        schedule = ensure_task("install_schedule.ps1", "-Ensure")
        if schedule == "installed":
            print("Расписание создано: каждый день с 09:00 до 18:00 по Минску, каждый час.", flush=True)
        elif schedule == "existing":
            print("Ранее установленное расписание сохранено.", flush=True)
        try:
            pairing = mobile(stack, Path(os.environ["LOCALAPPDATA"]) / "Goszakupki/mobile-server.json",
                             autostart=True)
            print("HTTPS готов:", pairing[0], flush=True)
            show_qr(*pairing)
        except Exception as exc:
            pairing = None
            print(f"Подключение Android недоступно: {exc}\nКабинет продолжает работать. См. README.", flush=True)
        wait_for_exit(pairing)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
