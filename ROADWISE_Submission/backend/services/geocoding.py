"""
US Location Search, Geocoding, Validation, and Timezone Parsing Helpers.

Supports ONLY US locations via:
1. Live OpenStreetMap Nominatim US geocoding (countrycodes=us, addressdetails=1)
2. Local US Accidents gazetteer fallback & enrichment (city/county/state centroids)
3. Strict validation rejecting non-US, ambiguous, or unresolvable locations
4. US timezone derivation and valid travel date/time parsing
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

US_STATE_NAME_TO_CODE: dict[str, str] = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
    "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
    "DISTRICT OF COLUMBIA": "DC", "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI",
    "IDAHO": "ID", "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA",
    "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME",
    "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE",
    "NEVADA": "NV", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM",
    "NEW YORK": "NY", "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH",
    "OKLAHOMA": "OK", "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI",
    "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX",
    "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}
VALID_US_STATE_CODES = set(US_STATE_NAME_TO_CODE.values())

STATE_TO_MODEL_TIMEZONE: dict[str, str] = {
    "CT": "US/Eastern", "DC": "US/Eastern", "DE": "US/Eastern", "FL": "US/Eastern",
    "GA": "US/Eastern", "IN": "US/Eastern", "KY": "US/Eastern", "MA": "US/Eastern",
    "MD": "US/Eastern", "ME": "US/Eastern", "MI": "US/Eastern", "NC": "US/Eastern",
    "NH": "US/Eastern", "NJ": "US/Eastern", "NY": "US/Eastern", "OH": "US/Eastern",
    "PA": "US/Eastern", "RI": "US/Eastern", "SC": "US/Eastern", "VA": "US/Eastern",
    "VT": "US/Eastern", "WV": "US/Eastern",
    "AL": "US/Central", "AR": "US/Central", "IA": "US/Central", "IL": "US/Central",
    "KS": "US/Central", "LA": "US/Central", "MN": "US/Central", "MO": "US/Central",
    "MS": "US/Central", "ND": "US/Central", "NE": "US/Central", "OK": "US/Central",
    "SD": "US/Central", "TN": "US/Central", "TX": "US/Central", "WI": "US/Central",
    "AZ": "US/Mountain", "CO": "US/Mountain", "ID": "US/Mountain", "MT": "US/Mountain",
    "NM": "US/Mountain", "UT": "US/Mountain", "WY": "US/Mountain",
    "CA": "US/Pacific", "NV": "US/Pacific", "OR": "US/Pacific", "WA": "US/Pacific",
}

MODEL_TZ_TO_IANA: dict[str, str] = {
    "US/Eastern": "America/New_York",
    "US/Central": "America/Chicago",
    "US/Mountain": "America/Denver",
    "US/Pacific": "America/Los_Angeles",
}

US_CONTIGUOUS_BOUNDS = {
    "lat_min": 24.0,
    "lat_max": 49.5,
    "lng_min": -125.0,
    "lng_max": -66.5,
}


def is_valid_us_coordinate(lat: float, lng: float) -> bool:
    return (
        US_CONTIGUOUS_BOUNDS["lat_min"] <= float(lat) <= US_CONTIGUOUS_BOUNDS["lat_max"]
        and US_CONTIGUOUS_BOUNDS["lng_min"] <= float(lng) <= US_CONTIGUOUS_BOUNDS["lng_max"]
    )


def infer_us_timezone(state_code: str, lng: float, fallback_tz: str | None = None) -> str:
    if fallback_tz and fallback_tz in MODEL_TZ_TO_IANA:
        return fallback_tz
    st = (state_code or "").strip().upper()
    if st in STATE_TO_MODEL_TIMEZONE:
        return STATE_TO_MODEL_TIMEZONE[st]
    if float(lng) >= -85.0:
        return "US/Eastern"
    if float(lng) >= -102.0:
        return "US/Central"
    if float(lng) >= -115.0:
        return "US/Mountain"
    return "US/Pacific"


def get_iana_timezone(model_tz: str, state_code: str = "") -> str:
    if state_code.upper() == "AZ":
        return "America/Phoenix"
    return MODEL_TZ_TO_IANA.get(model_tz, "America/New_York")


def _extract_state_code(address: dict[str, Any], display_name: str) -> str | None:
    iso = str(address.get("ISO3166-2-lvl4") or "")
    if iso.upper().startswith("US-"):
        code = iso.split("-", 1)[1].upper()
        if code in VALID_US_STATE_CODES:
            return code
    st_raw = str(address.get("state") or "").strip().upper()
    if st_raw in VALID_US_STATE_CODES:
        return st_raw
    if st_raw in US_STATE_NAME_TO_CODE:
        return US_STATE_NAME_TO_CODE[st_raw]
    for token in re.findall(r"\b([A-Z]{2})\b", display_name.upper()):
        if token in VALID_US_STATE_CODES and token != "US":
            return token
    return None


def _nominatim_search_us(query: str, limit: int = 8, timeout_s: float = 2.5) -> list[dict[str, Any]]:
    cleaned = query.strip()
    if len(cleaned) < 2:
        return []
    params = urllib.parse.urlencode(
        {
            "q": cleaned,
            "format": "jsonv2",
            "addressdetails": 1,
            "countrycodes": "us",
            "limit": min(max(int(limit), 1), 10),
        }
    )
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "ROADWISE-UrbanRiskAnalytics/2.0 (academic-project)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        items = json.loads(raw)
    except Exception:
        return []

    results: list[dict[str, Any]] = []
    for item in items if isinstance(items, list) else []:
        try:
            lat = float(item["lat"])
            lng = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not is_valid_us_coordinate(lat, lng):
            continue
        address = item.get("address") or {}
        if str(address.get("country_code") or "us").lower() != "us":
            continue
        display_name = str(item.get("display_name") or "").strip()
        state_code = _extract_state_code(address, display_name)
        if not state_code:
            continue
        city = str(
            address.get("city")
            or address.get("town")
            or address.get("village")
            or address.get("hamlet")
            or address.get("suburb")
            or address.get("county")
            or cleaned
        ).strip()
        county_raw = str(address.get("county") or city).strip()
        county = re.sub(r"\s+County$", "", county_raw, flags=re.IGNORECASE).strip() or city
        tz = infer_us_timezone(state_code, lng)
        road = str(address.get("road") or "").strip()
        short_label = f"{road}, {city}, {state_code}" if road else f"{city}, {state_code}"
        results.append(
            {
                "label": short_label,
                "display_name": display_name or short_label,
                "city": city,
                "county": county,
                "state": state_code,
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "timezone": tz,
                "iana_timezone": get_iana_timezone(tz, state_code),
                "source": "nominatim_us",
            }
        )
    return results


def _gazetteer_search(query: str, gazetteer: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    q = query.strip().lower()
    if len(q) < 2 or not gazetteer:
        return []

    q_norm = re.sub(r"[,\s]+", " ", q).strip()
    tokens = [t for t in q_norm.split(" ") if t]
    scored: list[tuple[int, int, dict[str, Any]]] = []

    for entry in gazetteer:
        city_l = entry["city"].lower()
        state_l = entry["state"].lower()
        county_l = entry["county"].lower()
        label_l = entry["label"].lower()
        haystack = f"{city_l} {county_l} {state_l} {label_l}"

        if not all(tok in haystack for tok in tokens):
            continue

        score = 1
        if label_l == q or city_l == q_norm:
            score = 100
        elif label_l.startswith(q) or city_l.startswith(tokens[0]):
            score = 60
        elif tokens[0] in city_l:
            score = 35
        scored.append((score, int(entry.get("sample_count", 0)), entry))

    scored.sort(key=lambda x: (-x[0], -x[1]))
    results: list[dict[str, Any]] = []
    for _, _, entry in scored[:limit]:
        tz = entry["timezone"]
        results.append(
            {
                "label": entry["label"],
                "display_name": f"{entry['city']}, {entry['county']} County, {entry['state']}, USA",
                "city": entry["city"],
                "county": entry["county"],
                "state": entry["state"],
                "lat": float(entry["lat"]),
                "lng": float(entry["lng"]),
                "timezone": tz,
                "iana_timezone": get_iana_timezone(tz, entry["state"]),
                "sample_count": int(entry.get("sample_count", 0)),
                "source": "us_accidents_gazetteer",
            }
        )
    return results


def search_us_places(
    query: str,
    gazetteer: list[dict[str, Any]],
    limit: int = 8,
    use_nominatim: bool = True,
) -> list[dict[str, Any]]:
    """Return validated US place suggestions from local US gazetteer + live Nominatim."""
    local_hits = _gazetteer_search(query, gazetteer, limit=limit)
    remote_hits = _nominatim_search_us(query, limit=limit) if use_nominatim else []

    merged: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, int, int]] = set()
    for item in remote_hits + local_hits:
        key = (
            item["city"].lower(),
            item["state"].upper(),
            round(float(item["lat"]) * 100),
            round(float(item["lng"]) * 100),
        )
        if key in seen_keys:
            continue
        seen_keys.add(key)
        merged.append(item)
        if len(merged) >= limit:
            break
    return merged


def resolve_us_place(
    place_query: str,
    gazetteer: list[dict[str, Any]],
    selected_place: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Validate and resolve a US location strictly to lat/lng, City/County/State, and Timezone.
    Raises ValueError if location cannot be validated inside the contiguous United States.
    """
    if selected_place is not None:
        try:
            lat = float(selected_place["lat"])
            lng = float(selected_place["lng"])
            st = str(selected_place["state"]).strip().upper()
            city = str(selected_place.get("city") or "").strip()
            county = str(selected_place.get("county") or city).strip()
            if st in US_STATE_NAME_TO_CODE:
                st = US_STATE_NAME_TO_CODE[st]
            if st in VALID_US_STATE_CODES and city and is_valid_us_coordinate(lat, lng):
                tz = infer_us_timezone(st, lng, selected_place.get("timezone"))
                display_name = str(
                    selected_place.get("display_name")
                    or selected_place.get("label")
                    or f"{city}, {st}, USA"
                ).strip()
                return {
                    "label": str(selected_place.get("label") or f"{city}, {st}"),
                    "display_name": display_name,
                    "city": city,
                    "county": county or city,
                    "state": st,
                    "lat": round(lat, 6),
                    "lng": round(lng, 6),
                    "timezone": tz,
                    "iana_timezone": get_iana_timezone(tz, st),
                    "source": str(selected_place.get("source") or "selected_suggestion"),
                }
        except (KeyError, TypeError, ValueError):
            pass

    cleaned = (place_query or "").strip()
    if len(cleaned) < 2:
        raise ValueError("Place query is required (at least 2 characters).")

    matches = search_us_places(cleaned, gazetteer=gazetteer, limit=5, use_nominatim=True)
    if not matches:
        raise ValueError(
            f"Could not geocode '{cleaned}' to a valid contiguous US location. "
            "Please select a US address, road, city, or corridor from the suggestions."
        )
    return matches[0]


def parse_travel_datetime(
    travel_datetime_str: str,
    model_timezone: str,
    state_code: str = "",
) -> dict[str, Any]:
    """
    Validate and parse a date-time string into location-local temporal features.
    Rejects empty, unparseable, or out-of-range dates/times cleanly.
    """
    raw = (travel_datetime_str or "").strip()
    if not raw:
        raise ValueError("Travel date and time are required.")

    # Normalize standard HTML datetime-local ("YYYY-MM-DDTHH:MM") or ISO strings
    candidate = raw.replace(" ", "T")
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"

    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValueError(
            "Invalid date/time format. Expected YYYY-MM-DDTHH:MM (for example, 2025-10-15T17:30)."
        ) from exc

    if dt.year < 2016 or dt.year > 2035:
        raise ValueError("Please enter a realistic travel year between 2016 and 2035.")

    iana_tz = get_iana_timezone(model_timezone, state_code)
    try:
        tz_obj = ZoneInfo(iana_tz)
        if dt.tzinfo is not None:
            local_dt = dt.astimezone(tz_obj)
        else:
            local_dt = dt.replace(tzinfo=tz_obj)
    except Exception:
        # Fallback if tzdata package is absent in environment
        local_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt

    return {
        "local_iso": local_dt.isoformat(),
        "formatted_local": local_dt.strftime("%Y-%m-%d %H:%M"),
        "iana_timezone": iana_tz,
        "model_timezone": model_timezone,
        "start_hour": int(local_dt.hour),
        "start_dayofweek": int(local_dt.weekday()),
        "start_month": int(local_dt.month),
        "day_of_year": int(local_dt.timetuple().tm_yday),
    }
