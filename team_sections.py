from bs4 import BeautifulSoup


def text(node):
    return node.get_text(' ', strip=True) if node else ''


def parse_squad(html):
    soup = BeautifulSoup(html, 'html.parser')
    result = []
    for row in soup.select('.p0c-team-squad__table .p0c-team-squad__row'):
        name = row.select_one('.p0c-team-squad__player-name')
        if not name:
            continue
        def cell(key): return text(row.select_one('.p0c-team-squad__cell-player--' + key))
        photo = row.select_one('.p0c-team-squad__player-photo')
        result.append({'name': text(name), 'id': name.get('href', '').rstrip('/').split('/')[-1],
                       'number': cell('shirt-number'), 'position': cell('position'), 'age': cell('age'),
                       'games': cell('games-played') or cell('appearances'),
                       'photo': (photo.get('data-lazy') or photo.get('src')) if photo else ''})
    return result


def parse_transfers(html):
    soup = BeautifulSoup(html, 'html.parser')
    groups = []
    for widget in soup.select('.widget-transfers'):
        rows = []
        for row in widget.select('.widget-transfers__table tbody tr'):
            player = row.select_one('.widget-transfers__link--player')
            if not player:
                continue
            def cell(key): return text(row.select_one('.widget-transfers__cell--' + key))
            rows.append({'name': player.get('title') or text(player), 'position': cell('position'),
                         'age': cell('age'), 'team': text(row.select_one('.widget-transfers__label--team')),
                         'fee': cell('price'), 'contract': cell('contract')})
        groups.append({'name': text(widget.select_one('.widget-transfers__header')), 'rows': rows})
    return groups


def parse_standings(html, team_id):
    soup = BeautifulSoup(html, 'html.parser')
    groups = []
    for table in soup.select('.p0c-competition-tables__table'):
        headings = [text(h) or h.get('title', '') for h in table.select('thead tr th')]
        indexes = [i for i, h in enumerate(headings) if h]
        rows = []
        for tr in table.select('tbody tr'):
            cells = tr.select(':scope > td')
            if len(cells) != len(headings):
                continue
            team = tr.select_one('.p0c-competition-tables__link')
            tid = team.get('href', '').rstrip('/').split('/')[-1] if team else tr.get('data-team-id', '')
            values = []
            for i in indexes:
                cell = cells[i]
                if cell.select_one('.p0c-competition-tables__team-name'):
                    value = text(cell.select_one('.p0c-competition-tables__team-name--full, .p0c-competition-tables__team-name'))
                elif cell.select_one('.p0c-competition-tables__rank'):
                    value = text(cell.select_one('.p0c-competition-tables__rank'))
                else:
                    value = text(cell)
                values.append(value)
            rows.append({'cells': values, 'highlight': tid == team_id})
        if rows:
            groups.append({'headers': [headings[i] for i in indexes], 'rows': rows})
    return groups
