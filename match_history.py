"""Match form from verified football comparison and basketball form pages."""
import json
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup


def text(element):
    return element.get_text(' ', strip=True) if element else ''


def score_text(element):
    if not element:
        return ''
    clone = BeautifulSoup(str(element), 'html.parser')
    for half in clone.select('[class*="half-time"]'):
        half.decompose()
    return clone.get_text(' ', strip=True)


def parse_form(html, match, sport, kickoff):
    soup = BeautifulSoup(html, 'html.parser')
    histories = {'home': [], 'away': []}
    ids = {side: str(match.get(side + '_source_id') or '') for side in histories}
    found = False
    if sport == 'basketball':
        for widget in soup.select('[data-module="perform/p0/components/team/matches"]'):
            try:
                team_id = str(json.loads(widget.get('data-settings', '{}'))['asyncRequestParams']['teamId'])
            except (KeyError, TypeError, ValueError):
                continue
            side = next((s for s in ids if ids[s] and ids[s] == team_id), None)
            if side is None:
                continue
            found = True
            for row in widget.select('.p0c-team-matches__row'):
                teams = row.select('.p0c-team-matches__team')
                button = row.select_one('.p0c-team-matches__button-score')
                time = row.select_one('[data-start-timestamp]')
                try:
                    played = datetime.fromtimestamp(int(time['data-start-timestamp']), timezone.utc)
                except (KeyError, TypeError, ValueError, OSError, OverflowError):
                    continue
                score = score_text(button)
                if len(teams) != 2 or not re.fullmatch(r'\d+\s*-\s*\d+', score) or played >= kickoff:
                    continue
                home_id = teams[0].get('href', '').rstrip('/').split('/')[-1]
                histories[side].append({'home': text(teams[0]), 'away': text(teams[1]), 'score': score,
                                        'played': played, 'own_home': home_id == team_id})
    else:
        for block in soup.select('.p0c-match-head-to-head__played-matches > div'):
            for row in block.select('.p0c-match-head-to-head__last-games--row'):
                home = row.select_one('.p0c-match-head-to-head__last-games--home-team-link')
                away = row.select_one('.p0c-match-head-to-head__last-games--away-team-link')
                if not home or not away:
                    continue
                row_ids = [home.get('href', '').rstrip('/').split('/')[-1], away.get('href', '').rstrip('/').split('/')[-1]]
                side = next((s for s in ids if ids[s] and ids[s] in row_ids), None)
                if side is None:
                    continue
                found = True
                try:
                    played = datetime.strptime(text(row.select_one('.p0c-match-head-to-head__last-games--date')), '%d/%m/%y').replace(tzinfo=kickoff.tzinfo)
                except ValueError:
                    continue
                score = text(row.select_one('.p0c-match-head-to-head__last-games--score'))
                if not re.fullmatch(r'\d+\s*-\s*\d+', score) or played.date() >= kickoff.date():
                    continue
                histories[side].append({'home': text(row.select_one('.p0c-match-head-to-head__last-games--home-team-name')),
                                        'away': text(row.select_one('.p0c-match-head-to-head__last-games--away-team-name')),
                                        'score': score, 'played': played, 'own_home': row_ids[0] == ids[side]})
    if not found:
        raise ValueError('Maç geçmişi henüz mevcut değil.')

    def block(side):
        unique = {(r['played'], r['home'], r['away']): r for r in histories[side]}
        results = []
        for row in sorted(unique.values(), key=lambda r: r['played'], reverse=True)[:5]:
            h, a = map(int, re.split(r'\s*-\s*', row['score']))
            own, other = (h, a) if row['own_home'] else (a, h)
            results.append({'home': row['home'], 'away': row['away'], 'score': row['score'],
                            'date': row['played'].astimezone(kickoff.tzinfo).strftime('%d.%m.%Y'),
                            'result': 'G' if own > other else 'B' if own == other else 'M'})
        results.reverse()  # UI shows newest first by reversing for rows.
        return {'team': match[side], 'results': results,
                'summary': {'count': len(results), 'wins': sum(r['result'] == 'G' for r in results),
                            'draws': sum(r['result'] == 'B' for r in results), 'losses': sum(r['result'] == 'M' for r in results)}}

    h2h = []
    for row in soup.select('.widget-basketball-match-previous-games__row'):
        teams = row.select('.widget-basketball-match-previous-games__team')
        time = row.select_one('[data-utc]')
        score = score_text(row.select_one('.widget-basketball-match-previous-games__button-score'))
        try:
            played = datetime.fromtimestamp(int(time['data-utc']) / 1000, timezone.utc)
        except (TypeError, KeyError, ValueError, OSError, OverflowError):
            continue
        team_ids = {t.get('href', '').rstrip('/').split('/')[-1] for t in teams}
        if len(teams) == 2 and team_ids == set(ids.values()) and played < kickoff and re.fullmatch(r'\d+\s*-\s*\d+', score):
            h2h.append({'home': text(teams[0]), 'away': text(teams[1]), 'score': score,
                        'date': played.astimezone(kickoff.tzinfo).strftime('%d.%m.%Y'), '_played': played})
    h2h.sort(key=lambda r: r['_played'], reverse=True)
    h2h = [{k: v for k, v in r.items() if k != '_played'} for r in h2h[:5]]
    return {'available': True, 'home': block('home'), 'away': block('away'), 'h2h': h2h}
