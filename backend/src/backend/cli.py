"""`uv run ats-mesh`: check everything is in place, then run the website.

uv run ats-mesh            start the server (Ctrl+C stops it)
uv run ats-mesh refresh    pull new jobs once and exit
uv run ats-mesh full       pull everything again once and exit
uv run ats-mesh --orgs update      add missing companies to your list
uv run ats-mesh --orgs rm "Name"   delete a company, its filters and its jobs
"""

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys

import psycopg
import uvicorn

from backend import config, db


def ensure_database() -> None:
    where = f"{config.DB_CONNECT.get('host', 'this machine')}/{config.DB_NAME}"
    try:
        if db.ensure_database():
            print(f"Created database {config.DB_NAME!r}")
        db.ensure_tables()
    except psycopg.Error as e:
        sys.exit(
            f"Can't use Postgres at {where}:\n  {e}\n"
            "Check that Postgres is running and that .env is right (see .env.example)."
        )
    print(f"Postgres OK ({where})")


def _source_hash() -> str:
    """Changes when anything the page is built from changes."""
    web = config.FRONTEND_DIR
    files = [p for d in ("src", "public") for p in (web / d).rglob("*") if p.is_file()]
    files += [
        web / name for name in ("index.html", "package-lock.json", "vite.config.ts")
    ]
    digest = hashlib.sha256()
    for path in sorted(files):
        if path.name != ".DS_Store" and path.exists():
            digest.update(path.relative_to(web).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def ensure_web_page() -> None:
    """Install npm packages and build the page, only when something changed."""
    web = config.FRONTEND_DIR
    built = config.FRONTEND_DIST / "index.html"
    stamp = config.FRONTEND_DIST / ".source-hash"
    wanted = _source_hash()
    if built.exists() and stamp.exists() and stamp.read_text() == wanted:
        return
    try:
        npm = shutil.which("npm")
        if not npm:
            raise FileNotFoundError("npm not found (install Node.js)")
        lock_hash = hashlib.sha256((web / "package-lock.json").read_bytes()).hexdigest()
        installed = web / "node_modules" / ".lock-hash"
        if not installed.exists() or installed.read_text() != lock_hash:
            print("Installing web packages...")
            subprocess.run([npm, "ci"], cwd=web, check=True)
            installed.write_text(lock_hash)
        print("Building the web page...")
        subprocess.run([npm, "run", "build"], cwd=web, check=True)
        stamp.write_text(wanted)
    except (OSError, subprocess.CalledProcessError) as e:
        if not built.exists():
            sys.exit(f"Couldn't build the web page: {e}")
        print(f"Couldn't rebuild the web page ({e}). Using the last build.")


def addresses() -> list[str]:
    """Where to point a browser."""
    if config.WEB_HOST != "0.0.0.0":
        return [config.WEB_HOST]
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # sends nothing, just picks an interface
            found.append(s.getsockname()[0])
        except OSError:
            pass
    return [*found, socket.gethostname(), "localhost"]


def serve() -> None:
    ensure_web_page()
    # imported late: the server looks for the built page when it loads
    from backend.web.server import app

    print("\nATS Mesh is at:")
    for address in addresses():
        print(f"  http://{address}:{config.WEB_PORT}")
    print("Ctrl+C to stop\n", flush=True)
    uvicorn.run(
        app,
        host=config.WEB_HOST,
        port=config.WEB_PORT,
        log_level="warning",
        timeout_graceful_shutdown=2,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="ats-mesh")
    parser.add_argument("command", nargs="?", choices=["refresh", "full"])
    parser.add_argument("--orgs", nargs="+", metavar=("update | rm", "NAME"))
    args = parser.parse_args()
    command, orgs_args = args.command, args.orgs
    if orgs_args and not (
        orgs_args == ["update"] or (len(orgs_args) == 2 and orgs_args[0] == "rm")
    ):
        parser.error('use --orgs update, or --orgs rm "Company Name"')
    code = 0
    try:
        ensure_database()
        if orgs_args:
            from backend import orgs

            if orgs_args[0] == "update":
                orgs.update()
            else:
                orgs.remove(orgs_args[1])
        elif command:
            from backend.pipeline import pull

            pull.run(full=command == "full")
        else:
            serve()
    except KeyboardInterrupt:
        print("\nStopped")
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
        code = 0 if e.code is None else e.code if isinstance(e.code, int) else 1
    except Exception:
        import traceback

        traceback.print_exc()
        code = 1
    # exit right away, even if a pull is still running in the background
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
