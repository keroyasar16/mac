import unittest
from datetime import date
from unittest.mock import patch
import app
from team_sections import parse_squad, parse_transfers, parse_standings


class TeamDateTests(unittest.TestCase):
    def test_roster_is_not_limited_to_starting_eleven(self):
        rows = ''.join(f'<tr class="p0c-team-squad__row"><td><a class="p0c-team-squad__player-name" href="/futbolcu/p/{i}">Player {i}</a></td></tr>' for i in range(28))
        self.assertEqual(len(parse_squad('<table class="p0c-team-squad__table">' + rows + '</table>')), 28)

    def test_transfer_details_are_not_extra_players(self):
        html = '''<div class="widget-transfers"><h2 class="widget-transfers__header">Gelen oyuncular</h2>
        <table class="widget-transfers__table"><tbody><tr><td><a class="widget-transfers__link--player" title="Full name">Name</a></td></tr>
        <tr class="widget-transfers__row--details"><td>Other details</td></tr></tbody></table></div>'''
        result = parse_transfers(html)
        self.assertEqual(len(result[0]['rows']), 1)
        self.assertEqual(result[0]['rows'][0]['name'], 'Full name')

    def test_standings_skips_blank_change_column_without_shifting_points(self):
        html = '''<table class="p0c-competition-tables__table"><thead><tr><th>#</th><th></th><th>Takım</th><th>P</th></tr></thead>
        <tbody><tr data-team-id="a"><td><span class="p0c-competition-tables__rank">1</span><label>1</label></td><td></td>
        <td><a class="p0c-competition-tables__link" href="/takim/a"><span class="p0c-competition-tables__team-name--full p0c-competition-tables__team-name">Team</span></a></td><td>32</td></tr></tbody></table>'''
        result = parse_standings(html, 'a')[0]
        self.assertEqual(result['headers'], ['#','Takım','P'])
        self.assertEqual(result['rows'][0]['cells'], ['1','Team','32'])
        self.assertTrue(result['rows'][0]['highlight'])

    def test_date_api_keeps_current_favorites_independent(self):
        old = {'match_id':'old','date':'12.11.2026'}
        current = {'match_id':'now','date':'16.11.2026'}
        with patch.object(app,'matches_for_day',return_value=[old]) as selected, \
             patch.object(app,'fetch_daily_matches',return_value=[current]),patch.object(app,'today_tr',return_value=date(2026,11,16)):
            data = app.app.test_client().get('/api/live-matches?date=2026-11-12').get_json()
        selected.assert_called_once_with('football',date(2026,11,12))
        self.assertEqual(data['day'],'12.11.2026')
        self.assertEqual(data['matches'],[old])
        self.assertEqual(data['favorite_matches'],[current,old])

    def test_historical_details_lookup_uses_selected_day(self):
        with app.app.test_request_context('/api/match/football/m/details?date=2026-11-12'), patch.object(app,'matches_for_day',return_value=[{'match_id':'m'}]) as fetch:
            self.assertEqual(app.lookup_match('football','m'), {'match_id':'m'})
        fetch.assert_called_once_with('football',date(2026,11,12))

    def test_bad_date_falls_back_to_today(self):
        with app.app.test_request_context('/?date=invalid'), patch.object(app,'today_tr',return_value=date(2026,11,16)):
            self.assertEqual(app.selected_match_day(),date(2026,11,16))

    def test_team_squad_page_contains_all_sections(self):
        with patch.object(app,'fetch_team_section',return_value=[]),patch.object(app,'build_nav_menu',return_value={}),patch.object(app,'maybe_warm_logo_directory'):
            r=app.app.test_client().get('/takim/Bursaspor?sport=football&team_id=abc&tab=kadro')
        self.assertEqual(r.status_code,200)
        for label in ('Fikstür','Kadro','Puan durumu','Transferler'):
            self.assertIn(label,r.get_data(as_text=True))


if __name__ == '__main__': unittest.main()
