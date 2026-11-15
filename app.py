import difflib
import gzip
import os
import random
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from math import exp, factorial
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, redirect, render_template, request
from werkzeug.serving import make_server
from player_ratings import build_lineups, fetch_feed
from mackolik_lineups import fetch_lineups as mackolik_fetch_lineups
from match_sources import LIVE_URL as MODERN_LIVE_URL, daily_matches as modern_daily_matches, parse_statistics, parse_incidents
from match_history import parse_form
from bot_analysis import basketball_prediction, squad_context, top_scores
from season_fixtures import parse_season
from team_sections import parse_squad, parse_transfers, parse_standings

RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
app = Flask(__name__, template_folder=str(RESOURCE_DIR / "templates"),
            static_folder=str(RESOURCE_DIR / "static"))


@app.after_request
def compress_html_response(response):
    if (
        response.status_code < 200
        or response.status_code >= 300
        or response.mimetype not in ("text/html", "application/json")
        or response.headers.get("Content-Encoding")
        or not request.accept_encodings.quality("gzip")
    ):
        return response

    content = response.get_data()
    if len(content) < 4096:
        return response

    response.set_data(gzip.compress(content, compresslevel=5, mtime=0))
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(response.get_data()))
    response.vary.add("Accept-Encoding")
    return response


SPORT_TYPES = {"football": 1, "basketball": 2}
SOFASCORE_API_URL = "https://api.sofascore.com/api/v1"
SOFASCORE_LEAGUE_IMAGE_URL = "https://api.sofascore.app/api/v1/unique-tournament/{league_id}/image"
SOFASCORE_TEAM_IMAGE_URL = "https://api.sofascore.app/api/v1/team/{team_id}/image"
TR_TZ = timezone(timedelta(hours=3), "TRT")  # Türkiye sabit UTC+3
TURKISH_MONTH_NAMES = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]
MACKOLIK_SEARCH_URL = "https://www.mackolik.com/arama"
MACKOLIK_LIVE_SCORES_URL = "https://vd.mackolik.com/livedata"
IDDAA_EVENTS_URL = "https://sportsbookv2.iddaa.com/sportsbook/events"
IDDAA_MARKET_CONFIG_URL = "https://sportsbookv2.iddaa.com/sportsbook/get_market_config"
SCORE_PATTERN = re.compile(r"^\d+\s*-\s*\d+(?:\s*\([^)]+\))?$")
INVALID_SLUG_CHARACTERS = re.compile(r"[^a-z0-9-]")
SCORE_GOALS_PATTERN = re.compile(r"^\s*(\d+)\s*-\s*(\d+)")
MACKOLIK_MATCH_ID_PATTERN = re.compile(r"/mac/[^/]+/([a-z0-9]+)$")
MACKOLIK_RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
MACKOLIK_REQUEST_ATTEMPTS = 5
MACKOLIK_MAX_RETRY_AFTER = 8
TURKISH_MONTHS = {
    "ocak": 1,
    "subat": 2,
    "mart": 3,
    "nisan": 4,
    "mayis": 5,
    "haziran": 6,
    "temmuz": 7,
    "agustos": 8,
    "eylul": 9,
    "ekim": 10,
    "kasim": 11,
    "aralik": 12,
}


def fixture_date_key(date_text):
    parts = date_text.lower().split()
    if len(parts) != 3:
        raise ValueError(f"Fikstür tarihi okunamadı: {date_text}")

    day, month_name, year = parts
    normalized_month = unicodedata.normalize("NFKD", month_name.translate(str.maketrans({"ı": "i"})))
    normalized_month = "".join(char for char in normalized_month if not unicodedata.combining(char))
    month = TURKISH_MONTHS.get(normalized_month)
    if month is None:
        raise ValueError(f"Fikstür tarihi okunamadı: {date_text}")

    try:
        return date(int(year), month, int(day))
    except ValueError as error:
        raise ValueError(f"Fikstür tarihi okunamadı: {date_text}") from error


def today_tr():
    return datetime.now(TR_TZ).date()


def format_turkish_date(value):
    return f"{value.day} {TURKISH_MONTH_NAMES[value.month - 1]} {value.year}"


def current_season_label():
    today = today_tr()
    season_start = today.year if today.month >= 7 else today.year - 1
    return f"{season_start} / {season_start + 1}"


def team_slug(team_name):
    if len(team_name) > 80:
        raise ValueError("Takım adı 80 karakterden kısa olmalı.")

    normalized = team_name.strip().lower().translate(str.maketrans({"ı": "i"}))
    normalized = unicodedata.normalize("NFKD", normalized)
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    slug = re.sub(r"[\s_]+", "-", normalized)
    slug = re.sub(r"-+", "-", slug).strip("-")

    if not slug or INVALID_SLUG_CHARACTERS.search(slug):
        raise ValueError("Lütfen geçerli bir takım adı girin.")

    return slug


def same_team_name(first, second):
    try:
        return team_slug(first) == team_slug(second)
    except ValueError:
        return first.casefold() == second.casefold()


def mackolik_headers():
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8",
        "Referer": "https://www.mackolik.com/",
        "Upgrade-Insecure-Requests": "1",
    }


def outbound_proxies():
    """Railway gibi veri merkezi IP'leri engellenirse OUTBOUND_PROXY değişkeniyle proxy kullanılabilir."""
    proxy = os.environ.get("OUTBOUND_PROXY", "").strip()
    return {"http": proxy, "https": proxy} if proxy else None


def _retry_delay(attempt, response=None):
    delay = 0.8 * (2**attempt) + random.uniform(0, 0.4)
    retry_after = response.headers.get("Retry-After", "") if response is not None else ""
    if retry_after.isdigit():
        delay = max(delay, min(int(retry_after), MACKOLIK_MAX_RETRY_AFTER))
    return delay


def mackolik_get(url, attempts=None, **kwargs):
    """GET isteği: geçici hatalarda (429/5xx/zaman aşımı) artan beklemeyle tekrar dener.

    Tüm denemeler başarısız olursa son yanıtı döndürür (çağıran raise_for_status çağırır)
    veya bağlantı hatasını yükseltir.
    """
    kwargs.setdefault("proxies", outbound_proxies())
    max_attempts = attempts or MACKOLIK_REQUEST_ATTEMPTS
    last_error = None
    for attempt in range(max_attempts):
        response = None
        try:
            response = requests.get(url, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as error:
            last_error = error
        else:
            if response.status_code not in MACKOLIK_RETRYABLE_STATUS_CODES:
                return response
            app.logger.warning(
                "Geçici HTTP %s %s, deneme %s/%s: %.200s",
                response.status_code,
                url,
                attempt + 1,
                max_attempts,
                (response.text or "").replace("\n", " "),
            )
            if attempt + 1 == max_attempts:
                return response

        if attempt + 1 == max_attempts:
            break
        time.sleep(_retry_delay(attempt, response))

    if last_error is not None:
        raise last_error
    raise RuntimeError("Mackolik isteği tamamlanamadı.")


_TTL_CACHE = {}
_TTL_LOCK = Lock()
_REFRESH_LOCKS = {}


def shared_refresh(func):
    """Concurrent browsers reuse a single cache refresh for the same request."""
    def wrapped(*args):
        key = (func.__name__, args)
        with _TTL_LOCK:
            lock = _REFRESH_LOCKS.setdefault(key, Lock())
        with lock:
            return func(*args)
    wrapped.__name__ = func.__name__
    return wrapped


def ttl_cache(ttl, stale_ttl=6 * 3600):
    """Sonuçları ttl saniye saklar; kaynak hata verirse stale_ttl süresine kadar eski veriyi döndürür."""

    def decorator(func):
        def wrapper(*args):
            key = (func.__name__, args)
            now = time.time()
            with _TTL_LOCK:
                cached = _TTL_CACHE.get(key)
            if cached and now - cached[0] < ttl:
                return cached[1]
            try:
                value = func(*args)
            except (requests.RequestException, ValueError):
                if cached and now - cached[0] < stale_ttl:
                    app.logger.warning("%s yenilenemedi, önbellekteki veri kullanılıyor.", func.__name__)
                    return cached[1]
                raise
            with _TTL_LOCK:
                _TTL_CACHE[key] = (time.time(), value)
            return value

        wrapper.__name__ = func.__name__
        return wrapper

    return decorator


def mackolik_team_logo(team_id):
    if not isinstance(team_id, int) or team_id <= 0:
        return ""
    return f"https://file.mackolikfeeds.com/teams/{team_id}"


def iddaa_headers():
    return {
        **mackolik_headers(),
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.iddaa.com",
        "Referer": "https://www.iddaa.com/program/futbol",
    }


@ttl_cache(3600, stale_ttl=7 * 24 * 3600)
def fetch_iddaa_market_config():
    response = mackolik_get(
        IDDAA_MARKET_CONFIG_URL,
        headers=iddaa_headers(),
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data") if isinstance(payload, dict) and payload.get("isSuccess") else None
    market_config = data.get("m") if isinstance(data, dict) else None
    if not isinstance(market_config, dict):
        raise ValueError("iddaa.com bahis türleri beklenmeyen biçimde geldi.")
    return market_config


@ttl_cache(15, stale_ttl=0)
def fetch_iddaa_events(sport_type=1):
    events = None
    for attempt in range(3):  # iddaa servisi ara sıra boş (null) veri döndürebiliyor
        response = mackolik_get(
            IDDAA_EVENTS_URL,
            params={"st": sport_type, "type": 0, "version": 0},
            headers=iddaa_headers(),
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) and payload.get("isSuccess") else None
        events = data.get("events") if isinstance(data, dict) else None
        if isinstance(events, list):
            break
        time.sleep(0.4)
    if not isinstance(events, list):
        raise ValueError("iddaa.com maç ve oran verisi beklenmeyen biçimde geldi.")
    return events


# iddaa.com canlı bülten türü. Canlı bahis uç noktası farklıysa IDDAA_LIVE_EVENT_TYPE ortam değişkeniyle değiştirilebilir.
IDDAA_LIVE_EVENT_TYPE = os.environ.get("IDDAA_LIVE_EVENT_TYPE", "1")


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_iddaa_live_events(sport_type=1):
    response = mackolik_get(
        IDDAA_EVENTS_URL,
        params={"st": sport_type, "type": IDDAA_LIVE_EVENT_TYPE, "version": 0},
        headers=iddaa_headers(),
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data") if isinstance(payload, dict) and payload.get("isSuccess") else None
    events = data.get("events") if isinstance(data, dict) else None
    if not isinstance(events, list):
        raise ValueError("iddaa.com canlı oran verisi beklenmeyen biçimde geldi.")
    return events


def safe_iddaa_live_events(sport_type=1):
    """Canlı oran kaynağı hata verirse boş liste döner; sayfa maç öncesi oranlarla çalışmaya devam eder."""
    try:
        return fetch_iddaa_live_events(sport_type)
    except (requests.RequestException, ValueError) as error:
        app.logger.warning("iddaa.com canlı oranları alınamadı: %s", error)
        return []


def merge_iddaa_events(prematch_events, live_events):
    live_ids = {
        str(event.get("i"))
        for event in live_events
        if isinstance(event, dict) and event.get("i") is not None
    }
    merged = [
        event
        for event in prematch_events
        if not (isinstance(event, dict) and str(event.get("i")) in live_ids)
    ]
    merged.extend(event for event in live_events if isinstance(event, dict))
    return merged, live_ids


def format_iddaa_odd(value):
    try:
        odd = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    if not odd.is_finite() or odd <= 1:
        return "Kapalı"
    return f"{odd:.2f}".replace(".", ",")


def iddaa_event_matches_fixture(event, fixture):
    if not same_team_name(event.get("hn", ""), fixture["home"]):
        return False
    if not same_team_name(event.get("an", ""), fixture["away"]):
        return False

    try:
        day, month, year = map(int, fixture["date"].split("."))
        fixture_date = date(year, month, day)
        event_start = datetime.fromtimestamp(int(event["d"]), TR_TZ)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return False

    # Sunucu saat diliminden bağımsız: Türkiye saatiyle karşılaştır; saat biliniyorsa 6 saatlik pencere kullan.
    time_match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(fixture.get("time") or "").strip())
    if time_match:
        fixture_start = datetime(
            year, month, day, int(time_match.group(1)), int(time_match.group(2)), tzinfo=TR_TZ
        )
        return abs(event_start - fixture_start) <= timedelta(hours=6)
    return abs((event_start.date() - fixture_date).days) <= 1


def has_open_iddaa_option(markets):
    return any(
        option.get("odd") not in ("Kapalı", "—")
        for market in markets
        for option in market.get("options", [])
    )


def normalize_iddaa_match_markets(events, event_ids, fixtures, market_config):
    requested_ids = {str(event_id) for event_id in event_ids if event_id}
    if not requested_ids and not fixtures:
        return {}

    events_by_id = {
        str(event.get("i")): event
        for event in events
        if isinstance(event, dict) and event.get("i") is not None
    }
    for fixture in fixtures:
        existing_id = str(fixture.get("iddaa_event_id") or "")
        if existing_id in events_by_id:
            continue

        candidates = [
            event
            for event in events
            if iddaa_event_matches_fixture(event, fixture)
        ]
        if candidates:
            best_event = max(candidates, key=lambda event: len(event.get("m") or []))
            fixture["iddaa_event_id"] = str(best_event["i"])
            requested_ids.add(fixture["iddaa_event_id"])

    if not requested_ids:
        return {}

    matches = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        event_id = str(event.get("i", ""))
        if event_id not in requested_ids:
            continue

        markets = event.get("m")
        if not isinstance(markets, list):
            continue

        normalized_markets = []
        for market in markets:
            if not isinstance(market, dict):
                continue

            config = market_config.get(f"{market.get('t')}_{market.get('st')}")
            if not isinstance(config, dict):
                config = {}
            name = config.get("n") or market.get("n")
            if not name:
                name = f"Bahis türü ({market.get('t')}/{market.get('st')})"

            threshold = market.get("sov")
            threshold_text = str(threshold) if threshold is not None else ""
            market_name = str(name).replace("{0}", threshold_text)
            market_name = market_name.replace("{h}", threshold_text)
            options = market.get("o")
            if not isinstance(options, list):
                options = []

            normalized_markets.append(
                {
                    "name": market_name,
                    "options": [
                        {
                            "name": str(option.get("n") or "Seçenek"),
                            "odd": format_iddaa_odd(option.get("odd")),
                        }
                        for option in options
                        if isinstance(option, dict)
                    ],
                }
            )

        matches[event_id] = normalized_markets

    return matches


def fetch_iddaa_match_markets(event_ids, fixtures=None):
    requested_ids = {str(event_id) for event_id in event_ids if event_id}
    fixtures = list(fixtures or [])
    if not requested_ids and not fixtures:
        return {}

    events = fetch_iddaa_events()
    return normalize_iddaa_match_markets(
        events,
        requested_ids,
        fixtures,
        fetch_iddaa_market_config(),
    )


# iddaa liste servisi bazı maçlar için bahis listesini boş verir. Tek maç uç noktası doğrulanamadığı için
# adaylar denenir; ortam değişkeniyle (virgülle ayrılmış, {id} içeren adresler) değiştirilebilir.
IDDAA_EVENT_DETAIL_URLS = [
    template.strip()
    for template in os.environ.get(
        "IDDAA_EVENT_DETAIL_URLS",
        f"{IDDAA_EVENTS_URL}/{{id}},https://sportsbookv2.iddaa.com/sportsbook/event/{{id}}",
    ).split(",")
    if template.strip()
]


def find_iddaa_event_in_payload(payload, event_id):
    data = payload.get("data") if isinstance(payload, dict) else None
    candidates = []
    if isinstance(data, dict):
        if isinstance(data.get("events"), list):
            candidates.extend(data["events"])
        if isinstance(data.get("event"), dict):
            candidates.append(data["event"])
        if "m" in data:
            candidates.append(data)
    elif isinstance(data, list):
        candidates.extend(data)
    with_markets = [c for c in candidates if isinstance(c, dict) and isinstance(c.get("m"), list) and c["m"]]
    for candidate in with_markets:
        if str(candidate.get("i")) == str(event_id):
            return candidate
    return with_markets[0] if len(with_markets) == 1 and with_markets[0].get("i") in (None, "") else None


@ttl_cache(15, stale_ttl=0)
def fetch_iddaa_event_markets(event_id):
    """Liste servisi bahisleri vermediğinde maçın oranlarını tek maç uç noktalarından almayı dener."""
    try:
        market_config = fetch_iddaa_market_config()
    except (requests.RequestException, ValueError):
        return []
    for template in IDDAA_EVENT_DETAIL_URLS:
        url = template.replace("{id}", str(event_id))
        try:
            response = mackolik_get(url, attempts=1, headers=iddaa_headers(), timeout=15)
            if response.status_code != 200:
                continue
            event = find_iddaa_event_in_payload(response.json(), event_id)
        except (requests.RequestException, ValueError):
            continue
        if event is None:
            continue
        markets = normalize_iddaa_match_markets([event], [event_id], [], market_config).get(str(event_id), [])
        if has_open_iddaa_option(markets):
            return markets
    return []


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_daily_matches_and_markets(sport="football"):
    sport_type = SPORT_TYPES[sport]
    with ThreadPoolExecutor(max_workers=4) as executor:
        matches_future = executor.submit(fetch_daily_matches, sport)
        events_future = executor.submit(fetch_iddaa_events, sport_type)
        market_config_future = executor.submit(fetch_iddaa_market_config)
        live_events_future = executor.submit(safe_iddaa_live_events, sport_type)

        matches = matches_future.result()
        live_events = live_events_future.result()
        try:
            events, _ = merge_iddaa_events(events_future.result(), live_events)
            market_config = market_config_future.result()
            markets = normalize_iddaa_match_markets(
                events,
                (match.get("iddaa_event_id") for match in matches),
                matches,
                market_config,
            )
        except (requests.RequestException, ValueError) as error:
            return matches, {}, error
    return matches, markets, None


def _mackolik_livedata(day):
    response = mackolik_get(
        MACKOLIK_LIVE_SCORES_URL,
        params={"date": day.strftime("%d/%m/%Y")},
        headers={
            **mackolik_headers(),
            "Referer": "https://arsiv.mackolik.com/Canli-Sonuclar",
        },
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    daily_matches = payload.get("m")
    if not isinstance(daily_matches, list):
        raise ValueError("Mackolik canlı maç verisi beklenmeyen biçimde geldi.")

    matches = []
    for item in daily_matches:
        if not isinstance(item, list) or len(item) < 38:
            continue

        competition = item[36]
        if not isinstance(competition, list) or len(competition) < 12:
            continue
        if competition[11] != 1:
            continue

        status = item[5]
        if status not in (0, 1, 2, 3, 4, 9):
            continue

        match_time = str(item[16] or "").strip()
        minute = str(item[6] or "").strip()
        if status == 2 or minute.upper() == "IY":
            status_label = "Devre Arası"
        elif status in (1, 3):
            status_label = f"{minute}'" if minute.isdigit() else (minute or "Canlı")
        elif status == 4:
            status_label = "Oynandı"
        elif status == 9:
            status_label = "Ertelendi"
        else:
            status_label = "Oynanacak"

        matches.append(
            {
                "match_id": str(item[0]),
                "home_id": item[1] if isinstance(item[1], int) else None,
                "away_id": item[3] if isinstance(item[3], int) else None,
                "iddaa_event_id": str(item[14] or ""),
                "home": str(item[2]),
                "away": str(item[4]),
                "home_logo": mackolik_team_logo(item[1]),
                "away_logo": mackolik_team_logo(item[3]),
                "score": str(item[7] or "").strip(),
                "time": match_time,
                "date": str(item[35] or "").strip().replace("/", "."),
                "country": str(competition[1] or "").strip(),
                "league": str(competition[3]),
                "league_label": " · ".join(
                    value
                    for value in (str(competition[1] or "").strip(), str(competition[3]).strip())
                    if value
                ),
                "is_live": status in (1, 2, 3),
                "is_finished": status == 4,
                "match_status": (
                    "finished"
                    if status == 4
                    else ("postponed" if status == 9 else ("live" if status in (1, 2, 3) else "upcoming"))
                ),
                "status_label": status_label,
            }
        )

    # Mackolik'in kendi sırası korunur (lig sırası + maç sırası); alfabetik/saat sıralaması yapılmaz.
    return matches


@ttl_cache(1, stale_ttl=0)
def fetch_mackolik_live_and_upcoming_matches():
    return _mackolik_livedata(today_tr())


@ttl_cache(12 * 3600, stale_ttl=7 * 24 * 3600)
def fetch_mackolik_past_day(day):
    return _mackolik_livedata(day)


def fetch_mackolik_livedata_history(team_id, requested_name, days=100):
    """Arama sayfası çalışmazken: canlı skor servisinin geçmiş günlerinden takımın biten maçlarını toplar."""
    today = today_tr()
    day_list = [today - timedelta(days=offset) for offset in range(1, days + 1)]
    failures = 0

    def load(day):
        nonlocal failures
        try:
            return fetch_mackolik_past_day(day)
        except (requests.RequestException, ValueError):
            failures += 1
            return []

    with ThreadPoolExecutor(max_workers=6) as executor:
        daily = list(executor.map(load, day_list))
    if failures > days // 2:
        raise ValueError("Mackolik geçmiş maç verileri alınamadı.")

    history = {}
    for day, matches in zip(day_list, daily):
        for match in matches:
            if not match["is_finished"] or team_id not in (match.get("home_id"), match.get("away_id")):
                continue
            if not SCORE_GOALS_PATTERN.match(match["score"] or ""):
                continue
            history.setdefault(day, []).append(
                {
                    "match_id": match["match_id"],
                    "date": day,
                    "url": "",
                    "statistics_url": "",
                    "home": match["home"],
                    "away": match["away"],
                    "score": match["score"],
                    "played": True,
                }
            )
    if not history:
        raise ValueError(f"Mackolik'te “{requested_name}” için son {days} günde oynanmış maç bulunamadı.")
    return history


# ----------------------------------------------------------------------------
# Sofascore (Mackolik hata verirse yedek kaynak)
# ----------------------------------------------------------------------------


def sofascore_headers():
    return {
        **mackolik_headers(),
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.sofascore.com/",
        "Origin": "https://www.sofascore.com",
    }


def sofascore_json(path, **params):
    response = None
    for base in (SOFASCORE_API_URL, "https://www.sofascore.com/api/v1"):
        response = mackolik_get(
            f"{base}{path}",
            attempts=2,
            params=params or None,
            headers=sofascore_headers(),
            timeout=15,
        )
        if response.status_code not in (403, 404):
            break
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as error:
        raise ValueError("Sofascore yanıtı okunamadı.") from error
    if not isinstance(payload, dict):
        raise ValueError("Sofascore yanıtı beklenmeyen biçimde geldi.")
    return payload


def sofascore_team_logo(team):
    team_id = (team or {}).get("id")
    return SOFASCORE_TEAM_IMAGE_URL.format(team_id=team_id) if isinstance(team_id, int) else ""


SOFASCORE_CATEGORY_TR = {
    "Europe": "Avrupa", "Turkey": "Türkiye", "Türkiye": "Türkiye", "USA": "ABD", "Spain": "İspanya",
    "England": "İngiltere", "Germany": "Almanya", "Italy": "İtalya", "France": "Fransa", "Greece": "Yunanistan",
    "Israel": "İsrail", "Russia": "Rusya", "Portugal": "Portekiz", "Netherlands": "Hollanda", "Belgium": "Belçika",
    "World": "Dünya", "Lithuania": "Litvanya", "Serbia": "Sırbistan", "Croatia": "Hırvatistan", "Poland": "Polonya",
    "Brazil": "Brezilya", "Argentina": "Arjantin", "Japan": "Japonya", "China": "Çin", "Australia": "Avustralya",
    "South America": "Güney Amerika", "North America": "Kuzey Amerika", "Asia": "Asya", "Africa": "Afrika",
}

BASKETBALL_PERIODS = {
    "1st quarter": "1. Çeyrek", "2nd quarter": "2. Çeyrek", "3rd quarter": "3. Çeyrek",
    "4th quarter": "4. Çeyrek", "1st half": "1. Yarı", "2nd half": "2. Yarı",
    "halftime": "Devre Arası", "overtime": "Uzatma", "ot": "Uzatma", "break": "Ara",
}


def sofascore_event_state(event, sport="football"):
    """(match_status, status_label, is_live, is_finished) döndürür."""
    status = event.get("status") or {}
    if sport == "basketball" and status.get("type") in ("inprogress", "interrupted"):
        description = str(status.get("description") or "").strip()
        return "live", BASKETBALL_PERIODS.get(description.lower(), description or "Canlı"), True, False
    status_type = status.get("type")
    code = status.get("code")
    if status_type == "finished":
        return "finished", "Oynandı", False, True
    if status_type in ("canceled", "postponed"):
        return "postponed", "Ertelendi" if status_type == "postponed" else "İptal", False, False
    if status_type in ("inprogress", "interrupted"):
        if code == 31:
            return "live", "Devre Arası", True, False
        period_start = (event.get("time") or {}).get("currentPeriodStartTimestamp")
        initial = (event.get("time") or {}).get("initial") or 0
        if isinstance(period_start, (int, float)):
            minute = int((time.time() - period_start) // 60 + initial // 60) + 1
            return "live", f"{max(minute, 1)}'", True, False
        return "live", status.get("description") or "Canlı", True, False
    return "upcoming", "Oynanacak", False, False


def sofascore_score(event):
    home = (event.get("homeScore") or {}).get("current")
    away = (event.get("awayScore") or {}).get("current")
    if isinstance(home, int) and isinstance(away, int):
        return f"{home} - {away}"
    return ""


def sofascore_event_start(event):
    timestamp = event.get("startTimestamp")
    if not isinstance(timestamp, (int, float)):
        raise ValueError("Sofascore maç saati okunamadı.")
    return datetime.fromtimestamp(timestamp, TR_TZ)


def sofascore_event_to_daily_match(event, sport="football"):
    home_team = event.get("homeTeam") or {}
    away_team = event.get("awayTeam") or {}
    if not home_team.get("name") or not away_team.get("name"):
        return None
    start = sofascore_event_start(event)
    tournament = event.get("tournament") or {}
    country = ((tournament.get("category") or {}).get("name") or "").strip()
    country = SOFASCORE_CATEGORY_TR.get(country, country)
    league = str(tournament.get("name") or "").strip()
    match_status, status_label, is_live, is_finished = sofascore_event_state(event, sport)
    return {
        "match_id": f"sf-{event.get('id')}",
        "iddaa_event_id": "",
        "home": str(home_team["name"]),
        "away": str(away_team["name"]),
        "home_logo": sofascore_team_logo(home_team),
        "away_logo": sofascore_team_logo(away_team),
        "score": sofascore_score(event),
        "time": start.strftime("%H:%M"),
        "date": start.strftime("%d.%m.%Y"),
        "country": country,
        "league": league,
        "league_label": " · ".join(value for value in (country, league) if value),
        "is_live": is_live,
        "is_finished": is_finished,
        "match_status": match_status,
        "status_label": status_label,
    }


@ttl_cache(1, stale_ttl=0)
def sofascore_scheduled_events(sport, day):
    payload = sofascore_json(f"/sport/{sport}/scheduled-events/{day.isoformat()}")
    return [event for event in payload.get("events") or [] if isinstance(event, dict)]


@ttl_cache(1, stale_ttl=0)
def fetch_sofascore_daily_matches(sport="football"):
    today = today_tr()
    events = []
    # Sofascore günü UTC'ye göre verir; Türkiye saatiyle bugünü yakalamak için dün + bugün çekilir.
    for day in (today - timedelta(days=1), today):
        try:
            events.extend(sofascore_scheduled_events(sport, day))
        except (requests.RequestException, ValueError):
            if day == today:
                raise

    def importance(event):
        tournament = event.get("tournament") or {}
        return (
            -(tournament.get("priority") or 0),
            tournament.get("id") or 0,
            event.get("startTimestamp") or 0,
        )

    seen = set()
    matches = []
    for event in sorted(events, key=importance):
        if event.get("id") in seen:
            continue
        seen.add(event.get("id"))
        try:
            match = sofascore_event_to_daily_match(event, sport)
        except ValueError:
            continue
        if match is None or match["date"] != today.strftime("%d.%m.%Y"):
            continue
        matches.append(match)
    if not matches:
        raise ValueError("Sofascore'dan bugünün maçları alınamadı.")
    return matches


def fetch_iddaa_basketball_matches():
    """Sofascore erişilemezse: iddaa.com basketbol bülteninden bugünün maçları (skor/durum bilgisi olmadan)."""
    today = today_tr()
    matches = []
    for event in fetch_iddaa_events(SPORT_TYPES["basketball"]):
        try:
            start = datetime.fromtimestamp(int(event["d"]), TR_TZ)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        if start.date() != today or not event.get("hn") or not event.get("an") or event.get("i") is None:
            continue
        league = str(event.get("ln") or event.get("lg") or "Basketbol").strip()
        matches.append(
            {
                "match_id": f"iddaa-{event['i']}",
                "iddaa_event_id": str(event["i"]),
                "home": str(event["hn"]),
                "away": str(event["an"]),
                "home_logo": "",
                "away_logo": "",
                "score": "",
                "time": start.strftime("%H:%M"),
                "date": start.strftime("%d.%m.%Y"),
                "country": "",
                "league": league,
                "league_label": league,
                "is_live": False,
                "is_finished": False,
                "match_status": "upcoming",
                "status_label": "Oynanacak",
            }
        )
    if not matches:
        raise ValueError("Bugün için basketbol maçı bulunamadı.")
    return matches


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_mackolik_modern_matches(sport, day):
    response = mackolik_get(MODERN_LIVE_URL, attempts=2,
                           params={'sports[]': 'Basketball' if sport == 'basketball' else 'Soccer',
                                   'matchDate': day.isoformat()},
                           headers=mackolik_headers(), timeout=(3.05, 10))
    response.raise_for_status()
    return modern_daily_matches(response.json(), sport, day)


def fetch_daily_matches(sport="football"):
    """Futbol: önce Mackolik, hata verirse Sofascore. Basketbol: Sofascore, hata verirse iddaa.com bülteni."""
    try:
        day = today_tr()
        with ThreadPoolExecutor(max_workers=2) as executor:
            current = executor.submit(fetch_mackolik_modern_matches, sport, day)
            previous = executor.submit(fetch_mackolik_modern_matches, sport, day - timedelta(days=1))
            matches = list(current.result())
            try:
                carry = [m for m in previous.result() if m['is_live']]
            except (requests.RequestException, ValueError):
                carry = []
        seen = {m['match_id'] for m in matches}
        matches.extend(m for m in carry if m['match_id'] not in seen)
        remember_team_logos(sport, matches)
        return matches
    except (requests.RequestException, ValueError):
        app.logger.warning('Maçkolik güncel liste alınamadı; yedek kaynak deneniyor (%s).', sport)
    if sport == "basketball":
        try:
            matches = fetch_sofascore_daily_matches("basketball")
        except (requests.RequestException, ValueError) as sofascore_error:
            app.logger.warning("Sofascore basketbol listesi alınamadı, iddaa.com deneniyor: %s", sofascore_error)
            try:
                matches = fetch_iddaa_basketball_matches()
            except (requests.RequestException, ValueError) as iddaa_error:
                app.logger.warning("iddaa.com basketbol listesi de alınamadı: %s", iddaa_error)
                raise sofascore_error
        remember_team_logos("basketball", matches)
        return matches

    try:
        matches = fetch_mackolik_live_and_upcoming_matches()
    except (requests.RequestException, ValueError) as mackolik_error:
        app.logger.warning("Mackolik maç listesi alınamadı, Sofascore deneniyor: %s", mackolik_error)
        try:
            matches = fetch_sofascore_daily_matches("football")
        except (requests.RequestException, ValueError) as sofascore_error:
            app.logger.warning("Sofascore maç listesi de alınamadı: %s", sofascore_error)
            raise mackolik_error
    remember_team_logos("football", matches)
    return matches


@ttl_cache(24 * 3600, stale_ttl=7 * 24 * 3600)
def sofascore_find_team(slug, requested_name):
    payload = sofascore_json("/search/all", q=requested_name)
    candidates = []
    for result in payload.get("results") or []:
        if not isinstance(result, dict) or result.get("type") != "team":
            continue
        entity = result.get("entity") or {}
        sport = (entity.get("sport") or {}).get("slug")
        if entity.get("id") is None or not entity.get("name") or sport not in (None, "football"):
            continue
        candidates.append(entity)

    for entity in candidates:
        try:
            if team_slug(entity["name"]) == slug:
                return entity["id"], entity["name"]
        except ValueError:
            continue
    raise ValueError(f"Sofascore'da “{requested_name}” takımı bulunamadı.")


@ttl_cache(60, stale_ttl=0)
def sofascore_team_events(team_id):
    events = []
    for path in ("last/0", "last/1", "next/0"):
        try:
            payload = sofascore_json(f"/team/{team_id}/events/{path}")
        except (requests.RequestException, ValueError):
            if path == "last/0":
                raise
            continue
        events.extend(event for event in payload.get("events") or [] if isinstance(event, dict))
    unique = {event.get("id"): event for event in events}
    return sorted(unique.values(), key=lambda event: event.get("startTimestamp") or 0)


def fetch_sofascore_team_history(slug, requested_name):
    """Mackolik geçmişiyle aynı biçimde: {tarih: [maçlar]}."""
    team_id, _ = sofascore_find_team(slug, requested_name)
    history = {}
    for event in sofascore_team_events(team_id):
        if (event.get("status") or {}).get("type") != "finished":
            continue
        score = sofascore_score(event)
        home_team = event.get("homeTeam") or {}
        away_team = event.get("awayTeam") or {}
        if not score or not home_team.get("name") or not away_team.get("name"):
            continue
        match_date = sofascore_event_start(event).date()
        # Kendi takımın adı Mackolik'teki yazımla eşleşsin diye istenen ad kullanılır.
        home_name = requested_name if home_team.get("id") == team_id else home_team["name"]
        away_name = requested_name if away_team.get("id") == team_id else away_team["name"]
        history.setdefault(match_date, []).append(
            {
                "match_id": f"sf-{event.get('id')}",
                "date": match_date,
                "url": "",
                "statistics_url": "",
                "home": home_name,
                "away": away_name,
                "score": score,
                "played": True,
            }
        )
    if not history:
        raise ValueError(f"Sofascore'da “{requested_name}” için oynanmış maç bulunamadı.")
    return history


def fetch_sofascore_team_fixtures(slug, requested_name):
    team_id, actual_team_name = sofascore_find_team(slug, requested_name)
    matches = []
    upcoming_match = None
    for event in sofascore_team_events(team_id):
        home_team = event.get("homeTeam") or {}
        away_team = event.get("awayTeam") or {}
        if not home_team.get("name") or not away_team.get("name"):
            continue
        try:
            start = sofascore_event_start(event)
        except ValueError:
            continue
        match_status, _, _, is_finished = sofascore_event_state(event)
        if match_status == "postponed":
            continue
        score = sofascore_score(event) if is_finished else ""
        result = ""
        if is_finished and score:
            home_goals, away_goals = map(int, SCORE_GOALS_PATTERN.match(score).groups())
            own, other = (home_goals, away_goals) if home_team.get("id") == team_id else (away_goals, home_goals)
            result = "Galibiyet" if own > other else ("Berabere" if own == other else "Mağlubiyet")
        home_ht = (event.get("homeScore") or {}).get("period1")
        away_ht = (event.get("awayScore") or {}).get("period1")
        tournament = event.get("tournament") or {}
        slug_part = event.get("slug") or ""
        custom_id = event.get("customId") or ""
        match = {
            "date": format_turkish_date(start.date()),
            "time": start.strftime("%H:%M"),
            "league": str(tournament.get("name") or ""),
            "home": home_team["name"],
            "home_logo": sofascore_team_logo(home_team),
            "score": score if is_finished and score else "-",
            "away": away_team["name"],
            "away_logo": sofascore_team_logo(away_team),
            "half_time": f"{home_ht} - {away_ht}" if isinstance(home_ht, int) and isinstance(away_ht, int) else "",
            "result": result,
            "url": (
                f"https://www.sofascore.com/football/match/{slug_part}/{custom_id}#id:{event.get('id')}"
                if slug_part and custom_id
                else ""
            ),
            "played": bool(is_finished and score),
            "statistics_url": "",
            "statistics": [],
            "statistics_error": False,
        }
        matches.append(match)
        if upcoming_match is None and not match["played"] and start.date() >= today_tr():
            upcoming_match = match

    if not matches:
        raise ValueError(f"Sofascore'da “{requested_name}” takımı için maç bulunamadı.")
    return actual_team_name, matches, upcoming_match, fixture_stats(matches)


def fixture_stats(matches):
    return {
        "wins": sum(match["played"] and match["result"] == "Galibiyet" for match in matches),
        "draws": sum(match["played"] and match["result"] == "Berabere" for match in matches),
        "losses": sum(match["played"] and match["result"] == "Mağlubiyet" for match in matches),
    }


def group_matches_by_league(matches, league_index=None):
    """Maçları lige göre gruplar; ligler ve maçlar kaynaktaki (Mackolik) sırayı korur."""
    groups = {}
    for match in matches:
        groups.setdefault(match["league_label"] or "Diğer", []).append(match)
    league_index = league_index or {}
    return [
        {"label": label, "order": league_index.get(label, position), "matches": items}
        for position, (label, items) in enumerate(groups.items())
    ]


def main_match_odds(markets):
    """Satır içinde gösterilecek 1 / X / 2 oranları."""
    three_way = [m for m in markets if len(m.get("options", [])) == 3]
    preferred = next(
        (m for m in three_way if "mac sonucu" in normalized_market_text(m.get("name", ""))),
        None,
    ) or next(
        (
            m
            for m in three_way
            if [normalized_market_text(o.get("name", "")) for o in m["options"]] in (["1", "x", "2"], ["1", "0", "2"])
        ),
        None,
    )
    if preferred is None:
        two_way = next(
            (
                m
                for m in markets
                if len(m.get("options", [])) == 2 and "mac sonucu" in normalized_market_text(m.get("name", ""))
            ),
            None,
        )
        if two_way is None:
            return []
        return [
            {"label": label, "odd": option.get("odd", "—")}
            for label, option in zip(["1", "2"], two_way["options"])
        ]
    labels = ["1", "X", "2"]
    return [{"label": label, "odd": option.get("odd", "—")} for label, option in zip(labels, preferred["options"])]



@app.route("/api/iddaa-debug")
def iddaa_debug_api():
    """Bir maçın iddaa verisinde neden görünmediğini anlamak için: /api/iddaa-debug?id=3299190&team=Fransa"""
    event_id = request.args.get("id", "").strip()
    team = request.args.get("team", "").strip()
    result = {"event_id": event_id, "team": team}
    try:
        events = merge_iddaa_events(fetch_iddaa_events(), safe_iddaa_live_events())[0]
    except (requests.RequestException, ValueError) as error:
        return jsonify({"error": f"iddaa events alınamadı: {error}"}), 502
    result["feed_event_count"] = len(events)
    by_id = {str(e.get("i")): e for e in events if isinstance(e, dict)}
    event = by_id.get(event_id)
    result["event_in_feed"] = event is not None
    if event is not None:
        markets = event.get("m")
        result["event_keys"] = sorted(event.keys())
        result["home_away"] = [event.get("hn"), event.get("an")]
        result["start"] = event.get("d")
        result["market_count"] = len(markets) if isinstance(markets, list) else None
        if isinstance(markets, list) and markets:
            first = markets[0]
            result["first_market_raw"] = {
                key: (value if key != "o" else value[:3] if isinstance(value, list) else value)
                for key, value in first.items()
            }
    if request.args.get("probe") and event_id:
        probes = []
        for template in IDDAA_EVENT_DETAIL_URLS:
            url = template.replace("{id}", event_id)
            try:
                response = mackolik_get(url, attempts=1, headers=iddaa_headers(), timeout=15)
                entry = {"url": url, "status": response.status_code}
                try:
                    body = response.json()
                    data = body.get("data") if isinstance(body, dict) else None
                    entry["top_keys"] = sorted(body.keys()) if isinstance(body, dict) else type(body).__name__
                    entry["data_type"] = type(data).__name__
                    entry["data_keys"] = sorted(data.keys())[:20] if isinstance(data, dict) else None
                    entry["has_markets"] = find_iddaa_event_in_payload(body, event_id) is not None
                except ValueError:
                    entry["body_start"] = (response.text or "")[:150]
            except requests.RequestException as error:
                entry = {"url": url, "error": str(error)[:150]}
            probes.append(entry)
        result["detail_endpoint_probe"] = probes
    if team:
        result["feed_events_with_team"] = [
            {"i": e.get("i"), "hn": e.get("hn"), "an": e.get("an"), "d": e.get("d"), "markets": len(e.get("m") or [])}
            for e in events
            if isinstance(e, dict)
            and (same_team_name(str(e.get("hn", "")), team) or same_team_name(str(e.get("an", "")), team))
        ][:10]
        try:
            result["mackolik_matches_with_team"] = [
                {
                    "match_id": m["match_id"], "iddaa_event_id": m["iddaa_event_id"],
                    "home": m["home"], "away": m["away"], "time": m["time"], "status": m["match_status"],
                }
                for m in fetch_daily_matches()
                if same_team_name(m["home"], team) or same_team_name(m["away"], team)
            ]
        except (requests.RequestException, ValueError):
            result["mackolik_matches_with_team"] = "alınamadı"
    return jsonify(result)


@app.route("/api/live-odds")
def live_odds_api():
    sport = request.args.get("sport", "football")
    if sport not in SPORT_TYPES:
        return jsonify({"error": "Geçersiz spor."}), 400
    try:
        matches, markets, odds_error = fetch_daily_matches_and_markets(sport)
    except (requests.RequestException, ValueError) as error:
        app.logger.warning("Canlı oranlar yenilenemedi: %s", error)
        return jsonify({"error": "Canlı oranlar şu anda yenilenemiyor."}), 502
    if odds_error is not None:
        app.logger.warning("Canlı oranlar yenilenemedi: %s", odds_error)
        return jsonify({"error": "iddaa.com oranlarına şu anda erişilemiyor."}), 502

    live_ids = {
        str(event.get("i"))
        for event in safe_iddaa_live_events(SPORT_TYPES[sport])
        if isinstance(event, dict) and event.get("i") is not None
    }
    odds = {}
    for match in matches:
        event_id = match.get("iddaa_event_id")
        if not event_id:
            continue
        event_markets = markets.get(event_id, [])
        odds[match["match_id"]] = {
            "iddaa_event_id": event_id,
            "main_odds": main_match_odds(event_markets),
            "markets": event_markets,
            "has_open_odds": has_open_iddaa_option(event_markets),
            "from_live_feed": event_id in live_ids,
        }
    response = jsonify({"updated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "odds": odds})
    response.headers["Cache-Control"] = "no-store"
    return response


@ttl_cache(60, stale_ttl=0)
def archived_favorite_day(sport, day):
    return fetch_mackolik_modern_matches(sport, day)


def favorite_history_day(sport, day):
    if day == today_tr() - timedelta(days=1):
        return fetch_mackolik_modern_matches(sport, day)
    return archived_favorite_day(sport, day)


def selected_match_day():
    raw = request.args.get('date', '').strip()
    try:
        return date.fromisoformat(raw) if raw else today_tr()
    except ValueError:
        return today_tr()


def matches_for_day(sport, day):
    if day == today_tr():
        return fetch_daily_matches(sport)
    return favorite_history_day(sport, day)


@app.route("/api/live-matches", methods=['GET', 'POST'])
def live_matches_api():
    sport = request.args.get("sport", "football")
    if sport not in SPORT_TYPES:
        return jsonify({"error": "Geçersiz spor."}), 400
    day_selected = selected_match_day()
    try:
        matches = matches_for_day(sport, day_selected)
    except requests.RequestException as error:
        app.logger.warning("Canlı Mackolik verisi yenilenemedi: %s", error)
        return jsonify({"error": "Canlı maç verisi şu anda yenilenemiyor."}), 502
    except ValueError:
        app.logger.warning("Canlı Mackolik verisi çözümlenemedi.")
        return jsonify({"error": "Canlı maç verisi şu anda okunamıyor."}), 502

    favorite_matches = list(matches)
    if day_selected != today_tr():
        try:
            current = fetch_daily_matches(sport)
            known = {str(m['match_id']) for m in current}
            favorite_matches = current + [m for m in favorite_matches if str(m['match_id']) not in known]
        except (requests.RequestException, ValueError):
            pass
    body = request.get_json(silent=True) or {} if request.method == 'POST' else {}
    saved = body.get('favorites', []) if isinstance(body, dict) else []
    if isinstance(saved, list):
        previous = set()
        for item in saved[:100]:
            if not isinstance(item, dict):
                continue
            try:
                day = datetime.strptime(str(item.get('date', '')), '%d.%m.%Y').date()
            except ValueError:
                continue
            if today_tr() - timedelta(days=90) <= day < today_tr():
                previous.add(day)
        def historical(day):
            try:
                candidates = favorite_history_day(sport, day)
                return [m for m in candidates if any(isinstance(f, dict) and f.get('date') == m['date'] and
                        (str(f.get('match_id')) == str(m['match_id']) or
                         (f.get('iddaa_event_id') and str(f['iddaa_event_id']) == str(m.get('iddaa_event_id'))) or
                         (f.get('home') == m['home'] and f.get('away') == m['away'] and f.get('time') == m['time']))
                        for f in saved[:100])]
            except (requests.RequestException, ValueError):
                return []
        if previous:
            known = {str(m['match_id']) for m in favorite_matches}
            with ThreadPoolExecutor(max_workers=3) as executor:
                for historic in executor.map(historical, sorted(previous, reverse=True)[:7]):
                    for item in historic:
                        if str(item['match_id']) not in known:
                            favorite_matches.append(item)
                            known.add(str(item['match_id']))
    league_key = request.args.get('lig', '').strip()
    search_text = fold_text(request.args.get('ara', ''))
    spec = next((item for item in SPORT_MENU[sport]['leagues'] if item['key'] == league_key), None)
    if spec:
        matches = [m for m in matches if match_in_league(m, spec)]
    elif search_text:
        matches = [m for m in matches if search_text in fold_text(m['home']) or search_text in fold_text(m['away']) or search_text in fold_text(m['league_label'])]
    response = jsonify(
        {
            "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "day": day_selected.strftime('%d.%m.%Y'),
            "matches": matches,
            "favorite_matches": favorite_matches,
        }
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/healthz")
def health_check():
    response = jsonify({"status": "ok"})
    response.headers["Cache-Control"] = "no-store"
    return response


@ttl_cache(60, stale_ttl=0)
def fetch_mackolik_team_matches(slug, requested_name):
    search_response = mackolik_get(
        MACKOLIK_SEARCH_URL,
        params={"keywords": requested_name},
        headers=mackolik_headers(),
        attempts=2,
        timeout=20,
    )
    search_response.raise_for_status()
    search_soup = BeautifulSoup(search_response.text, "html.parser")
    team_link = None

    for candidate in search_soup.select('a[href*="/r/takim/"]'):
        name_element = candidate.select_one(".widget-search__name")
        candidate_name = name_element.get_text(" ", strip=True) if name_element else candidate.get_text(" ", strip=True)
        try:
            candidate_slug = team_slug(candidate_name)
        except ValueError:
            continue
        if candidate_slug == slug:
            team_link = urljoin("https://www.mackolik.com", candidate.get("href"))
            break

    if team_link is None:
        raise ValueError(f"Mackolik'te “{requested_name}” takımı bulunamadı.")

    team_response = mackolik_get(
        team_link,
        headers=mackolik_headers(),
        attempts=2,
        timeout=20,
    )
    team_response.raise_for_status()
    team_soup = BeautifulSoup(team_response.text, "html.parser")
    team_matches = {}

    for match_link in team_soup.select("a.p0c-team-matches__button[href*='/mac/']"):
        row = match_link.find_parent("td")
        if row is None:
            continue

        day_month = match_link.select_one(".p0c-team-matches__match-date--day-month")
        year_element = match_link.select_one(".p0c-team-matches__match-date--year")
        if day_month is None or year_element is None:
            continue

        day, month = day_month.get_text(strip=True).split(".")
        match_date = date(int(year_element.get_text(strip=True)), int(month), int(day))
        match_id = MACKOLIK_MATCH_ID_PATTERN.search(match_link.get("href", ""))
        if match_id is None:
            continue

        match_path = match_link.get("href").rsplit("/mac/", 1)[1]
        match_slug = match_path.rsplit("/", 1)[0]
        team_names = row.select(".p0c-team-matches__team-full-name")
        home_name = team_names[0].get_text(" ", strip=True) if len(team_names) > 0 else ""
        away_name = team_names[1].get_text(" ", strip=True) if len(team_names) > 1 else ""
        home_score_element = row.select_one(".p0c-team-matches__team--home .p0c-team-matches__score")
        away_score_element = row.select_one(".p0c-team-matches__team--away .p0c-team-matches__score")
        home_score = home_score_element.get_text(strip=True) if home_score_element else ""
        away_score = away_score_element.get_text(strip=True) if away_score_element else ""
        score = f"{home_score} - {away_score}" if home_score.isdigit() and away_score.isdigit() else ""
        competition = ""
        header_row = match_link.find_parent("tr")
        if header_row is not None:
            for previous in header_row.find_previous_siblings("tr"):
                if previous.select_one("a.p0c-team-matches__button"):
                    continue
                header_text = previous.get_text(" ", strip=True)
                if header_text:
                    competition = header_text
                    break
        if not competition:
            heading = match_link.find_previous(class_=re.compile(r"competition|tournament|league", re.I))
            if heading is not None:
                competition = heading.get_text(" ", strip=True)
        competition = competition[:60]
        team_matches.setdefault(match_date, []).append(
            {
                "match_id": match_id.group(1),
                "competition": competition,
                "date": match_date,
                "url": urljoin(team_link, match_link.get("href", "")),
                "statistics_url": (
                    f"https://www.mackolik.com/mac/{match_slug}/istatistik/{match_id.group(1)}"
                ),
                "home": home_name,
                "away": away_name,
                "score": score,
                "played": bool(score),
            }
        )

    return team_matches


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_match_statistics(stats_url):
    response = mackolik_get(
        stats_url,
        headers=mackolik_headers(),
        timeout=(3.05, 8),
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    statistics = []
    for table in soup.select(".Opta-Stats-Bars"):
        rows = table.select("tr")
        for index, row in enumerate(rows):
            label_element = row.select_one(".Opta-Stats-Bars-Text")
            if label_element is None or index + 1 >= len(rows):
                continue

            values = rows[index + 1].select("td.Opta-Outer")
            if len(values) < 2:
                continue

            statistics.append(
                {
                    "home": values[0].get_text(" ", strip=True),
                    "label": label_element.get_text(" ", strip=True),
                    "away": values[-1].get_text(" ", strip=True),
                }
            )

    return statistics


@app.route("/api/match-statistics")
def match_statistics_api():
    stats_url = request.args.get("url", "")
    parsed_url = urlparse(stats_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.netloc != "www.mackolik.com"
        or parsed_url.query
        or parsed_url.fragment
        or not re.fullmatch(r"/mac/[^/]+/istatistik/[a-z0-9]+", parsed_url.path)
    ):
        return jsonify({"error": "Geçersiz Mackolik istatistik adresi."}), 400

    try:
        statistics = fetch_match_statistics(stats_url)
    except requests.RequestException as error:
        app.logger.warning("Mackolik maç istatistikleri alınamadı (%s): %s", stats_url, error)
        return jsonify({"error": "Mackolik maç istatistiklerine şu anda erişilemiyor."}), 502

    response = jsonify({"statistics": statistics})
    response.headers["Cache-Control"] = "no-store"
    return response


def fetch_mackolik_team_fixtures(slug, requested_name):
    history = fetch_mackolik_team_matches(slug, requested_name)
    actual_team_name = requested_name
    matches = []
    for match_date in sorted(history):
        for item in history[match_date]:
            for candidate in (item["home"], item["away"]):
                try:
                    if team_slug(candidate) == slug:
                        actual_team_name = candidate
                except ValueError:
                    continue

    for match_date in sorted(history):
        for item in history[match_date]:
            score = item["score"] if item["played"] else ""
            result = ""
            if score:
                home_goals, away_goals = map(int, SCORE_GOALS_PATTERN.match(score).groups())
                is_home = same_team_name(item["home"], actual_team_name)
                own, other = (home_goals, away_goals) if is_home else (away_goals, home_goals)
                result = "Galibiyet" if own > other else ("Berabere" if own == other else "Mağlubiyet")
            matches.append(
                {
                    "date": format_turkish_date(match_date),
                    "time": "",
                    "league": item.get("competition", ""),
                    "home": item["home"],
                    "home_logo": "",
                    "score": score or "-",
                    "away": item["away"],
                    "away_logo": "",
                    "half_time": "",
                    "result": result,
                    "url": item["url"],
                    "played": bool(score),
                    "statistics_url": item["statistics_url"] if item["played"] else "",
                    "statistics": [],
                    "statistics_error": False,
                    "_date": match_date,
                }
            )

    if not matches:
        raise ValueError(f"Mackolik'te “{requested_name}” takımı için maç bulunamadı.")

    today = today_tr()
    upcoming_match = next((m for m in matches if not m["played"] and m["_date"] >= today), None)
    for match in matches:
        match.pop("_date")
    return actual_team_name, matches, upcoming_match, fixture_stats(matches)


def fetch_team_fixtures(slug, requested_name, include_statistics=True):
    """Önce Mackolik; hata verirse Sofascore."""
    try:
        return fetch_mackolik_team_fixtures(slug, requested_name)
    except (requests.RequestException, ValueError) as mackolik_error:
        app.logger.warning(
            "Mackolik takım fikstürü alınamadı (%s): %s. Sofascore deneniyor.",
            requested_name,
            mackolik_error,
        )
        try:
            return fetch_sofascore_team_fixtures(slug, requested_name)
        except (requests.RequestException, ValueError) as sofascore_error:
            app.logger.warning("Sofascore takım fikstürü de alınamadı (%s): %s", requested_name, sofascore_error)
            if isinstance(sofascore_error, requests.RequestException):
                raise sofascore_error
            if isinstance(mackolik_error, requests.RequestException):
                raise mackolik_error
            raise ValueError(f"“{requested_name}” takımı Mackolik ve Sofascore'da bulunamadı.")


def team_goal_profile(team_name, matches):
    goals_for = 0
    goals_against = 0
    games = 0

    for match in matches:
        if not match["played"]:
            continue

        score = SCORE_GOALS_PATTERN.match(match["score"])
        if score is None:
            continue

        home_goals, away_goals = map(int, score.groups())
        if match["home"].casefold() == team_name.casefold():
            goals_for += home_goals
            goals_against += away_goals
            games += 1
        elif match["away"].casefold() == team_name.casefold():
            goals_for += away_goals
            goals_against += home_goals
            games += 1

    if not games:
        raise ValueError(f"{team_name} için tahmin oluşturacak oynanmış maç verisi bulunamadı.")

    return {
        "games": games,
        "goals_for_per_game": goals_for / games,
        "goals_against_per_game": goals_against / games,
    }


def poisson_probability(goals, expected_goals):
    return exp(-expected_goals) * expected_goals**goals / factorial(goals)


def predict_match(home_team, home_matches, away_team, away_matches):
    home_profile = team_goal_profile(home_team, home_matches)
    away_profile = team_goal_profile(away_team, away_matches)
    expected_home_goals = (home_profile["goals_for_per_game"] + away_profile["goals_against_per_game"]) / 2
    expected_away_goals = (away_profile["goals_for_per_game"] + home_profile["goals_against_per_game"]) / 2
    max_goals = 15
    home_probabilities = [poisson_probability(goals, expected_home_goals) for goals in range(max_goals + 1)]
    away_probabilities = [poisson_probability(goals, expected_away_goals) for goals in range(max_goals + 1)]

    home_win = draw = away_win = over_2_5 = 0.0
    total_probability = sum(home_probabilities) * sum(away_probabilities)
    most_likely_score = (0, 0)
    most_likely_score_probability = -1.0
    for home_goals, home_probability in enumerate(home_probabilities):
        for away_goals, away_probability in enumerate(away_probabilities):
            probability = home_probability * away_probability
            if home_goals > away_goals:
                home_win += probability
            elif home_goals == away_goals:
                draw += probability
            else:
                away_win += probability

            if home_goals + away_goals > 2:
                over_2_5 += probability
            if probability > most_likely_score_probability:
                most_likely_score = (home_goals, away_goals)
                most_likely_score_probability = probability

    outcome_probabilities = [home_win, draw, away_win]
    outcome_percentages = [probability / total_probability * 100 for probability in outcome_probabilities]
    rounded_outcomes = [int(probability) for probability in outcome_percentages]
    remaining_percentage_points = 100 - sum(rounded_outcomes)
    for index in sorted(
        range(len(outcome_percentages)),
        key=lambda item: outcome_percentages[item] - rounded_outcomes[item],
        reverse=True,
    )[:remaining_percentage_points]:
        rounded_outcomes[index] += 1

    winner = max(
        (
            (home_win, home_team),
            (draw, "Beraberlik"),
            (away_win, away_team),
        ),
        key=lambda outcome: outcome[0],
    )[1]

    return {
        "home_team": home_team,
        "away_team": away_team,
        "home_expected_goals": round(expected_home_goals, 1),
        "away_expected_goals": round(expected_away_goals, 1),
        "predicted_score": f"{most_likely_score[0]} - {most_likely_score[1]}",
        "predicted_score_probability": round(most_likely_score_probability / total_probability * 100),
        "home_win_probability": rounded_outcomes[0],
        "draw_probability": rounded_outcomes[1],
        "away_win_probability": rounded_outcomes[2],
        "over_2_5_probability": round(over_2_5 / total_probability * 100),
        "under_2_5_probability": round((total_probability - over_2_5) / total_probability * 100),
        "home_games": home_profile["games"],
        "away_games": away_profile["games"],
        "most_likely_outcome": winner,
    }


def normalized_market_text(value):
    normalized = unicodedata.normalize(
        "NFKD",
        str(value).casefold().translate(str.maketrans({"ı": "i"})),
    )
    return "".join(character for character in normalized if not unicodedata.combining(character))


def recent_team_results(team_name, matches_by_date, before_date, venue=None):
    matches = [
        match
        for match_date, dated_matches in matches_by_date.items()
        if match_date < before_date
        for match in dated_matches
        if match.get("played")
        and (
            same_team_name(match["home"], team_name)
            if venue == "home"
            else same_team_name(match["away"], team_name)
            if venue == "away"
            else same_team_name(match["home"], team_name) or same_team_name(match["away"], team_name)
        )
    ]
    matches.sort(key=lambda match: match["date"], reverse=True)
    return matches[:5]


def summarize_team_form(team_name, matches):
    results = []
    goals_for = []
    goals_against = []
    for match in matches:
        score = SCORE_GOALS_PATTERN.match(match["score"])
        if score is None:
            continue
        home_goals, away_goals = map(int, score.groups())
        is_home = same_team_name(match["home"], team_name)
        team_goals, opponent_goals = (
            (home_goals, away_goals) if is_home else (away_goals, home_goals)
        )
        goals_for.append(team_goals)
        goals_against.append(opponent_goals)
        results.append(
            "G" if team_goals > opponent_goals else ("B" if team_goals == opponent_goals else "M")
        )

    count = len(results)
    if not count:
        return {
            "team": team_name,
            "count": 0,
            "form": "Veri yok",
            "wins": 0,
            "draws": 0,
            "losses": 0,
            "goals_for": 0.0,
            "goals_against": 0.0,
        }

    return {
        "team": team_name,
        "count": count,
        "form": " · ".join(reversed(results)),
        "wins": results.count("G"),
        "draws": results.count("B"),
        "losses": results.count("M"),
        "goals_for": sum(goals_for) / count,
        "goals_against": sum(goals_against) / count,
    }


def expected_goals_from_form(team_overall, team_venue, opponent_overall, opponent_venue):
    venue_weight = 0.6 * min(team_venue["count"] / 3, 1)
    defense_venue_weight = 0.6 * min(opponent_venue["count"] / 3, 1)
    team_attack = (
        team_venue["goals_for"] * venue_weight
        + team_overall["goals_for"] * (1 - venue_weight)
    )
    opponent_defense = (
        opponent_venue["goals_against"] * defense_venue_weight
        + opponent_overall["goals_against"] * (1 - defense_venue_weight)
    )
    return max(0.05, (team_attack + opponent_defense) / 2)


def build_score_probabilities(home_goals, away_goals, multiplier=1.0):
    home_probabilities = [
        poisson_probability(goals, home_goals * multiplier) for goals in range(13)
    ]
    away_probabilities = [
        poisson_probability(goals, away_goals * multiplier) for goals in range(13)
    ]
    total = sum(home_probabilities) * sum(away_probabilities)
    return {
        (home_score, away_score): home_probability * away_probability / total
        for home_score, home_probability in enumerate(home_probabilities)
        for away_score, away_probability in enumerate(away_probabilities)
    }


def score_outcome(home_goals, away_goals):
    return "1" if home_goals > away_goals else ("0" if home_goals == away_goals else "2")


def market_option_probability(
    market_name,
    option_name,
    full_time_scores,
    first_half_scores,
    second_half_scores,
):
    market = normalized_market_text(market_name)
    option = normalized_market_text(option_name)
    is_first_half = "1. yari" in market or "ilk yari" in market
    is_second_half = "2. yari" in market or "ikinci yari" in market
    scores = (
        first_half_scores
        if is_first_half
        else second_half_scores
        if is_second_half
        else full_time_scores
    )
    if "handikap" in market or "korner" in market:
        return None
    threshold_match = re.search(r"(\d+(?:[.,]\d+)?)\s*$", market)
    threshold = float(threshold_match.group(1).replace(",", ".")) if threshold_match else None
    total_weight = 0.0
    matched_weight = 0.0

    for (home_goals, away_goals), probability in scores.items():
        total_weight += probability
        total_goals = home_goals + away_goals
        outcome = score_outcome(home_goals, away_goals)
        both_scored = home_goals > 0 and away_goals > 0
        selected = False

        if "ve karsilikli gol" in market and ("alt" in option or "ust" in option):
            if threshold is None:
                continue
            totals_selected = (
                ("alt" in option and total_goals < threshold)
                or ("ust" in option and total_goals > threshold)
            )
            goals_selected = (
                both_scored if option.endswith("var") else not both_scored if option.endswith("yok") else False
            )
            selected = totals_selected and goals_selected
        elif "ve alt" in option or "ve ust" in option:
            if threshold is None:
                continue
            selected = (
                (("alt" in option) and total_goals < threshold)
                or (("ust" in option) and total_goals > threshold)
            )
            result_match = re.match(r"^(1|0|2)\s+ve\s+(?:alt|ust)", option)
            both_goals_match = re.search(r"\b(var|yok)$", option)
            if result_match:
                selected = selected and outcome == result_match.group(1)
            elif both_goals_match:
                selected = selected and (
                    both_scored if both_goals_match.group(1) == "var" else not both_scored
                )
        elif "ve var" in option or "ve yok" in option:
            selected = both_scored if option.endswith("var") else not both_scored
            result_match = re.match(r"^(1|0|2)\s+ve\s+(?:var|yok)", option)
            if result_match:
                selected = selected and outcome == result_match.group(1)
        elif "cifte sans" in market:
            outcomes = set(re.findall(r"\b[012]\b", option))
            selected = bool(outcomes) and outcome in outcomes
        elif "karsilikli gol" in market:
            selected = both_scored if option in ("var", "evet") else not both_scored if option in ("yok", "hayir") else False
        elif "mac sonucu" in market or "yari sonucu" in market:
            selected = option == outcome
        elif "tek/cift" in market:
            is_odd = total_goals % 2 == 1
            selected = is_odd if option == "tek" else not is_odd if option == "cift" else False
        elif "alt" in market or "ust" in market or "toplam gol" in market:
            if "korner" in market:
                continue
            home_total = "ev sahibi" in market
            away_total = "deplasman" in market
            measured_total = home_goals if home_total else away_goals if away_total else total_goals
            if re.fullmatch(r"\d+-\d+\s*gol", option):
                bounds = re.match(r"(\d+)-(\d+)", option)
                selected = bool(bounds) and int(bounds.group(1)) <= measured_total <= int(bounds.group(2))
            elif re.match(r"\d+\+\s*gol", option):
                lower_bound = int(re.match(r"(\d+)\+", option).group(1))
                selected = measured_total >= lower_bound
            elif threshold is not None:
                selected = (
                    (option == "alt" and measured_total < threshold)
                    or (option == "ust" and measured_total > threshold)
                )
        else:
            continue

        if selected:
            matched_weight += probability

    return matched_weight / total_weight if total_weight else None


def is_simple_market(candidate):
    """Birleşik (ör. '0 ve Yok', 'MS ve Alt/Üst') ve yarı/korner marketlerini dışarıda bırakır."""
    market = normalized_market_text(candidate["market"])
    option = normalized_market_text(candidate["option"])
    if re.search(r"\bve\b", option) or re.search(r"\bve\b", market):
        return False
    if "yari" in market:
        return False
    if re.search(r"\d+\s*-\s*\d+|\d+\+", option):  # 0-1 gol, 4+ gol gibi aralıklar
        return False
    if "ev sahibi" in market or "deplasman" in market:  # takım toplamları
        return False
    return True


def choose_sensible_pick(candidates):
    """Oynanması mantıklı seçenek: yeterince olası, oranı ne düşük ne absürt yüksek."""
    simple = [c for c in candidates if is_simple_market(c)]

    def score(candidate):
        # Olasılık ana kriter; makul değer avantajı (en fazla %15) küçük bonus olur.
        return candidate["probability"] + min(max(candidate["edge"], 0), 15)

    tiers = [
        (
            lambda c: c["probability"] >= 55 and 1.40 <= float(c["odd"].replace(",", ".")) <= 2.60 and c["edge"] >= 0,
            "Dengeli seçim: yüksek olasılık, makul oran, pozitif beklenti",
        ),
        (
            lambda c: c["probability"] >= 50 and 1.35 <= float(c["odd"].replace(",", ".")) <= 2.80 and c["edge"] >= -5,
            "Dengeli seçim: yüksek olasılık, makul oran",
        ),
        (
            lambda c: c["probability"] >= 45 and float(c["odd"].replace(",", ".")) >= 1.25,
            "En makul seçenek: en yüksek olasılıklı, oranı kabul edilebilir",
        ),
    ]
    for condition, label in tiers:
        pool = [c for c in simple if condition(c)]
        if pool:
            return max(pool, key=lambda c: (score(c), c["probability"])), label

    fallback = simple or candidates
    return max(fallback, key=lambda c: c["probability"]), "En yüksek model olasılığı; dengeli bir seçenek bulunamadı"


MODEL_ONLY_MARKETS = [
    {"name": "Maç Sonucu", "options": [{"name": "1", "odd": "2,00"}, {"name": "0", "odd": "2,00"}, {"name": "2", "odd": "2,00"}]},
    {"name": "Çifte Şans", "options": [{"name": "1-0", "odd": "2,00"}, {"name": "1-2", "odd": "2,00"}, {"name": "0-2", "odd": "2,00"}]},
    {"name": "Alt/Üst 1.5", "options": [{"name": "Alt", "odd": "2,00"}, {"name": "Üst", "odd": "2,00"}]},
    {"name": "Alt/Üst 2.5", "options": [{"name": "Alt", "odd": "2,00"}, {"name": "Üst", "odd": "2,00"}]},
    {"name": "Alt/Üst 3.5", "options": [{"name": "Alt", "odd": "2,00"}, {"name": "Üst", "odd": "2,00"}]},
    {"name": "Karşılıklı Gol", "options": [{"name": "Var", "odd": "2,00"}, {"name": "Yok", "odd": "2,00"}]},
]


def recommend_iddaa_bet(
    home_team,
    away_team,
    home_matches,
    away_matches,
    kickoff_date,
    markets,
):
    home_recent = recent_team_results(home_team, home_matches, kickoff_date)
    home_at_home = recent_team_results(home_team, home_matches, kickoff_date, venue="home")
    away_recent = recent_team_results(away_team, away_matches, kickoff_date)
    away_away = recent_team_results(away_team, away_matches, kickoff_date, venue="away")
    home_form = summarize_team_form(home_team, home_recent)
    home_venue_form = summarize_team_form(home_team, home_at_home)
    away_form = summarize_team_form(away_team, away_recent)
    away_venue_form = summarize_team_form(away_team, away_away)

    if not home_recent or not away_recent:
        raise ValueError("Tahmin için iki takımın da Mackolik'te oynanmış maç verisi bulunamadı.")

    home_expected_goals = expected_goals_from_form(
        home_form, home_venue_form, away_form, away_venue_form
    )
    away_expected_goals = expected_goals_from_form(
        away_form, away_venue_form, home_form, home_venue_form
    )

    h2h_matches = {}
    for history in (home_matches, away_matches):
        for dated_matches in history.values():
            for match in dated_matches:
                if (
                    match.get("played")
                    and match["date"] < kickoff_date
                    and (
                        (
                            same_team_name(match["home"], home_team)
                            and same_team_name(match["away"], away_team)
                        )
                        or (
                            same_team_name(match["home"], away_team)
                            and same_team_name(match["away"], home_team)
                        )
                    )
                ):
                    h2h_matches[match["match_id"]] = match
    h2h_recent = sorted(
        h2h_matches.values(),
        key=lambda match: match["date"],
        reverse=True,
    )[:5]
    h2h_home_form = summarize_team_form(home_team, h2h_recent)
    h2h_away_form = summarize_team_form(away_team, h2h_recent)
    if h2h_recent:
        h2h_weight = min(0.2, 0.08 * len(h2h_recent))
        home_expected_goals = (
            home_expected_goals * (1 - h2h_weight) + h2h_home_form["goals_for"] * h2h_weight
        )
        away_expected_goals = (
            away_expected_goals * (1 - h2h_weight) + h2h_away_form["goals_for"] * h2h_weight
        )

    full_time_scores = build_score_probabilities(home_expected_goals, away_expected_goals)
    first_half_scores = build_score_probabilities(
        home_expected_goals,
        away_expected_goals,
        multiplier=0.45,
    )
    second_half_scores = build_score_probabilities(
        home_expected_goals,
        away_expected_goals,
        multiplier=0.45,
    )
    odds_estimated = not markets
    if odds_estimated:
        markets = MODEL_ONLY_MARKETS
    candidates = []
    for market in markets:
        for option in market.get("options", []):
            probability = market_option_probability(
                market["name"],
                option["name"],
                full_time_scores,
                first_half_scores,
                second_half_scores,
            )
            try:
                odd = float(option["odd"].replace(",", "."))
            except (AttributeError, ValueError):
                continue
            if probability is None or odd <= 1:
                continue

            if odds_estimated:
                # iddaa.com oran vermiyor: oran yerine modelin adil oranı kullanılır, değer avantajı hesaplanmaz.
                if probability <= 0.005:
                    continue
                odd = max(1.01, 1 / probability)
                candidates.append(
                    {
                        "market": market["name"],
                        "option": option["name"],
                        "odd": f"{odd:.2f}".replace(".", ","),
                        "probability": round(probability * 100, 1),
                        "implied_probability": round(probability * 100, 1),
                        "edge": 0.0,
                    }
                )
                continue

            candidates.append(
                {
                    "market": market["name"],
                    "option": option["name"],
                    "odd": option["odd"],
                    "probability": round(probability * 100, 1),
                    "implied_probability": round(100 / odd, 1),
                    "edge": round((probability * odd - 1) * 100, 1),
                }
            )

    if not candidates:
        raise ValueError("iddaa.com oranları içinde modelin hesaplayabildiği bir bahis seçeneği bulunamadı.")

    recommended, recommendation_type = choose_sensible_pick(candidates)

    alternatives = sorted(
        candidates,
        key=lambda candidate: (candidate["probability"], candidate["edge"]),
        reverse=True,
    )[:5]
    h2h_summary = [
        {
            "date": match["date"].strftime("%d.%m.%Y"),
            "home": match["home"],
            "score": match["score"],
            "away": match["away"],
        }
        for match in h2h_recent
    ]
    return {
        "home_team": home_team,
        "away_team": away_team,
        "home_form": home_form,
        "home_venue_form": home_venue_form,
        "away_form": away_form,
        "away_venue_form": away_venue_form,
        "h2h_home_form": h2h_home_form,
        "h2h_away_form": h2h_away_form,
        "h2h_matches": h2h_summary,
        "home_expected_goals": round(home_expected_goals, 2),
        "away_expected_goals": round(away_expected_goals, 2),
        "full_time_scores": full_time_scores,
        "odds_estimated": odds_estimated,
        "recommended": recommended,
        "recommendation_type": recommendation_type,
        "alternatives": alternatives,
        "analyzed_market_count": len(candidates),
    }


def fetch_team_history(slug, requested_name, team_id=None):
    """Sıra: Mackolik arama → Mackolik canlı skor geçmişi → Sofascore."""
    try:
        return fetch_mackolik_team_matches(slug, requested_name)
    except (requests.RequestException, ValueError) as mackolik_error:
        app.logger.warning("Mackolik takım geçmişi alınamadı (%s): %s", requested_name, mackolik_error)

    if team_id is not None:
        try:
            return fetch_mackolik_livedata_history(team_id, requested_name)
        except (requests.RequestException, ValueError) as livedata_error:
            app.logger.warning("Mackolik geçmiş günlerden de alınamadı (%s): %s", requested_name, livedata_error)

    try:
        return fetch_sofascore_team_history(slug, requested_name)
    except (requests.RequestException, ValueError) as sofascore_error:
        app.logger.warning("Sofascore takım geçmişi de alınamadı (%s): %s", requested_name, sofascore_error)
        raise sofascore_error


def analyze_mackolik_fixture(match):
    if not match.get("iddaa_event_id"):
        raise ValueError("Bu maç iddaa.com bahis bülteniyle eşleştirilemedi.")

    match_date_parts = match["date"].replace(".", "/").split("/")
    if len(match_date_parts) != 3:
        raise ValueError("Maç tarihi analiz için okunamadı.")
    day, month, year = map(int, match_date_parts)
    kickoff_date = date(year, month, day)

    home_slug = team_slug(match["home"])
    away_slug = team_slug(match["away"])
    if home_slug == away_slug:
        raise ValueError("Aynı takım eşleşmesi için analiz oluşturulamıyor.")

    home_history = fetch_team_history(home_slug, match["home"], match.get("home_id"))
    away_history = fetch_team_history(away_slug, match["away"], match.get("away_id"))
    markets_by_id = fetch_iddaa_match_markets([match["iddaa_event_id"]])
    markets = markets_by_id.get(match["iddaa_event_id"], [])
    if not has_open_iddaa_option(markets):
        markets = fetch_iddaa_event_markets(match["iddaa_event_id"])
    if not has_open_iddaa_option(markets):
        markets = []  # oran alınamadı: analiz modelin adil oranlarıyla yapılır

    prediction = recommend_iddaa_bet(
        match["home"],
        match["away"],
        home_history,
        away_history,
        kickoff_date,
        markets,
    )
    return prediction, markets


# ---------------------------------------------------------------------------
# İddaa botu sohbeti: kullanıcının bahis sorusunu modelin skor dağılımıyla yorumlar
# ---------------------------------------------------------------------------
_ANALYSIS_CACHE = {}
ANALYSIS_CACHE_SECONDS = 900


def cache_analysis(match_id, match, prediction, markets):
    now = time.time()
    for key in [k for k, v in _ANALYSIS_CACHE.items() if now - v["time"] > ANALYSIS_CACHE_SECONDS]:
        _ANALYSIS_CACHE.pop(key, None)
    _ANALYSIS_CACHE[match_id] = {
        "time": now,
        "match": match,
        "prediction": prediction,
        "markets": markets,
    }


def get_cached_analysis(match_id, sport='football'):
    cache_key = sport + ':' + match_id
    entry = _ANALYSIS_CACHE.get(cache_key)
    if entry and time.time() - entry["time"] <= ANALYSIS_CACHE_SECONDS:
        return entry
    daily_matches, iddaa_markets, odds_error = fetch_daily_matches_and_markets(sport)
    match = next((m for m in daily_matches if m["match_id"] == match_id), None)
    if match is None:
        raise ValueError("Maç bulunamadı. Lütfen maçı yeniden seçip analiz oluşturun.")
    prediction, markets = analyze_sports_fixture(match, sport, iddaa_markets.get(match.get('iddaa_event_id'), []))
    cache_analysis(cache_key, match, prediction, markets)
    return _ANALYSIS_CACHE[cache_key]


def _format_percent(value):
    text = str(round(abs(value)))
    return f"-%{text}" if value < 0 else f"%{text}"


def _format_odd(value):
    return f"{value:.2f}".replace(".", ",")


def _team_words(team_name):
    return [word for word in re.split(r"[^a-z0-9]+", normalized_market_text(team_name)) if len(word) >= 4]


def parse_bet_legs(text, home_team, away_team):
    """Mesajdaki bahis bacaklarını (MS, ÇŞ, KG, Alt/Üst) bulur. Her bacak: key, label, test(h, a)."""
    t = normalized_market_text(text)
    t = t.replace("ı", "i")
    legs = {}

    def add(key, label, test):
        legs.setdefault(key, {"key": key, "label": label, "test": test})

    # Maç sonucu
    result_labels = {"1": "MS1", "0": "MS0", "2": "MS2"}
    result_match = re.search(r"\b(?:ms|mac sonucu)\s*[-:]?\s*([012])\b", t)
    outcome = result_match.group(1) if result_match else None
    if outcome is None:
        if re.search(r"\b(ev sahibi|ev sahibinin)\b.*\b(kazan|galip|yener)", t):
            outcome = "1"
        elif re.search(r"\bdeplasman\w*\b.*\b(kazan|galip|yener)", t):
            outcome = "2"
        elif re.search(r"\bberabere|\bberaberlik", t):
            outcome = "0"
        else:
            home_named = any(word in t for word in _team_words(home_team))
            away_named = any(word in t for word in _team_words(away_team))
            if re.search(r"\b(kazan|galip|yener)", t) and home_named != away_named:
                outcome = "1" if home_named else "2"
    if outcome:
        add("ms", result_labels[outcome], lambda h, a, o=outcome: score_outcome(h, a) == o)

    # Çifte şans
    double_match = re.search(r"\b(1x|x2|12)\b", t)
    if double_match and (double_match.group(1) != "12" or re.search(r"\b(cs|cifte)", t)):
        code = double_match.group(1)
        allowed = {"1x": {"1", "0"}, "x2": {"0", "2"}, "12": {"1", "2"}}[code]
        add("cs", f"Çifte Şans {code.upper()}", lambda h, a, al=allowed: score_outcome(h, a) in al)

    # Karşılıklı gol
    if re.search(r"\bkg\b|karsilikli gol", t):
        wants_no = bool(re.search(r"\b(yok|hayir)\b", t))
        if wants_no:
            add("kg", "KG Yok", lambda h, a: not (h > 0 and a > 0))
        else:
            add("kg", "KG Var", lambda h, a: h > 0 and a > 0)

    # Alt / Üst
    ou_match = re.search(r"(\d(?:[.,]\d)?)\s*(alt|ust)\b", t) or re.search(r"\b(alt|ust)\s*(\d(?:[.,]\d)?)", t)
    if ou_match:
        groups = ou_match.groups()
        number, side = (groups[0], groups[1]) if groups[0][0].isdigit() else (groups[1], groups[0])
        threshold = float(number.replace(",", "."))
        label_number = f"{threshold:g}"
        if side == "alt":
            add("ou", f"{label_number} Alt", lambda h, a, th=threshold: h + a < th)
        else:
            add("ou", f"{label_number} Üst", lambda h, a, th=threshold: h + a > th)

    return list(legs.values())


def listed_odd_for(markets, scores, joint_probability):
    for market in markets or []:
        market_text = normalized_market_text(market["name"])
        if "yari" in market_text or "korner" in market_text or "handikap" in market_text:
            continue
        for option in market.get("options", []):
            probability = market_option_probability(market["name"], option["name"], scores, scores, scores)
            if probability is None or abs(probability - joint_probability) > 1e-9:
                continue
            try:
                odd = float(str(option["odd"]).replace(",", "."))
            except (TypeError, ValueError):
                continue
            if odd > 1:
                return {"market": market["name"], "option": option["name"], "odd": odd}
    return None


def build_chat_reply(prediction, markets, message):
    home = prediction["home_team"]
    away = prediction["away_team"]
    scores = prediction["full_time_scores"]
    home_xg = round(prediction["home_expected_goals"])
    away_xg = round(prediction["away_expected_goals"])
    legs = parse_bet_legs(message, home, away)
    normalized = normalized_market_text(message)

    if not legs:
        if re.search(r"oner|tavsiye|en iyi|ne oyna|hangi|mantikli secenek|banko", normalized):
            pick = prediction["recommended"]
            return {
                "reply": (
                    f"{home} – {away} için modelin en dengeli seçimi: {pick['market']} → {pick['option']} "
                    f"({'adil oran' if prediction.get('odds_estimated') else 'oran'} {pick['odd']}, "
                    f"model olasılığı {_format_percent(pick['probability'])}"
                    + ("" if prediction.get("odds_estimated") else f", modelin beklenen getirisi {_format_percent(pick['edge'])}")
                    + ").\n"
                    f"Beklenen gol {home_xg} – {away_xg}. Kendi kombinasyonunu da sorabilirsin; "
                    "ör. “MS1 + KG Var mantıklı mı?”"
                ),
                "bet": None,
            }
        return {
            "reply": (
                "Bahsi anlayamadım. Şu tür yazabilirsin: “MS1 + KG Var mantıklı mı?”, “2.5 Üst oynanır mı?”, "
                "“1X ve 2.5 Alt”, “MS2 kombo” ya da “Bu maça ne oynanır?”"
            ),
            "bet": None,
        }

    def joint_for(selected):
        return sum(
            probability
            for (h, a), probability in scores.items()
            if all(leg["test"](h, a) for leg in selected)
        )

    joint = joint_for(legs)
    leg_probs = [(leg, joint_for([leg])) for leg in legs]
    label = " + ".join(leg["label"] for leg in legs)
    p = joint * 100
    fair_odd = 1 / joint if joint > 0 else None

    odds_estimated = bool(prediction.get("odds_estimated"))
    listed = None if odds_estimated else (listed_odd_for(markets, scores, joint) if joint > 0 else None)
    edge = (joint * listed["odd"] - 1) * 100 if listed else None

    lines = [f"{home} – {away} · {label}"]
    lines.append(
        f"Model olasılığı {_format_percent(p)}"
        + (f" (adil oran ≈ {_format_odd(fair_odd)})." if fair_odd else ".")
    )
    if len(legs) > 1:
        parts = " · ".join(f"{leg['label']} {_format_percent(prob * 100)}" for leg, prob in leg_probs)
        lines.append(f"Bacaklar tek tek: {parts}.")
        independent = 1.0
        for _, prob in leg_probs:
            independent *= prob
        if independent > 0 and joint > independent * 1.05:
            lines.append("Bacaklar birbirini destekliyor; birlikte gerçekleşme ihtimali bağımsız hesaba göre daha yüksek.")
        elif independent > 0 and joint < independent * 0.95:
            lines.append(
                "Bacaklar birbirini zayıflatıyor; birlikte gerçekleşme ihtimali bağımsız hesaba göre "
                f"({_format_percent(independent * 100)}) daha düşük."
            )
        else:
            lines.append("Bacaklar birbirinden büyük ölçüde bağımsız; kombo olasılığı tek tek olasılıkların çarpımına yakın.")

    # Bacaklara özel gerekçeler
    home_scores = 1 - sum(pr for (h, a), pr in scores.items() if h == 0)
    away_scores = 1 - sum(pr for (h, a), pr in scores.items() if a == 0)
    keys = {leg["key"] for leg in legs}
    if "kg" in keys:
        kg_label = next(leg["label"] for leg in legs if leg["key"] == "kg")
        if kg_label == "KG Var":
            lines.append(
                f"KG Var için iki takımın da gol bulması gerekir: {home} gol atma {_format_percent(home_scores * 100)}, "
                f"{away} gol atma {_format_percent(away_scores * 100)} (beklenen gol {home_xg} – {away_xg})."
            )
        else:
            lines.append(
                f"KG Yok için en az bir takımın sıfır çekmesi gerekir: {home} gol atamama {_format_percent((1 - home_scores) * 100)}, "
                f"{away} gol atamama {_format_percent((1 - away_scores) * 100)}."
            )
    if "ms" in keys and "kg" in keys:
        ms_label = next(leg["label"] for leg in legs if leg["key"] == "ms")
        if ms_label == "MS1":
            lines.append(f"MS1 + KG Var: ev sahibi ({home}) kazanacak ve deplasman ({away}) da en az bir gol bulacak; skor 2-1, 3-1, 3-2 gibi olmalı.")
        elif ms_label == "MS2":
            lines.append(f"MS2 + KG Var: deplasman ({away}) kazanacak ve ev sahibi ({home}) da en az bir gol bulacak; skor 1-2, 1-3, 2-3 gibi olmalı.")
    if "ou" in keys and "kg" in keys:
        lines.append("Alt/Üst ile KG aynı yönde mi diye bak: Üst + KG Var birbirini destekler, Alt + KG Var ise dar bir skor aralığına (1-1, 2-1…) sıkışır.")

    # Oran ve değer
    if listed:
        lines.append(
            f"iddaa.com’da karşılığı: {listed['market']} → {listed['option']}, oran {_format_odd(listed['odd'])} "
            f"(oranın ima ettiği olasılık {_format_percent(100 / listed['odd'])}). "
            f"Modelin beklenen getirisi {_format_percent(edge)}."
        )
    elif odds_estimated:
        lines.append("iddaa.com bu maç için oran vermediğinden oran karşılaştırması yapılamadı; yalnızca model olasılığı ve adil oran var.")
    else:
        lines.append("Bu bahsin iddaa.com’da birebir açık bir karşılığı bulunamadı; oran karşılaştırması yapılamadı.")

    # Karar
    if joint <= 0:
        verdict = "Model bu bahse neredeyse hiç ihtimal vermiyor; mantıklı değil."
    elif edge is not None:
        if edge >= 5 and p >= 30:
            verdict = "Yorum: Mantıklı görünüyor — oran, modelin hesapladığı olasılığa göre değerli."
        elif edge >= 0:
            verdict = "Yorum: Sınırda — oran adil seviyede; belirgin bir avantaj yok."
        elif edge >= -8:
            verdict = "Yorum: Pek değerli değil — oran modelin olasılığına göre biraz düşük."
        else:
            verdict = "Yorum: Mantıklı değil — oran, modelin olasılığına göre belirgin şekilde düşük."
        if p < 20:
            verdict += " Ayrıca olasılık düşük olduğu için riski yüksek."
    else:
        if p >= 50:
            verdict = "Yorum: Olasılığı yüksek, ancak oran karşılaştırması yapılamadı."
        elif p >= 30:
            verdict = "Yorum: Orta olasılıklı; oran görmeden değer kararı veremem."
        else:
            verdict = "Yorum: Düşük olasılıklı ve riskli."
    lines.append(verdict)

    pick = prediction["recommended"]
    same_as_pick = (
        listed is not None
        and normalized_market_text(listed["market"]) == normalized_market_text(pick["market"])
        and normalized_market_text(listed["option"]) == normalized_market_text(pick["option"])
    )
    if not same_as_pick:
        lines.append(
            f"Karşılaştırma için modelin dengeli önerisi: {pick['market']} → {pick['option']} "
            f"(oran {pick['odd']}, {_format_percent(pick['probability'])})."
        )

    return {
        "reply": "\n".join(lines),
        "bet": {
            "label": label,
            "probability": round(p, 1),
            "fair_odd": round(fair_odd, 2) if fair_odd else None,
            "odd": listed["odd"] if listed else None,
            "edge": round(edge, 1) if edge is not None else None,
        },
    }


@app.route("/iddaa-bot/chat", methods=["POST"])
def iddaa_bot_chat():
    payload = request.get_json(silent=True) or {}
    match_id = str(payload.get("match_id", "")).strip()
    message = str(payload.get("message", "")).strip()[:300]
    if not match_id or not message:
        return jsonify({"error": "Lütfen önce bir maç analizi oluşturun ve sorunuzu yazın."}), 400
    try:
        sport = payload.get('sport', 'football')
        if sport not in SPORT_TYPES:
            raise ValueError('Geçersiz spor seçimi.')
        entry = get_cached_analysis(match_id, sport)
        p = entry['prediction']
        normalized = fold_text(message)
        if 'skor' in normalized:
            return jsonify({'reply': '\n'.join(f"{s['home']} - {s['away']}: {s['probability']}" for s in p['score_predictions'])})
        if any(word in normalized for word in ('kadro', 'sakat', 'dizilis')):
            return jsonify({'reply': '\n'.join(c['name'] + ': ' + c['analysis'] +
                    (' Eksikler: ' + ', '.join(c['absences']) if c['absences'] else ' Sakatlık bilgisi paylaşılmadı.')
                    for c in p.get('squad_context', {}).values())})
        if sport == 'basketball':
            pick = p['recommended']
            return jsonify({'reply': f"Model maç sonucu tahmini: {pick['option']} (%{pick['probability']}).\n" +
                            '\n'.join(f"{s['home']} - {s['away']}: {s['probability']}" for s in p['score_predictions'])})
        return jsonify(build_chat_reply(entry["prediction"], entry["markets"], message))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except requests.RequestException:
        app.logger.warning("İddaa botu sohbeti için veri alınamadı.", exc_info=True)
        return jsonify({"error": "Maç verilerine şu anda erişilemiyor. Lütfen tekrar deneyin."}), 502


def analyze_sports_fixture(match, sport, markets):
    context = {side: {'name': match[side], 'players': [], 'absences': [], 'formation': '',
                     'confirmed': False, 'absence_status': 'Bilgi paylaşılmadı',
                     'analysis': 'Kadro bilgisi henüz paylaşılmadı.'} for side in ('home', 'away')}
    try:
        history = fetch_mackolik_form(sport, match['mackolik_url'], match['match_id'], match['date'], match['time'],
                                      match['home'], match['away'], match.get('home_source_id', ''), match.get('away_source_id', ''))
    except (requests.RequestException, ValueError, KeyError):
        if sport == 'basketball':
            raise ValueError('Analiz için yeterli geçmiş maç bulunamadı.')
        prediction, markets = analyze_mackolik_fixture(match)
    else:
        if sport == 'basketball':
            prediction = basketball_prediction(match, history)
            # Only an explicitly matched moneyline market may supply displayed odds.
            moneyline = next((m for m in markets if 'mac sonucu' in normalized_market_text(m.get('name', ''))
                              and len(m.get('options', [])) == 2 and not any(t in normalized_market_text(m.get('name', ''))
                              for t in ('periyot', 'yari', 'handikap'))), None)
            if moneyline:
                for pick in prediction['alternatives']:
                    label = '1' if pick['option'] == match['home'] else '2'
                    option = next((o for o in moneyline['options'] if normalized_market_text(o.get('name', ''))
                                   in (label, normalized_market_text(pick['option']))), None)
                    if option:
                        pick['odd'] = option.get('odd', '—')
        else:
            def to_history(side):
                result = {}
                for row in history[side]['results']:
                    day = datetime.strptime(row['date'], '%d.%m.%Y').date()
                    result.setdefault(day, []).append({**row, 'date': day, 'played': True,
                        'match_id': row['date'] + ':' + row['home'] + ':' + row['away']})
                return result
            prediction = recommend_iddaa_bet(match['home'], match['away'], to_history('home'),
                                            to_history('away'), match_kickoff(match).date(), markets)
    try:
        response = mackolik_get(match['mackolik_url'], attempts=1, headers=mackolik_headers(), timeout=(3.05, 8))
        response.raise_for_status()
        context = squad_context(response.text, match, sport)
    except (requests.RequestException, ValueError, KeyError):
        pass
    prediction.update(sport=sport, squad_context=context)
    prediction['score_predictions'] = top_scores(prediction['full_time_scores'])
    return prediction, markets


@app.route("/iddaa-bot", methods=["GET", "POST"])
def iddaa_bot():
    matches = []
    hidden_matches = []
    page_error = None
    prediction = None
    selected_match_id = request.form.get("match_id", "")
    sport = request.values.get('sport', 'football')
    if sport not in SPORT_TYPES:
        sport = 'football'
    markets = []
    try:
        daily_matches, iddaa_markets, odds_error = fetch_daily_matches_and_markets(sport)
        matches = []
        for match in daily_matches:
            event_markets = iddaa_markets.get(match["iddaa_event_id"], [])
            if match["match_status"] == "live":
                reason = "Maç başladı; bot yalnızca başlamamış maçları analiz eder."
            elif match["match_status"] == "finished":
                reason = "Maç oynandı."
            elif match["match_status"] == "postponed":
                reason = "Maç ertelendi."
            else:
                matches.append({**match, "odds_missing": not has_open_iddaa_option(event_markets)})
                continue
            hidden_matches.append({**match, "hidden_reason": reason})
    except requests.RequestException as error:
        app.logger.warning("İddaa botu için Mackolik/iddaa maçları alınamadı: %s", error)
        page_error = "Mackolik veya iddaa.com maç bilgilerine şu anda erişilemiyor."
    except ValueError:
        app.logger.warning("İddaa botu için Mackolik/iddaa maç bilgileri çözümlenemedi.")
        page_error = "Mackolik veya iddaa.com maç bilgileri şu anda okunamıyor."

    if request.method == "POST" and page_error is None:
        match = next(
            (item for item in matches if item["match_id"] == selected_match_id),
            None,
        )
        if match is None:
            page_error = "Lütfen listeden yaklaşan bir maçı seçin."
        else:
            try:
                markets = iddaa_markets.get(match.get('iddaa_event_id'), [])
                prediction, markets = analyze_sports_fixture(match, sport, markets)
                cache_analysis(sport + ':' + match['match_id'], match, prediction, markets)
            except ValueError as error:
                page_error = str(error)
            except requests.RequestException as error:
                app.logger.warning("İddaa botu için Mackolik/iddaa verisi alınamadı: %s", error)
                response = getattr(error, "response", None)
                if response is not None and response.status_code in MACKOLIK_RETRYABLE_STATUS_CODES:
                    page_error = (
                        "Mackolik veya iddaa.com geçici olarak yanıt vermedi "
                        f"(HTTP {response.status_code}). Lütfen birkaç saniye sonra yeniden deneyin."
                    )
                elif response is not None and response.status_code in (401, 403):
                    page_error = (
                        "Mackolik veya iddaa.com sunucu isteğini engelledi "
                        f"(HTTP {response.status_code}). Sunucu IP adresi engellenmiş olabilir."
                    )
                else:
                    page_error = (
                        "Maç analizi için Mackolik veya iddaa.com verilerine şu anda erişilemiyor. "
                        "Lütfen tekrar deneyin."
                    )

    return render_template(
        "iddaa_bot.html",
        matches=matches,
        hidden_matches=hidden_matches,
        page_error=page_error,
        prediction=prediction,
        markets=markets,
        selected_match_id=selected_match_id,
        today=today_tr().strftime("%d.%m.%Y"),
        sport=sport,
        show_scores=request.form.get('action') == 'scores',
        current_sport=sport,
    )


def split_turkish_date(text):
    """'25 Eylül 2026' -> ('25.09', '2026')."""
    try:
        day, month_name, year = str(text).split()
        month = TURKISH_MONTH_NAMES.index(month_name) + 1
        return f"{int(day):02d}.{month:02d}", year
    except (ValueError, IndexError):
        return str(text), ""


def find_team_logo(team_name, matches):
    for match in matches:
        if same_team_name(match["home"], team_name) and match.get("home_logo"):
            return match["home_logo"]
        if same_team_name(match["away"], team_name) and match.get("away_logo"):
            return match["away_logo"]
    try:
        for match in fetch_daily_matches():
            if same_team_name(match["home"], team_name) and match.get("home_logo"):
                return match["home_logo"]
            if same_team_name(match["away"], team_name) and match.get("away_logo"):
                return match["away_logo"]
    except (requests.RequestException, ValueError):
        pass
    return ""


def build_team_fixture_groups(team_name, matches):
    """Maçları (kaynak sırasıyla) turnuvaya göre ardışık gruplara böler; A/Ü ve sonuç rengini hesaplar."""
    groups = []
    over_count = under_count = 0
    for match in matches:
        day_month, year = split_turkish_date(match["date"])
        state = "upcoming"
        over_under = ""
        if match["played"]:
            score = SCORE_GOALS_PATTERN.match(match["score"])
            if score:
                total_goals = sum(map(int, score.groups()))
                over_under = "over" if total_goals > 2 else "under"
                over_count += over_under == "over"
                under_count += over_under == "under"
            state = {"Galibiyet": "win", "Berabere": "draw", "Mağlubiyet": "loss"}.get(match["result"], "draw")
        home_score, away_score = "", ""
        if match["played"] and "-" in match["score"]:
            home_score, away_score = [part.strip() for part in match["score"].split("-", 1)]
        item = {
            **match,
            "day_month": day_month,
            "year": year,
            "state": state,
            "over_under": over_under,
            "home_score": home_score,
            "away_score": away_score,
            "home_is_team": same_team_name(match["home"], team_name),
            "away_is_team": same_team_name(match["away"], team_name),
        }
        label = match.get("league") or "Maçlar"
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "matches": []})
        groups[-1]["matches"].append(item)
    return groups, over_count, under_count


def render_team_page(team_input):
    team_input = team_input.strip()
    base_context = {
        "team_input": team_input,
        "team_name": team_input,
        "team_logo": "",
        "season_label": current_season_label(),
        "groups": [],
        "stats": {"wins": 0, "draws": 0, "losses": 0},
        "over_count": 0,
        "under_count": 0,
        "match_total": 0,
        "next_match": None,
        "error": None,
        "mackolik_url": f"{MACKOLIK_SEARCH_URL}?keywords={quote(team_input)}",
    }
    try:
        slug = team_slug(team_input)
        team_name, matches, upcoming_match, stats = fetch_team_fixtures(slug, team_input)
    except ValueError as error:
        return render_template("team.html", **{**base_context, "error": str(error)}), 404
    except requests.RequestException:
        app.logger.exception("Takım sayfası için fikstür alınamadı.")
        return render_template(
            "team.html",
            **{**base_context, "error": "Mackolik ve Sofascore’a şu anda erişilemiyor. Lütfen daha sonra tekrar deneyin."},
        ), 502

    groups, over_count, under_count = build_team_fixture_groups(team_name, matches)
    next_key = None
    if upcoming_match is not None:
        next_key = (upcoming_match["date"], upcoming_match["home"], upcoming_match["away"])
        for group in groups:
            for item in group["matches"]:
                item["is_next"] = (item["date"], item["home"], item["away"]) == next_key
    return render_template(
        "team.html",
        **{
            **base_context,
            "team_name": team_name,
            "team_logo": find_team_logo(team_name, matches),
            "groups": groups,
            "stats": stats,
            "over_count": over_count,
            "under_count": under_count,
            "match_total": len(matches),
            "next_match": upcoming_match,
            "mackolik_url": f"{MACKOLIK_SEARCH_URL}?keywords={quote(team_name)}",
        },
    )


# ----------------------------------------------------------------------------
# Spor dalları, üst menü, logo dizini
# ----------------------------------------------------------------------------


def fold_text(value):
    """Küçük harf + aksan/Türkçe karakter sadeleştirme (aramalar ve lig filtreleri için)."""
    text = str(value or "").lower().translate(str.maketrans({"ı": "i"}))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# Lig simgeleri Sofascore'un "unique-tournament" numaralarıyla gelir. Numarası kesin bilinmeyen liglerde logo gösterilmez.
SPORT_MENU = {
    "football": {
        "label": "Futbol",
        "path": "/",
        "leagues": [
            {"key": "ucl", "label": "UEFA Şampiyonlar Ligi", "logo_id": 7, "names": ["sampiyonlar ligi", "champions league"], "exclude": ["kadin", "women", "asya", "afrika", "afc", "caf"]},
            {"key": "uel", "label": "UEFA Avrupa Ligi", "logo_id": 679, "names": ["avrupa ligi", "europa league"], "exclude": ["konferans", "conference", "kadin", "women"]},
            {"key": "epl", "label": "Premier League", "logo_id": 17, "names": ["premier lig", "premier league"], "countries": ["ingiltere", "england"], "exclude": ["kadin", "women", "u21", "u23", "kupa", "cup"]},
            {"key": "laliga", "label": "LaLiga", "logo_id": 8, "names": ["la liga", "laliga", "primera"], "countries": ["ispanya", "spain"], "exclude": ["kadin", "women", "segunda", "kupa", "cup"]},
            {"key": "bundesliga", "label": "Bundesliga", "logo_id": 35, "names": ["bundesliga"], "countries": ["almanya", "germany"], "exclude": ["kadin", "women", " 2", "kupa", "cup"]},
            {"key": "seriea", "label": "Serie A", "logo_id": 23, "names": ["serie a"], "countries": ["italya", "italy"], "exclude": ["kadin", "women", "kupa", "cup"]},
            {"key": "superlig", "label": "Trendyol Süper Lig", "logo_id": 52, "names": ["super lig"], "countries": ["turkiye", "turkey"], "exclude": ["kadin", "women", "u19", "u21", "kupa", "cup"]},
            {"key": "ligue1", "label": "Ligue 1", "logo_id": 34, "names": ["ligue 1"], "countries": ["fransa", "france"], "exclude": ["kadin", "women", "kupa", "cup"]},
        ],
        "teams": [
            {"label": "Türkiye", "aliases": ["turkiye", "turkey"]},
            {"label": "Galatasaray", "aliases": ["galatasaray"]},
            {"label": "Fenerbahçe", "aliases": ["fenerbahce"]},
            {"label": "Beşiktaş", "aliases": ["besiktas"]},
            {"label": "Real Madrid", "aliases": ["real-madrid"]},
            {"label": "FC Barcelona", "aliases": ["barcelona", "fc-barcelona"]},
            {"label": "Manchester City", "aliases": ["manchester-city", "man-city"]},
        ],
    },
    "basketball": {
        "label": "Basketbol",
        "path": "/basketbol",
        "leagues": [
            {"key": "nba", "label": "NBA", "logo_id": 132, "names": ["nba"], "exclude": ["g league", "wnba", "summer"]},
            {"key": "euroleague", "label": "EuroLeague", "logo_id": 138, "names": ["euroleague", "euro league", "avrupa ligi"], "exclude": ["women", "kadin", "eurocup"]},
            {"key": "eurocup", "label": "EuroCup", "names": ["eurocup", "euro cup"], "exclude": ["women", "kadin"]},
            {"key": "bsl", "label": "Basketbol Süper Ligi", "names": ["basketbol super ligi", "bsl", "super lig"], "countries": ["turkiye", "turkey"], "exclude": ["women", "kadin", "kupa", "cup"]},
            {"key": "acb", "label": "Liga ACB", "names": ["liga acb", "acb", "acb ligi"], "exclude": ["women", "kadin"]},
        ],
        "teams": [
            {"label": "Anadolu Efes", "aliases": ["anadolu-efes", "efes"]},
            {"label": "Fenerbahçe Beko", "aliases": ["fenerbahce-beko", "fenerbahce"]},
            {"label": "Galatasaray", "aliases": ["galatasaray", "galatasaray-nef"]},
            {"label": "Beşiktaş", "aliases": ["besiktas", "besiktas-emlakjet"]},
            {"label": "Real Madrid", "aliases": ["real-madrid"]},
            {"label": "Los Angeles Lakers", "aliases": ["los-angeles-lakers", "la-lakers"]},
            {"label": "Golden State Warriors", "aliases": ["golden-state-warriors"]},
        ],
    },
}

# {spor: {takım slug'ı: logo adresi}} — logolar yalnızca gerçek maç verisinden (Mackolik/Sofascore) toplanır,
# böylece takım adıyla logo hiçbir zaman karışmaz.
LOGO_DIRECTORY = {"football": {}, "basketball": {}}
_LOGO_LOCK = Lock()
_LOGO_WARMUP = {"started": 0.0}


def remember_team_logos(sport, matches):
    with _LOGO_LOCK:
        directory = LOGO_DIRECTORY[sport]
        for match in matches:
            for name_key, logo_key in (("home", "home_logo"), ("away", "away_logo")):
                if match.get(logo_key):
                    try:
                        directory[team_slug(match[name_key])] = match[logo_key]
                    except ValueError:
                        continue


def _warm_football_logos():
    today = today_tr()
    for offset in range(1, 8):
        try:
            remember_team_logos("football", fetch_mackolik_past_day(today - timedelta(days=offset)))
        except (requests.RequestException, ValueError):
            continue


def maybe_warm_logo_directory():
    """Menüdeki kulüp/milli takım logoları için son günlerin Mackolik verisini arka planda tarar."""
    now = time.time()
    with _LOGO_LOCK:
        if now - _LOGO_WARMUP["started"] < 3600:
            return
        _LOGO_WARMUP["started"] = now
    Thread(target=_warm_football_logos, daemon=True).start()


def menu_team_logo(sport, aliases):
    with _LOGO_LOCK:
        for alias in aliases:
            if alias in LOGO_DIRECTORY[sport]:
                return LOGO_DIRECTORY[sport][alias]
    return ""


def build_nav_menu():
    menu = {}
    for sport, config in SPORT_MENU.items():
        base = config["path"]
        leagues = [
            {
                "label": league["label"],
                "url": f"{base}?lig={league['key']}",
                "logo": SOFASCORE_LEAGUE_IMAGE_URL.format(league_id=league["logo_id"]) if league.get("logo_id") else "",
            }
            for league in config["leagues"]
        ]
        teams = []
        for team in config["teams"]:
            url = f"/takim/{quote(team['label'], safe='')}" if sport == "football" else f"{base}?ara={quote(team['label'], safe='')}"
            teams.append({"label": team["label"], "url": url, "logo": menu_team_logo(sport, team["aliases"])})
        menu[sport] = {
            "label": config["label"],
            "path": base,
            "leagues": leagues,
            "teams": teams,
            "more": [
                {"label": "Bugünün tüm maçları", "url": base},
                {"label": "İddaa tahmin botu", "url": "/iddaa-bot"},
            ],
        }
    return menu


@app.context_processor
def inject_navigation():
    sport = "basketball" if request.path.startswith("/basketbol") else "football"
    maybe_warm_logo_directory()
    return {"nav_menu": build_nav_menu(), "current_sport": sport}


def match_in_league(match, spec):
    label = fold_text(match.get("league_label", ""))
    countries = spec.get("countries")
    if countries and not any(country in label for country in countries):
        return False
    if any(word in label for word in spec.get("exclude", [])):
        return False
    return any(name in label for name in spec["names"])


def featured_matches(matches, limit=14):
    """Üst şeritte gösterilecek canlı + yaklaşan maçlar: Mackolik'in önem (lig) sırasındaki ilk maçlar."""
    candidates = [m for m in matches if m["match_status"] in ("live", "upcoming")]
    picked = sorted(candidates, key=lambda m: m["order"])[:limit]
    return sorted(picked, key=lambda m: (not m["is_live"], m["time"] or "99:99", m["order"]))


def render_matches_page(sport):
    source_name = "Mackolik" if sport == "football" else "Sofascore"
    live_error = None
    selected_day = selected_match_day()
    try:
        if selected_day == today_tr():
            matches, iddaa_markets, odds_error = fetch_daily_matches_and_markets(sport)
        else:
            matches, iddaa_markets, odds_error = list(matches_for_day(sport, selected_day)), {}, None
    except requests.RequestException:
        app.logger.exception("%s maç verisi alınamadı.", source_name)
        matches, iddaa_markets, odds_error = [], {}, None
        live_error = f"{source_name} maç verisine şu anda erişilemiyor. Lütfen daha sonra tekrar deneyin."
    except ValueError:
        app.logger.exception("%s maç verisi çözümlenemedi.", source_name)
        matches, iddaa_markets, odds_error = [], {}, None
        live_error = f"{source_name} maç verisi şu anda okunamıyor. Lütfen daha sonra tekrar deneyin."
    else:
        if odds_error is not None:
            app.logger.warning("iddaa.com bahis verileri alınamadı: %s", odds_error)
            if isinstance(odds_error, requests.RequestException):
                odds_error = "iddaa.com bahis verilerine şu anda erişilemiyor. Lütfen daha sonra tekrar deneyin."
            else:
                odds_error = "iddaa.com bahis verileri şu anda okunamıyor. Lütfen daha sonra tekrar deneyin."
            iddaa_markets = {}
        else:
            for match in matches:
                match["has_iddaa_odds"] = has_open_iddaa_option(iddaa_markets.get(match["iddaa_event_id"], []))

    sport_type = SPORT_TYPES[sport]
    live_feed_ids = {
        str(event.get("i"))
        for event in (safe_iddaa_live_events(sport_type) if selected_day == today_tr() else [])
        if isinstance(event, dict) and event.get("i") is not None
    }
    league_index = {}
    for position, match in enumerate(matches):
        match["order"] = position
        match["league_label"] = match["league_label"] or "Diğer"
        league_index.setdefault(match["league_label"], len(league_index))
        match["main_odds"] = main_match_odds(iddaa_markets.get(match["iddaa_event_id"], []))
        match["odds_live"] = bool(match["is_live"] and match["iddaa_event_id"] in live_feed_ids)
    featured = featured_matches(matches)

    # Menüden gelen lig / takım filtresi
    filter_label = ""
    league_key = request.args.get("lig", "").strip()
    search_text = fold_text(request.args.get("ara", ""))
    visible = matches
    if league_key:
        spec = next((l for l in SPORT_MENU[sport]["leagues"] if l["key"] == league_key), None)
        if spec:
            filter_label = spec["label"]
            visible = [m for m in matches if match_in_league(m, spec)]
    elif search_text:
        filter_label = request.args.get("ara", "").strip()[:60]
        visible = [
            m for m in matches
            if search_text in fold_text(m["home"]) or search_text in fold_text(m["away"]) or search_text in fold_text(m["league_label"])
        ]

    upcoming_all = [m for m in visible if m["match_status"] in ("upcoming", "postponed")]
    live_all = [m for m in visible if m["is_live"]]
    finished_all = [m for m in visible if m["is_finished"]]
    return render_template(
        "live.html",
        sport=sport,
        sport_label=SPORT_MENU[sport]["label"],
        sport_path=SPORT_MENU[sport]["path"],
        groups={
            "live": group_matches_by_league(live_all, league_index),
            "upcoming": group_matches_by_league(upcoming_all, league_index),
            "finished": group_matches_by_league(finished_all, league_index),
        },
        matches=visible,
        featured=featured,
        filter_label=filter_label,
        league_order=league_index,
        today=selected_day.strftime("%d.%m.%Y"),
        selected_date=selected_day.isoformat(),
        is_today=selected_day == today_tr(),
        error=live_error,
        iddaa_markets=iddaa_markets,
        odds_error=odds_error,
    )


@app.route("/basketbol")
def basketball_page():
    return render_matches_page("basketball")


# ----------------------------------------------------------------------------
# Maç detay paneli: olaylar, istatistikler, form / karşılaşma geçmişi
# ----------------------------------------------------------------------------

SOFASCORE_STAT_LABELS = {
    "Ball possession": "Topa sahip olma", "Expected goals": "Beklenen gol (xG)", "Big chances": "Net gol fırsatı",
    "Total shots": "Toplam şut", "Shots on target": "İsabetli şut", "Shots off target": "İsabetsiz şut",
    "Blocked shots": "Engellenen şut", "Shots inside box": "Ceza sahası içi şut", "Shots outside box": "Ceza sahası dışı şut",
    "Corner kicks": "Korner", "Fouls": "Faul", "Offsides": "Ofsayt", "Yellow cards": "Sarı kart", "Red cards": "Kırmızı kart",
    "Goalkeeper saves": "Kaleci kurtarışı", "Passes": "Pas", "Accurate passes": "İsabetli pas", "Tackles": "Müdahale",
    "Free kicks": "Serbest vuruş", "Throw-ins": "Taç atışı", "Final third entries": "Son üçüncüye giriş",
    "Duels": "İkili mücadele", "Dispossessed": "Top kaybı", "Clearances": "Uzaklaştırma", "Interceptions": "Top kesme",
    "Field goals": "Saha içi sayı", "Free throws": "Serbest atış", "Rebounds": "Ribaund", "Assists": "Asist",
    "Steals": "Top çalma", "Blocks": "Blok", "Turnovers": "Top kaybı", "Timeouts": "Mola",
    "2-pointers": "2 sayılık", "3-pointers": "3 sayılık", "Fouls": "Faul", "Max points in a row": "Üst üste en çok sayı",
}


def match_kickoff(match):
    try:
        day, month, year = map(int, match["date"].split("."))
        hour, minute = map(int, str(match.get("time") or "0:0").split(":"))
        return datetime(year, month, day, hour, minute, tzinfo=TR_TZ)
    except (KeyError, ValueError):
        return None


def lookup_match(sport, match_id):
    return next((m for m in matches_for_day(sport, selected_match_day()) if m["match_id"] == match_id), None)


def find_sofascore_event(match, sport):
    """Maça karşılık gelen Sofascore olayını bulur (önce takım adları, sonra başlama saati + ad benzerliği)."""
    if str(match["match_id"]).startswith("sf-"):
        return {"id": int(str(match["match_id"])[3:])}
    kickoff = match_kickoff(match)
    if kickoff is None:
        raise ValueError("Maç saati okunamadı.")

    try:
        home_slug, away_slug = team_slug(match["home"]), team_slug(match["away"])
    except ValueError as error:
        raise ValueError("Takım adı okunamadı.") from error

    events = []
    for day in {kickoff.date() - timedelta(days=1), kickoff.date()}:
        try:
            events.extend(sofascore_scheduled_events(sport, day))
        except (requests.RequestException, ValueError):
            continue
    if not events:
        raise ValueError("Sofascore maç listesi alınamadı.")

    best, best_score = None, 0.0
    for event in events:
        try:
            event_home = team_slug((event.get("homeTeam") or {}).get("name", ""))
            event_away = team_slug((event.get("awayTeam") or {}).get("name", ""))
            start = sofascore_event_start(event)
        except ValueError:
            continue
        if event_home == home_slug and event_away == away_slug and abs(start - kickoff) <= timedelta(hours=12):
            return event
        if abs(start - kickoff) > timedelta(minutes=45):
            continue
        similarity = (
            difflib.SequenceMatcher(None, home_slug, event_home).ratio()
            + difflib.SequenceMatcher(None, away_slug, event_away).ratio()
        )
        if similarity > best_score:
            best, best_score = event, similarity
    if best is None or best_score < 1.0:
        raise ValueError("Bu maç Sofascore'da eşleştirilemedi.")
    return best


def normalize_sofascore_incidents(payload):
    incidents = []
    for item in payload.get("incidents") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("incidentType")
        minute = item.get("time")
        added = item.get("addedTime")
        minute_text = f"{minute}+{added}'" if minute is not None and added else (f"{minute}'" if minute is not None else "")
        side = "home" if item.get("isHome") else "away"
        if kind == "goal":
            note = {"ownGoal": "Kendi kalesine", "penalty": "Penaltı"}.get(item.get("incidentClass"), "")
            assist = (item.get("assist1") or {}).get("name", "")
            incidents.append({
                "type": "goal", "minute": minute_text, "team": side,
                "player": (item.get("player") or {}).get("name") or item.get("playerName") or "Gol",
                "detail": " · ".join(part for part in (note, f"Asist: {assist}" if assist else "") if part),
                "score": f"{item.get('homeScore')} - {item.get('awayScore')}",
            })
        elif kind == "card":
            card = {"yellow": "yellow", "red": "red", "yellowRed": "red"}.get(item.get("incidentClass"), "yellow")
            incidents.append({
                "type": card, "minute": minute_text, "team": side,
                "player": (item.get("player") or {}).get("name") or item.get("playerName") or "Kart",
                "detail": "İkinci sarı kart" if item.get("incidentClass") == "yellowRed" else "",
            })
        elif kind == "substitution":
            incidents.append({
                "type": "sub", "minute": minute_text, "team": side,
                "player": (item.get("playerIn") or {}).get("name", ""),
                "detail": f"Çıkan: {(item.get('playerOut') or {}).get('name', '')}",
            })
        elif kind == "period":
            incidents.append({
                "type": "period", "minute": "", "team": "",
                "player": {"HT": "Devre arası", "FT": "Maç sonu"}.get(item.get("text"), item.get("text") or ""),
                "detail": f"{item.get('homeScore')} - {item.get('awayScore')}" if item.get("homeScore") is not None else "",
            })
    incidents.reverse()  # Sofascore en yeniyi başa koyar
    return incidents


def normalize_sofascore_statistics(payload):
    groups = []
    for period in payload.get("statistics") or []:
        if not isinstance(period, dict) or period.get("period") != "ALL":
            continue
        for group in period.get("groups") or []:
            items = []
            for item in group.get("statisticsItems") or []:
                if not isinstance(item, dict) or item.get("name") is None:
                    continue
                items.append({
                    "label": SOFASCORE_STAT_LABELS.get(item["name"], item["name"]),
                    "home": str(item.get("home", "")), "away": str(item.get("away", "")),
                    "home_value": item.get("homeValue"), "away_value": item.get("awayValue"),
                })
            if items:
                groups.append({"name": group.get("groupName") or "", "items": items})
    return groups


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_sofascore_event_details(event_id):
    info, incidents, statistics, failures = {}, [], [], 0
    try:
        event = sofascore_json(f"/event/{event_id}").get("event") or {}
        info = {
            "stadium": ((event.get("venue") or {}).get("stadium") or {}).get("name", ""),
            "city": ((event.get("venue") or {}).get("city") or {}).get("name", ""),
            "referee": (event.get("referee") or {}).get("name", ""),
            "round": (event.get("roundInfo") or {}).get("name") or (event.get("roundInfo") or {}).get("round") or "",
        }
    except (requests.RequestException, ValueError):
        failures += 1
    try:
        incidents = normalize_sofascore_incidents(sofascore_json(f"/event/{event_id}/incidents"))
    except (requests.RequestException, ValueError):
        failures += 1
    try:
        statistics = normalize_sofascore_statistics(sofascore_json(f"/event/{event_id}/statistics"))
    except (requests.RequestException, ValueError):
        failures += 1
    if failures == 3:
        raise ValueError("Sofascore maç ayrıntıları alınamadı.")
    return {"info": info, "incidents": incidents, "statistics": statistics}


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_mackolik_details(sport, match_id, url):
    parsed = urlparse(url)
    prefix = '/basketbol' if sport == 'basketball' else ''
    if parsed.scheme != 'https' or parsed.netloc != 'www.mackolik.com' or not re.fullmatch(
            re.escape(prefix) + r'/mac/[^/]+/' + re.escape(match_id), parsed.path):
        raise ValueError('Geçersiz Maçkolik maç adresi.')
    stats_url = url.rsplit('/', 1)[0] + '/istatistik/' + match_id
    def load(address):
        response = mackolik_get(address, attempts=1, headers=mackolik_headers(), timeout=(3.05, 10))
        response.raise_for_status()
        return response.text
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(load, address) for address in (url, stats_url)]
        pages = []
        for future in futures:
            try:
                pages.append(future.result())
            except requests.RequestException:
                pages.append(None)
    if not any(pages):
        raise ValueError('Maçkolik maç sayfaları alınamadı.')
    incidents, events_available = parse_incidents(pages[0] or '') if sport == 'football' else ([], False)
    statistics = parse_statistics(pages[1] or pages[0] or '', sport)
    if not statistics and pages[0]:
        statistics = parse_statistics(pages[0], sport)
    return {'info': {}, 'incidents': incidents, 'statistics': statistics,
            'events_available': events_available, 'statistics_available': bool(statistics),
            'source': 'Maçkolik', 'updated_at': datetime.now(timezone.utc).isoformat(),
            'message': '' if statistics else 'Kaynak bu maç için henüz istatistik yayınlamadı; otomatik yeniden denenecek.'}


@app.route("/api/match/<sport>/<path:match_id>/details")
def match_details_api(sport, match_id):
    if sport not in SPORT_TYPES:
        return jsonify({"error": "Geçersiz spor."}), 404
    try:
        match = lookup_match(sport, match_id)
    except (requests.RequestException, ValueError):
        return jsonify({"available": False, "message": "Maç verisine şu anda erişilemiyor."}), 200
    if match is None:
        return jsonify({"available": False, "message": "Bu maç artık listede değil."}), 200
    details = None
    if match.get('mackolik_url'):
        try:
            details = fetch_mackolik_details(sport, str(match_id), match['mackolik_url'])
        except (requests.RequestException, ValueError, KeyError, TypeError):
            app.logger.warning('Maçkolik ayrıntıları alınamadı: %s', match_id)
    if details is not None:
        response = jsonify({'available': True, **details})
        response.headers['Cache-Control'] = 'no-store'
        return response
    try:
        event = find_sofascore_event(match, sport)
        details = fetch_sofascore_event_details(event["id"])
    except (requests.RequestException, ValueError) as error:
        app.logger.warning("Maç ayrıntıları alınamadı (%s - %s): %s", match["home"], match["away"], error)
        return jsonify({"available": False, "source": "Sofascore", "message": "Maç istatistiklerine şu anda erişilemiyor."}), 200
    response = jsonify({"available": True, "source": "Sofascore", **details,
                        "updated_at": datetime.now(timezone.utc).isoformat()})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/match/<sport>/<path:match_id>/lineups")
def match_lineups_api(sport, match_id):
    response_data = {"available": False, "message": "Kadro henüz açıklanmadı veya kaynağa erişilemiyor."}
    if sport != "football":
        return jsonify({"available": False, "message": "Kadro görünümü futbol için kullanılabilir."})
    try:
        match = lookup_match(sport, match_id)
        if match is None:
            return jsonify({"available": False, "message": "Maç listede bulunamadı."})
        response_data = fetch_mackolik_lineups(str(match['match_id']), match['date'],
                                               match.get('time', ''), str(match.get('iddaa_event_id') or ''))
    except (requests.RequestException, ValueError, TypeError, KeyError):
        app.logger.warning('Kadro alınamadı: %s', match_id)
    response = jsonify(response_data)
    response.headers['Cache-Control'] = 'no-store'
    return response


@shared_refresh
@ttl_cache(1, stale_ttl=0)
def fetch_mackolik_lineups(match_id, day, kickoff, code):
    match = {'match_id': match_id, 'date': day, 'time': kickoff, 'iddaa_event_id': code}
    return mackolik_fetch_lineups(match, mackolik_get, mackolik_headers())


@ttl_cache(120, stale_ttl=0)
def fetch_mackolik_form(sport, url, match_id, day, hour, home, away, home_id, away_id):
    parsed = urlparse(url)
    prefix = '/basketbol' if sport == 'basketball' else ''
    if parsed.scheme != 'https' or parsed.netloc != 'www.mackolik.com' or not re.fullmatch(
            re.escape(prefix) + r'/mac/[^/]+/' + re.escape(match_id), parsed.path):
        raise ValueError('Geçersiz maç adresi.')
    tab = 'form' if sport == 'basketball' else 'karsilastirma'
    address = url.rsplit('/', 1)[0] + '/' + tab + '/' + match_id
    response = mackolik_get(address, attempts=1, headers=mackolik_headers(), timeout=(3.05, 10))
    response.raise_for_status()
    kickoff = datetime.strptime(day + ' ' + hour, '%d.%m.%Y %H:%M').replace(tzinfo=TR_TZ)
    return parse_form(response.text, {'home': home, 'away': away, 'home_source_id': home_id,
                                      'away_source_id': away_id}, sport, kickoff)


@app.route("/api/match/<sport>/<path:match_id>/form")
def match_form_api(sport, match_id):
    if sport not in SPORT_TYPES:
        return jsonify({'available': False, 'message': 'Maç bulunamadı.'}), 404
    try:
        current = lookup_match(sport, match_id)
        if current and current.get('mackolik_url'):
            return jsonify(fetch_mackolik_form(sport, current['mackolik_url'], str(current['match_id']),
                                              current['date'], current.get('time') or '00:00',
                                              current['home'], current['away'],
                                              current.get('home_source_id', ''), current.get('away_source_id', '')))
    except (requests.RequestException, ValueError, KeyError, TypeError):
        app.logger.warning('Maçkolik maç geçmişi alınamadı: %s', match_id)
    if sport != "football":
        return jsonify({"available": False, "message": "Maç geçmişi henüz mevcut değil."}), 200
    try:
        match = lookup_match(sport, match_id)
        if match is None:
            return jsonify({"available": False, "message": "Bu maç artık listede değil."}), 200
        kickoff_date = match_kickoff(match).date()
        home_history = fetch_team_history(team_slug(match["home"]), match["home"], match.get("home_id"))
        away_history = fetch_team_history(team_slug(match["away"]), match["away"], match.get("away_id"))
    except (requests.RequestException, ValueError) as error:
        app.logger.warning("Form verisi alınamadı: %s", error)
        return jsonify({"available": False, "message": "Takım geçmişine şu anda erişilemiyor."}), 200

    def team_block(team, history):
        recent = recent_team_results(team, history, kickoff_date)
        summary = summarize_team_form(team, recent)
        results = []
        for item in reversed(recent):
            home_goals, away_goals = map(int, SCORE_GOALS_PATTERN.match(item["score"]).groups())
            is_home = same_team_name(item["home"], team)
            own, other = (home_goals, away_goals) if is_home else (away_goals, home_goals)
            results.append({
                "result": "G" if own > other else ("B" if own == other else "M"),
                "home": item["home"], "away": item["away"], "score": item["score"],
                "date": item["date"].strftime("%d.%m.%Y"),
            })
        return {"team": team, "summary": {k: summary[k] for k in ("count", "wins", "draws", "losses")}, "results": results}

    h2h = {}
    for history in (home_history, away_history):
        for dated in history.values():
            for item in dated:
                if (
                    item.get("played") and item["date"] < kickoff_date
                    and {team_slug(item["home"]), team_slug(item["away"])} == {team_slug(match["home"]), team_slug(match["away"])}
                ):
                    h2h[item["match_id"]] = item
    h2h_list = sorted(h2h.values(), key=lambda item: item["date"], reverse=True)[:5]
    return jsonify({
        "available": True,
        "home": team_block(match["home"], home_history),
        "away": team_block(match["away"], away_history),
        "h2h": [{"date": i["date"].strftime("%d.%m.%Y"), "home": i["home"], "score": i["score"], "away": i["away"]} for i in h2h_list],
    })


@app.route("/takim")
def team_search_redirect():
    name = request.args.get("team", "").strip()
    if not name:
        return redirect("/")
    sport = request.args.get('sport', 'football')
    return redirect(f"/takim/{quote(name, safe='')}?sport={sport if sport in SPORT_TYPES else 'football'}")


@app.route("/takim/<path:team_name>")
def team_page(team_name):
    sport = request.args.get('sport', 'football')
    source_id = request.args.get('team_id', '')
    if not source_id and sport in SPORT_TYPES:
        try:
            source_id = resolve_season_team(sport, team_name)
        except (requests.RequestException, ValueError):
            source_id = ''
    if sport in SPORT_TYPES and re.fullmatch(r'[a-z0-9]+', source_id):
        tab = request.args.get('tab', 'fikstur')
        if tab in ('kadro', 'puan-durumu', 'transferler'):
            section_error = False
            try:
                content = fetch_team_section(sport, source_id, team_name, tab)
            except (requests.RequestException, ValueError):
                content = []
                section_error = True
            return render_template('team_sections.html', team_name=team_name, source_id=source_id,
                                   sport=sport, current_sport=sport, tab=tab, content=content, section_error=section_error)
        try:
            season = fetch_team_season(sport, source_id, team_name)
            return render_template('season.html', season=season, error=None, sport=sport,
                                   team_name=team_name, current_sport=sport, source_id=source_id, tab='fikstur')
        except (requests.RequestException, ValueError):
            return render_template('season.html', season=None, error='Fikstür şu anda yüklenemedi.',
                                   sport=sport, team_name=team_name, current_sport=sport, source_id=source_id, tab='fikstur')
    if sport == 'basketball':
        return render_template('season.html', season=None, error='Takım bulunamadı.', sport=sport,
                               team_name=team_name, current_sport=sport)
    return render_team_page(team_name)


@shared_refresh
@ttl_cache(60, stale_ttl=0)
def fetch_team_section(sport, team_id, team_name, tab):
    if sport not in SPORT_TYPES or tab not in ('kadro', 'puan-durumu', 'transferler') or not re.fullmatch(r'[a-z0-9]+', team_id):
        raise ValueError('Geçersiz takım bölümü.')
    prefix = '/basketbol' if sport == 'basketball' else ''
    address = f'https://www.mackolik.com{prefix}/takim/{quote(team_name, safe="")}/{tab}/{team_id}'
    if sport == 'basketball' and tab == 'transferler':
        return []  # No verified basketball transfer endpoint is published by this source.
    if sport == 'basketball' and tab == 'puan-durumu':
        season = fetch_team_season(sport, team_id, team_name)
        if not season['results']:
            return []
        sample = min(season['results'], key=lambda m: abs((datetime.strptime(m['date'] + ' ' + m['time'], '%d.%m.%Y %H:%M').replace(tzinfo=TR_TZ) - datetime.now(TR_TZ)).total_seconds()))
        page = mackolik_get(sample['mackolik_url'], attempts=1, headers=mackolik_headers(), timeout=(3.05, 10))
        page.raise_for_status()
        soup = BeautifulSoup(page.text, 'html.parser')
        link = soup.select_one('[data-module="basketball/match/details-header"] a[href*="/puan-durumu/"]')
        if not link:
            return []
        address = link.get('href', '')
        parsed = urlparse(address)
        if parsed.scheme != 'https' or parsed.netloc != 'www.mackolik.com' or not parsed.path.startswith('/basketbol/puan-durumu/'):
            raise ValueError('Geçersiz lig adresi.')
    response = mackolik_get(address, attempts=1, headers=mackolik_headers(), timeout=(3.05, 10))
    response.raise_for_status()
    if tab == 'kadro':
        return parse_squad(response.text)
    if tab == 'transferler':
        return parse_transfers(response.text)
    groups = parse_standings(response.text, team_id)
    return groups if any(row['highlight'] for group in groups for row in group['rows']) else []


@ttl_cache(3600, stale_ttl=0)
def resolve_season_team(sport, name):
    if sport == 'basketball':
        for day in (today_tr(), today_tr() - timedelta(days=1)):
            matches = fetch_mackolik_modern_matches(sport, day)
            ids = {m[side + '_source_id'] for m in matches for side in ('home', 'away')
                   if same_team_name(m[side], name)}
            if len(ids) == 1:
                return ids.pop()
    response = mackolik_get('https://www.mackolik.com/ajax/search', params={'keywords': name},
                            attempts=1, headers=mackolik_headers(), timeout=(3.05, 8))
    response.raise_for_status()
    candidates = (((response.json().get('data') or {}).get('results') or {}).get('contestants') or [])
    ids = {str(c['id']) for c in candidates if c.get('sport') == ('Basketball' if sport == 'basketball' else 'Soccer')
           and c.get('id') and same_team_name(c.get('displayName') or c.get('name') or '', name)}
    if len(ids) != 1:
        raise ValueError('Takım eşleştirilemedi.')
    return ids.pop()


@shared_refresh
@ttl_cache(60, stale_ttl=0)
def fetch_team_season(sport, team_id, team_name):
    if sport not in SPORT_TYPES or not re.fullmatch(r'[a-z0-9]+', team_id):
        raise ValueError('Geçersiz takım.')
    prefix = '/basketbol' if sport == 'basketball' else ''
    address = f'https://www.mackolik.com{prefix}/takim/{quote(team_name, safe="")}/ma%C3%A7lar/{team_id}'
    response = mackolik_get(address, attempts=1, headers=mackolik_headers(), timeout=(3.05, 10))
    response.raise_for_status()
    return parse_season(response.text, sport, team_id, team_name)


@app.route('/api/match/<sport>/<path:match_id>/season')
def match_season_api(sport, match_id):
    if sport not in SPORT_TYPES:
        return jsonify({'available': False, 'message': 'Maç bulunamadı.'}), 404
    try:
        match = lookup_match(sport, match_id)
        if not match:
            raise ValueError('Maç bulunamadı.')
        def load(side):
            try:
                return fetch_team_season(sport, match[side + '_source_id'], match[side])
            except (requests.RequestException, ValueError, KeyError):
                return {'team': match[side], 'results': [], 'summary': {}, 'unavailable': True}
        def head_to_head():
            try:
                return fetch_mackolik_form(sport, match['mackolik_url'], match['match_id'], match['date'], match['time'],
                        match['home'], match['away'], match['home_source_id'], match['away_source_id']).get('h2h', [])
            except (requests.RequestException, ValueError, KeyError):
                return []
        with ThreadPoolExecutor(max_workers=3) as executor:
            home_future, away_future, h2h_future = executor.submit(load, 'home'), executor.submit(load, 'away'), executor.submit(head_to_head)
            home, away, h2h = home_future.result(), away_future.result(), h2h_future.result()
        response = jsonify({'available': True, 'home': home, 'away': away, 'h2h': h2h, 'scope': 'season'})
    except (requests.RequestException, ValueError):
        response = jsonify({'available': False, 'message': 'Sezon maçları henüz mevcut değil.'})
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route("/")
def index():
    if "team" not in request.args:
        return render_matches_page("football")

    if (
        request.args.get("team", "").strip()
        and not request.args.get("comparison_home")
        and not request.args.get("comparison_away")
        and request.args.get("view") != "predict"
    ):
        return redirect(f"/takim/{quote(request.args['team'].strip(), safe='')}")

    team_input = request.args.get("team", "Fenerbahçe").strip()
    comparison_home_input = request.args.get("comparison_home", "").strip()
    comparison_away_input = request.args.get("comparison_away", "").strip()
    if not team_input:
        team_input = "Fenerbahçe"

    try:
        slug = team_slug(team_input)
        team_name, matches, upcoming_match, stats = fetch_team_fixtures(slug, team_input)
    except ValueError as error:
        return render_template(
            "index.html",
            team_input=team_input,
            team_name=team_input,
            team_logo="",
            season_label=current_season_label(),
            matches=[],
            upcoming_match=None,
            stats={"wins": 0, "draws": 0, "losses": 0},
            error=str(error),
            comparison_home_input=comparison_home_input,
            comparison_away_input=comparison_away_input,
            prediction=None,
            prediction_error=None,
        ), 404
    except requests.RequestException:
        app.logger.exception("Takım fikstürü alınamadı.")
        return render_template(
            "index.html",
            team_input=team_input,
            team_name=team_input,
            team_logo="",
            season_label=current_season_label(),
            matches=[],
            upcoming_match=None,
            stats={"wins": 0, "draws": 0, "losses": 0},
            error="Mackolik ve Sofascore’a şu anda erişilemiyor. Lütfen daha sonra tekrar deneyin.",
            comparison_home_input=comparison_home_input,
            comparison_away_input=comparison_away_input,
            prediction=None,
            prediction_error=None,
        ), 502

    prediction = None
    prediction_error = None
    if comparison_home_input or comparison_away_input:
        try:
            if not comparison_home_input or not comparison_away_input:
                raise ValueError("Tahmin için iki takımın adını da girin.")

            home_slug = team_slug(comparison_home_input)
            away_slug = team_slug(comparison_away_input)
            if home_slug == away_slug:
                raise ValueError("Karşılaştırma için iki farklı takım seçin.")

            if home_slug == slug:
                home_name, home_matches = team_name, matches
            else:
                home_name, home_matches, _, _ = fetch_team_fixtures(
                    home_slug, comparison_home_input, include_statistics=False
                )

            if away_slug == slug:
                away_name, away_matches = team_name, matches
            elif away_slug == home_slug:
                away_name, away_matches = home_name, home_matches
            else:
                away_name, away_matches, _, _ = fetch_team_fixtures(
                    away_slug, comparison_away_input, include_statistics=False
                )

            prediction = predict_match(home_name, home_matches, away_name, away_matches)
        except ValueError as error:
            prediction_error = str(error)
        except requests.RequestException:
            app.logger.exception("Takım karşılaştırması için fikstür alınamadı.")
            prediction_error = "Tahmin için takım fikstürlerine şu anda erişilemiyor."

    return render_template(
        "index.html",
        team_input=team_input,
        team_name=team_name,
        team_logo=next(
            (
                match["home_logo"]
                if same_team_name(match["home"], team_name)
                else match["away_logo"]
                for match in matches
                if (
                    (same_team_name(match["home"], team_name) and match["home_logo"])
                    or (same_team_name(match["away"], team_name) and match["away_logo"])
                )
            ),
            "",
        ),
        season_label=current_season_label(),
        matches=matches,
        upcoming_match=upcoming_match,
        stats=stats,
        error=None,
        comparison_home_input=comparison_home_input,
        comparison_away_input=comparison_away_input,
        prediction=prediction,
        prediction_error=prediction_error,
    )


def run_desktop_app():
    import webview

    server = make_server("127.0.0.1", 0, app, threaded=True)
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        webview.create_window(
            "Goal Check",
            f"http://127.0.0.1:{server.server_port}",
            width=1280,
            height=900,
            min_size=(800, 600),
        )
        webview.start(gui="edgechromium")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    run_desktop_app()
