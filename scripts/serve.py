"""Start the API, plus the built web page if frontend/dist exists.

    uv run --project backend python scripts/serve.py [--host HOST] [--port PORT]

While working on the page, run `npm run dev` in frontend/ instead and open that.
API docs are at http://127.0.0.1:8000/docs
"""

import argparse
import threading
import webbrowser

import uvicorn
from backend.core import config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=config.HOST)
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument(
        "--no-browser", action="store_true", help="don't open a browser tab"
    )
    args = parser.parse_args()

    if not args.no_browser and (config.FRONTEND_DIST / "index.html").is_file():
        host = "127.0.0.1" if args.host in ("", "0.0.0.0") else args.host
        threading.Timer(
            1.0, webbrowser.open_new, [f"http://{host}:{args.port}"]
        ).start()
    uvicorn.run("backend.core.server:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
