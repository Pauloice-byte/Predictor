
import os
import httpx


class TimesFMError(Exception):
    pass


def forecast_goal_sequences(series: list[list[float]]) -> list[float]:
    base_url = os.getenv("TIMESFM_API_URL", "").rstrip("/")
    api_key = os.getenv("TIMESFM_API_KEY", "")

    if not base_url or not api_key:
        raise TimesFMError(
            "TimesFM service is not configured."
        )

    try:
        response = httpx.post(
            f"{base_url}/forecast",
            json={"series": series},
            headers={"X-TimesFM-Key": api_key},
            timeout=90.0,
        )
        response.raise_for_status()
        data = response.json()

    except httpx.HTTPError as exc:
        raise TimesFMError(
            f"TimesFM service request failed: {exc}"
        ) from exc

    forecasts = data.get("forecasts")

    if not isinstance(forecasts, list) or len(forecasts) != len(series):
        raise TimesFMError("TimesFM returned an invalid forecast.")

    try:
        values = [float(value) for value in forecasts]
    except (TypeError, ValueError) as exc:
        raise TimesFMError("TimesFM returned invalid values.") from exc

    if any(value < 0 or value > 10 for value in values):
        raise TimesFMError("TimesFM forecast is outside valid goal limits.")

    return values
