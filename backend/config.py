import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def parse_ids(value: str) -> list[int]:
    result = []

    for item in value.split(","):
        item = item.strip()

        if not item:
            continue

        try:
            number = int(item)
            if number > 0 and number not in result:
                result.append(number)
        except ValueError:
            continue

    return result


APP_NAME = os.getenv("APP_NAME", "Predictor")
APP_ENV = os.getenv("APP_ENV", "development")
APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Africa/Luanda")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{ROOT_DIR / 'predictor.db'}"
)

ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")

API_FOOTBALL_KEY = os.getenv("API_FOOTBALL_KEY", "")
API_FOOTBALL_BASE_URL = os.getenv(
    "API_FOOTBALL_BASE_URL",
    "https://v3.football.api-sports.io"
).rstrip("/")

API_FOOTBALL_LEAGUES = parse_ids(
    os.getenv("API_FOOTBALL_LEAGUES", "39,140,135,78,61")
)

PREFERRED_BOOKMAKER = os.getenv(
    "PREFERRED_BOOKMAKER",
    "PremierBet"
)

ALLOW_MANUAL_ODDS = env_bool("ALLOW_MANUAL_ODDS", True)

MIN_ACCUMULATOR_ODDS = env_float(
    "MIN_ACCUMULATOR_ODDS", 1.40
)

MAX_ACCUMULATOR_ODDS = env_float(
    "MAX_ACCUMULATOR_ODDS", 1.55
)

MIN_LEGS = env_int("MIN_LEGS", 1)
MAX_LEGS = env_int("MAX_LEGS", 3)

MIN_LEG_PROBABILITY = env_float(
    "MIN_LEG_PROBABILITY", 0.65
)

MIN_EXPECTED_VALUE = env_float(
    "MIN_EXPECTED_VALUE", 0.01
)

DAILY_RUN_ENABLED = env_bool("DAILY_RUN_ENABLED", True)
