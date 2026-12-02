import argparse
import json
import sys
import tomllib
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .index import Project
from .slice import Slice, parse_selector, select


def serve(initial, candidates, analyzer, open_browser):
    allowed = set(candidates)
    visible_files = {f["path"] for f in initial.get("files", [])}
    assets = {
        "/": ("index.html", "text/html"),
        "/ui.js": ("ui.js", "text/javascript"),
        "/ui.css": ("ui.css", "text/css"),
    }

    def allow_references(rows):
        allowed.update(
            target
            for row in rows
            for _, _, targets in row["references"]
            for target in targets
        )

    def register(result):
        for file in result.get("files", []):
            visible_files.add(file["path"])
            allow_references(file["lines"])
            allow_references(file["context_lines"])

    register(initial)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") not in {
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            }:
                return self.send_error(403)
            url = urlsplit(self.path)
            if url.path in assets:
                name, mime = assets[url.path]
                data = files("sift").joinpath("static", name).read_bytes()
            elif url.path == "/data":
                sid = parse_qs(url.query).get("id", [None])[0]
                if sid is not None and sid not in allowed:
                    return self.send_error(404)
                result = analyzer.result(sid) if sid else initial
                register(result)
                data = json.dumps(result, ensure_ascii=False).encode()
                mime = "application/json"
            elif url.path == "/context":
                query = parse_qs(url.query)
                file = query.get("file", [None])[0]
                if file not in visible_files:
                    return self.send_error(404)
                try:
                    first = int(query.get("first", [""])[0])
                    last = int(query.get("last", [""])[0])
                except ValueError:
                    return self.send_error(400)
                if not 1 <= first <= last <= analyzer.line_count(file):
                    return self.send_error(400)
                rows = analyzer.source_lines(file, range(first, last + 1))
                allow_references(rows)
                data = json.dumps(rows, ensure_ascii=False).encode()
                mime = "application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="Предпросмотр связанного Python-кода")
    parser.add_argument(
        "--version", action="version", version=f"sift {version('sift-code')}"
    )
    parser.add_argument("selector", metavar="FILE[::SYMBOL | :LINE:COLUMN]")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--lang")
    parser.add_argument("--format", choices=["web", "json"], default="web")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if not root.is_dir():
            raise ValueError(f"Нет каталога {root}")
        config = root / "pyproject.toml"
        settings = (
            tomllib.loads(config.read_text())
            if config.is_file() and not args.lang
            else {}
        )
        path, symbol, position = parse_selector(args.selector)
        suffix = Path(path).suffix.lower()
        language = (
            args.lang
            or settings.get("tool", {}).get("sift", {}).get("language")
            or {".py": "python"}.get(suffix, suffix or "python")
        )
        if not isinstance(language, str) or language.lower() not in {"python", "py"}:
            raise ValueError(f"Язык пока не поддерживается: {language}")
        p = Project(root)
        file, ids = select(p, args.selector)
        analyzer = Slice(p)
        explicit = symbol is not None or position is not None
        initial = (
            analyzer.result(ids[0])
            if explicit and len(ids) == 1
            else {
                "version": 1,
                "project": root.name,
                "file": file,
                "candidates": [asdict(p.symbols[s]) for s in ids],
            }
        )
        if args.format == "json":
            if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            print(json.dumps(initial, ensure_ascii=False, indent=2))
        else:
            serve(initial, ids, analyzer, not args.no_open)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"sift: {exc}\n")


if __name__ == "__main__":
    main()
