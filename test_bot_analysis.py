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
        for family in ('winner', 'total', 'home', 'away', 'spread'):
            picks = [r for r in p['alternatives'] if r['family'] == family]
            self.assertEqual(len(picks), 2)
            self.assertAlmostEqual(sum(r['probability'] for r in picks), 100, places=1)

    def test_basketball_listed_total_and_handicap(self):
        from basketball_markets import basketball_reply, evaluate
        match = {'home': 'Home', 'away': 'Away'}
        markets = [
            {'name': 'Maç Alt/Üst', 'line': '160,5',
             'options': [{'name': 'Alt', 'odd': '1,90'}, {'name': 'Üst', 'odd': '1,85'}]},
            {'name': 'Handikaplı Maç Sonucu', 'line': '-4,5',
             'options': [{'name': '1', 'odd': '1,80'}, {'name': '2', 'odd': '1,90'}]},
            {'name': 'İlk Yarı Alt/Üst', 'line': 80,
             'options': [{'name': 'Alt', 'odd': '1,90'}, {'name': 'Üst', 'odd': '1,90'}]},
        ]
        p = basketball_prediction(match, sample_history(), markets)
        listed = [pick for pick in p['alternatives'] if pick['source'] == 'iddaa']
        self.assertEqual({pick['line'] for pick in listed}, {160.5, -4.5, 4.5})
        self.assertIn('İddaa 1,85', basketball_reply(p, '160,5 üst'))
        self.assertIn('model çizgisi', basketball_reply(p, '165,5 üst'))
        exact = evaluate({(84, 76): .4, (85, 76): .6}, match, 'total', 'over', 160, 2)
        self.assertEqual((exact['probability'], exact['push_probability'], exact['edge']), (60, 40, 60))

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
            self.assertIn('data-q="Maç toplam sayı alt üst"', text)
            self.assertIn('Model çizgisi', text)
            analyze.assert_called_once()


if __name__ == '__main__':
    unittest.main()
