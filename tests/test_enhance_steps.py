"""強化逐門檻（2026-12-11）：門檻橫幅讀到一半（第 4 條名稱沒讀到），之後被同等級的強化頁取代時，
這個門檻的結果仍要留在 steps 裡。資料是實際遊玩存下的快照（+0→+15→+18，時之沙）。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'proto'), os.path.join(ROOT, 'app')]
from scan_upgrade import assemble  # noqa: E402

null, true, false = None, True, False
ITEMS = [{'tab': 'enhance',
  'banner': None,
  'guarantee': None,
  'main': {'value': 8.7, 'pct': True, 'preview': 45.9, 'level': 0, 'id_guess': 'defp', 'name_id': 'def'},
  'subs': [{'stat': 'atk', 'value': 16.0, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'er', 'value': 5.8, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'cr', 'value': 3.1, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'cd', 'value': 5.4, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': True}],
  'preview': True,
  'preview_value': 45.9,
  'kind': 'snap',
  't': 167.79022610001266,
  'crumb': '60時之沙/命途輪轉的谐',
  'checkpoint': False},
 {'tab': 'enhance',
  'banner': 15,
  'guarantee': None,
  'main': {'value': 45.9, 'pct': True, 'preview': None, 'level': 15, 'id_guess': 'defp', 'name_id': 'def'},
  'subs': [{'stat': 'atk', 'value': 16.0, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'er', 'value': 5.8, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'cr', 'value': 9.3, 'prev': 3.1, 'gain': 2, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
           {'stat': None, 'value': 5.4, 'pct': True, 'prev': None, 'gain': None, 'count': None, 'k': [], 'warn': '名稱被遮住', 'pending': False}],
  'preview': False,
  'kind': 'snap',
  't': 169.1836987999268,
  'crumb': None,
  'checkpoint': True},
 {'tab': 'enhance',
  'banner': None,
  'guarantee': None,
  'main': {'value': 45.9, 'pct': True, 'preview': 53.3, 'level': 15, 'id_guess': 'defp', 'name_id': 'def'},
  'subs': [{'stat': 'atk', 'value': 16.0, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'er', 'value': 5.8, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'cr', 'value': 9.3, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
           {'stat': 'cd', 'value': 5.4, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False}],
  'preview': True,
  'preview_value': 53.3,
  'kind': 'snap',
  't': 172.43191990000196,
  'crumb': '60時之沙/命途輪轉的谐',
  'checkpoint': False},
 {'tab': 'enhance',
  'banner': 18,
  'guarantee': None,
  'main': {'value': 53.3, 'pct': True, 'preview': None, 'level': 18, 'id_guess': 'defp', 'name_id': 'def'},
  'subs': [{'stat': 'atk', 'value': 16.0, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'er', 'value': 12.3, 'prev': 5.8, 'gain': 1, 'count': 1, 'k': [2], 'warn': None, 'pending': False},
           {'stat': 'cr', 'value': 9.3, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
           {'stat': 'cd', 'value': 5.4, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False}],
  'preview': False,
  'kind': 'snap',
  't': 173.84590630000457,
  'crumb': None,
  'checkpoint': True},
 {'tab': 'detail',
  'banner': None,
  'guarantee': None,
  'preview': False,
  'main': {'value': '53.3%', 'level': 18, 'id_guess': 'defp'},
  'subs': [{'stat': 'atk', 'value': 16.0, 'count': 0, 'k': [1], 'pending': False},
           {'stat': 'er', 'value': 12.3, 'count': 1, 'k': [2], 'pending': False},
           {'stat': 'cr', 'value': 9.3, 'count': 2, 'k': [3], 'pending': False},
           {'stat': 'cd', 'value': 5.4, 'count': 0, 'k': [1], 'pending': False}],
  'name': '命途輪轉的谐',
  'slot': 'sands',
  'kind': 'snap',
  't': 175.18450799991842,
  'crumb': None,
  'checkpoint': False}]


class EnhanceSteps(unittest.TestCase):
    def test_threshold_replaced_by_page_kept(self):
        import copy
        ev = [e for e in assemble(copy.deepcopy(ITEMS)) if e['type'] == 'enhance']
        self.assertEqual([(e['from_level'], e['to_level']) for e in ev], [(0, 15), (15, 18)])
        self.assertEqual([s['level'] for s in ev[0]['steps']], [15])
        self.assertEqual([s['level'] for s in ev[1]['steps']], [18])
        cr = {x['stat']: x['count'] for x in ev[0]['steps'][0]['subs']}
        self.assertEqual(cr, {'atk': 0, 'er': 0, 'cr': 2, 'cd': 0})


if __name__ == '__main__':
    unittest.main()
