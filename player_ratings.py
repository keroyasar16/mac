"""Opta bridge contract. No third-party rating is treated as an Opta rating."""
import math
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests


def instant(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result if result.tzinfo else None
    except (TypeError, ValueError):
        return None


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) and 0 <= value <= 10 else None
    except (TypeError, ValueError):
        return None


def rating_for(player, feed, mode):
    """Require exact bridge IDs; average only earlier completed rated matches."""
    if mode != 'average':
        row = feed.get('current', {}).get(str(player['id']), {})
        if not isinstance(row, dict):
            return None, 0
        return number(row.get('rating')), 1 if number(row.get('rating')) is not None else 0
    kickoff = instant(feed.get('kickoff'))
    rows = {}
    history = feed.get('history', {}).get(str(player['id']), [])
    for row in history if isinstance(history, list) else []:
        if not isinstance(row, dict):
            continue
        played = instant(row.get('kickoff'))
        rating = number(row.get('rating'))
        if (kickoff and played and played < kickoff and row.get('status') == 'finished'
                and row.get('competition_id') == feed.get('competition_id')
                and row.get('season_id') == feed.get('season_id')
                and row.get('match_id') and str(row['match_id']) != str(feed.get('match_id'))
                and rating is not None):
            rows[str(row['match_id'])] = rating
    return (round(sum(rows.values()) / len(rows), 2), len(rows)) if rows else (None, 0)


def fetch_feed(event_id, event, mode):
    """URL belongs to a configured server-side adapter, not an invented Opta API."""
    url = os.environ.get('OPTA_BRIDGE_URL', '').strip()
    if not url:
        return None, 'Opta puan bağlantısı henüz yapılandırılmadı.'
    if urlparse(url).scheme != 'https':
        return None, 'Opta bağlantısı HTTPS kullanmalıdır.'
    headers = {'Accept': 'application/json'}
    token = os.environ.get('OPTA_BRIDGE_TOKEN', '').strip()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    response = requests.get(url, params={'sofascore_event_id': event_id}, headers=headers,
                            timeout=(4, 10), allow_redirects=False)
    response.raise_for_status()
    feed = response.json()
    competition = str(((event.get('tournament') or {}).get('uniqueTournament') or {}).get('id', ''))
    season = str((event.get('season') or {}).get('id', ''))
    if (not isinstance(feed, dict) or feed.get('source') != 'Opta'
            or feed.get('metric') != 'player_rating_0_10'
            or str(feed.get('sofascore_event_id')) != str(event_id)
            or not competition or str(feed.get('sofascore_competition_id')) != competition
            or not season or str(feed.get('sofascore_season_id')) != season
            or not feed.get('competition_id') or not feed.get('season_id') or not feed.get('match_id')):
        return None, 'Opta verisinin maç, turnuva, sezon veya puan türü doğrulanamadı.'
    actual_kickoff = datetime.fromtimestamp(event['startTimestamp'], timezone.utc)
    if instant(feed.get('kickoff')) != actual_kickoff:
        return None, 'Opta maç başlama saati eşleşmiyor.'
    updated = instant(feed.get('updated_at'))
    age = (datetime.now(timezone.utc) - updated).total_seconds() if updated else None
    if mode == 'live' and (age is None or age > 120 or age < -30):
        return None, 'Canlı Opta puanları güncel değil; yeni veri bekleniyor.'
    if not isinstance(feed.get('current', {}), dict) or not isinstance(feed.get('history', {}), dict):
        return None, 'Opta puan verisi okunamadı.'
    return feed, ''


def build_lineups(payload, event, feed=None):
    mode = ('final' if (event.get('status') or {}).get('type') == 'finished' else
            'live' if (event.get('status') or {}).get('type') == 'inprogress' else 'average')
    result = {'mode': mode, 'confirmed': payload.get('confirmed') is True, 'teams': []}
    for side in ('home', 'away'):
        data = payload.get(side) or {}
        team = event.get(side + 'Team') or {}
        players = []
        for entry in data.get('players') or []:
            if not isinstance(entry, dict):
                continue
            player = entry.get('player') or {}
            if not player.get('id'):
                continue
            rating, count = rating_for(player, feed, mode) if feed else (None, 0)
            players.append({'id': player['id'], 'name': player.get('shortName') or player.get('name') or '',
                            'number': entry.get('shirtNumber', player.get('jerseyNumber', '')),
                            'position': entry.get('position') or player.get('position') or '',
                            'substitute': bool(entry.get('substitute')), 'rating': rating, 'rating_count': count,
                            'photo': f"https://api.sofascore.app/api/v1/player/{player['id']}/image"})
        starters = [p for p in players if not p['substitute']]
        starters.sort(key=lambda p: p['position'] != 'G')
        players = starters + [p for p in players if p['substitute']]
        result['teams'].append({'side': side, 'name': team.get('name', ''),
                                'formation': data.get('formation') or '', 'players': players})
    return result
