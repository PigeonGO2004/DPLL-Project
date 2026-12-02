"""Serve a read-only DPLL results viewer on the local computer."""

from argparse import ArgumentParser
from csv import DictReader
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from shutil import copyfileobj
from urllib.parse import parse_qs, urlsplit
import webbrowser


def run_directories(root: Path) -> dict[str, Path]:
    """List completed runs, newest first. Ignore staging and unrelated directories."""
    if not root.exists():
        return {}
    runs = []
    for path in root.iterdir():
        if path.name.startswith(".") or not path.is_dir() or path.resolve() != path:
            continue
        files = [path / name for name in ("summary.json", "trace.csv", "events.jsonl")]
        if all(f.is_file() and f.resolve() == f for f in files):
            runs.append(path)
    runs.sort(key=lambda p: (p / "summary.json").stat().st_mtime_ns, reverse=True)
    return {path.name: path for path in runs}


def read_metadata(run: Path) -> dict:
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    with (run / "trace.csv").open(encoding="utf-8", newline="") as trace:
        refs = [float(row["time_s"]) for row in DictReader(trace)]
    if len(refs) != summary["reference_samples"] or len(refs) < 2:
        raise ValueError("REF 快照数量与运行摘要不符")
    return {
        "logging": summary["event_log"],
        "count": summary["recorded_events"],
        "refs": refs,
        "period": 1 / summary["config"]["reference"]["frequency_hz"],
    }


def create_server(directory: Path, port: int) -> ThreadingHTTPServer:
    from plotly.offline import get_plotlyjs

    root = directory.resolve()
    assets = Path(__file__).with_name("viewer_assets")
    static = {
        "/": ("text/html", assets / "viewer.html"),
        "/viewer.js": ("text/javascript", assets / "viewer.js"),
        "/navigation.js": ("text/javascript", assets / "navigation.js"),
        "/signals.js": ("text/javascript", assets / "signals.js"),
    }
    plotly = get_plotlyjs().encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def headers_for(self, content_type: str, length: int) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def send_data(self, content_type: str, data: bytes) -> None:
            self.headers_for(content_type, len(data))
            self.wfile.write(data)

        def send_json(self, value: object) -> None:
            self.send_data("application/json", json.dumps(value, allow_nan=False).encode("utf-8"))

        def do_GET(self) -> None:
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                self.send_error(403)
                return
            request = urlsplit(self.path)
            try:
                if request.path in static:
                    content_type, path = static[request.path]
                    self.send_data(content_type, path.read_bytes())
                elif request.path == "/plotly.js":
                    self.send_data("text/javascript", plotly)
                elif request.path == "/runs":
                    self.send_json(list(run_directories(root)))
                elif request.path in ("/metadata", "/events"):
                    name = parse_qs(request.query).get("run", [""])[0]
                    run = run_directories(root).get(name)
                    if run is None:
                        self.send_error(404)
                    elif request.path == "/metadata":
                        self.send_json(read_metadata(run))
                    else:
                        log = run / "events.jsonl"
                        with log.open("rb") as stream:
                            self.headers_for("application/x-ndjson", log.stat().st_size)
                            copyfileobj(stream, self.wfile)
                else:
                    self.send_error(404)
            except (BrokenPipeError, ConnectionResetError):
                return
            except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as error:
                self.log_error("Cannot read run: %s", error)
                self.send_error(422)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path("results"),
                        help="Parent directory containing simulation runs (default: results).")
    parser.add_argument("--port", type=int, default=8765, help="Local port (default: 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Print the URL without opening a browser.")
    args = parser.parse_args()
    try:
        server = create_server(args.directory, args.port)
    except ImportError:
        parser.exit(2, "Install Plotly: python -m pip install plotly\n")
    except (OSError, OverflowError) as error:
        parser.exit(2, f"DPLL viewer: {error}\n")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"{args.directory.resolve()}\n{url}  (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
