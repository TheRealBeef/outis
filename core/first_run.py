#!/usr/bin/env python3
"""Outis first-run setup (run by docker/entrypoint.sh; native: ``python core/first_run.py``).

Creates data directories, initializes the database, and sets up an
initial admin user. Safe to re-run (skips what already exists).
"""

import os
import platform
import secrets
import subprocess
import sys
import traceback

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
from src.constants import (
    DATA_DIR, APP_DB, AUTH_FILE, UPLOAD_DIR, FIRST_RUN_DB_STAMP_FILE,
    TTS_CACHE_DIR, DEEP_RESEARCH_DIR, CHROMA_DIR,
    MEMORY_VECTORS_DIR, AGENT_WORKSPACE_DIR, PASSWORD_MIN_LENGTH,
)
from core.auth import RESERVED_USERNAMES, password_too_long, username_problem
from core.atomic_io import atomic_write_json
from core.owner_identity import auth_disabled

DIRS = [
    DATA_DIR,
    UPLOAD_DIR,
    TTS_CACHE_DIR,
    DEEP_RESEARCH_DIR,
    CHROMA_DIR,
    MEMORY_VECTORS_DIR,
    AGENT_WORKSPACE_DIR,
    os.path.join(BASE_DIR, "logs"),
]


def create_dirs():
    for d in DIRS:
        os.makedirs(d, exist_ok=True)
        print(f"  [ok] {os.path.relpath(d, BASE_DIR)}/")


def _db_stamp():
    """(schema, app.db identity) or None (no file yet, or another DATABASE_URL: always init). Schema = hash of
    core/database.py (models + migrations); identity = device + inode (a restored or swapped file is a new
    one)."""
    import hashlib
    if os.environ.get("DATABASE_URL", f"sqlite:///{APP_DB}") != f"sqlite:///{APP_DB}":
        return None
    try:
        st = os.stat(APP_DB)
        with open(os.path.join(BASE_DIR, "core", "database.py"), "rb") as fh:
            schema = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None
    if not st.st_size:
        return None
    return f"{schema} {st.st_dev} {st.st_ino}"


def _read_stamp():
    try:
        with open(FIRST_RUN_DB_STAMP_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _write_stamp(value):
    tmp = f"{FIRST_RUN_DB_STAMP_FILE}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(value)
        os.replace(tmp, FIRST_RUN_DB_STAMP_FILE)
    except OSError:
        pass


def init_database():
    """Create all SQLAlchemy tables.

    Skipped while the stamp matches (same app.db file, same core/database.py). The app's own import of
    core.database runs every migration at start anyway; this only saves the second run per container start.
    """
    sys.path.insert(0, BASE_DIR)
    stamp = _db_stamp()
    if stamp is not None and _read_stamp() == stamp:
        print("  [skip] Database initialized for this schema")
        return
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{APP_DB}")

    from core.database import Base, engine
    Base.metadata.create_all(bind=engine)
    print("  [ok] Database initialized")
    stamp = _db_stamp()
    if stamp is not None:
        _write_stamp(stamp)


def _username_refusal(username):
    if username in RESERVED_USERNAMES:
        return f"'{username}' is a reserved username"
    return username_problem(username)


def _password_refusal(password):
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"The password must have at least {PASSWORD_MIN_LENGTH} characters"
    if password_too_long(password):
        return "The password is too long"
    return None


def _prompt_admin_credentials():
    """Interactively ask for admin username and password when running in a terminal."""
    import getpass

    print()
    print("  Set up your admin account:")
    print("  (Press Enter to accept defaults)")
    print()

    while True:
        username = input("  Username [admin]: ").strip().lower()
        if not username:
            username = "admin"
        problem = _username_refusal(username)
        if problem:
            print(f"  {problem}")
            continue
        break

    while True:
        password = getpass.getpass("  Password: ")
        if not password:
            print("  Password cannot be empty.")
            continue
        problem = _password_refusal(password)
        if problem:
            print(f"  {problem}")
            continue
        confirm = getpass.getpass("  Confirm password: ")
        if password != confirm:
            print("  Passwords don't match. Try again.")
            continue
        break

    return username, password


def create_default_admin():
    """Create an initial admin user if none exists."""
    auth_path = AUTH_FILE
    if os.path.exists(auth_path):
        print("  [skip] auth.json already exists")
        return "exists"

    try:
        import bcrypt

        username = os.getenv("OUTIS_ADMIN_USER", "").strip().lower()
        password = os.getenv("OUTIS_ADMIN_PASSWORD", "").strip()

        for name, problem in (("OUTIS_ADMIN_USER", username and _username_refusal(username)),
                              ("OUTIS_ADMIN_PASSWORD", password and _password_refusal(password))):
            if problem:
                print(f"  [error] {name} cannot be used: {problem}")
                return "refused"

        if not (username and password):
            if sys.stdin.isatty() and not os.getenv("OUTIS_SKIP_ADMIN_PROMPT"):
                username, password = _prompt_admin_credentials()
            else:
                password = password or secrets.token_urlsafe(18)

        username = username or "admin"
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        auth_data = {
            "users": {
                username: {
                    "password_hash": hashed,
                    "is_admin": True,
                }
            }
        }
        atomic_write_json(auth_path, auth_data, indent=2, mode=0o600)

        if sys.stdin.isatty() and not os.getenv("OUTIS_ADMIN_PASSWORD"):
            print(f"  [ok] Admin account created ({username})")
        else:
            print(f"  [ok] Initial admin user created ({username})")
            if not os.getenv("OUTIS_ADMIN_PASSWORD"):
                print(f"        Temporary password: {password}")
                print(f"        ** Change it after first login. Set OUTIS_ADMIN_PASSWORD to choose your own. **")
        return "created"
    except ImportError as e:
        if "incompatible architecture" in str(e).lower():
            print("  [error] bcrypt loaded with the wrong CPU architecture.")
            print("          Rebuild the venv with an arm64 Python:")
            print("            rm -rf venv && /opt/homebrew/bin/python3.11 -m venv venv")
            print("            ./venv/bin/pip install -r requirements.txt")
            return "skipped"
        print("  [warn] bcrypt not installed — skipping admin user creation")
        print("         Run: pip install bcrypt")
        return "skipped"


def create_env():
    """Copy .env.example to .env if it doesn't exist."""
    env_path = os.path.join(BASE_DIR, ".env")
    example_path = os.path.join(BASE_DIR, ".env.example")
    if os.path.exists(env_path):
        print("  [skip] .env already exists")
        return
    if os.path.exists(example_path):
        import shutil
        shutil.copy2(example_path, env_path)
        print("  [ok] .env created from .env.example")
        print("        ** Edit .env with your LLM host and API keys **")
    else:
        print("  [warn] .env.example not found — create .env manually")


def check_deps():
    """Check for common missing dependencies."""
    missing = []
    for mod in ["fastapi", "uvicorn", "sqlalchemy", "bcrypt", "httpx", "dotenv"]:
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print(f"\n  [warn] Missing packages: {', '.join(missing)}")
        print(f"         Run: pip install -r requirements.txt")
    else:
        print("  [ok] All core dependencies installed")


def check_arch():
    """Stop early, with guidance, if we're on Apple Silicon but running an
    Intel (x86_64) Python through Rosetta.

    A venv built with such an interpreter installs and loads compiled packages
    (bcrypt, pydantic-core, onnxruntime, …) for the wrong CPU architecture, then
    dies deep inside an import with a cryptic
    "(mach-o file, but is an incompatible architecture)" error. Catching it here
    turns that into one clear, actionable message.
    """
    if sys.platform != "darwin" or platform.machine() == "arm64":
        return

    # platform.machine() == "x86_64": either a genuine Intel Mac (fine) or an x86 interpreter running under
    # Rosetta on Apple Silicon (the case we must catch).
    try:
        translated = subprocess.run(
            ["sysctl", "-n", "sysctl.proc_translated"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except Exception:
        translated = ""
    if translated != "1":
        return

    print("\n  [error] This is an Apple Silicon Mac, but setup is running under an")
    print("          Intel (x86_64) Python through Rosetta. Compiled packages would")
    print('          load as the wrong architecture and crash with "incompatible')
    print('          architecture" later on.')
    print("\n          Rebuild the environment with Homebrew's arm64 Python:")
    print("            brew install python@3.11          # if you don't have it yet")
    print("            rm -rf venv")
    print("            /opt/homebrew/bin/python3.11 -m venv venv")
    print("            ./venv/bin/pip install -r requirements.txt")
    print("            ./venv/bin/python core/first_run.py\n")
    sys.exit(1)


def main():
    print("\n=== Outis Setup ===\n")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"), encoding="utf-8-sig")

    check_arch()

    print("1. Creating directories...")
    create_dirs()

    print("\n2. Environment file...")
    create_env()

    print("\n3. Checking dependencies...")
    check_deps()

    print("\n4. Initializing database...")
    try:
        init_database()
    except Exception as e:
        print(f"  [warn] Database init failed: {e}")
        print("         This is OK if dependencies aren't installed yet.")

    print("\n5. Creating initial admin...")

    admin_status = "failed"

    try:
        admin_status = create_default_admin()
    except Exception as e:
        print(f"  [warn] Admin creation failed: {e}")
        admin_status = "failed"

    print("\n=== Setup complete ===" if admin_status in ("created", "exists") else "\n=== Setup not finished ===")
    if admin_status in ("created", "exists") and not os.getenv("OUTIS_SKIP_RUN_HINT"):
        print(f"\nStart the server with:")
        print(f"  python -m uvicorn app:app --host 127.0.0.1 --port 7000")
        print(f"\nThen open http://localhost:7000")

    if admin_status == "created":
        print("Login with your admin credentials.\n")
    elif admin_status == "exists":
        print("Login with your existing admin credentials.\n")
    elif admin_status == "skipped":
        print("Admin creation did not happen: dependencies are missing.\nRun 'pip install bcrypt' and rerun setup.\n")
    elif admin_status == "refused":
        print("Admin creation did not happen: correct the value named above and start again.\n")
    else:
        print("Admin creation did not happen: a system or file error occurred.\nCheck write permissions for the 'data' directory and rerun setup.\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
    # Without accounts anybody who reaches the server could create the first admin
    if not auth_disabled() and not os.path.exists(AUTH_FILE):
        sys.exit(1)
