"""No-key weather lookup via Open-Meteo."""

import asyncio
import json
import re
import urllib.parse
import urllib.request

from src.tools.utils import invalid_args, tool_args, tool_ok


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "Outis/1.0"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.load(response)


def weather_location_from_query(query: str) -> str | None:
    """Place from plain weather phrasing only."""
    text = re.sub(r"\s+", " ", query).strip(" ?.! ")
    patterns = (
        r"^(?:what(?:'s| is) the )?(?:current |today(?:'s)? |tomorrow(?:'s)? )?"
        r"(?:weather|forecast)(?: like)? (?:in|for|at) (?P<place>.+)$",
        r"^(?:weather|forecast) (?P<place>.+)$",
        r"^(?P<place>.+?) (?:weather|forecast)\b.*$",
    )
    for pattern in patterns:
        match = re.match(pattern, text, re.IGNORECASE)
        if match:
            place = re.sub(r"\b(?:today|tomorrow|now|current)\b.*$", "", match.group("place"), flags=re.IGNORECASE).strip(" ,")
            if 1 <= len(place) <= 100:
                return place
    return None


class WeatherUnavailable(LookupError):
    """No place found or incomplete provider answer."""


def fetch_forecast(location: str, *, units: str = "metric") -> dict:
    """Geocode + 3-day forecast (blocking). Raises WeatherUnavailable, OSError / ValueError."""
    geo_url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({
        "name": location, "count": 1, "language": "en", "format": "json",
    })
    geo = _get_json(geo_url)
    places = geo.get("results") or []
    if not places:
        raise WeatherUnavailable(f"No location found for {location!r}")
    place = places[0]
    params = {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "forecast_days": 3,
        "timezone": place.get("timezone") or "auto",
    }
    if units == "imperial":
        params.update(temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch")
    forecast_url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    forecast = _get_json(forecast_url)
    current = forecast.get("current") or {}
    daily = forecast.get("daily") or {}
    if not current.get("time") or not daily.get("time"):
        raise WeatherUnavailable("Weather provider returned incomplete forecast data")
    place_parts = list(dict.fromkeys(filter(None, [place.get("name"), place.get("admin1"), place.get("country")])))
    return {
        "location": ", ".join(place_parts),
        "timezone": forecast.get("timezone"),
        "current": current,
        "current_units": forecast.get("current_units") or {},
        "daily": daily,
        "daily_units": forecast.get("daily_units") or {},
        "source": forecast_url,
        "provider": "Open-Meteo",
    }


_WEATHER_TEXT_MAX = 40
_WEATHER_PLACE_MAX = 160


def _fixed_shape(data: dict) -> dict:
    """Forecast as numbers, bools, short strings; place name clipped."""
    def keep(value, cap=_WEATHER_TEXT_MAX):
        if isinstance(value, bool) or isinstance(value, (int, float)) or value is None:
            return value
        if isinstance(value, str):
            return value[:cap] if len(value) <= cap else None
        return None

    def section(value):
        if not isinstance(value, dict):
            return {}
        out = {}
        for key, item in value.items():
            key = str(key)[:_WEATHER_TEXT_MAX]
            out[key] = [keep(v) for v in item] if isinstance(item, list) else keep(item)
        return out

    return {
        "location": str(data.get("location") or "")[:_WEATHER_PLACE_MAX],
        "timezone": keep(data.get("timezone")),
        "current": section(data.get("current")),
        "current_units": section(data.get("current_units")),
        "daily": section(data.get("daily")),
        "daily_units": section(data.get("daily_units")),
        "source": str(data.get("source") or "")[:500],
        "provider": keep(data.get("provider")),
    }


class WeatherTool:
    async def execute(self, content: str, ctx: dict) -> dict:
        try:
            try:
                args = tool_args(content, text_key="location")
            except ValueError as exc:
                return invalid_args(f"get_weather expects a location string or JSON object ({exc})")
            location = str(args.get("location") or "").strip()
            if not location or len(location) > 160:
                return invalid_args("get_weather requires a location (up to 160 characters)")

            try:
                data = await asyncio.to_thread(fetch_forecast, location)
            except WeatherUnavailable as exc:
                return {"error": str(exc), "exit_code": 1}
            return tool_ok(json.dumps(_fixed_shape(data), ensure_ascii=False), trust="own",
                           evidence_status="available")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"error": f"Weather lookup failed: {exc}", "exit_code": 1}
