"""Evaluate full-game basketball markets from the bot's score distribution."""
import math
import re
import unicodedata


LABELS = {
    'winner': 'Maç sonucu', 'total': 'Maç toplam sayı alt/üst',
    'home': 'Ev sahibi toplam sayı alt/üst', 'away': 'Deplasman toplam sayı alt/üst',
    'spread': 'Handikaplı maç sonucu',
}
NUMBER = r'[-+]?\d+(?:[.,]\d+)?'


def fold(value):
    value = str(value).lower().replace('ı', 'i').replace('−', '-')
    return ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c))


def describe(value):
    return f'{value:g}'.replace('.', ',')


def evaluate(scores, match, family, side, line=None, odd='-', source='model'):
    if family == 'winner':
        option = match[side]
        margin = lambda h, a: h - a if side == 'home' else a - h
    elif family == 'spread':
        option = f'{match[side]} {line:+g}'.replace('.', ',')
        margin = lambda h, a: (h - a if side == 'home' else a - h) + line
    else:
        option = f'{describe(line)} {"Alt" if side == "under" else "Üst"}'
        def margin(h, a):
            points = h if family == 'home' else a if family == 'away' else h + a
            return line - points if side == 'under' else points - line

    win, push = 0.0, 0.0
    for (h, a), mass in scores.items():
        outcome = margin(h, a)
        if outcome > 0:
            win += mass
        elif outcome == 0:
            push += mass
    try:
        decimal_odd = float(str(odd).replace(',', '.'))
    except ValueError:
        decimal_odd = 0
    if not math.isfinite(decimal_odd) or decimal_odd <= 1:
        decimal_odd, odd = 0, '-'
    return {
        'family': family, 'side': side, 'line': line,
        'market': LABELS[family] + ' (uzatma dahil)', 'option': option,
        'probability': round(win * 100, 1), 'push_probability': round(push * 100, 1),
        'odd': odd, 'source': source,
        'implied_probability': round(100 / decimal_odd, 1) if decimal_odd else None,
        'edge': round((win * decimal_odd + push - 1) * 100, 1) if decimal_odd else None,
    }


def listed_selections(markets, match):
    for market in markets:
        name = fold(market.get('name', ''))
        options = market.get('options', [])
        if len(options) != 2 or re.search(
            r'\byari\b|periyot|ceyrek|quarter|normal sure|uzatma haric|\bve\b|oyuncu|\btek\b|\bcift\b|ilk|fark araligi',
            name,
        ):
            continue
        if 'handikap' in name:
            family = 'spread'
        elif re.search(r'\b(?:alt|ust)\b', name):
            if 'ev sahibi' in name or fold(match['home']) in name:
                family = 'home'
            elif 'deplasman' in name or fold(match['away']) in name:
                family = 'away'
            else:
                family = 'total'
        elif 'mac sonucu' in name or 'mac galibi' in name:
            family = 'winner'
        else:
            continue

        threshold = fold(market.get('line', ''))
        if not re.fullmatch(NUMBER, threshold):
            numbers = re.findall(NUMBER, name)
            threshold = numbers[0] if len(numbers) == 1 else ''
        for option in options:
            label = fold(option.get('name', '')).strip()
            if family in ('winner', 'spread'):
                explicit = re.search(r'([+-]\d+(?:[.,]\d+)?)', label) if family == 'spread' else None
                team = (label[:explicit.start()] if explicit else label).strip(' ()')
                if team in ('1', 'ms 1', 'ms1', 'ev sahibi', fold(match['home'])):
                    side = 'home'
                elif team in ('2', 'ms 2', 'ms2', 'deplasman', fold(match['away'])):
                    side = 'away'
                else:
                    continue
                if family == 'winner':
                    yield family, side, None, option.get('odd', '-')
                elif explicit:
                    yield family, side, float(explicit[1].replace(',', '.')), option.get('odd', '-')
                elif threshold.startswith(('+', '-')):
                    adjustment = float(threshold.replace(',', '.'))
                    yield family, side, adjustment if side == 'home' else -adjustment, option.get('odd', '-')
            else:
                direction = re.search(r'\b(alt|ust)\b', label)
                numbers = re.findall(NUMBER, label)
                line = numbers[0] if len(numbers) == 1 else threshold
                if direction and re.fullmatch(NUMBER, line) and float(line.replace(',', '.')) > 0:
                    yield family, 'under' if direction[1] == 'alt' else 'over', float(line.replace(',', '.')), option.get('odd', '-')


def basketball_options(scores, match, markets, home_points, away_points):
    listed = {}
    for family, side, line, odd in listed_selections(markets, match):
        pick = evaluate(scores, match, family, side, line, odd, 'iddaa')
        if pick['edge'] is not None:
            key = family, side, line
            if key not in listed or pick['edge'] > listed[key]['edge']:
                listed[key] = pick

    lines = {
        'winner': None, 'total': math.floor(home_points + away_points) + .5,
        'home': math.floor(home_points) + .5, 'away': math.floor(away_points) + .5,
        'spread': math.floor(away_points - home_points) + .5,
    }
    picks = list(listed.values())
    for family, line in lines.items():
        if any(pick['family'] == family for pick in listed.values()):
            continue
        sides = ('home', 'away') if family in ('winner', 'spread') else ('under', 'over')
        for side in sides:
            pick_line = -line if family == 'spread' and side == 'away' else line
            picks.append(evaluate(scores, match, family, side, pick_line))

    def rank(pick):
        edge = pick['edge']
        return edge is not None, edge if edge is not None else 0, pick['probability']

    picks.sort(key=rank, reverse=True)
    return picks


def pick_reason(pick, prediction):
    home = prediction['home_expected_goals']
    away = prediction['away_expected_goals']
    family = pick['family']
    if family == 'total':
        return f'Beklenen toplam {home + away} sayı.'
    if family in ('home', 'away'):
        return f'Takımın beklenen skoru {home if family == "home" else away} sayı.'
    if family == 'spread':
        return f'Beklenen skor {home}–{away}. Handikap seçilen takımın skoruna eklenir.'
    return f'Beklenen skor {home}–{away}.'


def basketball_reply(prediction, message):
    query = fold(message)
    match = {side: prediction[f'{side}_team'] for side in ('home', 'away')}
    if re.search(r'periyot|ceyrek|\byari\b|oyuncu|normal sure|uzatma haric', query):
        return 'Bu maç için model, uzatma dahil maç sonu skorunu analiz ediyor.'
    family = None
    side = None
    if 'handikap' in query:
        family = 'spread'
    elif re.search(r'\b(?:alt|ust|toplam)\b', query):
        family = 'total'
        if 'ev sahibi' in query or fold(match['home']) in query:
            family = 'home'
        elif 'deplasman' in query or fold(match['away']) in query:
            family = 'away'
        direction = re.search(r'\b(alt|ust)\b', query)
        if direction:
            side = 'under' if direction[1] == 'alt' else 'over'
    elif 'mac sonucu' in query or 'kim kazanir' in query:
        family = 'winner'
    if family in ('spread', 'winner'):
        if 'ev sahibi' in query or fold(match['home']) in query:
            side = 'home'
        elif 'deplasman' in query or fold(match['away']) in query:
            side = 'away'
    picks = [p for p in prediction['alternatives'] if
             (family is None or p['family'] == family) and (side is None or p['side'] == side)]
    line_text = re.search(r'[+-]\d+(?:[.,]\d+)?' if family == 'spread' else NUMBER, query)
    if family in ('total', 'home', 'away', 'spread') and line_text:
        line = float(line_text[0].replace(',', '.'))
        if family == 'spread' and side is None:
            return 'Handikapı hangi takım için soruyorsun? Örneğin “ev sahibi -5,5 handikap”.'
        if abs(line) > 1000 or (family != 'spread' and line <= 0):
            return 'Geçerli bir sayı çizgisi yaz.'
        picks = [p for p in picks if p['line'] == line]
        if not picks:
            sides = (side,) if side else ('under', 'over')
            picks = [evaluate(prediction['full_time_scores'], match, family, item, line) for item in sides]
    elif family is None:
        picks = list({key: next(p for p in picks if p['family'] == key)
                      for key in dict.fromkeys(p['family'] for p in picks)}.values())

    lines = []
    for pick in picks[:6]:
        text = f"{LABELS[pick['family']]} · {pick['option']} · %{describe(pick['probability'])}"
        if pick['push_probability']:
            text += f" · İade %{describe(pick['push_probability'])}"
        if pick['edge'] is not None:
            text += f" · İddaa {pick['odd']} · Model getirisi %{describe(pick['edge'])}"
        else:
            text += ' · İddaa oranı yok'
            if pick['line'] is not None:
                text += ' (model çizgisi)'
        lines.append(f'{text}. {pick_reason(pick, prediction)}')
    return '\n'.join(lines) or 'Bu seçenek için model değerlendirmesi bulunamadı.'
