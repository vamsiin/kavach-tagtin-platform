"""The key that signs login tokens. JWT_SECRET in the environment wins; without it a random key is made once and kept in
.jwt_secret beside the database, so that the key is never one that can be read in the source code."""
import os
import secrets
from pathlib import Path

from ..database import DATABASE_URL

# values that have appeared in the source or the deployment notes: anyone can read them
PUBLIC_VALUES = {"", "CHANGE-ME-INSECURE-DEV-ONLY-SECRET", "change-me"}


def secret_path() -> Path:
    if DATABASE_URL.startswith("sqlite:///"):
        db = DATABASE_URL.removeprefix("sqlite:///")
        if db and db != ":memory:":
            return Path(db).resolve().parent / ".jwt_secret"
    return Path(".jwt_secret").resolve()


def load_secret() -> str:
    value = os.environ.get("JWT_SECRET", "").strip()
    if value not in PUBLIC_VALUES:
        return value
    path = secret_path()
    try:
        with open(path, "x", encoding="ascii") as f:      # "x": two workers starting together cannot both write it
            f.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    except FileExistsError:
        pass
    value = path.read_text(encoding="ascii").strip()
    if len(value) < 32:
        raise RuntimeError(f"{path} does not hold a signing key: delete it and start again.")
    return value
