"""Fixed outbound HTTP profiles. No caller-supplied values or persistent state."""
from itertools import cycle
from random import SystemRandom
from threading import Lock

USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0",
)

# Each worker starts with an independent ordering. Never change identity on error.
_rotation = cycle(SystemRandom().sample(USER_AGENTS, len(USER_AGENTS)))
_lock = Lock()


def new_user_agent() -> str:
    """Allocate once per session, including all its pages and retries."""
    with _lock:
        return next(_rotation)


# CLI adapters without a shared HTTP session run one job per interpreter.
OPERATOR_AGENT = new_user_agent()
