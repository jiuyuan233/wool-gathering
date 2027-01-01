"""离线回归：python -m unittest discover -s tests"""
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import free_feeds as feeds

TODAY = date(2027, 1, 1)
TM = dict(id='a', provider='示例', type='free_tier', published=True, verify_status='verified',
          verified_at='2026-12-31T17:00:00Z', value='每月免费 100 次', url='https://example.org/free')
GAME = dict(id=1, title='New Game (Epic Games) Giveaway', type='Game', status='Active',
            published_date='2026-12-29', end_date='2027-01-01', platforms='Epic Games Store',
            description='免费', gamerpower_url='https://www.gamerpower.com/game',
            open_giveaway_url='https://www.gamerpower.com/open/game')


class FreeFeeds(unittest.TestCase):
    def test_eligibility(self):
        bad = [dict(TM, **kw) for kw in [dict(verify_status='stale'), dict(published=False),
               dict(deadline='2026-12-31'), dict(verified_at='2026-01-01'), dict(gate='subscription'),
               dict(value='首充送'), dict(url='https://example.org/?inviteCode=abc'), dict(url='file:///x')]]
        self.assertFalse(feeds.parse_feed('TokenMost', bad, TODAY))

    def test_stable_id(self):
        a, = feeds.parse_feed('TokenMost', [None, {}, TM, TM], TODAY)
        b, = feeds.parse_feed('TokenMost', [dict(TM, value='每月免费 200 次')], TODAY)
        self.assertEqual(a['id'], b['id'])
        self.assertIsNone(a['end_date'])

    def test_model_prices(self):
        good = dict(id='example/model:free', pricing=dict(prompt='0', completion='0'))
        rows = [good, dict(good, id='a/b'), dict(good, id='a/new:free', pricing=dict(prompt=0, completion=1)),
                dict(good, id='~a/alias:free'), dict(good, id='a/c:free', pricing={})]
        model, = feeds.parse_feed('OpenRouter', {'data': rows}, TODAY)
        self.assertTrue(model['claim_url'].endswith('example/model:free'))

    def test_game_deadline(self):
        game, = feeds.parse_feed('GamerPower', [GAME, dict(GAME, id=2, end_date='N/A')], TODAY)
        self.assertEqual(game['end_date'], '2027-01-01')
        self.assertFalse(feeds.parse_feed('GamerPower', [GAME], TODAY + timedelta(days=1)))

    def test_game_duplicate(self):
        self.assertEqual(feeds.game_key('New Game (Epic Games)'), feeds.game_key('[Epic Game Store] new-game（限免）'))
        self.assertNotEqual(feeds.game_key('New Game (Steam)'), feeds.game_key('New Game (Epic Games)'))

    def test_outage_and_expiry(self):
        with tempfile.TemporaryDirectory() as d, patch.object(feeds, 'CACHE', Path(d)), \
                patch.object(feeds, 'today_bj', return_value=TODAY), patch.object(feeds.requests, 'get') as get:
            get.return_value.json.side_effect = [[TM], {'data': []}, [GAME]]
            feeds.refresh_feeds()
            get.side_effect = feeds.requests.Timeout()
            feeds.refresh_feeds()
            self.assertEqual(len(list(feeds.current_offers([], TODAY))), 2)
            self.assertEqual(len(list(feeds.current_offers([], TODAY + timedelta(days=1)))), 1)
            self.assertFalse(list(feeds.current_offers([], TODAY + timedelta(days=4))))
