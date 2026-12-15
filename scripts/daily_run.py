import os
import sys
import json
import urllib.request
import urllib.error


API_URL = os.getenv("PREDICTOR_URL", "").rstrip("/")
ADMIN_KEY = os.getenv("PREDICTOR_ADMIN_KEY", "")


def main():
    if not API_URL or not ADMIN_KEY:
        print("Missing PREDICTOR_URL or PREDICTOR_ADMIN_KEY.")
        sys.exit(1)

    url = API_URL + "/api/admin/run-daily"

    request = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "X-Admin-Key": ADMIN_KEY
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=120
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

            print(json.dumps(
                result,
                indent=2,
                ensure_ascii=False
            ))

    except urllib.error.HTTPError as error:
        print("API error:", error.code)
        print(error.read().decode("utf-8"))
        sys.exit(1)

    except Exception as error:
        print("Daily run failed:", str(error))
        sys.exit(1)


if __name__ == "__main__":
    main()
