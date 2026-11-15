import re
from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup

TR = timezone(timedelta(hours=3))


def parse_season(html, sport, team_id, name):
    soup = BeautifulSoup(html, 'html.parser')
    root = soup.select_one('[data-module="perform/p0/components/team/matches"]')
    if root is None:
        raise ValueError('Sezon fikstürü henüz mevcut değil.')
    rows, seen = [], set()
    league = ''
    for row in root.select('.p0c-team-matches__row'):
        if 'p0c-team-matches__row--header' in row.get('class', []):
            league = row.get_text(' ', strip=True) or league
            continue
        button = row.select_one('[data-start-timestamp][href]')
        home = row.select_one('.p0c-team-matches__team--home')
        away = row.select_one('.p0c-team-matches__team--away')
        if not button or not home or not away:
            continue
        def team(block):
            link = block.select_one('.p0c-team-matches__team-name')
            full = block.select_one('.p0c-team-matches__team-full-name')
            crest = block.select_one('img')
            return {'name': (full or link).get_text(' ', strip=True) if (full or link) else '',
                    'id': link.get('href', '').rstrip('/').split('/')[-1] if link else '',
                    'logo': crest.get('src', '') if crest else ''}
        h, a = team(home), team(away)
        if team_id not in (h['id'], a['id']):
            continue
        name = h['name'] if h['id'] == team_id else a['name']
        try:
            kickoff = datetime.fromtimestamp(int(button['data-start-timestamp']), TR)
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        url = button.get('href', '')
        mid = url.rstrip('/').split('/')[-1]
        if mid in seen or not re.fullmatch('[a-z0-9]+', mid):
            continue
        seen.add(mid)
        hs, aws = home.select_one('.p0c-team-matches__score'), away.select_one('.p0c-team-matches__score')
        hs, aws = hs.get_text(strip=True) if hs else '', aws.get_text(strip=True) if aws else ''
        has_score = hs.isdigit() and aws.isdigit()
        played = has_score and any(c.endswith(('--win', '--lose', '--draw')) for c in button.get('class', []))
        live = has_score and not played
        own, other = ((int(hs), int(aws)) if h['id'] == team_id else (int(aws), int(hs))) if played else (0, 0)
        result = ('G' if own > other else 'B' if own == other else 'M') if played else ''
        rows.append({'match_id': mid, 'home': h['name'], 'away': a['name'],
                     'home_source_id': h['id'], 'away_source_id': a['id'],
                     'home_logo': h['logo'], 'away_logo': a['logo'],
                     'date': kickoff.strftime('%d.%m.%Y'), 'time': kickoff.strftime('%H:%M'),
                     'score': f'{hs} - {aws}' if has_score else '', 'played': played, 'is_live': live, 'result': result,
                     'league': league, 'mackolik_url': url, '_timestamp': kickoff.timestamp()})
    rows.sort(key=lambda r: r['_timestamp'])
    for row in rows:
        row.pop('_timestamp', None)
    return {'team': name, 'team_id': team_id, 'sport': sport, 'scope': 'season', 'results': rows,
            'summary': {'count': sum(r['played'] for r in rows),
                        'wins': sum(r['result'] == 'G' for r in rows),
                        'draws': sum(r['result'] == 'B' for r in rows),
                        'losses': sum(r['result'] == 'M' for r in rows)}}
