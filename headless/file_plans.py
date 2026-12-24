"""Execute only the short follow-ups authorized by a live-file controller."""
from collections import deque
from copy import deepcopy
import re

from conditional_decisions import matches, same_deck_copies
from special_prompts import checked_indices


PASS = '不连锁'
HAND_EFFECT = re.compile(r'(.+)@(我H[0-9]+) .+')
UNKNOWN_CARD = re.compile(r'^(?:(?:通召|特召|变位|盖怪|盖魔陷|发动|攻击|是) )?(?:未知|[0-9]+)@[我敌]')
SUPPORTED = {10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 24, 26, 143}


def text(value):
    return isinstance(value, str) and bool(value.strip())


def hand(state):
    return {slot: card for slot, card in state['cards'].items() if slot.startswith('我H')}


def numbers(values, count):
    return (isinstance(values, list) and len(values) == count
            and all(type(value) is int and 0 <= value <= 0xffffffff for value in values))


def expand_step(step):
    if not isinstance(step, str):
        return step
    if re.fullmatch(r'我(?:M[0-6]|S[0-7])',step):
        return {'kind':18, 'label':step}
    if re.fullmatch(r'(?:攻|守|里守) (?!未知$|[0-9]+$)[^*]+',step):
        return {'kind':19, 'label':step}
    raise ValueError('Short steps require an exact own zone or position with full card name')


def matches_context(step, prompt, chain):
    kind = prompt['kind']
    if 'chain' in step and step['chain'] != chain:
        return False
    if kind == 12:
        effect = step.get('effect_id')
        if type(effect) is not int or effect != prompt['effect_id']:
            return False
        if effect == 221:
            return (prompt.get('summon') is not None and step.get('summon') == prompt['summon']
                    and text(step.get('card')) and type(step.get('accept')) is bool and 'label' not in step)
        return effect >= 10000
    if kind == 13:
        # A system question (e.g. battle replay) can concern a different attack.
        effect = step.get('effect_id')
        return (type(effect) is int and effect >= 10000 and effect == prompt.get('effect_id')
                and text(step.get('question')) and step['question'] == prompt.get('question')
                and not re.search(r'#\d+$|%ls', step['question'])
                and step.get('chain') == chain and step['label'] in prompt['choices'])
    if kind == 26:
        # The same -1 response can mean either finish or cancel. Bind both flags,
        # both card lists and the purpose of the selection, including on a decline.
        keys = ('hint_id', 'min', 'max', 'finishable', 'cancelable', 'choices', 'already')
        if (not prompt.get('hint_id') or step.get('chain') != chain
                or any(key not in prompt or type(step.get(key)) is not type(prompt[key])
                       or step[key] != prompt[key] for key in keys)):
            return False
        labels = prompt['choices'] + prompt['already']
        return (step['label'] in prompt['choices'] and len(set(labels)) == len(labels)
                and not any(UNKNOWN_CARD.search(label) for label in labels))
    if kind == 15:
        actual_hint = prompt.get('hint_id')
        if not actual_hint or step.get('chain') != chain:
            return False
        if 'hint_id' in step and (type(step['hint_id']) is not int or step['hint_id'] != actual_hint):
            return False
        if 'hint' in step:
            return text(step['hint']) and step['hint'] == prompt.get('hint_alias')
        return 'hint_id' in step
    return True


def material_start(p, state, me, names):
    # 504 is the initial send-to-grave selection. Never inherit a hint from a previous batch.
    if (p['kind'] != 26 or p.get('hint_id') != 504 or p['already'] or state['targets']
            or any(not link.startswith('我:') for link in state['chain'])):
        return False
    raw, count = p['raw'], len(p['choices'])
    if (count < 3 or len(raw) != 8+8*count or raw[:7] != bytes((26,me,0,0,3,3,count))
            or raw[-1] != 0 or any(UNKNOWN_CARD.search(label) for label in p['choices'])):
        return False
    slots = set()
    for i in range(7, len(raw)-1, 8):
        slot = raw[i+4:i+7]
        if (slot[0] != me or slot[1] not in (2,4,8) or slot in slots
                or int.from_bytes(raw[i:i+4],'little') not in names):
            return False
        slots.add(slot)
    return True


class MaterialFollow:
    """Bind three explicit picks to one uninterrupted native selection."""
    def __init__(self, seat, command):
        p = seat.pending
        self.state = deepcopy(seat.public_state())
        indices = checked_indices(command['materials'],len(p['choices']))
        if len(indices) != 3 or not material_start(p,self.state,seat.me,seat.names):
            raise ValueError('仅限本题开放的三素材联合选择，请按顺序指定三个不同的候选编号')
        self.reason = command['reason']
        raw = p['raw']
        self.remaining = [raw[i:i+8] for i in range(7,len(raw)-1,8)]
        self.steps = deque(self.remaining[i] for i in indices)
        self.picked = [self.steps.popleft()]
        self.remaining.pop(indices[0])

    def observe(self, packet, me):
        return False

    def choose(self, prompt, state, me):
        raw = prompt['raw']
        prefix = (bytes((26,me,0,0,3,3,len(self.remaining))) + b''.join(self.remaining)
                  + bytes((len(self.picked),)))
        if (state != self.state or prompt.get('hint_id') is not None or not raw.startswith(prefix)
                or len(raw) != len(prefix)+8*len(self.picked)
                or sorted(raw[i:i+8] for i in range(len(prefix),len(raw),8)) != sorted(self.picked)):
            return None
        pick = self.steps.popleft()
        index = self.remaining.index(pick)
        self.picked.append(self.remaining.pop(index))
        return {'choice':index,'reason':self.reason,
                'plan_step':{'kind':26,'label':prompt['choices'][index],'ordinal':len(self.picked)}}


def authorization_hints(seat):
    p = seat.pending
    k, choices = p['kind'], p['choices']
    if k == 26 and material_start(p,seat.public_state(),seat.me,seat.names):
        return {'materials':'可按首题编号提交三张有序素材，替代 choice'}
    if k == 16 and p.get('pass_options'):
        return {'pass_next':'仅在本次不连锁时可选一条 pass_options'}
    if k == 19:
        return {'current_only':True}
    if k == 18 and p.get('place_card') and p['place_count']==1 and all(x.startswith('我M') for x in choices):
        return {'follow':{'card':p['place_card'],'step':'<攻/守/里守>'}}
    if k == 15 and p.get('hint_id')==509 and p['min']==p['max']==1 and p['raw'][1]==seat.me:
        allowed = [i for i,(label,reply) in enumerate(p['options'])
                   if len(reply)==2 and '@我' in label and not UNKNOWN_CARD.search(label)
                   and int.from_bytes(p['raw'][6+8*reply[1]:10+8*reply[1]],'little') in seat.names]
        if allowed:
            return {'on':allowed,'follow':{'card':'<所选卡名@我方卡位>','step':'<已决定的落点及可选攻守>'}}
    if (k == 10 and p.get('attack_ref') and not seat.chain and not seat.targets
            and not any(side!=seat.me and zone==4 for side,zone,_ in seat.field)):
        allowed = [i for i,label in enumerate(choices) if label.startswith('攻击 ') and label.endswith(' 可直击')
                   and seat.action_codes[i] in seat.names and not UNKNOWN_CARD.search(label)]
        if allowed:
            return {'on':allowed,'attack_pass':'仅已决定直击并放行时，按 attack_ref 指定时点'}
    if k == 11 and p['raw'][1]==seat.me and not seat.targets and not any(link.startswith('敌:') for link in seat.chain):
        allowed = [i for i,label in enumerate(choices) if label.startswith(('通召 ','特召 ','盖怪 ','盖魔陷 '))
                   and seat.action_codes[i] in seat.names and not UNKNOWN_CARD.search(label)]
        if allowed:
            return {'on':allowed,'follow':'<已决定的落点及可选攻守>'}


class ActionFollow:
    """One declared action, consumed by the very next native prompts, including forced ones."""
    def __init__(self, seat, command, decision, reply):
        p, spec = seat.pending, command['follow']
        self.reason = command['reason']
        self.state = seat.public_state()
        self.steps = deque()
        self.hint = None
        if isinstance(spec,dict):
            if set(spec)!={'card','step'} or p['kind'] not in (15,18):
                raise ValueError('Bind a placement to the exact selected card')
            selected = decision.removeprefix('选取 ') if p['kind']==15 else p.get('place_card')
            if not selected or spec['card']!=selected:
                raise ValueError('The placement card does not match this prompt')
            spec = spec['step']
        elif self.state['targets'] or any(link.startswith('敌:') for link in self.state['chain']):
            raise ValueError('An existing chain or target requires explicit placement card identity')
        if (not text(spec) or p['raw'][1]!=seat.me
                or set(command) & {'plan','then','priority_passes','pass_next','auto_pass','packet','order'}):
            raise ValueError('follow requires one isolated action without another plan')
        if p['kind']==10:
            direct = spec=='直击' and 'attack_pass' in command
            match = re.fullmatch(r'攻击 .+@我M([0-6])'+(' 可直击' if direct else ''),decision)
            if (not match or self.state['chain']
                    or self.state['active']!='我' or seat.action_codes[command['choice']] not in seat.names):
                raise ValueError('The target must match a declared attack')
            targets = {}
            for (side,zone,slot),card in seat.field.items():
                if side!=seat.me and zone==4:
                    code = card.get('code')
                    if card.get('position') not in (1,4) or code not in seat.names:
                        raise ValueError('All attack targets must be visible and known')
                    key = f'敌M{slot}'
                    targets[key] = seat.names[code]+'@'+key
            if direct:
                if targets:
                    raise ValueError('Direct attack pass requires an empty opposing monster zone')
            else:
                if spec not in targets:
                    raise ValueError('Specify the exact visible enemy monster slot')
                choices = ['取消'] + [targets[key] for key in sorted(targets)]
                self.steps.append({'kind':15,'label':targets[spec],'choices':choices})
                self.hint = 549
            if 'attack_pass' in command:
                attacker = int(match[1])
                if seat.field.get((seat.me,4,attacker),{}).get('code')!=seat.action_codes[command['choice']]:
                    raise ValueError('Attacker identity changed')
                self.bind_attack(seat,command['attack_pass'],attacker,None if direct else int(spec[-1]))
            return

        zone,_,position = spec.partition(' ')
        if p['kind']==18 and decision.startswith('我M') and p.get('place_card') and p['place_count']==1:
            self.code, position = p['hint_id'], spec
        else:
            if not re.fullmatch(r'我(?:M[0-6]|S[0-7])(?: (?:攻|守|里守))?',spec) or (position and zone[1]!='M'):
                raise ValueError('Specify a single own zone and optionally the monster position')
            if p['kind']==11 and decision.startswith(('通召 ','特召 ','盖怪 ','盖魔陷 ')):
                self.code = seat.action_codes[command['choice']]
            elif (p['kind']==15 and p['min']==p['max']==1 and len(reply)==2 and reply[0]==1
                  and '@我' in decision):
                offset = 6+reply[1]*8
                self.code = int.from_bytes(p['raw'][offset:offset+4],'little')
            else:
                raise ValueError('Placement requires a summon, set or single own card selection')
            if self.code not in seat.names:
                raise ValueError('Cannot bind placement to an unknown card')
            self.steps.append({'kind':18,'label':zone})
            self.hint = self.code
        if position:
            if position not in ('攻','守','里守'):
                raise ValueError('Specify the exact position')
            self.steps.append({'kind':19,'label':position+' '+seat.names[self.code]})

    def bind_attack(self, seat, permission, attacker, target):
        ref = seat.pending.get('attack_ref')
        if (not ref or not isinstance(permission,list) or len(permission) not in (3,4)
                or not numbers(permission[:2],2) or permission[:2]!=[ref['id'],ref['expected_key_count']]
                or permission[2:] not in (['攻击宣言时'],['攻击宣言时','战斗阶段中'])):
            raise ValueError('Specify the displayed attack reference, key count and exact pass windows')
        me = seat.me
        def location(side,slot):
            card = seat.field.get((side,4,slot),{})
            if card.get('position') not in (1,4) or card.get('code') not in seat.names:
                raise ValueError('Unknown attacker or target')
            return bytes((side,4,slot,card['position']))
        src = location(me,attacker)
        dst = bytes(4) if target is None else location(1-me,target)
        self.attack_event = bytes((110,))+src+dst
        self.attack_text = '攻击 '+seat.where(src)+' → '+('直接' if target is None else seat.where(dst))
        self.attack_options = seat.battle_pass['raw'][12:]
        for window in permission[2:]:
            self.steps.append({'kind':16,'label':PASS,'window':window,'choices':ref['choices'],
                               'key_count':ref['expected_key_count'] if window=='攻击宣言时' else 0})

    def observe(self, packet, me):
        if packet == b'\x03':
            return True
        if self.steps[0]['kind']==16:
            if packet!=self.attack_event:
                return False
            if packet[0]==110:
                self.state['recent'] = self.state['recent'][-8:]+[self.attack_text]
            self.attack_event = None
            return True
        if self.hint is not None and packet == bytes((2,3,me))+self.hint.to_bytes(4,'little'):
            self.hint = None
            return True
        return False

    def choose(self, prompt, state, me):
        step = self.steps.popleft()
        kind, raw = prompt['kind'], prompt['raw']
        if (self.hint is not None or state!=self.state or kind!=step['kind'] or raw[1]!=me
                or prompt['choices'].count(step['label'])!=1):
            return None
        if kind==18 and (prompt['place_count']!=1 or prompt.get('hint_id')!=self.code
                         or any(not label.startswith(step['label'][:2]) for label in prompt['choices'])):
            return None
        if kind==19 and raw[2:6]!=self.code.to_bytes(4,'little'):
            return None
        if kind==15 and (prompt.get('hint_id')!=549 or raw[2:5]!=bytes((2,1,1))
                         or prompt['choices']!=step['choices']):
            return None
        if kind==16:
            timing = [0x1000000,0x1000000] if step['window']=='战斗阶段中' else [0x1000,0]
            if (self.attack_event is not None or raw[12:]!=self.attack_options
                    or raw[2]*14!=len(self.attack_options) or prompt['choices']!=step['choices']
                    or prompt['key_count']!=step['key_count'] or prompt['timing']!=timing):
                return None
            self.attack_event = bytes((2,1,me,24,0,0,0))
            return {'choice':prompt['choices'].index(PASS),'reason':self.reason,'priority_hint':step['window']}
        return {'choice':prompt['choices'].index(step['label']),'reason':self.reason,'plan_step':step}


class FilePlan:
    def __init__(self, command, state):
        self.legacy = 'then' in command
        steps = command['then'] if self.legacy else command.get('plan', [])
        if not isinstance(steps, list) or len(steps) > 8:
            raise ValueError('plan or then must contain at most eight steps')
        if not self.legacy:
            steps = [expand_step(step) for step in steps]
        for step in steps:
            if self.legacy:
                if (not isinstance(step, dict) or not text(step.get('reason')) or not text(step.get('label'))
                        or '*' in step['label'] or set(step) & {'card', 'cards', 'accept'}):
                    raise ValueError('Each then step needs an exact label and a reason')
                if step.get('kind') == 16 and type(step['kind']) is int:
                    continue
            self.validate_step(step)
        passes = [index for index, step in enumerate(steps) if not self.legacy and step['kind'] == 16]
        if passes:
            index, *extra = passes
            if (extra or not 0 < index < len(steps)-1
                    or steps[index-1]['kind'] != 12 or steps[index-1].get('accept') is not True
                    or steps[index+1]['kind'] != 15 or steps[index+1].get('chain') != steps[index]['chain']):
                raise ValueError('A planned pass must be between an approved kind 12 trigger and its kind 15 selection')
        self.steps = deque(steps)
        self.state = state
        self.reason = command['reason']
        self.passes = 0
        self.allow = []
        self.pass_hand = hand(state) if passes else None
        self.hand_changed = False
        self.confirmed_card = None
        self.confirmed_link = False
        if 'auto_pass' in command:
            scope = command['auto_pass']
            if not isinstance(scope, dict) or scope.get('active') != '我' or any(
                    scope.get(key) != state[key] for key in ('turn', 'phase', 'active')):
                raise ValueError('auto_pass must match your current turn and phase')
            if any(scope.get(key, True) is not True for key in ('stop_on_opponent_event', 'stop_on_new_draw')):
                raise ValueError('auto_pass must stop on opposing events and draws')
            self.allow = scope.get('allow')
            self.passes = scope.get('max_passes')
            if (not isinstance(self.allow, list) or not self.allow
                    or any(not text(pattern) or '@我' not in pattern for pattern in self.allow)
                    or type(self.passes) is not int or self.passes <= 0):
                raise ValueError('auto_pass requires own card patterns and a positive max_passes')

    @staticmethod
    def validate_step(step):
        if not isinstance(step, dict) or type(step.get('kind')) is not int or step['kind'] not in SUPPORTED:
            raise ValueError('Unsupported plan step')
        if 'reason' in step and not text(step['reason']):
            raise ValueError('Plan step reason must be nonempty text')
        kind = step['kind']
        forms = set(step) & {'label', 'card', 'cards', 'accept'}
        if kind == 16:
            chain, choices = step.get('chain'), step.get('choices')
            if not (forms == {'label'} and step['label'] == PASS
                    and type(step.get('key_count',0)) is int and 0 <= step.get('key_count',0) <= 255
                    and isinstance(chain, list) and len(chain) == 1 and text(chain[0]) and chain[0].startswith('我:')
                    and isinstance(choices, list) and len(choices) > 1
                    and all(text(choice) and (choice == PASS or HAND_EFFECT.fullmatch(choice)) for choice in choices)
                    and PASS in choices and len(set(choices)) == len(choices)
                    and numbers(step.get('timing'), 2) and numbers(step.get('effect_ids'), len(choices)-1)):
                raise ValueError('A planned pass requires one own link, timing masks and all hand choices with effect IDs')
            return
        if forms == {'label'} and text(step['label']):
            return
        if forms == {'card', 'accept'} and kind == 12 and text(step['card']) and type(step['accept']) is bool:
            return
        if forms == {'cards'} and kind == 15 and isinstance(step['cards'], list) and all(map(text, step['cards'])):
            return
        raise ValueError('Plan step requires label, kind 12 card/accept, or kind 15 cards')

    def __bool__(self):
        return bool(self.steps or self.allow)

    def observe(self, packet, me):
        if self.pass_hand is None:
            return
        kind = packet[0]
        if ((kind == 33 and packet[1] == me) or
                (kind == 50 and any(packet[i:i+2] == bytes((me, 2)) for i in (5, 9)))):
            self.hand_changed = True
        if self.confirmed_card is not None:
            if (kind == 70 and not self.confirmed_link and packet[9] == me
                    and packet[1:5] == self.confirmed_card):
                self.confirmed_link = True
            elif kind not in (3, 6, 7, 71):
                self.confirmed_card = None
                self.confirmed_link = False

    def matches_planned_pass(self, step, prompt, state):
        if (not self.confirmed_link or self.hand_changed or state['active'] != '我'
                or self.pass_hand != hand(state) or step['chain'] != state['chain']
                or step.get('key_count',0) != prompt['key_count']
                or any(step[key] != prompt.get(key) for key in ('choices', 'timing', 'effect_ids'))):
            return False
        for choice in step['choices']:
            if choice != PASS:
                name, slot = HAND_EFFECT.fullmatch(choice).groups()
                if self.pass_hand.get(slot) != name:
                    return False
        return True

    def choose(self, prompt, state, me, repeatable_chain):
        if any(self.state[key] != state[key] for key in ('turn', 'phase', 'active', 'lp')):
            return None, None, 'scope_changed'
        enemy = lambda view: {key: card for key, card in view['cards'].items() if key.startswith('敌')}
        if enemy(self.state) != enemy(state) or any(link.startswith('敌:') for link in state['chain']):
            return None, None, 'opponent_event'
        step = self.steps[0] if self.steps else None
        if any(UNKNOWN_CARD.search(label) for label in prompt['choices']):
            return None, None, 'plan_context_changed'
        if prompt['kind'] == 16 and self.allow and (step is None or step['kind'] != 16):
            if not self.passes:
                return None, None, 'pass_budget_reached'
            if PASS not in prompt['choices'] or any(
                    option != PASS and not any(self.known_effect(pattern, option) for pattern in self.allow)
                    for option in prompt['choices']):
                return None, None, 'unexpected_chain_option'
            if not repeatable_chain:
                return None, None, 'chain_context_changed'
            self.passes -= 1
            return {'choice': prompt['choices'].index(PASS), 'reason': self.reason,
                    'auto_pass_allow': self.allow, 'auto_pass_remaining': self.passes}, 'auto_pass', None
        if step is None or prompt['kind'] != step['kind']:
            return None, None, 'unexpected_prompt'
        if (prompt.get('manual_packet') or prompt.get('declare') or prompt.get('place_count', 1) > 1
                or (prompt['kind'] == 20 and prompt.get('min', 1) > 1)):
            return None, None, 'unsupported_prompt'
        if (any(key in step and step[key] != state[key] for key in ('turn','phase','active','targets'))
                or ('choices' in step and step['choices'] != prompt['choices'])):
            return None, None, 'plan_context_changed'
        if step['kind'] == 16:
            if self.legacy:
                if (not repeatable_chain or step.get('choices') != prompt['choices']
                        or any(step.get(key) != state[key] for key in ('turn','phase','chain'))):
                    return None, None, 'legacy_plan_mismatch'
            elif not self.matches_planned_pass(step, prompt, state):
                return None, None, 'planned_pass_context_changed'
        if not matches_context(step, prompt, state['chain']):
            return None, None, 'plan_context_changed'
        answer = self.match_step(step, prompt, me)
        if answer is None:
            return None, None, 'plan_target_missing_or_ambiguous'
        self.steps.popleft()
        if not self.legacy and step['kind'] == 12 and self.steps and self.steps[0]['kind'] == 16:
            self.confirmed_card = prompt['raw'][2:6]
        if step['kind'] == 16:
            self.pass_hand = None
        return {**answer, 'reason': step.get('reason') or self.reason, 'plan_step': step}, 'planned', None

    @staticmethod
    def known_effect(pattern, label):
        if matches(pattern, label):
            return True
        card = re.match(r'.*?@我[DHMSGE]\d+(?= |$)', label)
        return bool(card and re.search(r'@我[DHMSGE](?:\*|\d+)$', pattern) and matches(pattern, card[0]))

    @staticmethod
    def match_step(step, prompt, me):
        choices = prompt['choices']
        if 'card' in step:
            # Bind the yes/no decision to the exact card even on a decline.
            card = re.match(r'是 (.*?)@[我敌][DHMSGE]\d+(?= |$)', choices[0]) if choices else None
            if not card or card[1] != step['card']:
                return None
            return {'choice': 0 if step['accept'] else 1}

        multi = 'cards' in step
        if multi and not prompt['min'] <= len(step['cards']) <= prompt['max']:
            return None
        patterns = step['cards'] if multi else [step['label']]
        selected = []
        for pattern in patterns:
            indices = [i for i, label in enumerate(choices) if matches(pattern, label)
                       and (not multi or len(prompt['options'][i][1]) == 2)]
            if len(indices) > 1 and not (prompt['kind'] == 15 and pattern.endswith('@我D*')
                                        and same_deck_copies(prompt['raw'], indices, me)):
                return None
            index = next((i for i in indices if i not in selected), None)
            if index is None:
                return None
            selected.append(index)
        if multi:
            return {'indices': selected}
        if (prompt['kind'] == 15 and len(prompt['options'][selected[0]][1]) == 2
                and not prompt['min'] <= 1 <= prompt['max']):
            return None
        return {'choice': selected[0]}
