"""
The contact address Liquipedia requires in our User-Agent.

Their client requirements ask for "a custom User-Agent identifying the project
and including contact details"; a generic agent risks being blocked. So the
address is mandatory, not decorative — but it is also personal data, and this
repository is public, so it must not be committed.

It is read from LIQUIPEDIA_CONTACT, falling back to a `.env` at the repository
root (gitignored). If neither supplies it, the network clients raise rather
than sending a request with a placeholder: an unreachable contact address is
worse than an absent one, because it looks like compliance.

    export LIQUIPEDIA_CONTACT="you@example.com"
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPO_URL = "https://github.com/kevinraihan/DraftPicks"

_ENV_VAR = "LIQUIPEDIA_CONTACT"


class MissingContact(RuntimeError):
    """Raised when a network client is built without a contact address."""


def _from_dotenv() -> str | None:
    path = PROJECT_ROOT / ".env"
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == _ENV_VAR:
            return value.strip().strip("'\"") or None
    return None


def contact() -> str:
    value = os.environ.get(_ENV_VAR) or _from_dotenv()
    if not value:
        raise MissingContact(
            f"{_ENV_VAR} is not set. Liquipedia's API terms require a contact "
            "address in the User-Agent, and requests without one risk being "
            "blocked.\n\n"
            "    export LIQUIPEDIA_CONTACT='you@example.com'\n\n"
            f"or add the line to {PROJECT_ROOT / '.env'} (gitignored)."
        )
    return value


def user_agent(name: str, version: str) -> str:
    """`Name/version (repo; contact)` — the shape Liquipedia asks for."""
    return f"{name}/{version} ({REPO_URL}; {contact()})"
