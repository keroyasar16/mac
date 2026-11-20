"""football-data.org API v4 integration for match data."""
import os
import re
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from typing import Any

import requests

TR_TZ = timezone(timedelta(hours=3), "TRT")  # Türkiye sabit UTC+3

FOOTBALL_DATA_API_URL = "https://api.football-data.org/v4"
FOOTBALL_DATA_API_KEY = os.environ.get("FOOTBALL_DATA_API_KEY", "").strip()

# Status mapping from football-data.org to app internal status
STATUS_MAP = {
    "SCHEDULED": "upcoming",
    "TIMED": "upcoming",
    "IN_PLAY": "live",
    "PAUSED": "live",
    "FINISHED": "finished",
    "SUSPENDED": "postponed",
    "POSTPONED": "postponed",
    "CANCELLED": "postponed",
    "AWARDED": "finished",
}

# Status label mapping for display
STATUS_LABEL_MAP = {
    "SCHEDULED": "Oynanacak",
    "TIMED": "Oynanacak",
    "IN_PLAY": "Canlı",
    "PAUSED": "Devre Arası",
    "FINISHED": "Oynandı",
    "SUSPENDED": "Ertelendi",
    "POSTPONED": "Ertelendi",
    "CANCELLED": "İptal",
    "AWARDED": "Oynandı",
}

# Common Turkish league/competition codes we want to prioritize
TURKISH_COMPETITIONS = {
    2014,  # Süper Lig
    2022,  # TFF 1. Lig
    2023,  # TFF 2. Lig
    2024,  # TFF 3. Lig
}

# Major European competitions
MAJOR_COMPETITIONS = {
    2001,  # Champions League
    2002,  # Premier League
    2003,  # Bundesliga
    2004,  # Serie A
    2005,  # La Liga
    2006,  # Ligue 1
    2007,  # Eredivisie
    2008,  # Primeira Liga
    2009,  # Belgian Pro League
    2010,  # Süper Lig (duplicate code)
    2013,  # Championship
    2014,  # Süper Lig
    2015,  # Ligue 1
    2016,  # Super Cup
    2017,  # Europa League
    2018,  # Europa Conference League
    2019,  # World Cup
    2020,  # European Championship
    2021,  # Nations League
}


def football_data_headers() -> dict[str, str]:
    """Headers for football-data.org API requests."""
    if not FOOTBALL_DATA_API_KEY:
        raise ValueError("FOOTBALL_DATA_API_KEY environment variable not set")
    return {
        "X-Auth-Token": FOOTBALL_DATA_API_KEY,
        "Accept": "application/json",
    }


def get_competition_priority(competition_id: int) -> int:
    """Return priority for sorting competitions (lower = higher priority)."""
    if competition_id in TURKISH_COMPETITIONS:
        return 0
    if competition_id in MAJOR_COMPETITIONS:
        return 1
    return 2


def map_status(fd_status: str) -> tuple[str, str, bool, bool]:
    """Map football-data.org status to app status format.
    Returns: (match_status, status_label, is_live, is_finished)
    """
    match_status = STATUS_MAP.get(fd_status, "upcoming")
    status_label = STATUS_LABEL_MAP.get(fd_status, fd_status)
    is_live = match_status == "live"
    is_finished = match_status == "finished"
    return match_status, status_label, is_live, is_finished


def format_score(score: dict[str, Any] | None) -> str:
    """Format score from football-data.org format."""
    if not score or not isinstance(score.get("fullTime"), dict):
        return ""
    home = score["fullTime"].get("home")
    away = score["fullTime"].get("away")
    if isinstance(home, int) and isinstance(away, int):
        return f"{home} - {away}"
    return ""


def parse_utc_date(utc_date_str: str) -> datetime:
    """Parse UTC date string from football-data.org."""
    return datetime.fromisoformat(utc_date_str.replace("Z", "+00:00"))


def utc_to_tr(utc_dt: datetime) -> datetime:
    """Convert UTC datetime to Turkey timezone."""
    return utc_dt.astimezone(TR_TZ)


def football_data_match_to_app(match: dict[str, Any]) -> dict[str, Any] | None:
    """Convert football-data.org match format to app's internal match format."""
    try:
        utc_date = parse_utc_date(match["utcDate"])
        tr_date = utc_to_tr(utc_date)

        home_team = match["homeTeam"]
        away_team = match["awayTeam"]
        competition = match["competition"]
        area = match.get("area", {})

        fd_status = match.get("status", "SCHEDULED")
        match_status, status_label, is_live, is_finished = map_status(fd_status)

        score_str = format_score(match.get("score"))

        return {
            "match_id": f"fd-{match['id']}",
            "iddaa_event_id": "",  # football-data.org doesn't provide iddaa codes
            "home": home_team.get("name", ""),
            "away": away_team.get("name", ""),
            "home_logo": home_team.get("crest", ""),
            "away_logo": away_team.get("crest", ""),
            "home_id": home_team.get("id"),
            "away_id": away_team.get("id"),
            "home_source_id": home_team.get("id"),
            "away_source_id": away_team.get("id"),
            "score": score_str,
            "time": tr_date.strftime("%H:%M"),
            "date": tr_date.strftime("%d.%m.%Y"),
            "country": area.get("name", ""),
            "league": competition.get("name", ""),
            "league_label": " · ".join(
                filter(None, (area.get("name", ""), competition.get("name", "")))
            ),
            "is_live": is_live,
            "is_finished": is_finished,
            "match_status": match_status,
            "status_label": status_label,
            "source": "football-data.org",
            "source_updated_at": match.get("lastUpdated"),
            "competition_id": competition.get("id"),
            "competition_code": competition.get("code"),
            "mackolik_url": "",  # Not applicable for football-data.org
        }
    except (KeyError, TypeError, ValueError) as e:
        # Log error but don't break the whole fetch
        print(f"Error converting match {match.get('id')}: {e}")
        return None


@ttl_cache(30, stale_ttl=60)  # Cache for 30 seconds, stale for 60
def fetch_daily_matches_football_data(target_date: date | None = None) -> list[dict[str, Any]]:
    """Fetch matches for a specific date from football-data.org."""
    if target_date is None:
        target_date = date.today()

    # football-data.org uses date filter in format yyyy-MM-dd
    date_str = target_date.isoformat()

    try:
        response = requests.get(
            f"{FOOTBALL_DATA_API_URL}/matches",
            params={"date": date_str},
            headers=football_data_headers(),
            timeout=(3.05, 15),
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        raise ValueError(f"football-data.org API error: {e}") from e
    except ValueError as e:
        raise ValueError(f"football-data.org response parse error: {e}") from e

    matches = data.get("matches", [])
    if not isinstance(matches, list):
        raise ValueError("football-data.org matches data is not a list")

    converted = []
    for match in matches:
        app_match = football_data_match_to_app(match)
        if app_match:
            converted.append(app_match)

    # Sort by competition priority, then by time
    converted.sort(key=lambda m: (
        get_competition_priority(m.get("competition_id", 9999)),
        m.get("time", "99:99"),
    ))

    return converted


@ttl_cache(3600, stale_ttl=24 * 3600)  # Cache for 1 hour
def fetch_team_matches_football_data(team_id: int, limit: int = 100) -> list[dict[str, Any]]:
    """Fetch recent matches for a specific team."""
    try:
        response = requests.get(
            f"{FOOTBALL_DATA_API_URL}/teams/{team_id}/matches",
            params={"limit": limit, "status": "FINISHED"},
            headers=football_data_headers(),
            timeout=(3.05, 15),
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        raise ValueError(f"football-data.org team matches error: {e}") from e

    matches = data.get("matches", [])
    converted = []
    for match in matches:
        app_match = football_data_match_to_app(match)
        if app_match and app_match["is_finished"]:
            converted.append(app_match)
    return converted


def fetch_competition_matches_football_data(
    competition_id: int, date_from: date | None = None, date_to: date | None = None
) -> list[dict[str, Any]]:
    """Fetch matches for a specific competition."""
    params = {}
    if date_from:
        params["dateFrom"] = date_from.isoformat()
    if date_to:
        params["dateTo"] = date_to.isoformat()

    try:
        response = requests.get(
            f"{FOOTBALL_DATA_API_URL}/competitions/{competition_id}/matches",
            params=params,
            headers=football_data_headers(),
            timeout=(3.05, 15),
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        raise ValueError(f"football-data.org competition matches error: {e}") from e

    matches = data.get("matches", [])
    converted = []
    for match in matches:
        app_match = football_data_match_to_app(match)
        if app_match:
            converted.append(app_match)
    return converted


# Simple TTL cache decorator for football_data module
_TTL_CACHE_FD = {}
_TTL_LOCK_FD = None


def _get_lock_fd():
    global _TTL_LOCK_FD
    if _TTL_LOCK_FD is None:
        from threading import Lock
        _TTL_LOCK_FD = Lock()
    return _TTL_LOCK_FD


def ttl_cache(ttl: int, stale_ttl: int = 0):
    """Simple TTL cache decorator."""
    import time
    from functools import wraps

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            key = (func.__name__, args, tuple(sorted(kwargs.items())))
            now = time.time()
            lock = _get_lock_fd()
            with lock:
                cached = _TTL_CACHE_FD.get(key)
            if cached and now - cached[0] < ttl:
                return cached[1]
            try:
                value = func(*args, **kwargs)
            except (requests.RequestException, ValueError):
                if cached and stale_ttl and now - cached[0] < stale_ttl:
                    return cached[1]
                raise
            with lock:
                _TTL_CACHE_FD[key] = (time.time(), value)
            return value

        return wrapper

    return decorator


@ttl_cache(3600, stale_ttl=24 * 3600)  # Cache for 1 hour
def fetch_team_season_football_data(team_id: int) -> dict[str, Any]:
    """Fetch team season data from football-data.org (matches + standings info)."""
    try:
        # Get team info
        team_response = requests.get(
            f"{FOOTBALL_DATA_API_URL}/teams/{team_id}",
            headers=football_data_headers(),
            timeout=(3.05, 15),
        )
        team_response.raise_for_status()
        team_data = team_response.json()

        # Get team matches (both finished and upcoming)
        matches_response = requests.get(
            f"{FOOTBALL_DATA_API_URL}/teams/{team_id}/matches",
            params={"limit": 200},
            headers=football_data_headers(),
            timeout=(3.05, 15),
        )
        matches_response.raise_for_status()
        matches_data = matches_response.json()

        matches = matches_data.get("matches", [])
        converted_matches = []
        for match in matches:
            app_match = football_data_match_to_app(match)
            if app_match:
                converted_matches.append(app_match)

        # Sort by date
        converted_matches.sort(key=lambda m: m.get("date", ""))

        return {
            "team": team_data.get("name", ""),
            "team_id": team_id,
            "crest": team_data.get("crest", ""),
            "matches": converted_matches,
            "source": "football-data.org",
        }
    except requests.RequestException as e:
        raise ValueError(f"football-data.org team season error: {e}") from e