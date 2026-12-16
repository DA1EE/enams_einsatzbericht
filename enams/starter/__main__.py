"""Weboberfläche zum Starten des Berichtsgenerators.

  python -m enams.starter                  (öffnet http://127.0.0.1:8765/ im Browser)
  python -m enams.starter --port 8800 --no-browser
  python -m enams.starter --host 0.0.0.0 --allowed-networks 192.168.10.0/24 --browse-root /tageszips --no-browser
                                           (im Container: aus dem Heimnetz erreichbar, nur eingehängte Ordner)

Ohne --host lauscht der Server nur auf 127.0.0.1. Mit --host 0.0.0.0 ist er im Netz erreichbar, beantwortet aber
nur Anfragen von diesem Rechner und aus --allowed-networks. Beenden mit Strg+C (im Container: docker compose stop);
ein laufender Bericht wird dabei abgebrochen.
"""
from __future__ import annotations
import argparse, signal, sys, threading, webbrowser
from .server import STANDARD_PORT, Starter


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m enams.starter", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1",
                    help="Adresse, auf der der Server lauscht (Default: %(default)s; 0.0.0.0 = alle, z. B. im Container)")
    ap.add_argument("--port", type=int, default=STANDARD_PORT, help="Port (Default: %(default)s)")
    ap.add_argument("--allowed-networks", dest="netze", action="append", metavar="CIDR", default=[],
                    help="Netze, aus denen Anfragen erlaubt sind, z. B. 192.168.10.0/24; mehrfach oder durch Komma "
                         "getrennt. Dieser Rechner selbst ist immer erlaubt")
    ap.add_argument("--hostname", dest="hostnamen", action="append", metavar="NAME", default=[],
                    help="weitere Namen, unter denen die Seite aufgerufen wird (z. B. nas.fritz.box); IP-Adressen, "
                         "localhost und der Rechnername gelten ohnehin")
    ap.add_argument("--browse-root", dest="wurzeln", action="append", metavar="DIR", default=[],
                    help="nur Pfade in diesen Ordnern zulassen und sie in der Seite zur Auswahl anbieten statt des "
                         "Dateidialogs (mehrfach; im Container die eingehängten Ordner)")
    ap.add_argument("--no-browser", dest="ohne_browser", action="store_true", help="Browser nicht automatisch öffnen")
    a = ap.parse_args(argv)
    try:
        server = Starter(a.port, a.host, erlaubte_netze=a.netze, hostnamen=a.hostnamen, wurzeln=a.wurzeln)
    except ValueError as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 2
    except OSError as fehler:
        print(f"Fehler: {a.host}:{a.port} nicht verfügbar ({fehler.strerror}); anderen Port mit --port wählen.", file=sys.stderr)
        return 1
    print(f"ENAMS-Starter: {server.url}  (beenden mit Strg+C)", flush=True)
    if server.netzbetrieb:
        print(f"Im Netz auf {a.host}:{server.port}; erlaubt: dieser Rechner"
              + "".join(f", {n}" for n in server.netze) + ("" if server.netze else " (keine --allowed-networks)"), flush=True)
    if server.wurzeln:
        print("Freigegebene Ordner: " + ", ".join(map(str, server.wurzeln)), flush=True)
    if not a.ohne_browser:
        threading.Timer(0.5, webbrowser.open, (server.url,)).start()

    def beenden(*_):                                     # docker stop: SIGTERM wie Strg+C behandeln
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, beenden)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        server.beende_laeufe()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
