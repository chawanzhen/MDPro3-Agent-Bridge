"""Exercise native placement prompts without a client, card database or live room."""
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from director import decide
from drive import compact
from session import Session, i32


def placement(kind, count, mask, me=0):
    seat = Session.__new__(Session)
    seat.me = me
    seat.probe = False
    seat.turn, seat.phase = 1, 4
    seat.prompt_id = seat.hint = 0
    seat.names = {}
    seat.origin = time.perf_counter()
    seat.repeatable_chain = seat.selection_hint = seat.last_response_at = None
    seat.priority_authorization = seat.follow = seat.file_plan = seat.plan_stopped = None
    seat.player_name, seat.live_source = 'Player', 'controller'
    seat.live_times, seat.decision_times = {}, {}
    seat.lock, seat.decisions = threading.Lock(), None
    seat.log, seat.status, seat.send = Mock(), Mock(), Mock()
    seat.public_state = lambda: {'turn':1, 'cards':{}, 'recent':[]}
    seat.prompt(kind, bytes([me,count])+i32(~mask))
    return seat


def respond(seat, **choice):
    seat.answer({'id':1,'reason':'explicit placement',**choice},seat.live_source)


class PlaceTests(unittest.TestCase):
    def test_two_zones_in_requested_order(self):
        for kind in (18,24):
            with self.subTest(kind=kind):
                seat = placement(kind,2,1 | 4 | (1<<24),me=1)
                view = compact({'decision':seat.pending})
                self.assertEqual(view['choices'],['[0] 我M0','[1] 我M2','[2] 敌S0'])
                self.assertEqual(view['place_count'],2)
                self.assertTrue(view['multiselect'])
                with self.assertRaises(ValueError):
                    respond(seat,indices=[0,1,2])
                respond(seat,indices=[2,0])
                seat.send.assert_called_once_with(1,bytes.fromhex('000800010400'))

    def test_no_autofill_even_when_all_zones_required(self):
        for kind in (18,24):
            seat = placement(kind,2,3)
            window = seat.pending
            seat.send.assert_not_called()
            for invalid in ({'choice':0},{'indices':[0]},{'indices':[1,1]},
                            {'indices':[0,2]},{'indices':[0,True]},{'indices':[]},
                            {'packet':'000400'},{'packet':'000400000400'},
                            {'packet':'000400010401'},{'packet':'00040000040100'}):
                with self.subTest(kind=kind,invalid=invalid):
                    with self.assertRaises(ValueError):
                        respond(seat,**invalid)
                    self.assertIs(seat.pending,window)
                    seat.send.assert_not_called()
            respond(seat,packet='000401000400')
            seat.send.assert_called_once_with(1,bytes.fromhex('000401000400'))

    def test_single_slot_still_uses_choice(self):
        seat = placement(18,1,3)
        respond(seat,choice=1)
        seat.send.assert_called_once_with(1,bytes.fromhex('000401'))

    @patch('director.write_json')
    def test_director_waits_for_explicit_zone_names(self, write):
        seat = placement(24,2,7)
        seat.game = Mock()  # The window has already been decoded by placement().
        seat.chain, seat.lp, seat.field = [], [8000,8000], {}
        msg = seat.pending['raw']
        with self.assertRaises(ValueError):
            decide(seat,msg,[],0,Path('.'))
        seat.send.assert_not_called()
        window = write.call_args.args[1]
        self.assertEqual(window['place_count'],2)
        step = window['template'][:-1]+[['我M2','我M0']]
        decide(seat,msg,[step],0,Path('.'))
        seat.send.assert_called_once_with(1,bytes.fromhex('000402000400'))
