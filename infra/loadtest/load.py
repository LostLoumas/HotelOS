"""Load test of the public search and booking path. Standard library only.

    python3 infra/loadtest/load.py http://127.0.0.1:8000

It MAKES REAL BOOKINGS: run it against a staging copy, never the live hotel, with the "search",
"booking" and "holds" rate limits raised there.
"""

# ruff: noqa: S310, S311
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000") + "/api/v1/public"
USERS = 20
timings: dict[str, list[float]] = {}
statuses: Counter = Counter()
lock = threading.Lock()


def call(name, path, body=None, headers=None):
    request = urllib.request.Request(
        f"{BASE}/{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status, text = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    except OSError:
        status, text = 0, b""
    with lock:
        timings.setdefault(name, []).append(time.perf_counter() - started)
        statuses[(name, status)] += 1
    try:
        return status, json.loads(text or b"null")
    except ValueError:
        return status, None


def search(check_in, nights=2):
    check_out = check_in + timedelta(days=nights)
    return call("search", f"availability?check_in={check_in}&check_out={check_out}&adults=2")


def book(category, plan, check_in):
    room = {
        "category": category,
        "rate_plan": plan,
        "check_in": str(check_in),
        "check_out": str(check_in + timedelta(days=2)),
        "adults": 2,
    }
    status, quote = call("quote", "quotes", {"rooms": [room]})
    if status != 201:
        return status
    status, hold = call("hold", "holds", {"quote": quote["id"]})
    if status != 201:
        return status
    guest = {
        "full_name": "Load Test",
        "email": f"load-{uuid.uuid4().hex[:8]}@example.test",
        "phone": "+351900000000",
    }
    status, _ = call(
        "book",
        "bookings",
        {
            "hold": hold["token"],
            "quote": quote["id"],
            "guest": guest,
            "payment_method": "at_hotel",
            "locale": "en",
            "accept_terms": True,
        },
        {"Idempotency-Key": str(uuid.uuid4())},
    )
    return status


def main() -> int:
    status, site = call("site", "site")
    if status != 200 or not site["booking_open"]:
        print("Online booking must be open on the target.")
        return 1
    today = date.fromisoformat(site["today"])
    # A fresh window on every run, far enough ahead to be empty on a staging copy.
    race_day = today + timedelta(days=random.randint(200, 300))
    status, found = search(race_day)
    target = next(item for item in found if item["offers"])
    category, plan = target["category"], target["offers"][0]["rate_plan"]

    with ThreadPoolExecutor(USERS) as pool:
        started = time.perf_counter()
        days = [today + timedelta(days=random.randint(5, 150)) for _ in range(600)]
        list(pool.map(search, days))
        print(f"600 searches, {USERS} at a time: {600 / (time.perf_counter() - started):.0f}/s")

        started = time.perf_counter()
        days = [today + timedelta(days=random.randint(5, 150)) for _ in range(200)]
        results = list(pool.map(lambda day: book(category, plan, day), days))
        rate = 200 / (time.perf_counter() - started)
        refused = dict(Counter(r for r in results if r != 201))
        print(f"200 bookings on mixed dates: {rate:.1f}/s, {results.count(201)} confirmed")
        print(f"  not confirmed, by status: {refused or 'none'}")

    # Everybody wants the same two nights at once.
    guests = 60
    with ThreadPoolExecutor(guests) as pool:
        results = list(pool.map(lambda _: book(category, plan, race_day), range(guests)))
    won = results.count(201)
    _, after = search(race_day)
    left = next(item for item in after if item["category"] == category)["left"]
    print(f"{guests} guests racing for the same nights: {won} confirmed, {left} rooms left")

    for name, values in timings.items():
        values.sort()
        print(
            f"{name:8} n={len(values):4}  median {values[len(values) // 2] * 1000:5.0f} ms  "
            f"95% {values[int(len(values) * 0.95) - 1 if len(values) > 1 else 0] * 1000:5.0f} ms"
        )
    broken = {k: n for k, n in statuses.items() if k[1] in (0, 429) or k[1] >= 500}
    print("server errors, timeouts and rate limits:", broken or "none")
    return 1 if broken or left != 0 else 0


if __name__ == "__main__":
    sys.exit(main())
