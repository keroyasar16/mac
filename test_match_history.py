import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from match_history import parse_form, score_text


class HistoryTests(unittest.TestCase):
    def test_halftime_not_part_of_final_score(self):
        from bs4 import BeautifulSoup
        cell = BeautifulSoup('<span>101 - 103 <span class="p0c-team-matches__half-time">(54 - 47)</span></span>', 'html.parser').span
        self.assertEqual(score_text(cell), '101 - 103')

    def test_basketball_uses_matching_team_and_excludes_current(self):
        row = '''<li class="p0c-team-matches__row"><a data-start-timestamp="{stamp}"></a>
            <a class="p0c-team-matches__team" href="/basketbol/takim/home/maclar/h">Home</a>
            <a class="p0c-team-matches__team" href="/basketbol/takim/away/maclar/a">Away</a>
            <span class="p0c-team-matches__button-score">76 - 71 <span class="p0c-team-matches__half-time">(45 - 27)</span></span></li>'''
        start = datetime(2026, 11, 15, 15, tzinfo=timezone.utc)
        html = '''<div data-module="perform/p0/components/team/matches" data-settings='{"asyncRequestParams":{"teamId":"h"}}'>'''
        html += row.format(stamp=int(start.timestamp()) - 86400) + row.format(stamp=int(start.timestamp())) + '</div>'
        data = parse_form(html, {'home': 'Home', 'away': 'Away', 'home_source_id': 'h', 'away_source_id': 'a'}, 'basketball', start)
        self.assertEqual(len(data['home']['results']), 1)
        self.assertEqual(data['home']['results'][0]['result'], 'G')
        self.assertEqual(data['home']['results'][0]['score'], '76 - 71')
        self.assertEqual(data['away']['results'], [])

    def test_missing_source_is_not_fake_empty_history(self):
        with self.assertRaises(ValueError):
            parse_form('<html></html>', {}, 'basketball', datetime.now(timezone.utc))

    def test_basketball_form_route_supported(self):
        import app
        match = {'match_id': 'm', 'mackolik_url': 'https://www.mackolik.com/basketbol/mac/h-a/m',
                 'date': '15.11.2026', 'time': '18:00', 'home': 'Home', 'away': 'Away',
                 'home_source_id': 'h', 'away_source_id': 'a'}
        expected = {'available': True, 'home': {'team': 'Home', 'results': []},
                    'away': {'team': 'Away', 'results': []}, 'h2h': []}
        with patch.object(app, 'lookup_match', return_value=match), patch.object(app, 'fetch_mackolik_form', return_value=expected) as fetch:
            response = app.app.test_client().get('/api/match/basketball/m/form')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_json()['available'])
            fetch.assert_called_once()


if __name__ == '__main__':
    unittest.main()
