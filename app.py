#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Manfred bicikli térkép v10 rendszámkereső + gyorsított ikonkezelés

Mobilra optimalizált verzió:
- teljes képernyős térkép
- alul felhúzható mobil panel
- nagy, érintésbarát gombok
- gyors akku-szűrő gombok
- látható térképrészen legjobb e-bike lista
- rendszámkereső részleges és pontos egyezéssel
- klaszterezett, kötegelt és változásalapú ikonfrissítés
- battery_cache.json 10 percenként frissül
- 0.0.0.0 host, hogy telefonról is elérhető legyen ugyanazon a Wi-Fi-n

Indítás:
    pip install flask requests
    python manfred_bike_map_v10_plate_search_fast.py

Megnyitás gépen:
    http://127.0.0.1:5055

Megnyitás telefonon ugyanazon a Wi-Fi-n:
    http://A-GEP-IP-CIME:5055

Fontos:
- NEM hív Rental/StartRental végpontot.
- NEM hív Rental/WaitForOpen végpontot.
- NEM indít bérlést.
- Akkuhoz csak Rental/PrepareRental választ használ:
  {"bicycle": "<rendszám>"}
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import requests
from flask import Flask, jsonify, request, Response

app = Flask(__name__)

APP_DIR = Path(__file__).resolve().parent
BATTERY_CACHE_PATH = APP_DIR / "battery_cache.json"

ROOT = "https://repo.manfred.mobi/odata.svc/('Root')"
VISIBLE_BIKES_URL = f"{ROOT}/Rental/GetVisibleBicycles"
PREPARE_RENTAL_URL = f"{ROOT}/Rental/PrepareRental"

REFRESH_INTERVAL_SECONDS = 10 * 60
PREPARE_DELAY_SECONDS = 0.30
MAX_REFRESH_PLATES = 800

BIKE_TYPES = [
    {"label": "Manfred01", "filter": "GardenBike-Manfred01", "electric": True},
    {"label": "ManfredBoost2", "filter": "GardenBike-ManfredBoost2", "electric": True},
    {"label": "ManfredCore", "filter": "GardenBike-ManfredCore", "electric": False},
    {"label": "ManfredBoost3", "filter": "GardenBike-ManfredBoost3", "electric": True},
    {"label": "ManfredBoost3_1", "filter": "GardenBike-ManfredBoost3_1", "electric": True},
]

TYPE_BY_FILTER = {t["filter"]: t for t in BIKE_TYPES}

PIN_CODE_LABELS = {
    "1": "bérelt / használatban",
    "2": "invisible / nem normál láthatóság",
    "10": "normál Manfred",
    "11": "GardenBike",
    "12": "e-bike",
}

BIKE_ICON_DATA_URIS = {'1': 'data:image/png;base64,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', '2': 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADQAAAA8CAYAAAApK5mGAAAAAXNSR0IArs4c6QAAC99JREFUeAHVWllsFMkZruk5PMYH2ALM5YsrXhDmDoIQY4Q4JNYbEgUSCCT2S5QLlkh5ygu2IiVCAe1uEi3ihWxWSRSBSHbRIg4h4V3MobDImADLjblPY461sT0z3fm+cldT3Z7xgcej3V9qdXd1d9X/1V//WS3EAJBlWT5Pkw9t8mwfA0ZJ7ZxAQK626upqn3ZtERjfsc+W+k4yY9/3hwKi/ySZsRm3FIBz5875du3axbN49OiRr7a2ls3WqlWrOj/qBM73netkAusTcWB7cHU2Vq5c6S8vLw/wwH2Qx+TJk0PqGD9+fBra5LV6PnPmTJ4D/JZ9qH61/lMHRgdCpsjc0aNHhzc1NS3u6Oj4cyQS2WOaZiPea7ZeUXMsFmuIRqOftre3/47vKsAEyL4gMUNNVCpAKaWWQAiCzCgQHuZ7S8349sN79+7NRr8hJWUCU6tAJJv05aWWFsEQCGfbShKxr4aGhm9wkuyl67fHjWc5kweGS8uWyIAQgP2JY4hOXfNr0uqRAj2AETU1NbIjWCff+fPn/Xv27CkqLi4+CEtUGPebjqcievVvwmw+Lcwnp4X1ZaNsI/lCQ4Qvs0gYOPz5K4SRt0Bee8nv96+fO3fuW5DW0jVr1lyHhTTRbCqeurOCvu7A8DkBoUODx61bt6aNGTPmANqHeN+P3a8VkTM18twXChSsEIGSt4V/RHk8Hm7cuXPnB8uWLaufNGlSDG5ASvB1AUkw9CtY0/79+/fHBUMJtB+r6jMQLwUgseDsd7pIDHw8A6glK1asqB87dqwJXui7CCguKCNB/9Lj0zlC+Y3du3cXjx49eqcXTPSL98TLT6b3G4zs69ZHog19sU8PI4Mx9sEdO3aMvXbtmkGerFdhVK8ASanAABjsYPPmzbkTJ0484NWZSEONaD+50dGPZBD7Yp/s28UQQE2ZMuUAeSFPuDfIYzxD0aWhc4n6fLBm1Bs/rNmWYDD4K+EB09FQLQaSQlOrRXDqJlcbnPVfoEu/wdKP0VBYSlSaTrkkZIMRkI4P8Zdx4cKFIi8YLomBBkPiGN7lR15gzhcADFdQl0CY5GohYJhnP6wJ2wPwBwdgQsuc5zAA1JlkLrPuiGY+/Ga9y1AgdPqspKRkCaWEVSRNOZafqZ47ErKtmsHIGJbEuHz58jQdDKnj81+nDIzkCWN1HK1ytZEnSokriAbCTkkcwbiWHBXtxYsXPgSOvsLCwl/qz2jJojc/Eqmm2IPaLlZ08ODBb5FHTr6wLbIiBxAbibatrc2HwwgEAhV6JxHPek4lea1eKBRau2nTplxKifmUTk7oY4cUMnS/e/duGU2l8wy6E7vVs3QCb8Dj50yT1wx/OLuJnst+saQiF96T/XdH7IfvUqdI5G3RokWl69atOwyrJxNL9a6hgaGpFkVFRT6ItMzbYW/ICOV0DgglTlv4H4cBRT48D4yvxBR3tvsR9qTN+2uv+uYE6ZSbm1uBpFFmxXaW7HMAqUVIc8gzRPptV2c3Pxa9IZpahkHttd+VMxos3STBqYNSZrvZ3CDfo8L31sgw0NUJxqEQVljmZvqyU/UAaTEYTeNswIH9Fzo0Rb3USlPt6bAnCgFMcFp13GcE8fLfxX2ymEbuNJEOE64I2fBNGK6SvLy8aEVFRQw6JeM7J3yA/zEIqLm5OXD79u27ug61/iunx8G5vDgo3+OhBqd+tEFiOnGZsb0D0Tl9jEwzetH/oB82O/cMWuGLRo0cOTJy6tQpRg0mIwYHkG0QZH0AbS16Zy0fdp9bUdkZqug6w2AzcrpGpFfUi7YDC116yMiaOqYTl6vXmnkp48fuABs8ZyB4jjAK37lzpwRkeHOLUaNGib5QYFylBEN9oCSj59+V7bRmVkujDF/SvuVWfKYJUpcgGU5WO74NvrERE7NR9JXoZmxw8t7Q4jfnJYpT/8hrrVzMIYCkj6JEmIUGJm2URoGWjPcy7sN1EKDlBKCN/TGEoqEgiOjVD2QfIUg6EXl5II/QH592Lw8pITtoTQhIxEmTFUkdsJdTEAxx2TCi4OyTYelr0BYc95NOxqBnKjUnCNXOPnzdjON9hpju5oMHDxzGKRQejoRozxHDyYcwh2f0j3Vn6CUTjBl55fK67eBCKRHHQNgOM/LFu1IiJLbxGd+J4F1+I8cYvqBbB2tkFLnuOem6enSREJdcOBy2DMOwiN7VWW5iQNQRSoa6JL05ZjJEZymLJR+8GtC2YsoX8R016wF7qXZ0YxT8+d9x3SNPO0JeybMaQkpIvcBcXXYeCFgPHz78RP84YC+LeMTZV4pPKzToe9c7dcSeeS8RDKXCSeK7NMUhfCuXqjYBXjI8RZTHjx8fIa9ZWVmWzbvUJxnL2ZZOxUTW8ePHGwoKCp4pX0QG/VhWiUIgaXIBTPkhswcnLPMqOFYleb3UFY8oQT0n4nKbPXv2EYRoFjcBGLIpa61bCZ/ui1pbW/+Ynp7+C/WcIXxbglkfaAovOewqc8FU/2PcuHE/zcnJiSKyiYnOmp0EpIJTn0ofeAsP3GXZsUN/XrlINbFu563ZXb16dRsyAotbNdR93Uqr4NQx3RAfFc2cM2fOZ4jp6vSOqCfd+aRkE8cKznrH1UaekDqcRqRtMgVXuq/IlbEywMOatLA2TRQkTMzC710DYB0zgk4V0Wl7C491dXU/Q6RtpaWlWcOGDbPIc6KM1TF/tBxKStClba5BYF695aWBII4R9IRCL1++fH/16tWNmOgYwJj0nWp7U5FfXagkj+cbN26Iixcv0ukKgPt8xowZ39ejb7WmzQefioECE7JDJUVMF7Zv31514sSJ1vz8fPPkyZOygO8t3icsNOLSYPUHiheAmIvnzZt3VAdFiiAQZYE+WZUgqTNxJEMwhw4dWl5VVXWN0oHu9K7QqONirYteGMoXmz9/fiO2NpZ7YzwuP+Y9DEL7S5Q6a3BeMByzvr7+R0uXLr0OMCbSBdOux8ldCG+20GV/SHOygokTz6gzxKZPn34aHS8vLS39J0KOAud9KG0YuY0sc6Hg0ddSF4HQ0CTYTnnGiZw1a1YDbgkmRp5wKBXp8k23+0MsPKrUvKWlxWhsbPQfPny4uKysbK8OyvUdK0QAF7v9sQxc4254IUIwhkyVBZNEboDLDFs4b1ZWVl5HuYrOUx2ccFO8DlGfWG9QW/VwuOnIQTK2bt2aD4DvWwNEKHZu4xgYMwNHmHuuautf9JfsFF2C0v43GIQja+/evVMY9VpJIvZ16dKl5UOHDs3ixGGphzmRnl3xfpOsedn/D/jtnyXSKC2cM1Efy0atuQzM/M96TUJsVkcg6C8bRwb7ticuqEkm6dv7rj9GCMyewUGc0S1bthQij7ph9ZH4zb59+0rhKDORsA1in2pbn2NZnT9giIEi7x8kjrQIirNs9ZEQaFIyWQRDqXCi1B8lVgp/kZEDaQYjRFCc5b4Yi+fPn/+BE0Ew9u8x8mcLHUSqADn//ChQnF0yhkdZvTEUiJrPEAzel2AoGU0qrw3ktX8v0/514245r2OouMq6HnzVzxcvXlznDZUU0ccgnFqDGnqMkQgDTTtyNjVnmdpfzDSSUlI/M9HcDgEBZKWVWG/eRoqSQ4niOy61AVf+PpFaegiLMsDkUKTuBZj9EkQWf/eCYRsi+BJ8VjhixIhhBMUlmzJd6Q2RGTAVzszMHI7EawKSw6k4ZiFEWgKvf0mBQW51D5WaeXj2TQAuxacTOAGUbLIA9T+UEJ1VyytXrvjgU9LAWDoYlhbr2LFjLRs2bPgtErP7PNavX79B2P4M76VlZGSEsdsRRgU0oH6S6jcvIgnE2Z0wYULo/v372bBeg3EfxgFcQT/ueRi4Vv/nMLCMYhJ4tGLz9wWs3NOzZ89GkvGvabIkZK1duzbyJQg5VBOWVRPy/ieQ2FNE5U+xvJ7iHdb5nuH+CQA+yc7OfgwwTYgMnsMwRJMBRvIikkiUFDfOEO4HETUY8EeUjlR4GD46UgtgYzTXrKnRXMPEx5IFhpSM35wdshmTeYul5VP8MwV1CUFfw/fU5pT9jfjakObxnV3qr5R5/jrQ/wFQA41vh9Ld9gAAAABJRU5ErkJggg==', '10': 'data:image/png;base64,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', '11': 'data:image/png;base64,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', '12': 'data:image/png;base64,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'}

SESSION = requests.Session()
SESSION.headers.update({
    "Accept": "application/json",
    "Content-Type": "application/json",
    "User-Agent": "ManfredMapViewer/10.0-Mobile",
})

STATE_LOCK = threading.Lock()
REFRESH_THREAD_STARTED = False

REFRESH_STATE: dict[str, Any] = {
    "enabled": True,
    "isRefreshing": False,
    "lastStartedAt": None,
    "lastFinishedAt": None,
    "nextRefreshAt": None,
    "currentPlate": None,
    "total": 0,
    "done": 0,
    "found": 0,
    "errors": [],
    "message": "Még nem futott frissítés.",
}


def now_ts() -> int:
    return int(time.time())


def format_ts(ts: int | float | None) -> str | None:
    if not ts:
        return None
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))


def api_get_json(url: str, *, params: Any | None = None, timeout: int = 25) -> dict[str, Any]:
    r = SESSION.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def api_post_json(url: str, *, json_body: dict[str, Any], timeout: int = 25) -> dict[str, Any]:
    r = SESSION.post(url, json=json_body, timeout=timeout)
    r.raise_for_status()
    return r.json()


def recursive_find_first(obj: Any, wanted_keys: set[str]) -> Any | None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in wanted_keys:
                return value
        for value in obj.values():
            found = recursive_find_first(value, wanted_keys)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = recursive_find_first(item, wanted_keys)
            if found is not None:
                return found
    return None


def normalize_battery_level(value: Any) -> Any:
    if value is None:
        return None
    try:
        return int(float(value))
    except Exception:
        return value


def extract_battery_from_prepare_response(data: dict[str, Any]) -> tuple[Any, Any, str | None]:
    level = recursive_find_first(data, {
        "BatteryLevel", "batteryLevel",
        "BatteryPercent", "batteryPercent",
        "BatteryPercentage", "batteryPercentage",
        "ChargeLevel", "chargeLevel",
    })
    charging = recursive_find_first(data, {"IsCharging", "isCharging"})
    status_code = recursive_find_first(data, {"StatusCode", "statusCode"})
    return normalize_battery_level(level), (bool(charging) if charging is not None else None), status_code


def parse_position_row(row: str, bike_type: dict[str, Any]) -> dict[str, Any] | None:
    parts = [p.strip() for p in row.split(",")]
    if len(parts) < 4:
        return None

    plate, code, lon, lat = parts[:4]

    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except ValueError:
        return None

    return {
        "plate": plate.upper(),
        "code": code,
        "codeLabel": PIN_CODE_LABELS.get(code, f"ismeretlen kód: {code}"),
        "lon": lon_f,
        "lat": lat_f,
        "type": bike_type["label"],
        "typeFilter": bike_type["filter"],
        "electric": bool(bike_type["electric"]),
        "batteryLevel": None,
        "isCharging": None,
        "batterySource": None,
        "prepareStatus": None,
        "prepareError": None,
        "batteryUpdatedAt": None,
    }


def fetch_bikes_for_type(type_filter: str) -> list[dict[str, Any]]:
    bike_type = TYPE_BY_FILTER[type_filter]
    data = api_get_json(VISIBLE_BIKES_URL, params=[("filteredTypes", type_filter)])
    positions = data.get("Result", {}).get("Positions", []) or []

    bikes = []
    for row in positions:
        parsed = parse_position_row(row, bike_type=bike_type)
        if parsed:
            bikes.append(parsed)

    return bikes


def fetch_bikes_precise(selected_filters: list[str] | None = None) -> list[dict[str, Any]]:
    if selected_filters:
        filters = [f for f in selected_filters if f in TYPE_BY_FILTER]
    else:
        filters = [t["filter"] for t in BIKE_TYPES]

    merged: dict[str, dict[str, Any]] = {}
    for type_filter in filters:
        for bike in fetch_bikes_for_type(type_filter):
            merged[bike["plate"]] = bike

    bikes = list(merged.values())
    apply_battery_cache_to_bikes(bikes)
    return bikes


def load_battery_cache() -> dict[str, Any]:
    if not BATTERY_CACHE_PATH.exists():
        return {
            "version": 1,
            "updatedAt": None,
            "updatedAtText": None,
            "refreshIntervalSeconds": REFRESH_INTERVAL_SECONDS,
            "batteries": {},
            "summary": {"total": 0, "found": 0, "errors": 0},
        }

    try:
        with BATTERY_CACHE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if "batteries" not in data or not isinstance(data["batteries"], dict):
            data["batteries"] = {}
        return data
    except Exception:
        return {
            "version": 1,
            "updatedAt": None,
            "updatedAtText": None,
            "refreshIntervalSeconds": REFRESH_INTERVAL_SECONDS,
            "batteries": {},
            "summary": {"total": 0, "found": 0, "errors": 0},
            "loadError": "battery_cache.json nem olvasható vagy hibás JSON.",
        }


def save_battery_cache(cache: dict[str, Any]) -> None:
    tmp_path = BATTERY_CACHE_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, BATTERY_CACHE_PATH)


def apply_battery_cache_to_bikes(bikes: list[dict[str, Any]]) -> None:
    cache = load_battery_cache()
    batteries = cache.get("batteries", {})

    for bike in bikes:
        item = batteries.get(bike["plate"])
        if not item:
            continue

        bike["batteryLevel"] = item.get("batteryLevel")
        bike["isCharging"] = item.get("isCharging")
        bike["batterySource"] = "battery_cache.json"
        bike["prepareStatus"] = item.get("statusCode")
        bike["prepareError"] = item.get("error")
        bike["batteryUpdatedAt"] = item.get("updatedAtText")


def prepare_rental_for_battery(plate: str) -> dict[str, Any]:
    plate = plate.upper().strip()
    time.sleep(PREPARE_DELAY_SECONDS)

    ts = now_ts()
    result = {
        "plate": plate,
        "batteryLevel": None,
        "isCharging": None,
        "ok": False,
        "source": "PrepareRental",
        "statusCode": None,
        "error": None,
        "updatedAt": ts,
        "updatedAtText": format_ts(ts),
    }

    try:
        data = api_post_json(PREPARE_RENTAL_URL, json_body={"bicycle": plate}, timeout=25)
        level, charging, status_code = extract_battery_from_prepare_response(data)

        result["statusCode"] = status_code

        if level is not None:
            result["batteryLevel"] = level
            result["isCharging"] = charging
            result["ok"] = True
        else:
            result["error"] = "A válaszban nincs BatteryLevel mező."

    except requests.HTTPError as exc:
        response_text = ""
        try:
            response_text = exc.response.text[:500] if exc.response is not None else ""
        except Exception:
            pass
        result["error"] = f"HTTP hiba: {exc}; válasz: {response_text}"

    except Exception as exc:
        result["error"] = str(exc)

    return result


def get_all_electric_plates() -> list[str]:
    bikes = fetch_bikes_precise()
    plates = []
    seen = set()

    for bike in bikes:
        if not bike.get("electric"):
            continue
        plate = bike["plate"]
        if plate not in seen:
            seen.add(plate)
            plates.append(plate)

    return plates[:MAX_REFRESH_PLATES]


def refresh_battery_cache_once(reason: str = "scheduled") -> dict[str, Any]:
    started_at = now_ts()

    with STATE_LOCK:
        if REFRESH_STATE["isRefreshing"]:
            return dict(REFRESH_STATE)

        REFRESH_STATE.update({
            "isRefreshing": True,
            "lastStartedAt": started_at,
            "lastStartedAtText": format_ts(started_at),
            "currentPlate": None,
            "total": 0,
            "done": 0,
            "found": 0,
            "errors": [],
            "message": f"Akku cache frissítés indul: {reason}",
        })

    try:
        plates = get_all_electric_plates()
    except Exception as exc:
        finished_at = now_ts()
        with STATE_LOCK:
            REFRESH_STATE.update({
                "isRefreshing": False,
                "lastFinishedAt": finished_at,
                "lastFinishedAtText": format_ts(finished_at),
                "nextRefreshAt": finished_at + REFRESH_INTERVAL_SECONDS,
                "nextRefreshAtText": format_ts(finished_at + REFRESH_INTERVAL_SECONDS),
                "message": f"Nem sikerült lekérni az elektromos biciklik listáját: {exc}",
            })
        return dict(REFRESH_STATE)

    cache = load_battery_cache()
    batteries = cache.get("batteries", {})
    if not isinstance(batteries, dict):
        batteries = {}

    total = len(plates)

    with STATE_LOCK:
        REFRESH_STATE.update({
            "total": total,
            "done": 0,
            "found": 0,
            "message": f"Akku cache frissítés fut: {total} elektromos bicikli.",
        })

    found = 0
    errors: list[dict[str, Any]] = []

    for idx, plate in enumerate(plates, start=1):
        with STATE_LOCK:
            REFRESH_STATE["currentPlate"] = plate

        result = prepare_rental_for_battery(plate)
        batteries[plate] = result

        if result.get("batteryLevel") is not None:
            found += 1
        else:
            errors.append({
                "plate": plate,
                "statusCode": result.get("statusCode"),
                "error": result.get("error"),
            })

        if idx % 10 == 0:
            partial = {
                "version": 1,
                "updatedAt": now_ts(),
                "updatedAtText": format_ts(now_ts()),
                "refreshIntervalSeconds": REFRESH_INTERVAL_SECONDS,
                "batteries": batteries,
                "summary": {
                    "total": total,
                    "done": idx,
                    "found": found,
                    "errors": len(errors),
                    "partial": True,
                },
            }
            save_battery_cache(partial)

        with STATE_LOCK:
            REFRESH_STATE.update({
                "done": idx,
                "found": found,
                "errors": errors[-20:],
                "message": f"Akku cache frissítés fut: {idx}/{total}, talált: {found}.",
            })

    finished_at = now_ts()
    next_refresh_at = finished_at + REFRESH_INTERVAL_SECONDS

    final_cache = {
        "version": 1,
        "updatedAt": finished_at,
        "updatedAtText": format_ts(finished_at),
        "refreshIntervalSeconds": REFRESH_INTERVAL_SECONDS,
        "batteries": batteries,
        "summary": {
            "total": total,
            "done": total,
            "found": found,
            "errors": len(errors),
            "partial": False,
        },
    }
    save_battery_cache(final_cache)

    with STATE_LOCK:
        REFRESH_STATE.update({
            "isRefreshing": False,
            "lastFinishedAt": finished_at,
            "lastFinishedAtText": format_ts(finished_at),
            "nextRefreshAt": next_refresh_at,
            "nextRefreshAtText": format_ts(next_refresh_at),
            "currentPlate": None,
            "total": total,
            "done": total,
            "found": found,
            "errors": errors[-20:],
            "message": f"Akku cache frissítve: {found}/{total} biciklinél van BatteryLevel.",
        })

    return dict(REFRESH_STATE)


def battery_refresh_loop() -> None:
    while True:
        try:
            cache = load_battery_cache()
            updated_at = cache.get("updatedAt")
            current = now_ts()

            if updated_at:
                try:
                    age = current - int(float(updated_at))
                except Exception:
                    age = REFRESH_INTERVAL_SECONDS + 1
            else:
                age = REFRESH_INTERVAL_SECONDS + 1

            if age < REFRESH_INTERVAL_SECONDS:
                wait_seconds = max(5, REFRESH_INTERVAL_SECONDS - age)
                next_at = current + wait_seconds
                with STATE_LOCK:
                    REFRESH_STATE.update({
                        "isRefreshing": False,
                        "lastFinishedAt": updated_at,
                        "lastFinishedAtText": format_ts(updated_at),
                        "nextRefreshAt": next_at,
                        "nextRefreshAtText": format_ts(next_at),
                        "total": cache.get("summary", {}).get("total", 0),
                        "done": cache.get("summary", {}).get("done", 0),
                        "found": cache.get("summary", {}).get("found", 0),
                        "message": f"Akku cache még friss, következő frissítés {int(wait_seconds)} mp múlva.",
                    })
                time.sleep(wait_seconds)
                continue

            refresh_battery_cache_once(reason="automatic")

        except Exception as exc:
            finished_at = now_ts()
            with STATE_LOCK:
                REFRESH_STATE.update({
                    "isRefreshing": False,
                    "lastFinishedAt": finished_at,
                    "lastFinishedAtText": format_ts(finished_at),
                    "nextRefreshAt": finished_at + REFRESH_INTERVAL_SECONDS,
                    "nextRefreshAtText": format_ts(finished_at + REFRESH_INTERVAL_SECONDS),
                    "message": f"Háttérfrissítő hiba: {exc}",
                })

        time.sleep(REFRESH_INTERVAL_SECONDS)


def ensure_refresh_thread() -> None:
    global REFRESH_THREAD_STARTED
    with STATE_LOCK:
        if REFRESH_THREAD_STARTED:
            return
        REFRESH_THREAD_STARTED = True
        REFRESH_STATE["message"] = "Háttérfrissítő elindítva."

    thread = threading.Thread(target=battery_refresh_loop, daemon=True)
    thread.start()


@app.before_request
def before_request_start_thread() -> None:
    ensure_refresh_thread()


@app.get("/api/types")
def api_types() -> Response:
    return jsonify({"types": BIKE_TYPES, "pinCodes": PIN_CODE_LABELS})


@app.get("/api/icons")
def api_icons() -> Response:
    return jsonify({"ok": True, "icons": BIKE_ICON_DATA_URIS})


@app.get("/api/bikes")
def api_bikes() -> Response:
    selected_filters = request.args.getlist("types")
    try:
        bikes = fetch_bikes_precise(selected_filters)
        return jsonify({
            "ok": True,
            "count": len(bikes),
            "bikes": bikes,
            "preciseTypes": True,
            "message": "A biciklik az 5 típusos filteredTypes API-ból lettek lekérve, akku battery_cache.json-ból."
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502


@app.get("/api/battery/cache")
def api_battery_cache() -> Response:
    ensure_refresh_thread()
    cache = load_battery_cache()
    with STATE_LOCK:
        state = dict(REFRESH_STATE)
    return jsonify({"ok": True, "cache": cache, "state": state})




@app.get("/")
def index() -> Response:
    return Response(INDEX_HTML, mimetype="text/html")


INDEX_HTML = r"""
<!doctype html>
<html lang="hu">
<head>
  <meta charset="utf-8">
  <title>Manfred bicikli térkép v10 rendszámkereső + gyorsított ikonkezelés</title>
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1">

  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
  <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css"/>
  <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css"/>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>

  <style>
    :root {
      --panel-bg: rgba(255,255,255,.98);
      --text: #111827;
      --muted: #6b7280;
      --line: #e5e7eb;
      --blue: #2563eb;
      --green: #16a34a;
      --orange: #d97706;
      --red: #dc2626;
      --gray: #6b7280;
      --purple: #7c3aed;
    }

    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }

    html, body {
      height: 100%;
      width: 100%;
      margin: 0;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--text);
      overscroll-behavior: none;
      touch-action: manipulation;
    }

    #map {
      position: fixed;
      inset: 0;
      height: 100dvh;
      width: 100vw;
      z-index: 1;
    }

    .leaflet-control-zoom {
      display: none;
    }

    .leaflet-popup-content {
      margin: 12px;
      font-size: 15px;
      line-height: 1.35;
      min-width: 220px;
    }

    .popup-title {
      font-weight: 800;
      font-size: 18px;
      margin-bottom: 4px;
    }

    .bikeIconWrap {
      position: relative;
      width: 58px;
      height: 74px;
      display: flex;
      align-items: flex-end;
      justify-content: center;
    }

    .bikeIconWrap img {
      width: 42px;
      height: 50px;
      display: block;
      object-fit: contain;
    }

    .leaflet-marker-icon,
    .leaflet-marker-shadow {
      will-change: transform;
    }

    .batteryBubble {
      position: absolute;
      left: 50%;
      transform: translateX(-50%);
      top: 6px;
      min-width: 42px;
      height: 24px;
      padding: 0 8px;
      border-radius: 9999px;
      color: white;
      font-weight: 900;
      font-size: 12px;
      line-height: 24px;
      text-align: center;
      letter-spacing: -0.1px;
      box-shadow: 0 2px 7px rgba(0,0,0,.25);
      border: 1.5px solid rgba(255,255,255,.95);
      white-space: nowrap;
    }

    .topBar {
      position: fixed;
      top: calc(env(safe-area-inset-top) + 8px);
      left: 8px;
      right: 8px;
      z-index: 1000;
      display: flex;
      gap: 8px;
      align-items: center;
      pointer-events: none;
    }

    .brandPill {
      pointer-events: auto;
      background: var(--panel-bg);
      border-radius: 999px;
      box-shadow: 0 4px 16px rgba(0,0,0,.18);
      padding: 9px 12px;
      font-weight: 800;
      font-size: 15px;
      max-width: calc(100vw - 110px);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .floatingActions {
      margin-left: auto;
      display: flex;
      gap: 8px;
      pointer-events: auto;
    }

    .fab {
      width: 46px;
      height: 46px;
      border-radius: 999px;
      border: 0;
      background: var(--panel-bg);
      box-shadow: 0 4px 16px rgba(0,0,0,.20);
      font-size: 20px;
      display: grid;
      place-items: center;
      cursor: pointer;
      color: var(--text);
    }

    .sheet {
      position: fixed;
      left: 0;
      right: 0;
      bottom: 0;
      z-index: 1001;
      background: var(--panel-bg);
      border-radius: 20px 20px 0 0;
      box-shadow: 0 -6px 26px rgba(0,0,0,.25);
      transform: translateY(calc(100% - 118px - env(safe-area-inset-bottom)));
      transition: transform .22s ease;
      max-height: calc(88dvh - env(safe-area-inset-top));
      display: flex;
      flex-direction: column;
      padding-bottom: env(safe-area-inset-bottom);
    }

    .sheet.open {
      transform: translateY(0);
    }

    .sheetHandleArea {
      padding: 8px 12px 4px;
      cursor: grab;
      touch-action: none;
    }

    .sheetHandle {
      width: 46px;
      height: 5px;
      background: #d1d5db;
      border-radius: 999px;
      margin: 0 auto 8px;
    }

    .sheetHeader {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 0 14px 10px;
      border-bottom: 1px solid var(--line);
    }

    .sheetTitle {
      min-width: 0;
    }

    .sheetTitle b {
      display: block;
      font-size: 16px;
      line-height: 1.15;
    }

    .sheetTitle span {
      display: block;
      color: var(--muted);
      font-size: 12px;
      margin-top: 2px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .sheetBody {
      overflow: auto;
      padding: 12px 14px 14px;
      -webkit-overflow-scrolling: touch;
    }

    .section {
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 10px;
      margin-bottom: 10px;
      background: #fff;
    }

    .sectionTitle {
      font-weight: 800;
      margin-bottom: 8px;
      font-size: 14px;
    }

    .buttonRow {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }

    button.action {
      border: 0;
      min-height: 44px;
      border-radius: 12px;
      padding: 10px 12px;
      background: #111827;
      color: white;
      font-weight: 700;
      font-size: 14px;
      cursor: pointer;
      flex: 1 1 auto;
    }

    button.secondary { background: #4b5563; }
    button.warn { background: #b45309; }
    button.blue { background: var(--blue); }
    button.green { background: var(--green); }

    .chipGrid {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }

    .chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      min-height: 40px;
      border-radius: 999px;
      padding: 8px 10px;
      background: #f3f4f6;
      border: 1px solid var(--line);
      font-size: 13px;
      font-weight: 700;
      user-select: none;
    }

    .chip input {
      width: 18px;
      height: 18px;
    }

    .batteryQuick {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      margin-top: 8px;
    }

    .batteryQuick button {
      border: 1px solid var(--line);
      border-radius: 12px;
      min-height: 42px;
      background: #f9fafb;
      font-weight: 800;
      font-size: 14px;
      color: var(--text);
    }

    .batteryQuick button.active {
      background: #111827;
      color: #fff;
      border-color: #111827;
    }

    input[type="range"] {
      width: 100%;
      accent-color: var(--green);
    }

    progress {
      width: 100%;
      height: 16px;
      border-radius: 999px;
      overflow: hidden;
    }

    .statGrid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
    }

    .statBox {
      background: #f3f4f6;
      border-radius: 12px;
      padding: 9px;
    }

    .statBox strong {
      display: block;
      font-size: 20px;
    }

    .statBox span {
      color: var(--muted);
      font-size: 12px;
    }

    .small {
      color: var(--muted);
      font-size: 12px;
      line-height: 1.35;
    }

    .plateSearchRow {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 8px;
    }

    .plateSearchInput {
      width: 100%;
      min-width: 0;
      min-height: 44px;
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 10px 12px;
      font: inherit;
      font-size: 16px;
      font-weight: 750;
      text-transform: uppercase;
      background: #fff;
      color: var(--text);
      outline: none;
    }

    .plateSearchInput:focus {
      border-color: var(--blue);
      box-shadow: 0 0 0 3px rgba(37,99,235,.13);
    }

    .searchResults {
      display: grid;
      gap: 6px;
      margin-top: 8px;
    }

    .searchResultButton {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 11px;
      padding: 9px 10px;
      background: #f9fafb;
      color: var(--text);
      text-align: left;
      cursor: pointer;
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 8px;
      align-items: center;
    }

    .searchResultButton b {
      font-size: 15px;
    }

    .searchResultButton span {
      color: var(--muted);
      font-size: 12px;
    }

    .topList {
      display: grid;
      gap: 7px;
    }

    .bikeItem {
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 9px 10px;
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 8px;
      align-items: center;
      background: #fff;
    }

    .bikeItem b {
      font-size: 16px;
    }

    .bikeItem small {
      display: block;
      color: var(--muted);
      margin-top: 2px;
      font-size: 12px;
    }

    .batteryBadge {
      min-width: 54px;
      height: 34px;
      border-radius: 9999px;
      display: grid;
      place-items: center;
      color: white;
      font-weight: 900;
      font-size: 16px;
      padding: 0 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,.18);
    }

    .legend {
      display: grid;
      gap: 4px;
    }

    .legendLine {
      display: flex;
      align-items: center;
      gap: 7px;
      font-size: 12px;
      color: var(--muted);
    }

    .legendDot {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      flex: 0 0 auto;
    }

    .desktopPanel {
      display: none;
    }

    @media (min-width: 760px) {
      .sheet {
        left: 12px;
        right: auto;
        bottom: 12px;
        width: 410px;
        border-radius: 20px;
        max-height: calc(100vh - 24px);
        transform: translateY(0);
        padding-bottom: 0;
      }

      .sheetHandleArea {
        display: none;
      }

      .sheetHeader {
        padding-top: 12px;
        border-radius: 20px 20px 0 0;
      }

      .leaflet-control-zoom {
        display: block;
      }
    }
  </style>
</head>
<body>
<div id="map"></div>

<div class="topBar">
  <div class="brandPill" id="brandPill">Manfred térkép</div>
  <div class="floatingActions">
    <button class="fab" onclick="locateMe()" title="Saját helyzet">⌖</button>
    <button class="fab" onclick="loadBikes()" title="Frissítés">↻</button>
    <button class="fab" onclick="toggleSheet()" title="Panel">☰</button>
  </div>
</div>

<div class="sheet" id="sheet">
  <div class="sheetHandleArea" id="sheetHandleArea" onclick="toggleSheet()">
    <div class="sheetHandle"></div>
  </div>

  <div class="sheetHeader">
    <div class="sheetTitle">
      <b>Manfred biciklik</b>
      <span id="sheetSubtitle">Betöltés...</span>
    </div>
    <button class="action blue" style="flex:0 0 auto; min-height:40px;" onclick="toggleSheet()">Panel</button>
  </div>

  <div class="sheetBody">
    <div class="section">
      <div class="sectionTitle">Rendszám keresése</div>
      <div class="plateSearchRow">
        <input
          id="plateSearch"
          class="plateSearchInput"
          type="search"
          inputmode="search"
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          placeholder="Pl. ABC-123"
          oninput="updatePlateSearchResults()"
          onkeydown="handlePlateSearchKey(event)"
        >
        <button class="action blue" style="flex:0 0 auto;" onclick="searchPlate()">Keresés</button>
      </div>
      <div class="small" id="plateSearchStatus" style="margin-top:7px;">Írj be legalább egy karaktert.</div>
      <div class="searchResults" id="plateSearchResults"></div>
    </div>

    <div class="section">
      <div class="sectionTitle">Frissítés</div>
      <div class="buttonRow">
        <button class="action secondary" onclick="loadBikes()">Biciklik frissítése</button>
      </div>
      <progress id="batteryProgress" value="0" max="100"></progress>
      <div class="small" id="cacheLine">Akku cache: -</div>
    </div>

    <div class="section">
      <div class="sectionTitle">Akku szűrő</div>
      <div class="batteryQuick">
        <button onclick="setMinBattery(0)" id="q0" class="active">0%+</button>
        <button onclick="setMinBattery(30)" id="q30">30%+</button>
        <button onclick="setMinBattery(50)" id="q50">50%+</button>
        <button onclick="setMinBattery(70)" id="q70">70%+</button>
      </div>

      <label class="small" style="display:block; margin-top:10px;">
        Minimum akku: <b><span id="minBatteryLabel">0</span>%</b>
        <input id="minBattery" type="range" min="0" max="100" value="0" oninput="applyBatteryFilter()">
      </label>

      <label class="chip" style="margin-top:8px;">
        <input id="hideUnknownBattery" type="checkbox" onchange="applyBatteryFilter()">
        Ismeretlen akkus e-bike elrejtése
      </label>
    </div>

    <div class="section">
      <div class="sectionTitle">Típusok</div>
      <div class="chipGrid" id="typeFilters"></div>
      <div class="buttonRow" style="margin-top:8px;">
        <button class="action secondary" onclick="clearFilters()">Minden típus</button>
      </div>
    </div>

    <div class="section">
      <div class="sectionTitle">Állapot</div>
      <div class="statGrid" id="statsGrid">
        <div class="statBox"><strong>-</strong><span>Összes</span></div>
        <div class="statBox"><strong>-</strong><span>Akkuval</span></div>
      </div>
    </div>

    <div class="section">
      <div class="sectionTitle">Legjobb látható e-bike-ok</div>
      <div class="topList" id="topBikes">Még nincs adat.</div>
    </div>


    <div class="section">
      <div class="sectionTitle">Színek</div>
      <div class="legend">
        <div class="legendLine"><span class="legendDot" style="background:#16a34a"></span>akku ≥ 50%</div>
        <div class="legendLine"><span class="legendDot" style="background:#d97706"></span>akku 20–49%</div>
        <div class="legendLine"><span class="legendDot" style="background:#dc2626"></span>akku 0–19%</div>
        <div class="legendLine"><span class="legendDot" style="background:#2563eb"></span>ManfredCore / nem elektromos</div>
        <div class="legendLine"><span class="legendDot" style="background:#6b7280"></span>akku nincs cache-ben</div>
      </div>
    </div>
  </div>
</div>

<script>
const map = L.map("map", {
  zoomControl: true,
  preferCanvas: true,
  tap: true
}).setView([47.4979, 19.0402], 12);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 20,
  updateWhenIdle: true,
  keepBuffer: 2,
  attribution: "&copy; OpenStreetMap"
}).addTo(map);

let bikeLayer = L.markerClusterGroup({
  chunkedLoading: true,
  chunkInterval: 45,
  chunkDelay: 18,
  removeOutsideVisibleBounds: true,
  maxClusterRadius: 56,
  disableClusteringAtZoom: 19,
  showCoverageOnHover: false,
  animate: false,
  animateAddingMarkers: false,
  spiderfyOnMaxZoom: true
}).addTo(map);
let userLayer = L.layerGroup().addTo(map);
let searchLayer = L.layerGroup().addTo(map);
let allBikes = [];
let bikesByPlate = new Map();
let batteryCache = {};
let bikeIcons = {};
let markersByPlate = new Map();
let markerRenderSignatures = new Map();
let markerPopupSignatures = new Map();
let cachePollTimer = null;
let drawTimer = null;
let sheetOpen = false;

const typeColors = {
  "ManfredCore": "#2563eb",
  "Manfred01": "#6b7280",
  "ManfredBoost2": "#6b7280",
  "ManfredBoost3": "#6b7280",
  "ManfredBoost3_1": "#6b7280"
};

function batteryColor(level) {
  if (level === null || level === undefined) return null;
  if (Number(level) < 20) return "#dc2626";
  if (Number(level) < 50) return "#d97706";
  return "#16a34a";
}

function colorForBike(bike) {
  return batteryColor(bike.batteryLevel) || typeColors[bike.type] || "#111827";
}


function iconCodeForBike(bike) {
  return bike.code && bikeIcons[bike.code] ? bike.code : (bike.electric ? "12" : "10");
}

function makeBikeIcon(bike) {
  const code = iconCodeForBike(bike);
  const imgSrc = bikeIcons[code] || bikeIcons["12"];
  const hasBattery = bike.electric && bike.batteryLevel !== null && bike.batteryLevel !== undefined;
  const roundedBattery = hasBattery ? Math.round(Number(bike.batteryLevel)) : null;
  const batteryHtml = hasBattery
    ? `<div class="batteryBubble" style="background:${batteryColor(roundedBattery)}">${roundedBattery}%</div>`
    : "";

  return L.divIcon({
    className: "",
    html: `<div class="bikeIconWrap">${batteryHtml}<img src="${imgSrc}" alt=""></div>`,
    iconSize: [58, 74],
    iconAnchor: [29, 72],
    popupAnchor: [0, -66]
  });
}

async function loadIcons() {
  const res = await fetch("/api/icons");
  const data = await res.json();
  if (data.ok) bikeIcons = data.icons || {};
}

function toggleSheet(force) {
  const sheet = document.getElementById("sheet");
  sheetOpen = force === undefined ? !sheetOpen : !!force;
  sheet.classList.toggle("open", sheetOpen);
  setTimeout(() => map.invalidateSize(), 250);
}

function setMinBattery(value) {
  document.getElementById("minBattery").value = value;
  applyBatteryFilter();

  for (const v of [0, 30, 50, 70]) {
    document.getElementById("q" + v).classList.toggle("active", v === value);
  }
}

async function initTypes() {
  const res = await fetch("/api/types");
  const data = await res.json();

  const container = document.getElementById("typeFilters");
  container.innerHTML = "";

  for (const t of data.types) {
    const wrapper = document.createElement("label");
    wrapper.className = "chip";
    wrapper.innerHTML = `
      <input type="checkbox" class="typeCheck" value="${t.filter}" onchange="scheduleDrawBikes()">
      ${t.label.replace("Manfred", "") || t.label}${t.electric ? " ⚡" : ""}
    `;
    container.appendChild(wrapper);
  }
}

function selectedTypes() {
  return [...document.querySelectorAll(".typeCheck:checked")].map(x => x.value);
}

function scheduleDrawBikes(delay = 55) {
  if (drawTimer !== null) clearTimeout(drawTimer);
  drawTimer = setTimeout(() => {
    drawTimer = null;
    drawBikes();
  }, delay);
}

function canonicalPlate(value) {
  return String(value || "")
    .toLocaleUpperCase("hu-HU")
    .replace(/[\s-]+/g, "")
    .trim();
}

function sortedPlateMatches(query, limit = 12) {
  const wanted = canonicalPlate(query);
  if (!wanted) return [];

  return allBikes
    .map(bike => {
      const plate = canonicalPlate(bike.plate);
      let rank = 99;
      if (plate === wanted) rank = 0;
      else if (plate.startsWith(wanted)) rank = 1;
      else if (plate.includes(wanted)) rank = 2;
      return { bike, rank };
    })
    .filter(item => item.rank < 99)
    .sort((a, b) => a.rank - b.rank || a.bike.plate.localeCompare(b.bike.plate, "hu"))
    .slice(0, limit)
    .map(item => item.bike);
}

function updatePlateSearchResults() {
  const input = document.getElementById("plateSearch");
  const status = document.getElementById("plateSearchStatus");
  const results = document.getElementById("plateSearchResults");
  const query = input.value.trim();
  results.replaceChildren();

  if (!query) {
    status.innerText = "Írj be legalább egy karaktert.";
    return;
  }

  const matches = sortedPlateMatches(query);
  status.innerText = matches.length
    ? `${matches.length}${matches.length === 12 ? "+" : ""} találat`
    : "Nincs ilyen rendszám a most lekért biciklik között.";

  for (const bike of matches.slice(0, 8)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "searchResultButton";

    const left = document.createElement("div");
    const plate = document.createElement("b");
    plate.textContent = bike.plate;
    const meta = document.createElement("span");
    const battery = bike.batteryLevel === null || bike.batteryLevel === undefined
      ? "akku: -"
      : `akku: ${Math.round(Number(bike.batteryLevel))}%`;
    meta.textContent = `${bike.type} · ${battery}`;
    left.append(plate, meta);

    const arrow = document.createElement("b");
    arrow.textContent = "›";
    button.append(left, arrow);
    button.addEventListener("click", () => focusBike(bike.plate));
    results.appendChild(button);
  }
}

function handlePlateSearchKey(event) {
  if (event.key === "Enter") {
    event.preventDefault();
    searchPlate();
  }
}

function searchPlate() {
  const input = document.getElementById("plateSearch");
  const status = document.getElementById("plateSearchStatus");
  const matches = sortedPlateMatches(input.value, 50);
  if (!matches.length) {
    status.innerText = "Nincs ilyen rendszám a most lekért biciklik között.";
    return;
  }

  const wanted = canonicalPlate(input.value);
  const exact = matches.find(bike => canonicalPlate(bike.plate) === wanted);
  focusBike((exact || matches[0]).plate);
}

function clearFilters() {
  document.querySelectorAll(".typeCheck").forEach(x => x.checked = false);
  document.getElementById("minBattery").value = 0;
  document.getElementById("minBatteryLabel").innerText = "0";
  document.getElementById("hideUnknownBattery").checked = false;
  for (const v of [0, 30, 50, 70]) {
    document.getElementById("q" + v).classList.toggle("active", v === 0);
  }
  scheduleDrawBikes(0);
}

function applyCacheToLoadedBikes() {
  for (const bike of allBikes) {
    const item = batteryCache[bike.plate];
    if (!item) continue;

    bike.batteryLevel = item.batteryLevel;
    bike.isCharging = item.isCharging;
    bike.batterySource = "battery_cache.json";
    bike.prepareStatus = item.statusCode || null;
    bike.prepareError = item.error || null;
    bike.batteryUpdatedAt = item.updatedAtText || null;
  }
}

function popupForBike(bike) {
  const battery = bike.batteryLevel === null || bike.batteryLevel === undefined
    ? (bike.electric ? "nincs adat / még nincs cache-ben" : "nem elektromos")
    : Math.round(Number(bike.batteryLevel)) + "%";

  const charging = bike.isCharging === null || bike.isCharging === undefined
    ? ""
    : `<br>Töltés: ${bike.isCharging ? "igen" : "nem"}`;

  const updated = bike.batteryUpdatedAt ? `<br>Akku frissítve: ${bike.batteryUpdatedAt}` : "";
  const prep = bike.prepareStatus ? `<br>Prepare státusz: ${bike.prepareStatus}` : "";
  const err = bike.prepareError ? `<br>Hiba: ${bike.prepareError}` : "";

  return `
    <div class="popup-title">${bike.plate}</div>
    Típus: ${bike.type} ${bike.electric ? "⚡" : ""}<br>
    Pin-kód: ${bike.code} – ${bike.codeLabel}<br>
    Akku: ${battery}${charging}${updated}${prep}${err}<br>
    Koordináta: ${bike.lat.toFixed(6)}, ${bike.lon.toFixed(6)}
  `;
}

function markerRenderSignature(bike) {
  const battery = bike.batteryLevel === null || bike.batteryLevel === undefined
    ? "-"
    : Math.round(Number(bike.batteryLevel));
  return `${bike.lat}|${bike.lon}|${iconCodeForBike(bike)}|${battery}`;
}

function markerPopupSignature(bike) {
  return [
    bike.type,
    bike.code,
    bike.codeLabel,
    bike.batteryLevel,
    bike.isCharging,
    bike.batteryUpdatedAt,
    bike.prepareStatus,
    bike.prepareError,
    bike.lat,
    bike.lon
  ].join("|");
}

function drawBikes() {
  const minBattery = Number(document.getElementById("minBattery").value);
  const hideUnknown = document.getElementById("hideUnknownBattery").checked;
  const selectedTypeSet = new Set(selectedTypes());
  const batteryFilterActive = minBattery > 0;
  const visiblePlates = new Set();
  const markersToAdd = [];
  const markersToRemove = [];

  let selectedTotal = 0;
  let shown = 0;
  let electric = 0;
  let knownBattery = 0;

  for (const bike of allBikes) {
    if (selectedTypeSet.size && !selectedTypeSet.has(bike.typeFilter)) continue;
    selectedTotal++;

    if (bike.electric) {
      electric++;
      if (bike.batteryLevel !== null && bike.batteryLevel !== undefined) {
        knownBattery++;
        if (Number(bike.batteryLevel) < minBattery) continue;
      } else if (hideUnknown || batteryFilterActive) {
        continue;
      }
    } else if (batteryFilterActive) {
      continue;
    }

    visiblePlates.add(bike.plate);
    shown++;

    const renderSignature = markerRenderSignature(bike);
    const popupSignature = markerPopupSignature(bike);
    let marker = markersByPlate.get(bike.plate);

    if (!marker) {
      marker = L.marker([bike.lat, bike.lon], {
        icon: makeBikeIcon(bike),
        keyboard: false,
        riseOnHover: false
      });
      marker.bindPopup(popupForBike(bike), { maxWidth: 290 });
      markersByPlate.set(bike.plate, marker);
      markerRenderSignatures.set(bike.plate, renderSignature);
      markerPopupSignatures.set(bike.plate, popupSignature);
      markersToAdd.push(marker);
      continue;
    }

    if (markerRenderSignatures.get(bike.plate) !== renderSignature) {
      const current = marker.getLatLng();
      if (current.lat !== bike.lat || current.lng !== bike.lon) {
        marker.setLatLng([bike.lat, bike.lon]);
      }
      marker.setIcon(makeBikeIcon(bike));
      markerRenderSignatures.set(bike.plate, renderSignature);
    }

    if (markerPopupSignatures.get(bike.plate) !== popupSignature) {
      marker.setPopupContent(popupForBike(bike));
      markerPopupSignatures.set(bike.plate, popupSignature);
    }
  }

  for (const [plate, marker] of markersByPlate) {
    if (visiblePlates.has(plate)) continue;
    markersToRemove.push(marker);
    markersByPlate.delete(plate);
    markerRenderSignatures.delete(plate);
    markerPopupSignatures.delete(plate);
  }

  if (markersToRemove.length) bikeLayer.removeLayers(markersToRemove);
  if (markersToAdd.length) bikeLayer.addLayers(markersToAdd);

  document.getElementById("statsGrid").innerHTML = `
    <div class="statBox"><strong>${selectedTotal}</strong><span>Összes</span></div>
    <div class="statBox"><strong>${knownBattery}</strong><span>Akkuval</span></div>
    <div class="statBox"><strong>${electric}</strong><span>Elektromos</span></div>
    <div class="statBox"><strong>${shown}</strong><span>Megjelenítve</span></div>
  `;

  document.getElementById("sheetSubtitle").innerText =
    `${shown} látható szűrő után · ${knownBattery}/${electric} e-bike akkuval`;

  document.getElementById("brandPill").innerText =
    `⚡ ${knownBattery}/${electric} akku · ${shown} db`;

  updateTopVisibleBikes();
  updatePlateSearchResults();
}

function updateTopVisibleBikes() {
  const bounds = map.getBounds();
  const minBattery = Number(document.getElementById("minBattery").value);
  const selectedTypeSet = new Set(selectedTypes());

  const bikes = allBikes
    .filter(b => !selectedTypeSet.size || selectedTypeSet.has(b.typeFilter))
    .filter(b => b.electric)
    .filter(b => bounds.contains([b.lat, b.lon]))
    .filter(b => b.batteryLevel !== null && b.batteryLevel !== undefined)
    .filter(b => Number(b.batteryLevel) >= minBattery)
    .sort((a, b) => Number(b.batteryLevel) - Number(a.batteryLevel))
    .slice(0, 8);

  const container = document.getElementById("topBikes");

  if (!bikes.length) {
    container.innerHTML = `<div class="small">Nincs akkuadatos e-bike a látható térképrészen.</div>`;
    return;
  }

  container.innerHTML = bikes.map(b => {
    const rounded = Math.round(Number(b.batteryLevel));
    const color = batteryColor(rounded);
    return `
      <div class="bikeItem" onclick="focusBike('${b.plate}')">
        <div>
          <b>${b.plate}</b>
          <small>${b.type} · ${b.lat.toFixed(5)}, ${b.lon.toFixed(5)}</small>
        </div>
        <div class="batteryBadge" style="background:${color}">${rounded}%</div>
      </div>
    `;
  }).join("");
}

function focusBike(plate) {
  const bike = bikesByPlate.get(plate);
  if (!bike) return;

  document.getElementById("plateSearch").value = plate;
  document.getElementById("plateSearchStatus").innerText = `${plate} megjelenítve a térképen.`;
  document.getElementById("plateSearchResults").replaceChildren();
  toggleSheet(false);
  searchLayer.clearLayers();

  const marker = markersByPlate.get(plate);
  if (marker) {
    map.setView([bike.lat, bike.lon], Math.max(map.getZoom(), 17), { animate: false });
    bikeLayer.zoomToShowLayer(marker, () => {
      window.setTimeout(() => marker.openPopup(), 60);
    });
    return;
  }

  // Ha egy aktív szűrő elrejti, külön kiemelt markerrel akkor is megmutatjuk.
  const searchMarker = L.marker([bike.lat, bike.lon], {
    icon: makeBikeIcon(bike),
    keyboard: false,
    riseOnHover: false,
    zIndexOffset: 2000
  });
  searchMarker.bindPopup(popupForBike(bike), { maxWidth: 290 });
  searchMarker.addTo(searchLayer);
  map.setView([bike.lat, bike.lon], 19, { animate: false });
  window.setTimeout(() => searchMarker.openPopup(), 60);
}

async function loadBikes() {
  document.getElementById("sheetSubtitle").innerText = "Biciklik betöltése...";

  const res = await fetch("/api/bikes");
  const data = await res.json();

  if (!data.ok) {
    document.getElementById("cacheLine").innerText = "Bicikli hiba: " + data.error;
    return;
  }

  allBikes = data.bikes || [];
  bikesByPlate = new Map(allBikes.map(bike => [bike.plate, bike]));
  searchLayer.clearLayers();
  applyCacheToLoadedBikes();
  drawBikes();
}

async function loadBatteryCache() {
  const res = await fetch("/api/battery/cache");
  const data = await res.json();

  if (!data.ok) {
    document.getElementById("cacheLine").innerText = "Akku cache hiba.";
    return;
  }

  const cache = data.cache || {};
  const state = data.state || {};
  batteryCache = cache.batteries || {};

  applyCacheToLoadedBikes();
  scheduleDrawBikes(0);

  const total = state.total || 0;
  const done = state.done || 0;

  document.getElementById("batteryProgress").max = total || 100;
  document.getElementById("batteryProgress").value = done || 0;

  const running = state.isRefreshing ? "frissül" : "kész";
  document.getElementById("cacheLine").innerText =
    `Akku cache: ${cache.updatedAtText || "-"} · ${running} · ${done}/${total}`;
}

function applyBatteryFilter() {
  const value = Number(document.getElementById("minBattery").value);
  document.getElementById("minBatteryLabel").innerText = value;

  for (const v of [0, 30, 50, 70]) {
    document.getElementById("q" + v).classList.toggle("active", v === value);
  }

  scheduleDrawBikes();
}

function locateMe() {
  if (!navigator.geolocation) {
    alert("A böngésző nem támogatja a helymeghatározást.");
    return;
  }

  navigator.geolocation.getCurrentPosition(
    pos => {
      const lat = pos.coords.latitude;
      const lon = pos.coords.longitude;
      const acc = pos.coords.accuracy || 20;

      userLayer.clearLayers();

      L.circle([lat, lon], {
        radius: acc,
        color: "#111827",
        fillColor: "#111827",
        fillOpacity: 0.08,
        weight: 1
      }).addTo(userLayer);

      L.circleMarker([lat, lon], {
        radius: 8,
        color: "#111827",
        fillColor: "#111827",
        fillOpacity: 1,
        weight: 2
      }).addTo(userLayer);

      map.setView([lat, lon], 16, { animate: true });
    },
    err => alert("Nem sikerült helyzetet kérni: " + err.message),
    { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 }
  );
}

map.on("moveend zoomend", updateTopVisibleBikes);

let startY = null;
let dragging = false;

const handle = document.getElementById("sheetHandleArea");
handle.addEventListener("touchstart", e => {
  startY = e.touches[0].clientY;
  dragging = true;
}, { passive: true });

handle.addEventListener("touchend", e => {
  if (!dragging || startY === null) return;
  const endY = e.changedTouches[0].clientY;
  const delta = endY - startY;

  if (delta < -30) toggleSheet(true);
  if (delta > 30) toggleSheet(false);

  startY = null;
  dragging = false;
}, { passive: true });

Promise.all([loadIcons(), initTypes()]).then(async () => {
  await loadBatteryCache();
  await loadBikes();
  cachePollTimer = setInterval(loadBatteryCache, 15000);
});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    # 0.0.0.0: telefonról is elérhető legyen ugyanazon a Wi-Fi-n.
    # use_reloader=False: ne induljon el kétszer a háttérfrissítő debug módban.
    app.run(host="0.0.0.0", port=5055, debug=True, use_reloader=False)
