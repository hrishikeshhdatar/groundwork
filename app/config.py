"""Settings come from the environment, so no key is ever in the code."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv():
    """First the app's own .env, then the keys that scripts/add_keys.py saved in the home folder."""
    for f in (ROOT / ".env", Path.home() / ".groundwork.env"):
        if f.exists():
            for line in f.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    if v.strip().strip('"\''):  # An empty line in .env doesn't hide a saved key.
                        os.environ.setdefault(k.strip(), v.strip().strip('"\''))


load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


GEMINI_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.5-flash-lite")     # reads and labels
GEMINI_WRITER = env("GEMINI_WRITER_MODEL", "gemini-3.5-flash")  # writes. 3.8 is newer, but the free tier answers "unavailable" too often
GEMINI_SPARE = ["gemini-3.1-flash-lite", "gemini-3.8-flash"]  # If those two are full or gone.
# Any service that speaks the OpenAI chat format, such as Groq, can be used instead.
OPENAI_KEY, OPENAI_BASE, OPENAI_MODEL = env("OPENAI_API_KEY"), env("OPENAI_BASE_URL", "https://api.groq.com/openai/v1"), env("OPENAI_MODEL")
if env("OPENROUTER_API_KEY"):  # One setting is enough for OpenRouter.
    OPENAI_KEY, OPENAI_BASE, OPENAI_MODEL = env("OPENROUTER_API_KEY"), "https://openrouter.ai/api/v1", env("OPENROUTER_MODEL", "openrouter/free")
TAVILY_KEY = env("TAVILY_API_KEY")
ON_VERCEL = bool(env("VERCEL"))
# Vercel can pause a server once it has replied. There, a run is done inside a request that stays open.
HELD = ON_VERCEL or env("HELD_RUNS") == "1"
DATABASE_URL = env("DATABASE_URL") or env("POSTGRES_URL")
SQLITE_PATH = env("SQLITE_PATH", "/tmp/groundwork.db" if ON_VERCEL else str(ROOT / "data" / "groundwork.db"))
CONTACT = env("CONTACT_EMAIL", "")  # The SEC asks automated readers to say who they are.
PAID = env("SEARCH_PLAN").lower() == "paid"  # One setting for a paid search plan: a list of 200 then fits in a day.
DAILY_LIVE_RUNS = int(env("DAILY_LIVE_RUNS", "400" if PAID else "30"))
DESK_LIVE_RUNS = int(env("DESK_LIVE_RUNS", "200" if PAID else "20"))
IP_LIVE_RUNS = int(env("IP_LIVE_RUNS", "200" if PAID else "20"))  # From one network address, whatever the number of browsers.
AI_PER_HOUR = int(env("AI_PER_HOUR", "90"))
BULK_AT_ONCE = int(env("BULK_AT_ONCE", "6" if PAID else "3"))  # People researched side by side when a list runs on the server.
PUBLIC_URL = env("PUBLIC_URL") or (f"https://{env('VERCEL_PROJECT_PRODUCTION_URL')}" if env("VERCEL_ENV") == "production" and env("VERCEL_PROJECT_PRODUCTION_URL") else "")
SECRET = env("APP_SECRET") or env("DATABASE_URL") or env("POSTGRES_URL")  # Locks stored keys and signs the app's calls to itself.
RUNS_PER_HOUR = int(env("RUNS_PER_HOUR", "300"))
BULK_LINES = int(env("BULK_LINES", "200"))
SECURE_COOKIE = env("SECURE_COOKIE", "1" if ON_VERCEL else "0") == "1"

HAS_AI = bool(GEMINI_KEY or (OPENAI_KEY and OPENAI_MODEL))
HAS_SEARCH = bool(TAVILY_KEY)
PACE = float(env("EXAMPLE_PACE", "0.7"))  # Seconds per step in a saved example, so people can follow it.
