"""Gemeinsamer Teil der Weboberflächen (starter, bewertung): Wer anfragen darf, und einheitliche Antworten.

Gegen Aufrufe aus anderen Webseiten im selben Browser: Host muss localhost, eine IP-Adresse oder ein ausdrücklich erlaubter
Name sein (DNS-Rebinding), POST nur als JSON und vom selben Ursprung (CSRF). Die Seiten laden nichts aus dem Internet (CSP).
"""
from __future__ import annotations
import ipaddress, json, socket, sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

CSP = ("default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src 'self' data:; frame-ancestors 'none'")


def netze(texte: list[str] | None) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """--allowed-networks: Netze in CIDR-Schreibweise, auch durch Komma getrennt (z. B. 192.168.10.0/24)."""
    out = []
    for teil in (t.strip() for text in texte or [] for t in text.replace(",", " ").split()):
        try:
            out.append(ipaddress.ip_network(teil, strict=False))
        except ValueError as fehler:
            raise ValueError(f"Ungültiges Netz „{teil}“ (z. B. 192.168.10.0/24)") from fehler
    return out


def _ip(text: str):
    try:
        ip = ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


class Webserver(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, handler: type, port: int, host: str = "127.0.0.1", erlaubte_netze: list[str] | None = None,
                 hostnamen: list[str] | None = None):
        if ":" in host:
            self.address_family = socket.AF_INET6
        super().__init__((host, port), handler)
        self.port = self.server_address[1]
        self.netzbetrieb = not (_ip(host) and _ip(host).is_loopback) and host != "localhost"
        self.netze = netze(erlaubte_netze)
        namen = {n.strip().lower() for text in hostnamen or [] for n in text.split(",") if n.strip()}
        if self.netzbetrieb:
            namen |= {socket.gethostname().lower(), f"{socket.gethostname().lower()}.local"}
        self.namen = {"localhost", *namen}

    def handle_error(self, request, client_address):
        """A browser that closes the connection early, e.g. because the user moved on, is not an error."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def client_erlaubt(self, adresse: str) -> bool:
        """Rechner, der anfragt: immer dieser Rechner selbst, sonst nur aus den erlaubten Netzen."""
        ip = _ip(adresse)
        return ip is not None and (ip.is_loopback or any(ip in n for n in self.netze))

    def host_erlaubt(self, host: str) -> bool:
        """Host-Kopfzeile (gegen DNS-Rebinding): localhost, Loopback, im Netzbetrieb jede IP-Adresse und die Namen
        dieses Rechners bzw. aus --hostname. Der Port zählt nicht (im Container kann er außen ein anderer sein)."""
        name = (urlparse(f"//{host}").hostname or "") if host else ""
        ip = _ip(name)
        if ip is not None:
            return ip.is_loopback or self.netzbetrieb
        return name.lower() in self.namen


class Anfrage(BaseHTTPRequestHandler):
    server: Webserver

    def log_message(self, format, *args):                 # leise; Fehler sieht man auf der Seite
        pass

    # --- Antworten ---
    def _senden(self, status: int, inhalt: bytes, typ: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(inhalt)

    def _json(self, daten, status: int = 200) -> None:
        self._senden(status, json.dumps(daten, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _fehler(self, text: str, status: int = 400) -> None:
        self._json({"fehler": text}, status)

    def _zugriff(self) -> str | None:
        """Fehlertext, wenn die Anfrage abgewiesen wird: fremder Rechner oder unbekannter Host."""
        if not self.server.client_erlaubt(self.client_address[0]):
            return f"Zugriff von {self.client_address[0]} nicht erlaubt"
        if not self.server.host_erlaubt(self.headers.get("Host", "")):
            return "Unbekannter Host"
        return None

    def _seite(self, inhalt: bytes) -> None:
        self._senden(200, inhalt, "text/html; charset=utf-8", {"Content-Security-Policy": CSP})

    def _post_daten(self) -> dict | None:
        """Content of a POST request; None if it was rejected (the answer is then already sent)."""
        if fehler := self._zugriff():
            self._fehler(fehler, HTTPStatus.FORBIDDEN)
            return None
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host', '')}":
            self._fehler("Fremde Herkunft", HTTPStatus.FORBIDDEN)
            return None
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self._fehler("Nur JSON", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return None
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            daten = json.loads(self.rfile.read(min(laenge, 1_000_000)) or b"{}")
            if not isinstance(daten, dict):
                raise ValueError("Objekt erwartet")
        except ValueError as fehler:
            self._fehler(f"Ungültige Anfrage: {fehler}")
            return None
        return daten
