"""Launch the portable DormFix presentation app."""
import argparse
from datetime import datetime
import hashlib
from http.client import HTTPConnection, HTTPException
from http.server import ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import socket
import sys
import webbrowser


ROOT = Path(__file__).resolve().parent
EDITION = "DormFix-Spaces-2026-12-01"


def choose_database(folder, fresh):
    folder.mkdir(parents=True, exist_ok=True)
    sessions = sorted(folder.glob("session-*.sqlite3"))
    if not fresh:
        return sessions[-1] if sessions else folder / "session-00000000-initial.sqlite3"
    return folder / ("session-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite3")


def same_instance(host, port, instance):
    connection = HTTPConnection(host, port, timeout=0.6)
    try:
        connection.request("GET", "/_dormfix/health")
        response = connection.getresponse()
        if response.status != 200:
            return False
        info = json.loads(response.read(4096))
        return info.get("edition") == EDITION and info.get("instance") == instance
    except (OSError, HTTPException, ValueError, AttributeError):
        return False
    finally:
        connection.close()


def private_address(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in ipaddress.IPv4Network(block) for block in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise argparse.ArgumentTypeError("Choose this computer's private Wi-Fi IPv4 address.")
    return str(address)


class DemoServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    parser = argparse.ArgumentParser(description="Start the local DormFix web app.")
    parser.add_argument("--fresh", action="store_true", help="Create a separate, empty practice session.")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--lan-ip", type=private_address, help="Optional phone demo on this private Wi-Fi IP.")
    parser.add_argument("--data-dir", type=Path, default=Path(os.getenv("DORMFIX_DATA_DIR", ROOT / "data")))
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    folder = args.data_dir.resolve()
    if args.lan_ip:
        folder = folder / "phone-demo"
    database = choose_database(folder, args.fresh)
    os.environ["DORMFIX_DB_PATH"] = str(database)
    instance = hashlib.sha256(str(database).casefold().encode("utf-8")).hexdigest()[:20]
    sys.path.insert(0, str(ROOT / "app"))
    from server import Handler
    from ticket_service import initialize
    host = args.lan_ip or "127.0.0.1"
    ports = range(args.port, min(args.port + 20, 65536)) if args.port else (0,)
    for port in ports:
        try:
            server = DemoServer((host, port), Handler)
            break
        except OSError:
            if port and same_instance(host, port, instance):
                url = f"http://{host}:{port}/"
                print("Already running:", url, flush=True)
                if not args.no_browser:
                    webbrowser.open(url+"?actor=resident.alex")
                return
    else:
        raise SystemExit("Could not open a local port. Close an earlier demo or use --port.")
    with server:
        initialize()
        server.edition = EDITION
        server.instance = instance
        server.mobile_demo = bool(args.lan_ip)
        server.label_base = f"http://{host}:{server.server_port}"
        url = server.label_base + "/"
        print(f"DormFix is ready: {url}\nSession: {database.name}\nKeep this window open during the presentation. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(url+"?actor=resident.alex")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
