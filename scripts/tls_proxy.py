"""Run the deployment proxy unprivileged on loopback with a disposable certificate."""

import socket
import ssl
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Proxy:
    port: int
    context: ssl.SSLContext


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def proxy(api_port: int) -> Iterator[Proxy]:
    """Only substitute installation paths, domain and listener ports."""
    dist = ROOT / "frontend/dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError("Build frontend/dist before checking the proxy")
    with TemporaryDirectory(prefix="support-tls-") as directory:
        tmp = Path(directory)
        (tmp / "logs").mkdir()
        cert = tmp / "fullchain.pem"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=127.0.0.1",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
                "-keyout",
                str(tmp / "privkey.pem"),
                "-out",
                str(cert),
            ],
            check=True,
            capture_output=True,
        )
        port = free_port()
        plain = free_port()
        while plain == port:
            plain = free_port()
        config = (ROOT / "deploy/support.conf").read_text()
        for original, local in [
            ("listen 80;", f"listen 127.0.0.1:{plain};"),
            ("listen 443 ssl;", f"listen 127.0.0.1:{port} ssl;"),
            ("support.example.org", "127.0.0.1"),
            ("127.0.0.1:8000", f"127.0.0.1:{api_port}"),
            ("/etc/support/tls/", str(tmp) + "/"),
            ("/var/log/nginx/support-error.log", str(tmp / "error.log")),
            ("/var/www/support/current", f'"{dist}"'),
        ]:
            if original not in config:
                raise ValueError(f"Missing deployment setting {original}")
            config = config.replace(original, local)
        wrapper = """worker_processes 1;
daemon off;
pid nginx.pid;
error_log stderr crit;
events { worker_connections 128; }
http {
  types { text/html html; text/css css; application/javascript js; font/woff2 woff2; }
  client_body_temp_path bodies;
  proxy_temp_path proxy;
  fastcgi_temp_path fastcgi;
  uwsgi_temp_path uwsgi;
  scgi_temp_path scgi;
"""
        (tmp / "nginx.conf").write_text(wrapper + config + "\n}\n")
        args = ["nginx", "-p", str(tmp) + "/", "-e", "stderr", "-c", "nginx.conf"]
        subprocess.run([*args, "-t"], check=True)
        process = subprocess.Popen(args)
        try:
            deadline = time.monotonic() + 8
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("Local TLS proxy failed to start")
            yield Proxy(port, ssl.create_default_context(cafile=str(cert)))
        finally:
            process.terminate()
            process.wait(timeout=10)
