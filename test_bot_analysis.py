import unittest
from unittest.mock import patch

from bot_analysis import basketball_prediction, percent, squad_context


def sample_history():
    def rows(team):
        return [{'home': team, 'away': 'Other', 'score': f'{80+i} - {75+i}', 'result': 'G',
                 'date': f'{i+1:02d}.11.2026'} for i in range(5)]
    return {'home': {'results': rows('Home')}, 'away': {'results': rows('Away')}, 'h2h': []}


class BotTests(unittest.TestCase):
    def test_basketball_distribution_and_integer_scores(self):
        p = basketball_prediction({'home': 'Home', 'away': 'Away'}, sample_history())
        self.assertAlmostEqual(sum(p['full_time_scores'].values()), 1)
        self.assertTrue(all(h != a for h, a in p['full_time_scores']))
        self.assertEqual(len(p['score_predictions']), 5)
        self.assertTrue(all(type(s['home']) is int and type(s['away']) is int for s in p['score_predictions']))
        self.assertTrue(all('.' not in s['probability'] for s in p['score_predictions']))
        self.assertEqual(sum(r['probability'] for r in p['alternatives']), 100)

    def test_small_probabilities_do_not_round_to_zero(self):
        self.assertEqual(percent(.001), '%1’den az')
        self.assertEqual(percent(.257), '%26')

    def test_insufficient_history_does_not_invent_scores(self):
        h = sample_history()
        h['home']['results'] = h['home']['results'][:2]
        with self.assertRaises(ValueError):
            basketball_prediction({'home': 'Home', 'away': 'Away'}, h)

    def test_missing_squads_not_claimed_healthy(self):
        data = squad_context('<html></html>', {'home': 'Home', 'away': 'Away'}, 'basketball')
        self.assertFalse(data['home']['confirmed'])
        self.assertEqual(data['home']['absence_status'], 'Bilgi paylaşılmadı')
        self.assertEqual(data['home']['players'], [])

    def test_basketball_bot_renders_score_button(self):
        import app
        match = {'match_id': 'basket-test', 'home': 'Home', 'away': 'Away', 'time': '23:59',
                 'league': 'NBA', 'match_status': 'upcoming', 'iddaa_event_id': ''}
        p = basketball_prediction(match, sample_history())
        p['squad_context'] = squad_context('', match, 'basketball')
        with patch.object(app, 'fetch_daily_matches_and_markets', return_value=([match], {}, None)), \
             patch.object(app, 'analyze_sports_fixture', return_value=(p, [])) as analyze, \
             patch.object(app, 'maybe_warm_logo_directory'), patch.object(app, 'build_nav_menu', return_value={}):
            response = app.app.test_client().post('/iddaa-bot', data={'sport': 'basketball', 'match_id': 'basket-test', 'action': 'scores'})
            self.assertEqual(response.status_code, 200)
            text = response.get_data(as_text=True)
            self.assertIn('Skor tahmini', text)
            self.assertIn('Kadro ve maç öncesi durum', text)
            self.assertIn('name="sport" value="basketball"', text)
            analyze.assert_called_once()


if __name__ == '__main__':
    unittest.main()
