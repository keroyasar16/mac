import unittest
from datetime import date
from unittest.mock import patch

import app


class RefreshTests(unittest.TestCase):
    def match(self, mid, league, day='15.11.2026'):
        return {'match_id': mid, 'iddaa_event_id': mid, 'date': day, 'time': '22:45',
                'home': 'Home', 'away': 'Away', 'country': 'ABD', 'league': league,
                'league_label': 'ABD ' + league, 'score': '20 - 15', 'is_live': True,
                'is_finished': False, 'match_status': 'live', 'status_label': 'Canlı'}

    def test_favorites_update_outside_selected_league(self):
        matches = [self.match('1', 'NBA'), self.match('2', 'EuroLeague')]
        with patch.object(app, 'fetch_daily_matches', return_value=matches):
            response = app.app.test_client().post('/api/live-matches?sport=basketball&lig=nba', json={'favorites': []})
        data = response.get_json()
        self.assertEqual([m['match_id'] for m in data['matches']], ['1'])
        self.assertEqual(len(data['favorite_matches']), 2)

    def test_previous_day_favorite_refresh(self):
        old = self.match('old', 'NBA', '14.11.2026')
        old['is_live'], old['is_finished'], old['score'] = False, True, '100 - 99'
        with patch.object(app, 'today_tr', return_value=date(2026, 11, 15)), \
             patch.object(app, 'fetch_daily_matches', return_value=[]), \
             patch.object(app, 'favorite_history_day', return_value=[old]) as history:
            response = app.app.test_client().post('/api/live-matches?sport=basketball', json={'favorites': [{'match_id': 'old', 'date': '14.11.2026'}]})
        history.assert_called_once()
        self.assertEqual(response.get_json()['favorite_matches'][0]['score'], '100 - 99')

    def test_one_second_cache_really_expires(self):
        calls = []
        @app.shared_refresh
        @app.ttl_cache(1, stale_ttl=0)
        def unique_refresh_test():
            calls.append(1)
            return len(calls)
        with patch.object(app.time, 'time', return_value=100):
            self.assertEqual(unique_refresh_test(), 1)
        with patch.object(app.time, 'time', return_value=100.5):
            self.assertEqual(unique_refresh_test(), 1)
        with patch.object(app.time, 'time', return_value=101.1):
            self.assertEqual(unique_refresh_test(), 2)


if __name__ == '__main__':
    unittest.main()
