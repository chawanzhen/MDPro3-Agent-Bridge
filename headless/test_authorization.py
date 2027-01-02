"""Live-seat authorization and transport checks without game assets."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import drive
from compact_requests import view_base, view_digest
from priority_windows import FieldUpdates
from session import i32
from test_place import placement


def material(cards, already=(), *, cancel=0, finish=0, side=0):
    return bytes([26,side,finish,cancel,3,3,len(cards)]) + b''.join(cards) + bytes([len(already)]) + b''.join(already)


def card(i, code=101, zone=2):
    return i32(code)+bytes([0,zone,i,0])


CARDS = [card(i) for i in range(4)]


def begin(cards=CARDS, hint=504, **flags):
    s = placement(18,1,3)
    s.strings, s.unique_hint_texts = {504:'送墓'}, set()
    s.names = {101:'甲',102:'乙'}
    s.field, s.chain, s.targets, s.replay = {}, ['我:效果'], [], []
    s.priority_queries, s.summon_trigger = FieldUpdates(), Mock()
    s.public_state = lambda: dict(turn=1,phase='主要1',active='我',lp=[8000,8000],chain=s.chain,
                                  cards={},targets=s.targets,recent=[])
    s.start, s.selection_hint = None, hint
    s.game(material(cards,**flags))
    return s


def choose(s, **fields):
    s.answer(dict(id=s.pending['id'],reason='选择具体卡位',**fields),s.live_source)


class MaterialTests(unittest.TestCase):
    def test_three_explicit_slots_reindex_even_with_identical_names(self):
        s = begin()
        self.assertIn('materials',drive.compact({'decision':s.pending})['auth'])
        choose(s,materials=[2,0,3])
        s.game(material([CARDS[i] for i in (0,1,3)], [CARDS[2]]))
        s.game(material([CARDS[i] for i in (1,3)], [CARDS[0],CARDS[2]]))
        self.assertEqual([c.args[1] for c in s.send.call_args_list],[b'\x01\x02',b'\x01\x00',b'\x01\x01'])
        self.assertIsNone(s.follow)
        self.assertIsNone(s.pending)

    def test_no_default_and_bad_authorization_never_commits_first_pick(self):
        s = begin()
        for bad in ([1,2], [0,1,1], [0,1,4], [0,True,2], ['0',1,2], None):
            with self.assertRaises(ValueError):
                choose(s,materials=bad)
        for extra in ({'choice':0},{'plan':[]},{'follow':'我M1'},{'indices':[0]}):
            with self.assertRaises(ValueError):
                choose(s,materials=[0,1,2],**extra)
        s.send.assert_not_called()
        choose(s,choice=0)
        s.game(material(CARDS[1:],CARDS[:1]))
        self.assertEqual(s.send.call_count,1)

    def test_reject_ambiguous_or_unbound_start(self):
        for s in (begin(hint=None),begin(hint=506),begin(cancel=1),begin(finish=1),
                  begin([card(0),card(0,102),card(1)]),begin([card(0,0),*CARDS[1:]]),
                  begin([card(0,zone=1),*CARDS[1:]]),begin(side=1)):
            self.assertNotIn('materials',s.pending.get('auth',{}))
            with self.assertRaises(ValueError):
                choose(s,materials=[0,1,2])
            s.send.assert_not_called()

    def test_any_intervening_event_invalidates_even_if_candidates_match(self):
        for event in (bytes([90,0,1])+i32(101), bytes([90,1,1])+i32(0), b'\x03',
                      bytes([2,3,0])+i32(504),bytes([40,1])):
            s = begin()
            choose(s,materials=[0,1,2])
            s.game(event)
            s.game(material(CARDS[1:],CARDS[:1]))
            self.assertIsNone(s.follow)
            self.assertTrue(s.plan_stopped)
            self.assertEqual(s.send.call_count,1)

    def test_same_prompt_after_event_does_not_inherit_authorization(self):
        s = begin()
        choose(s,materials=[0,1,2])
        s.chain.append('敌:新效果')
        s.game(material(CARDS[1:],CARDS[:1]))
        self.assertIsNotNone(s.pending)
        self.assertEqual(s.send.call_count,1)

    def test_only_special_summon_gets_card_follow_hint(self):
        s = begin()
        for hint in (509,506,None):
            s.selection_hint = hint
            s.game(bytes([15,0,0,1,1,2])+b''.join(CARDS[:2]))
            self.assertEqual('follow' in s.pending.get('auth',{}),hint==509)
        s.probe = True
        s.selection_hint = 504
        s.game(material(CARDS))
        self.assertNotIn('auth',s.pending)
        with self.assertRaises(ValueError):
            choose(s,materials=[0,1,2])

    def test_exact_remaining_and_already_selected_required(self):
        for packet in (material(CARDS[1:2],CARDS[:1]),material(CARDS[1:3],CARDS[:1]),material(CARDS[1:],CARDS[1:2]),
                       material(CARDS[1:],CARDS[:1],cancel=1),material(CARDS[1:],CARDS[:1],finish=1),
                       material([card(1,102),*CARDS[2:]],CARDS[:1]),material(CARDS[1:][::-1],CARDS[:1]),
                       material(CARDS[1:],CARDS[:1],side=1),bytes([19,0])+i32(101)+bytes([5])):
            s = begin()
            choose(s,materials=[0,1,2])
            s.game(packet)
            self.assertIsNotNone(s.pending)
            self.assertIsNone(s.follow)
            self.assertTrue(s.plan_stopped)
            self.assertEqual(s.send.call_count,1)


class TossTests(unittest.TestCase):
    def seat(self, me=0):
        s = begin()
        del s.public_state
        s.me, s.active, s.lp, s.observed = me, 0, [8000,8000], []
        s.pending_tosses = []
        s.strings = {600:'保留',601:'反转'}
        return s

    def test_rolls_reach_both_seats_before_explicit_choice(self):
        for me in (0,1):
            s = self.seat(me)
            dice, coin = bytes([131,0,3,6,1,4]), bytes([130,1,2,0,1])
            for packet in (dice,coin):
                s.game(bytes([2,3,me])+i32(504))
                s.battle_pass = s.file_plan = s.repeatable_chain = object()
                s.game(packet)
                self.assertIsNone(s.file_plan)
                self.assertIsNone(s.repeatable_chain)
                self.assertIsNone(s.battle_pass)
                self.assertEqual(s.replay[-1],packet)
            s.game(bytes([14,me,2])+i32(600)+i32(601))
            view = drive.compact({'current':s.public_state(),'decision':s.pending})
            self.assertIn(('敌' if me else '我')+' 掷骰子 原始结果 [6, 1, 4]',view['recent'][0])
            self.assertIn(('我' if me else '敌')+' 抛硬币 原始结果 [反面(0), 正面(1)]',view['recent'][1])
            self.assertEqual(view['choices'],['[0] 保留','[1] 反转'])
            self.assertEqual(view['hint'],'')
            s.send.assert_not_called()
            choose(s,choice=1)
            s.send.assert_called_once_with(1,i32(1))

    def test_unseen_rolls_survive_moves_and_unique_replies_until_live_choice(self):
        s = self.seat()
        s.game(bytes([131,0,1,2]))
        s.game(bytes([130,1,1,0]))
        rolls = s.observed.copy()
        for i in range(10):
            s.game(bytes([50])+i32(101)+bytes([0,1,0,0,0,16,i,1])+i32(0))
        s.game(bytes([14,0,1])+i32(600))
        s.game(bytes([14,0,2])+i32(600)+i32(601))
        self.assertEqual(s.send.call_count,1)
        self.assertEqual(s.public_state()['recent'],rolls+s.observed[-9:])
        choose(s,choice=0)
        self.assertEqual(s.public_state()['recent'],s.observed[-9:])

    def test_repeated_rolls_change_recent_and_invalid_packets_do_not_invent_results(self):
        s = self.seat()
        for _ in range(10):
            before = s.public_state()['recent']
            s.game(bytes([131,0,1,6]))
            self.assertNotEqual(before,s.public_state()['recent'])
        for packet in ([130],[130,0,2,1],[130,1,1,2],[131,0,1,0],[131,0,1,7],[131,2,1,5]):
            s.game(bytes(packet))
            self.assertIn('无法解析',s.observed[-1])


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = {}
        self.state = dict(player='Gemini',pid=7,phase='decision',
                          current=dict(turn=2,cards={'我M1':'甲'},recent=[],targets=[],chain=[]),
                          decision=dict(id=1,kind=19,opened_utc_ms=10,choices=['攻 甲','守 甲']))

    def window(self, after=-1, cache=None):
        drive.write_atomic(self.root/'state.json',self.state,replace=True)
        return drive.next_window(self.root,None,after,True,0,None,
                                 stream_cache=self.cache if cache is None else cache)

    def test_stream_delta_preserves_choices_and_never_crosses_reconnect(self):
        self.assertEqual(self.window()['mode'],'full')
        self.state['previous_digest'] = view_digest(view_base(self.state))
        self.state['decision'].update(id=2,kind=26,already=['乙'],choices=['丙','丁'])
        view = self.window(1)
        self.assertEqual(view['mode'],'delta')
        self.assertEqual(view['choices'],['[0] 丙','[1] 丁'])
        self.assertEqual(view['already'],['乙'])
        self.assertEqual(self.window(1,{})['mode'],'full')
        self.assertEqual(self.window()['mode'],'full')

    def test_sensitive_context_forces_full(self):
        for change in ({'targets':['敌M2']},{'cards':{'我H1':'乙'}},{'turn':3},
                       {'recent':['新事件']},{'chain':['敌:效果']}):
            self.window()
            self.state['previous_digest'] = view_digest(view_base(self.state))
            before = self.state['current']
            self.state['current'] = dict(before,**change)
            p = self.state['decision']
            p.update(id=p['id']+1,kind=15)
            self.assertEqual(self.window(p['id']-1)['mode'],'full')
            self.state['current'] = before

    def test_stale_ticket_rejected_and_question_mark_rereads(self):
        self.window()
        data = io.StringIO('?\n["1-first",0,"过期"]\n')
        with patch('drive.sys.stdin',data), patch('drive.sys.stdout',io.StringIO()) as output, \
                patch('drive.secrets.token_hex',side_effect=['first','second','third']):
            drive.stream(self.root,None,-1)
        views = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([v['reply_to'] for v in views],['1-first','1-second','1-third'])
        self.assertTrue(all(v['mode']=='full' for v in views))
        self.assertIn('choice_error',views[-1])
        self.assertFalse((self.root/'choice.json').exists())

    def test_digest_mismatch_and_stop_force_full_view(self):
        self.window()
        self.state['previous_digest'] = 'wrong'
        self.state['decision']['id'] = 2
        self.assertEqual(self.window(1)['mode'],'full')
        self.state['previous_digest'] = view_digest(view_base(self.state))
        self.state['decision']['id'] = 3
        self.state['plan_stopped'] = 'materials_window_changed'
        self.assertEqual(self.window(2)['mode'],'full')

    def test_bad_follow_and_changed_prompt_do_not_publish(self):
        self.window()
        payload = dict(id=1,choice=0,reason='明确选择')
        for extra in ({'follow':'我M1'},{'materials':[0,1,2]}):
            with self.assertRaises(ValueError):
                drive.submit(self.root,None,dict(payload,**extra))
        self.state['decision']['choices'].reverse()
        drive.write_atomic(self.root/'state.json',self.state,replace=True)
        with self.assertRaises(ValueError):
            drive.submit(self.root,None,payload,stream_cache=self.cache)
        self.assertFalse((self.root/'choice.json').exists())
