import os
import sys
import httpx


def main():
    base_url = os.getenv("PREDICTOR_URL", "").rstrip("/")
    admin_key = os.getenv("PREDICTOR_ADMIN_KEY", "")

    if not base_url:
        print("ERROR: PREDICTOR_URL is missing.")
        return 1

    if not admin_key:
        print("ERROR: PREDICTOR_ADMIN_KEY is missing.")
        return 1

    url = f"{base_url}/api/admin/run-daily"

    try:
        response = httpx.post(
            url,
            headers={
                "X-Admin-Key": admin_key,
                "Content-Type": "application/json",
            },
            timeout=180.0,
        )

        print("HTTP status:", response.status_code)
        print(response.text)

        response.raise_for_status()
        return 0

    except httpx.HTTPError as exc:
        print("Daily run failed:", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
