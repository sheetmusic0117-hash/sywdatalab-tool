"""重塑選擇畫面（2026-12-16）：實際遊玩存下的快照（死之羽，選攻擊力%＋暴擊傷害，維持原狀）。
- 選擇畫面讀到兩次（先沒看到選了哪邊、0.5 秒後「維持原狀」）：只能存成一筆，選擇用第二次讀到的。
- 左邊暴擊傷害 31.1 的圓圈沒讀到：用重塑頁同一列讀到的 4，不能當成 0（否則總命中 1 → 5 被標成可疑）。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'proto'), os.path.join(ROOT, 'app')]
from scan_upgrade import assemble  # noqa: E402

ITEMS = [{'tab': 'reshape',
  'banner': None,
  'guarantee': 2,
  'main': {'value': 311.0, 'pct': False, 'preview': None, 'level': 20, 'id_guess': 'atk', 'name_id': 'atk'},
  'subs': [{'stat': 'atkp', 'value': 4.1, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'cr', 'value': 2.7, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
           {'stat': 'em', 'value': 40.0, 'prev': None, 'gain': None, 'count': 1, 'k': [2], 'warn': None, 'pending': False},
           {'stat': 'cd', 'value': 31.1, 'prev': None, 'gain': None, 'count': 4, 'k': [4, 5], 'warn': None, 'pending': False}],
  'preview': False,
  'kind': 'snap',
  't': 8575.862517499976,
  'crumb': '死之羽/古海玄幽的夜想',
  'checkpoint': False},
 {'kind': 'reshape_marks', 't': 8578.70958179998, 'rows': [2, 3]},
 {'kind': 'reshape_marks', 't': 8580.792579399975, 'rows': [0, 3]},
 {'kind': 'reshape_choice',
  't': 8586.802928299992,
  'left': {'tab': 'choice',
           'banner': None,
           'guarantee': None,
           'main': {'value': 311.0, 'pct': False, 'preview': None, 'level': 20, 'id_guess': 'atk', 'name_id': 'atk'},
           'subs': [{'stat': 'atkp', 'value': 4.1, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                    {'stat': 'cr', 'value': 2.7, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                    {'stat': 'em', 'value': 40.0, 'prev': None, 'gain': None, 'count': 1, 'k': [2], 'warn': None, 'pending': False},
                    {'stat': 'cd', 'value': 31.1, 'prev': None, 'gain': None, 'count': None, 'k': [4, 5], 'warn': None, 'pending': False}],
           'raw': '攻撃力311攻撃力4.1%暴撃率2.7%元素精通40暴傷害31.1%',
           'preview': False},
  'right': {'tab': 'choice',
            'banner': None,
            'guarantee': None,
            'main': {'value': 311.0, 'pct': False, 'preview': None, 'level': 20, 'id_guess': 'atk', 'name_id': 'atk'},
            'subs': [{'stat': 'atkp', 'value': 14.6, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
                     {'stat': 'cr', 'value': 2.7, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                     {'stat': 'em', 'value': 61.0, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
                     {'stat': 'cd', 'value': 12.4, 'prev': None, 'gain': None, 'count': 1, 'k': [2], 'warn': None, 'pending': False}],
            'raw': '攻撃力311攻撃力14.6%暴撃率2.7%元素精通61暴撃傷害12.4%',
            'preview': False},
  'pick': None,
  'tries': 1,
  'retry_at': 8587.278072799974},
 {'kind': 'reshape_choice',
  't': 8587.271467899991,
  'left': {'tab': 'choice',
           'banner': None,
           'guarantee': None,
           'main': {'value': 311.0, 'pct': False, 'preview': None, 'level': 20, 'id_guess': 'atk', 'name_id': 'atk'},
           'subs': [{'stat': 'atkp', 'value': 4.1, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                    {'stat': 'cr', 'value': 2.7, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                    {'stat': 'em', 'value': 40.0, 'prev': None, 'gain': None, 'count': 1, 'k': [2], 'warn': None, 'pending': False},
                    {'stat': 'cd', 'value': 31.1, 'prev': None, 'gain': None, 'count': None, 'k': [4, 5], 'warn': None, 'pending': False}],
           'raw': '攻撃力311攻撃力4.1%暴撃率2.7%元素精通40暴撃傷害31.1%',
           'preview': False},
  'right': {'tab': 'choice',
            'banner': None,
            'guarantee': None,
            'main': {'value': 311.0, 'pct': False, 'preview': None, 'level': 20, 'id_guess': 'atk', 'name_id': 'atk'},
            'subs': [{'stat': 'atkp', 'value': 14.6, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
                     {'stat': 'cr', 'value': 2.7, 'prev': None, 'gain': None, 'count': 0, 'k': [1], 'warn': None, 'pending': False},
                     {'stat': 'em', 'value': 61.0, 'prev': None, 'gain': None, 'count': 2, 'k': [3], 'warn': None, 'pending': False},
                     {'stat': 'cd', 'value': 12.4, 'prev': None, 'gain': None, 'count': 1, 'k': [2], 'warn': None, 'pending': False}],
            'raw': '攻撃力311攻撃力14.6%暴撃率2.7%元素精通61暴撃傷害12.4%',
            'preview': False},
  'pick': 'left',
  'tries': 2,
  'retry_at': 8588.093197299993}]


class ReshapeChoice(unittest.TestCase):
    def test_one_event_with_choice_and_counts(self):
        evs = assemble(sorted(ITEMS, key=lambda i: i['t']))
        self.assertEqual(len(evs), 1)
        e = evs[0]
        self.assertEqual(e['type'], 'reshape')
        self.assertEqual(e['kept'], 'original')
        self.assertEqual(e['pair'], ['atkp', 'cd'])
        self.assertEqual([x['count'] for x in e['before']], [0, 0, 1, 4])
        self.assertEqual(e['warnings'], [])


if __name__ == '__main__':
    unittest.main()
