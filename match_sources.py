"""Verified public Mackolik live-score and match-page adapters."""
import json
import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

LIVE_URL = 'https://www.mackolik.com/perform/p0/ajax/components/competition/livescores/json'
TR = timezone(timedelta(hours=3))


def daily_matches(payload, sport, day):
    data = payload.get('data') or {}
    if payload.get('status') != 'success' or not isinstance(data.get('matches'), dict):
        raise ValueError('Maçkolik maç listesi okunamadı.')
    matches = []
    for event in data['matches'].values():
        competition = (data.get('competitions') or {}).get(event.get('competitionId')) or {}
        if competition.get('sport') != ('B' if sport == 'basketball' else 'S'):
            continue
        try:
            kickoff = datetime.fromtimestamp(event['mstUtc'] / 1000, TR)
            match_id = event['id']
            home, away = event['homeTeam'], event['awayTeam']
            if kickoff.date() != day or not home.get('name') or not away.get('name'):
                continue
            if not re.fullmatch('[a-z0-9]+', match_id):
                continue
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
        prefix = '/basketbol' if sport == 'basketball' else ''
        slug = event.get('matchSlug') or 'mac'
        if any(c in slug for c in '/?#'):
            continue
        live, finished = event.get('state') == 'live', event.get('state') == 'post'
        substate_raw = event.get('substate')
        substate = substate_raw if isinstance(substate_raw, str) else ''
        postponed = substate in ('postponed', 'cancelled')
        state = 'live' if live else 'finished' if finished else 'postponed' if postponed else 'upcoming'
        score = event.get('score') or {}
        hs, aws = str(score.get('home', '')), str(score.get('away', ''))
        def crest(team):
            if sport == 'basketball':
                return f"https://secure.cache.images.core.optasports.com/basketball/teams/30x30/uuid_{team['id']}.png"
            return f"https://file.mackolikfeeds.com/teams/{team['id']}"
        country, league = (competition.get('country') or {}).get('name', ''), competition.get('name', '')
        # Canlı maçlarda substate dakika bilgisini içerir (ör: "45", "HT", "90+3")
        if live and substate and substate not in ('postponed', 'cancelled', 'null', 'none'):
            substate_upper = substate.upper()
            if substate.isdigit():
                label = f"{substate}'"
            elif substate_upper in ('HT', 'IY', 'H.T.', 'HALFTIME', 'HALF_TIME', 'HALF-TIME'):
                label = 'İY'
            else:
                label = substate
        else:
            label = event.get('statusBoxContent') or ('Canlı' if live else 'MS' if finished else 'Ertelendi' if postponed else 'Oynanacak')
        matches.append({'match_id': match_id, 'home': home['name'], 'away': away['name'],
                        'home_logo': crest(home), 'away_logo': crest(away), 'home_id': None, 'away_id': None,
                        'iddaa_event_id': str(event.get('iddaaCode') or ''),
                        'date': kickoff.strftime('%d.%m.%Y'), 'time': kickoff.strftime('%H:%M'),
                        'country': country, 'league': league, 'league_label': ' · '.join(filter(None, (country, league))),
                        'score': f'{hs} - {aws}' if hs.isdigit() and aws.isdigit() else '',
                        'is_live': live, 'is_finished': finished, 'match_status': state, 'status_label': str(label),
                        'source': 'Maçkolik', 'source_updated_at': event.get('lastUpdated'),
                        'home_source_id': home['id'], 'away_source_id': away['id'],
                        'mackolik_url': f'https://www.mackolik.com{prefix}/mac/{slug}/{match_id}'})
    return matches


def numeric(value):
    match = re.search(r'-?\d+(?:[.,]\d+)?', value)
    return float(match[0].replace(',', '.')) if match else None


def parse_statistics(html, sport):
    soup = BeautifulSoup(html, 'html.parser')
    groups = []
    if sport == 'football':
        names = ['Genel', 'Pas', 'Hücum', 'Savunma', 'Disiplin']
        for index, table in enumerate(soup.select('.Opta-Stats-Bars')):
            items = []
            for row in table.select('tr'):
                label = row.select_one('.Opta-Stats-Bars-Text')
                if not label:
                    continue
                values_row = row.find_next_sibling('tr')
                values = values_row.select('td.Opta-Outer') if values_row else []
                if len(values) < 2:
                    continue
                home, away = values[0].get_text(' ', strip=True), values[-1].get_text(' ', strip=True)
                items.append({'label': label.get_text(' ', strip=True), 'home': home, 'away': away,
                              'home_value': numeric(home), 'away_value': numeric(away)})
            if items:
                groups.append({'name': names[index] if index < len(names) else 'İstatistikler', 'items': items})
    else:
        totals = []
        for side in ('home', 'away'):
            table = soup.select_one(f'.widget-basketball-match-box-score__team--{side} table')
            totals.append([c.get_text(' ', strip=True) for c in table.select('tfoot tr td')] if table else [])
        labels = {2: 'Sayı', 3: 'Ribaund', 4: 'Asist', 5: '2 sayılık (isabet/deneme)',
                  6: '3 sayılık (isabet/deneme)', 7: 'Serbest atış (isabet/deneme)',
                  8: 'Faul', 9: 'Blok', 10: 'Top çalma', 11: 'Top kaybı'}
        items = []
        for col, label in labels.items():
            if all(len(t) > col for t in totals):
                home, away = totals[0][col], totals[1][col]
                if home in ('', '-') and away in ('', '-'):
                    continue
                items.append({'label': label, 'home': home, 'away': away,
                              'home_value': numeric(home), 'away_value': numeric(away)})
        if items:
            groups.append({'name': 'Takım toplamları', 'items': items})
    return groups


def parse_incidents(html):
    soup = BeautifulSoup(html, 'html.parser')
    widget = soup.select_one('[data-module="key-events"]')
    if not widget:
        return [], False
    settings = json.loads(widget.get('data-settings', '{}'))
    result = []
    for row in settings.get('keyEvents') or []:
        kind = row.get('type')
        detail = ''
        if kind == 'goal':
            detail = {'penalty-goal': 'Penaltı', 'own-goal': 'Kendi kalesine'}.get(row.get('subType'), '')
            if row.get('assistPlayerName'):
                detail = ' · '.join(filter(None, [detail, 'Asist: ' + row['assistPlayerName']]))
        elif kind == 'card':
            kind = 'yellow' if row.get('subType') == 'yc' else 'red'
        elif kind == 'substitute':
            kind, detail = 'sub', 'Çıkan: ' + (row.get('playerOutName') or '')
        else:
            continue
        result.append({'type': kind, 'minute': str(row.get('timeMin') or '') + "'",
                       'team': row.get('position') or '', 'player': row.get('playerName') or '',
                       'detail': detail, 'score': row.get('score') or ''})
    return result, True
