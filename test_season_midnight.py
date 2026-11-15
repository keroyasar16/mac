import unittest
from datetime import date
from unittest.mock import patch

import app
from season_fixtures import parse_season


class MidnightSeasonTests(unittest.TestCase):
    def test_live_matches_continue_after_midnight_for_both_sports(self):
        for sport in ('football', 'basketball'):
            current = {'match_id': 'new', 'is_live': False}
            live = {'match_id': 'old-live', 'is_live': True}
            ended = {'match_id': 'old-ended', 'is_live': False}
            with patch.object(app, 'today_tr', return_value=date(2026, 11, 16)), \
                 patch.object(app, 'fetch_mackolik_modern_matches', side_effect=lambda s,d: [current] if d.day==16 else [live,ended]), \
                 patch.object(app, 'remember_team_logos'):
                self.assertEqual({m['match_id'] for m in app.fetch_daily_matches(sport)}, {'new', 'old-live'})

    def test_duplicate_overnight_match_not_duplicated(self):
        live = {'match_id': 'same', 'is_live': True}
        with patch.object(app, 'fetch_mackolik_modern_matches', return_value=[live]), patch.object(app, 'remember_team_logos'):
            self.assertEqual(len(app.fetch_daily_matches()), 1)

    def test_previous_day_source_failure_keeps_today(self):
        with patch.object(app,'today_tr',return_value=date(2026,11,16)), patch.object(app,'remember_team_logos'):
            def load(sport,day):
                if day.day==15: raise ValueError('unavailable')
                return [{'match_id':'today','is_live':False}]
            with patch.object(app,'fetch_mackolik_modern_matches',side_effect=load):
                self.assertEqual(app.fetch_daily_matches()[0]['match_id'],'today')

    def test_entire_fixture_list_keeps_early_and_future_matches(self):
        rows = []
        for n in range(1,11):
            rows.append(f'''<tr class="p0c-team-matches__row"><td><a class="p0c-team-matches__button--win" data-start-timestamp="{1790000000+n*86400}" href="https://www.mackolik.com/mac/home-away/m{n}"></a>
            <div class="p0c-team-matches__team--home"><a class="p0c-team-matches__team-name" href="/takim/home/maclar/h"><span class="p0c-team-matches__team-full-name">Home</span></a><span class="p0c-team-matches__score">2</span></div>
            <div class="p0c-team-matches__team--away"><a class="p0c-team-matches__team-name" href="/takim/away/maclar/a"><span class="p0c-team-matches__team-full-name">Away</span></a><span class="p0c-team-matches__score">1</span></div></td></tr>''')
        html = '<div data-module="perform/p0/components/team/matches"><table>' + ''.join(rows) + '</table></div>'
        result = parse_season(html,'football','h','Home')
        self.assertEqual(len(result['results']),10)
        self.assertEqual(result['summary']['wins'],10)

    def test_season_team_page_renders(self):
        season={'team':'Bursaspor','results':[],'summary':{'wins':0,'draws':0,'losses':0}}
        with patch.object(app,'fetch_team_season',return_value=season), patch.object(app,'maybe_warm_logo_directory'), patch.object(app,'build_nav_menu',return_value={}):
            r=app.app.test_client().get('/takim/Bursaspor?sport=basketball&team_id=abc')
        self.assertEqual(r.status_code,200)
        self.assertIn('Tüm sezon',r.get_data(as_text=True))

    def test_overnight_favorite_not_overwritten_by_history(self):
        current={'match_id':'carry','date':'15.11.2026','is_live':True,'score':'2 - 1'}
        cached={**current,'is_live':False,'score':'0 - 0'}
        with patch.object(app,'today_tr',return_value=date(2026,11,16)), \
             patch.object(app,'fetch_daily_matches',return_value=[current]), \
             patch.object(app,'favorite_history_day',return_value=[cached]):
            r=app.app.test_client().post('/api/live-matches',json={'favorites':[{'match_id':'carry','date':'15.11.2026'}]})
        self.assertEqual(r.get_json()['favorite_matches'],[current])


if __name__ == '__main__': unittest.main()
