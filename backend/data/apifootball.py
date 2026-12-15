from datetime import date
import httpx

from backend.config import (
    API_FOOTBALL_BASE_URL,
    API_FOOTBALL_KEY,
)


class APIFootballError(Exception):
    pass


class APIFootball:
    def __init__(self):
        self.base_url = API_FOOTBALL_BASE_URL
        self.api_key = API_FOOTBALL_KEY

    @property
    def configured(self):
        return bool(self.api_key)

    def get(self, endpoint: str, params: dict | None = None):
        if not self.configured:
            raise APIFootballError(
                "API_FOOTBALL_KEY has not been configured."
            )

        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        try:
            response = httpx.get(
                url,
                params=params or {},
                headers={"x-apisports-key": self.api_key},
                timeout=30.0
            )
            response.raise_for_status()
            data = response.json()

        except httpx.HTTPError as exc:
            raise APIFootballError(
                f"API-Football request failed: {exc}"
            ) from exc

        except ValueError as exc:
            raise APIFootballError(
                "API-Football returned invalid JSON."
            ) from exc

        errors = data.get("errors")

        if errors:
            raise APIFootballError(
                f"API-Football reported: {errors}"
            )

        if not isinstance(data.get("response"), list):
            raise APIFootballError(
                "Unexpected API-Football response format."
            )

        return data["response"]

    def fixtures_for_date(self, target_date: date):
        return self.get(
            "fixtures",
            {
                "date": target_date.isoformat(),
                "timezone": "Africa/Luanda",
            }
        )

    def odds_for_date(self, target_date: date):
        return self.get(
            "odds",
            {
                "date": target_date.isoformat(),
                "timezone": "Africa/Luanda",
            }
        )

    def bookmakers(self, search: str = ""):
        params = {}

        if search:
            params["search"] = search

        return self.get("odds/bookmakers", params)

    def status(self):
        if not self.configured:
            raise APIFootballError(
                "API_FOOTBALL_KEY has not been configured."
            )

        url = f"{self.base_url}/status"

        try:
            response = httpx.get(
                url,
                headers={"x-apisports-key": self.api_key},
                timeout=20.0
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPError as exc:
            raise APIFootballError(str(exc)) from exc
