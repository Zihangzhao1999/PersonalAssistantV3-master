from __future__ import annotations

import argparse
import sys
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class SpaStaticHandler(SimpleHTTPRequestHandler):
    """Serve static frontend assets and fall back to index.html for app routes."""

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code == HTTPStatus.NOT_FOUND:
            index_path = Path(self.directory or ".") / "index.html"
            if index_path.exists():
                self.path = "/index.html"
                return self.do_GET()
        super().send_error(code, message, explain)

    def log_message(self, format: str, *args: object) -> None:
        message = "%s - - [%s] %s\n" % (
            self.address_string(),
            self.log_date_time_string(),
            format % args,
        )
        sys.stdout.write(message)
        sys.stdout.flush()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the built Skylar frontend on a fixed host/port.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--root", required=True, help="Directory containing the built frontend assets.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"Static frontend root does not exist: {root}", file=sys.stderr)
        return 1
    index_path = root / "index.html"
    if not index_path.exists():
        print(f"Static frontend root is missing index.html: {index_path}", file=sys.stderr)
        return 1

    handler = partial(SpaStaticHandler, directory=str(root))
    try:
        with ThreadingHTTPServer((args.host, args.port), handler) as httpd:
            httpd.serve_forever()
    except OSError as exc:
        print(
            f"Static frontend server failed to bind {args.host}:{args.port}: {exc}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
