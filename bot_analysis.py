"""Basketball score distribution and verified squad context for the bot."""
import math
import re
from statistics import mean, pstdev
from bs4 import BeautifulSoup
from basketball_markets import basketball_options, pick_reason
from mackolik_lineups import parse_lineups


def percent(probability):
    if 0 < probability < .01:
        return '%1’den az'
    if .99 < probability < 1:
        return '%99’dan fazla'
    return f'%{round(probability * 100)}'


def top_scores(scores, count=5):
    return [{'home': int(h), 'away': int(a), 'probability': percent(p)}
            for (h, a), p in sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:count]]


def basketball_prediction(match, history, markets=()):
    def profile(side):
        team = match[side]
        rows = history[side]['results']
        scored, conceded = [], []
        for row in rows:
            h, a = map(int, re.split(r'\s*-\s*', row['score']))
            own_home = row['home'] == team
            scored.append(h if own_home else a)
            conceded.append(a if own_home else h)
        if len(scored) < 3:
            raise ValueError('Skor tahmini için iki takımın da en az 3 tamamlanmış maçı gerekiyor.')
        wins = sum(r['result'] == 'G' for r in rows)
        return {'team': team, 'form': ''.join(r['result'] for r in rows), 'count': len(rows),
                'wins': wins, 'draws': 0, 'losses': len(rows) - wins,
                'goals_for': round(mean(scored)), 'goals_against': round(mean(conceded)),
                '_scored': scored, '_conceded': conceded}
    home, away = profile('home'), profile('away')
    hm = (mean(home['_scored']) + mean(away['_conceded'])) / 2
    am = (mean(away['_scored']) + mean(home['_conceded'])) / 2
    hs = max(8, (pstdev(home['_scored']) + pstdev(away['_conceded'])) / 2)
    aws = max(8, (pstdev(away['_scored']) + pstdev(home['_conceded'])) / 2)
    def bins(mu, sd):
        def cdf(x): return .5 * (1 + math.erf((x - mu) / (sd * math.sqrt(2))))
        return {i: cdf(i + .5) - cdf(i - .5) for i in range(max(0, int(mu - 6 * sd)), int(mu + 6 * sd) + 1)}
    scores = {(h, a): hp * ap for h, hp in bins(hm, hs).items() for a, ap in bins(am, aws).items() if h != a}
    total = sum(scores.values())
    scores = {score: p / total for score, p in scores.items()}
    picks = basketball_options(scores, match, markets, hm, am)
    recommended = next((p for p in picks if p['edge'] is not None and p['edge'] > 0), None)
    label = 'Modelde pozitif beklenen getiri'
    if recommended is None:
        recommended = max(picks, key=lambda p: p['probability'])
        label = 'En yüksek model olasılığı'
    prediction = {'sport': 'basketball', 'home_team': match['home'], 'away_team': match['away'],
                  'home_form': home, 'away_form': away, 'home_venue_form': None, 'away_venue_form': None,
                  'home_expected_goals': round(hm), 'away_expected_goals': round(am),
                  'full_time_scores': scores, 'score_predictions': top_scores(scores),
                  'recommended': recommended, 'alternatives': picks, 'odds_estimated': False,
                  'recommendation_type': label, 'h2h_matches': history['h2h'],
                  'analyzed_market_count': len(picks), 'h2h_home_form': None, 'h2h_away_form': None}
    for pick in picks:
        pick['reason'] = pick_reason(pick, prediction)
    return prediction



def squad_context(html, match, sport):
    soup = BeautifulSoup(html, 'html.parser')
    result = {side: {'name': match[side], 'formation': '', 'players': [], 'absences': [],
                     'confirmed': False, 'absence_status': 'Bilgi paylaşılmadı'} for side in ('home', 'away')}
    if sport == 'football':
        try:
            lineups = parse_lineups(html, {'id': match['match_id'], 'state': 'pre',
                                          'homeTeam': {'name': match['home']}, 'awayTeam': {'name': match['away']}})
            for team in lineups['teams']:
                result[team['side']].update(formation=team['formation'],
                        players=[p['name'] for p in team['players'] if not p['substitute']], confirmed=lineups['confirmed'])
        except ValueError:
            pass
    else:
        for side in result:
            table = soup.select_one(f'.widget-basketball-match-box-score__team--{side}')
            if table:
                link = table.select_one('.widget-basketball-match-box-score__team-link')
                team_id = link.get('href', '').rstrip('/').split('/')[-1] if link else ''
                if not team_id or team_id != str(match.get(side + '_source_id')):
                    continue
                starters = table.select('.widget-basketball-match-box-score__player--starting')
                result[side]['players'] = [p.get('title') or p.get_text(' ', strip=True) for p in starters]
                result[side]['confirmed'] = False  # box-score starting marker is not confirmation of a future starting five
    for widget in soup.select('[data-module="sidelined-players"]'):
        crest = widget.select_one('.widget-sidelined-players__header-crest')
        team_id = crest.get('src', '').rstrip('/').split('/')[-1] if crest else ''
        side = next((s for s in result if team_id and team_id == str(match.get(s + '_source_id'))), None)
        if side is None:
            continue
        for row in widget.select('.widget-sidelined-players__item'):
            player = row.select_one('.widget-sidelined-players__name')
            if player:
                result[side]['absences'].append(player.get_text(' ', strip=True))
        if result[side]['absences']:
            result[side]['absence_status'] = 'Sakat / cezalı listesi'
    for side in result:
        context = result[side]
        notes = []
        if context['players']:
            notes.append(('Açıklanan kadro' if context['confirmed'] else 'Muhtemel kadro') + f": {len(context['players'])} oyuncu.")
        else:
            notes.append('Maç kadrosu henüz açıklanmadı.')
        if context['formation']:
            notes.append(context['formation'] + ' dizilişi.')
        if context['absences']:
            notes.append(f"{len(context['absences'])} oyuncu sakat / cezalı listesinde; maç öncesi kadro belirsizliği bulunuyor.")
        context['analysis'] = ' '.join(notes)
    return result
