import unittest
from datetime import date
from unittest.mock import patch

from match_sources import daily_matches, parse_statistics, parse_incidents


class SourceTests(unittest.TestCase):
    def event(self):
        return {'id': 'abc', 'homeTeam': {'id': 'h', 'name': 'Home'}, 'awayTeam': {'id': 'a', 'name': 'Away'},
                'matchSlug': 'home-away', 'competitionId': 'league', 'mstUtc': 1794736800000,
                'state': 'live', 'score': {'home': '10', 'away': '9'}, 'iddaaCode': 12}

    def test_basketball_source_and_date(self):
        payload = {'status': 'success', 'data': {'competitions': {'league': {'sport': 'B', 'name': 'NBA'}},
                    'matches': {'abc': self.event()}}}
        matches = daily_matches(payload, 'basketball', date(2026, 11, 15))
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['score'], '10 - 9')
        self.assertIn('/basketbol/mac/', matches[0]['mackolik_url'])
        self.assertEqual(daily_matches(payload, 'football', date(2026, 11, 15)), [])
        self.assertEqual(daily_matches(payload, 'basketball', date(2026, 11, 16)), [])

    def test_bad_payload_is_failure_not_empty_success(self):
        with self.assertRaises(ValueError):
            daily_matches({'status': 'fail'}, 'basketball', date(2026, 11, 15))

    def test_football_percent_and_decimal(self):
        groups = parse_statistics('<table class="Opta-Stats-Bars"><tr><th class="Opta-Stats-Bars-Text">Pas %</th></tr>'
                '<tr><td class="Opta-Outer">%86,6</td><td></td><td class="Opta-Outer">%79,2</td></tr></table>', 'football')
        self.assertEqual(groups[0]['items'][0]['home_value'], 86.6)
        self.assertEqual(groups[0]['items'][0]['away'], '%79,2')

    def test_no_statistics_is_not_zeroes(self):
        self.assertEqual(parse_statistics('<html></html>', 'football'), [])
        self.assertEqual(parse_statistics('<html></html>', 'basketball'), [])

    def test_events_verified_embedded_json(self):
        html = '''<div data-module="key-events" data-settings='{"keyEvents":[{"type":"goal","subType":"penalty-goal","timeMin":"26","position":"away","playerName":"Player","score":"3-1"}]}'></div>'''
        events, available = parse_incidents(html)
        self.assertTrue(available)
        self.assertEqual(events[0]['detail'], 'Penaltı')
        self.assertEqual(events[0]['team'], 'away')

    def test_details_uses_working_source_without_sofa(self):
        import app
        result = {'statistics': [{'name': 'Genel', 'items': []}], 'info': {}, 'incidents': [], 'source': 'Maçkolik'}
        with patch.object(app, 'lookup_match', return_value={'mackolik_url': 'https://www.mackolik.com/mac/home-away/abc'}), \
             patch.object(app, 'fetch_mackolik_details', return_value=result), \
             patch.object(app, 'find_sofascore_event') as sofa:
            response = app.app.test_client().get('/api/match/football/abc/details')
            self.assertTrue(response.get_json()['available'])
            self.assertEqual(response.get_json()['source'], 'Maçkolik')
            sofa.assert_not_called()


if __name__ == '__main__':
    unittest.main()
