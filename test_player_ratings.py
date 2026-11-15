import unittest
from unittest.mock import patch
from player_ratings import rating_for, build_lineups, fetch_feed, number


class RatingTests(unittest.TestCase):
    def setUp(self):
        self.feed = {'competition_id': 'c', 'season_id': 's', 'match_id': 'now',
                     'kickoff': '2026-11-15T18:00:00Z', 'current': {'1': {'rating': 8.4}},
                     'history': {'1': []}}

    def row(self, match, rating=7, **changes):
        return {'competition_id': 'c', 'season_id': 's', 'match_id': match, 'rating': rating,
                'kickoff': '2026-11-01T18:00:00Z', 'status': 'finished', **changes}

    def test_average_scope_and_deduplication(self):
        self.feed['history']['1'] = [self.row('a', 6), self.row('a', 6), self.row('b', 8),
             self.row('other', 10, competition_id='cup'), self.row('old', 10, season_id='old'),
             self.row('future', 10, kickoff='2026-12-01T18:00:00Z'), self.row('now', 10),
             self.row('playing', 10, status='inprogress'), self.row('missing', None)]
        self.assertEqual(rating_for({'id': 1}, self.feed, 'average'), (7, 2))

    def test_live_and_final_use_only_current_match(self):
        for mode in ('live', 'final'):
            self.assertEqual(rating_for({'id': 1}, self.feed, mode), (8.4, 1))
            self.assertEqual(rating_for({'id': 2}, self.feed, mode), (None, 0))

    def test_no_rating_substitution(self):
        result = build_lineups({'home': {'players': [{'player': {'id': 1, 'name': 'Test'},
                                                      'statistics': {'rating': 9.9}}]}}, {})
        self.assertIsNone(result['teams'][0]['players'][0]['rating'])

    def test_missing_history(self):
        self.assertEqual(rating_for({'id': 1}, self.feed, 'average'), (None, 0))

    def test_valid_range(self):
        for value in (None, True, 'nan', 'inf', -1, 100):
            self.assertIsNone(number(value))

    def test_unconfigured_feed(self):
        with patch.dict('os.environ', {'OPTA_BRIDGE_URL': ''}):
            self.assertIsNone(fetch_feed(1, {}, 'live')[0])

    def test_status(self):
        for status, expected in [('notstarted', 'average'), ('inprogress', 'live'), ('finished', 'final')]:
            self.assertEqual(build_lineups({}, {'status': {'type': status}})['mode'], expected)

    def test_bridge_mismatch_and_stale(self):
        event = {'startTimestamp': 1794765600, 'tournament': {'uniqueTournament': {'id': 2}}, 'season': {'id': 3}}
        feed = {**self.feed, 'source': 'Opta', 'metric': 'player_rating_0_10',
                'sofascore_event_id': 1, 'sofascore_competition_id': 2, 'sofascore_season_id': 3,
                'kickoff': '2026-11-15T18:00:00Z', 'updated_at': '2000-01-01T00:00:00Z'}
        # Use the same explicit instant; do not depend on wall clock for kickoff.
        from player_ratings import instant
        event['startTimestamp'] = instant(feed['kickoff']).timestamp()
        with patch.dict('os.environ', {'OPTA_BRIDGE_URL': 'https://example.test/opta'}), patch('player_ratings.requests.get') as get:
            get.return_value.json.return_value = feed
            self.assertIsNone(fetch_feed(1, event, 'live')[0])
            self.assertIsNotNone(fetch_feed(1, event, 'average')[0])
            feed['sofascore_season_id'] = 9
            self.assertIsNone(fetch_feed(1, event, 'average')[0])

    def test_route_without_opta(self):
        import app
        event = {'id': 1, 'status': {'type': 'inprogress'}, 'homeTeam': {'name': 'Home'}}
        payload = {'confirmed': True, 'home': {'players': [{'player': {'id': 1, 'name': 'Player'}, 'statistics': {'rating': 9}}]}}
        expected = build_lineups(payload, event)
        with patch.object(app, 'lookup_match', return_value={'match_id': '1', 'date': '15.11.2026'}), \
             patch.object(app, 'fetch_mackolik_lineups', return_value={'available': True, **expected}):
            response = app.app.test_client().get('/api/match/football/sf-1/lineups')
            self.assertEqual(response.status_code, 200)
            data = response.get_json()
            self.assertTrue(data['available'])
            self.assertEqual(data['mode'], 'live')
            self.assertIsNone(data['teams'][0]['players'][0]['rating'])
            self.assertEqual(response.headers['Cache-Control'], 'no-store')


if __name__ == '__main__':
    unittest.main()
