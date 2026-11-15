import unittest
from mackolik_lineups import parse_lineups, resolve_match


class MackolikTests(unittest.TestCase):
    def test_exact_id(self):
        event = {'id': 'uuid', 'rbId': 123}
        self.assertEqual(resolve_match({'match_id': '123'}, {'data': {'matches': {'uuid': event}}}), event)

    def test_no_fuzzy_matching(self):
        with self.assertRaises(ValueError):
            resolve_match({'match_id': 'wrong', 'home': 'Finlandiya'},
                          {'data': {'matches': {'uuid': {'id': 'uuid'}}}})

    def test_unpublished(self):
        with self.assertRaises(ValueError):
            parse_lineups('<html></html>', {'id': 'm'})

    def test_parse_verified_structure(self):
        html = '''<div data-module="match-stats" data-settings='{"asyncRequestParams":{"matchId":"m","ajaxViewName":"starting-formation"}}'>
        <div data-match-status="postGame"><i class="Opta-Starter"></i>
        <div class="Opta-Crest Opta-Home"><span class="Opta-TeamFormation">4-3-3</span></div>
        <div class="widget-match-stats__team-container--home"><table><tr data-person-id="p">
        <td class="widget-match-stats__cell--shirt-number">12</td>
        <td class="widget-match-stats__cell--person-position"><abbr title="Kaleci">K</abbr></td>
        <td><a class="widget-match-stats__person-name">Player</a></td></tr></table></div></div></div>'''
        data = parse_lineups(html, {'id': 'm', 'homeTeam': {'name': 'Home'}, 'state': 'post'})
        self.assertEqual(data['mode'], 'final')
        self.assertTrue(data['confirmed'])
        team = data['teams'][0]
        self.assertEqual(team['formation'], '4-3-3')
        self.assertEqual(team['players'][0]['number'], '12')
        self.assertIsNone(team['players'][0]['rating'])


if __name__ == '__main__':
    unittest.main()
