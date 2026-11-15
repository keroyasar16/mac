"""Parse only fields verified on public Mackolik match pages."""
import json
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

LIVE_URL = 'https://www.mackolik.com/perform/p0/ajax/components/competition/livescores/json'


def resolve_match(match, payload):
    candidates = list((payload.get('data', {}).get('matches') or {}).values())
    match_id = str(match.get('match_id', ''))
    exact = [m for m in candidates if str(m.get('id')) == match_id or
             (m.get('rbId') is not None and str(m['rbId']) == match_id)]
    if len(exact) == 1:
        return exact[0]
    # Legacy livedata uses numeric IDs; modern pages use UUIDs. Use the common
    # iddaa event ID plus kickoff, never fuzzy player/team matching.
    code = str(match.get('iddaa_event_id') or '')
    if not code:
        raise ValueError('Maçkolik maç kimliği eşleştirilemedi.')
    exact = [m for m in candidates if str(m.get('iddaaCode') or '') == code]
    if len(exact) != 1:
        raise ValueError('Maçkolik maç kimliği tekil olarak eşleştirilemedi.')
    selected = exact[0]
    start = datetime.fromtimestamp(selected['mstUtc'] / 1000, timezone.utc)
    from datetime import timedelta
    local = start.astimezone(timezone(timedelta(hours=3)))
    if local.strftime('%d.%m.%Y') != match.get('date') or local.strftime('%H:%M') != match.get('time'):
        raise ValueError('Maçkolik maç tarihi veya saati eşleşmedi.')
    return selected


def parse_lineups(html, match):
    soup = BeautifulSoup(html, 'html.parser')
    starting = None
    bench = None
    for widget in soup.select('[data-module="match-stats"]'):
        try:
            params = json.loads(widget.get('data-settings', '{}')).get('asyncRequestParams', {})
        except (ValueError, AttributeError):
            continue
        if str(params.get('matchId')) != str(match['id']):
            continue
        if params.get('ajaxViewName') == 'starting-formation':
            starting = widget
        elif params.get('ajaxViewName') == 'substitutions':
            bench = widget
    if starting is None:
        raise ValueError('Maçkolik kadrosu henüz yayınlanmadı.')
    wrapper = starting.select_one('[data-match-status]')
    status = wrapper.get('data-match-status') if wrapper else ''
    mode = 'final' if status == 'postGame' else 'live' if match.get('state') == 'live' else 'average'
    teams = []
    for side, opta_side in (('home', 'Home'), ('away', 'Away')):
        players, seen = [], set()
        for widget, substitute in ((starting, False), (bench, True)):
            if widget is None:
                continue
            for row in widget.select(f'.widget-match-stats__team-container--{side} tr[data-person-id]'):
                player_id = row['data-person-id']
                if player_id in seen:
                    continue
                link = row.select_one('.widget-match-stats__person-name')
                if not link:
                    continue
                seen.add(player_id)
                shirt = row.select_one('.widget-match-stats__cell--shirt-number')
                pos = row.select_one('.widget-match-stats__cell--person-position abbr')
                position = {'Kaleci': 'G', 'Defans': 'D', 'Orta Saha': 'M', 'Forvet': 'F'}.get(pos.get('title') if pos else '', '')
                players.append({'id': player_id, 'name': link.get_text(' ', strip=True),
                                'number': shirt.get_text(strip=True) if shirt else '',
                                'position': position, 'substitute': substitute,
                                'rating': None, 'rating_count': 0,
                                'photo': f'https://file.mackolikfeeds.com/people/{player_id}'})
        formation = starting.select_one(f'.Opta-Crest.Opta-{opta_side} .Opta-TeamFormation')
        teams.append({'side': side, 'name': (match.get(side + 'Team') or {}).get('name', ''),
                      'formation': formation.get_text(strip=True) if formation else '', 'players': players})
    if not any(team['players'] for team in teams):
        raise ValueError('Maçkolik kadrosu henüz yayınlanmadı.')
    return {'available': True, 'mode': mode, 'confirmed': bool(starting.select('.Opta-Starter')),
            'teams': teams, 'source': 'Maçkolik', 'rating_source': None,
            'rating_message': 'Maçkolik web yanıtında oyuncu puanları ve turnuva ortalamaları bulunmuyor.',
            'updated_at': None}


def fetch_lineups(match, get, headers):
    day = datetime.strptime(match['date'], '%d.%m.%Y').date()
    response = get(LIVE_URL, attempts=1, headers=headers,
                   params={'sports[]': 'Soccer', 'matchDate': day.isoformat()}, timeout=(3.05, 10))
    response.raise_for_status()
    selected = resolve_match(match, response.json())
    if not re.fullmatch(r'[a-z0-9]+', selected['id']):
        raise ValueError('Geçersiz Maçkolik kimliği.')
    # The match page contains the squad; /kadro/<id> is not a valid route.
    slug = selected.get('matchSlug') or 'mac'
    if '/' in slug or '?' in slug or '#' in slug:
        raise ValueError('Geçersiz Maçkolik maç adresi.')
    response = get(f"https://www.mackolik.com/mac/{slug}/{selected['id']}",
                   attempts=1, headers=headers, timeout=(3.05, 10))
    response.raise_for_status()
    return parse_lineups(response.text, selected)
