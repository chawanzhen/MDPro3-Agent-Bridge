"""Apply explicit permissions for routine MDPro3 priority windows."""

from collections import Counter
from copy import deepcopy
from struct import unpack_from

from special_prompts import PHASE


# HINT_EVENT string IDs and TIMING constants in the bundled client.
# Battle substeps are exposed as 战斗开始 by this server.
HINTS = {
    20: ("抽卡阶段中", 0x1, (1,)),
    21: ("准备阶段中", 0x2, (2,)),
    23: ("即将结束主要阶段", 0x4, (4, 256)),
    24: ("战斗阶段中", 0x1000000, (8,)),
    25: ("战斗阶段结束时", 0x10, (8,)),
    26: ("结束阶段中", 0x20, (512,)),
    28: ("战斗阶段开始", 0x8, (8,)),
    29: ("即将结束战斗步骤", 0x4000000, (8,)),
}
HINT_NAMES = [label for label, _, _ in HINTS.values()]
PHASE_NUMBER = {label: value for value, label in PHASE.items()}
PHASE_TRANSITIONS = {(1, 2), (4, 8), (4, 512), (256, 512)}
PRIORITY_INSTRUCTIONS = """
你还可以用 priority_hints 授权自动选择不连锁，最多覆盖紧接着的两个窗口。
仅在当前选择不连锁，且你愿意在接下来对应的常规时点继续放弃所有当前可发动的效果时，
列出你同意的提示。可以在抽卡阶段中决定连同准备阶段的提示都放弃，也可以只授权单一时点。
引擎只有在同一回合、场面和连锁未变、效果均属于当前这一组、期间没有新抽卡、攻击、召唤、
效果发动或其他新事件时才会执行；每次真实事件发生都会丢弃授权。
想在某个时点重新评估就不要授权那个时点。当你给出 plan 时，以 plan 为准，priority_hints 留空。
"""


class FieldUpdates:
    def __init__(self):
        self.latest = {}

    def unchanged(self, packet):
        kind = packet[0]
        if kind not in (6, 7):
            return False
        key = packet[:3 if kind == 6 else 4]
        old = self.latest.get(key)
        if old == packet:
            return True
        for other in list(self.latest):
            if other[0] != kind and other[1:3] == key[1:3]:
                del self.latest[other]
        self.latest[key] = packet
        return False


def chain_options(raw):
    if raw[0] != 16 or len(raw) != 12 + 14 * raw[2]:
        return None
    return Counter(raw[i:i + 14] for i in range(12, len(raw), 14))


def known_chain_choices(choices):
    return len(set(choices)) == len(choices) and all(
        label == '不连锁' or ('@我' in label and not label.startswith('未知@')
                           and not label.split('@')[0].isdecimal()) for label in choices)


def attack_reference(seat):
    """The last manually passed candidates are a reference, never an authorization."""
    ref = seat.battle_pass
    if not ref or seat.phase!=8 or seat.active!=seat.me or seat.chain or seat.targets:
        return None
    options = chain_options(ref['raw'])
    if not options or not known_chain_choices(ref['choices']):
        return None
    for option in options:
        side,zone,slot = option[6:9]
        code = int.from_bytes(option[2:6],'little')
        if (side!=seat.me or code not in seat.names
                or seat.field.get((side,zone,slot),{}).get('code')!=code):
            return None
    # At attack declaration only allow the explicitly anticipated count where
    # every candidate is marked. The earlier prompt can have a different count.
    return {'id':ref['id'],'expected_key_count':ref['raw'][2],
            'choices':ref['choices'],'effect_ids':ref['effect_ids']}


def pass_templates(prompt, state):
    """Offer explicit next-window names. Never infer permission from the current pass."""
    choices = prompt['choices']
    if (prompt['kind'] != 16 or state['chain'] or state['targets'] or not chain_options(prompt['raw'])
            or '不连锁' not in choices or not known_chain_choices(choices)):
        return []
    phase = state['phase']
    active = 0 if state['active'] == '我' else 1
    current, other = prompt['timing'][active], prompt['timing'][1-active]
    if phase == '抽卡':
        if current == 1:
            if other not in (0, 0x210000):
                return []
            paths = [(21,)]
        else:
            paths = [(20,), (20,21)]
    elif phase in ('主要1','主要2'):
        ends = (28,26) if phase == '主要1' else (26,)
        paths = [(n,) for n in ends] if current == 4 else [(23,), *((23,n) for n in ends)]
    elif phase == '战斗开始':
        if current == 0x1000:
            paths = [(24,)]
        elif current == 0x4000000:
            paths = [(25,)]
        else:
            paths = [(29,), (29,25)]
    else:
        return []

    def step(number):
        label, mask, _ = HINTS[number]
        # Both players have priority in the routine battle window. The native
        # draw -> standby transition can retain the other side's timing bits.
        timing = [mask,mask] if number == 24 else [0,0]
        timing[active] = mask
        if number == 21 and current == 1:
            timing[1-active] = other
        return {'hint':label,'timing':timing,'key_count':0}

    return [[step(n) for n in path] for path in paths]


def priority_hint(before, after, events, me):
    p1, p2 = PHASE_NUMBER.get(before["phase"]), PHASE_NUMBER.get(after["phase"])
    events = [p for p in events if p != b"\x03"]
    if p1 != p2:
        if (p1, p2) not in PHASE_TRANSITIONS or len(events) != 2 or events[0] != b"\x29" + p2.to_bytes(2, "little"):
            return None
        events = events[1:]
    if len(events) != 1 or len(events[0]) != 7 or events[0][:3] != bytes((2, 1, me)):
        return None
    hint = HINTS.get(int.from_bytes(events[0][3:], "little"))
    return hint if hint and p2 in hint[2] else None


def priority_pass(previous, current, allowed, me):
    if (not allowed or previous["choice"] != "不连锁" or current["prompt"] != "连锁"
            or previous["prompt_id"] + 1 != current["prompt_id"] or "不连锁" not in current["legal"]):
        return None
    before, after = previous["state"], current["state"]
    if any(before[key] != after[key] for key in before if key != "phase"):
        return None
    hint = priority_hint(before, after, current["events"], me)
    if not hint or hint[0] not in allowed:
        return None
    label, timing, _ = hint
    raw, old_raw = current["raw"], previous["raw"]
    options, old_options = chain_options(raw), chain_options(old_raw)
    if not options or not old_options or raw[1] != old_raw[1] or options - old_options:
        return None
    if not set(current["legal"]).issubset(previous["legal"]):
        return None
    side1, side2 = unpack_from("<II", raw, 4)
    return label if side1 | side2 == timing else None


class FilePriorityPasses:
    """Consume up to two explicitly named, consecutive priority windows."""

    def __init__(self, prompt, state, choice, steps, reason, continuation):
        if not isinstance(steps, list) or not 1 <= len(steps) <= 2:
            raise ValueError("priority_passes requires one or two windows")
        for step in steps:
            if not isinstance(step, dict) or step.get("hint") not in HINT_NAMES:
                raise ValueError("Each priority pass requires a known phase hint")
            if type(step.get('key_count',0)) is not int or not 0 <= step.get('key_count',0) <= 255:
                raise ValueError('Invalid key_count')
            timing = step.get("timing")
            if (not isinstance(timing, list) or len(timing) != 2
                    or any(type(value) is not int or not 0 <= value <= 0xffffffff for value in timing)):
                raise ValueError("Each priority pass requires the two exact timing masks")
        self.previous_options = None
        self.previous_choices = None
        if prompt["kind"] == 16 and choice == "不连锁" and not state["chain"]:
            self.previous_options = prompt["raw"][12:]
            self.previous_choices = prompt["choices"]
        elif (prompt["kind"] == 11 and choice == "战斗阶段" and state["phase"] == "主要1"
              and state["active"] == "我" and not state["chain"] and len(steps) == 1
              and steps[0]["hint"] == "战斗阶段开始"
              and all(isinstance(steps[0].get(key), list) for key in ("choices", "effect_ids"))):
            pass
        else:
            raise ValueError("Authorize from an empty-chain pass, or declare the battle-start candidates when entering battle")
        self.steps = list(steps)
        self.state = deepcopy(state)
        self.reason = reason
        self.continuation = continuation
        self.events = []

    def observe(self, packet):
        if packet == b"\x03":
            return True
        if len(self.events) >= 2 or (packet[0], len(packet)) not in ((2, 7), (41, 3)):
            return False
        self.events.append(packet)
        return True

    def choose(self, prompt, state, me):
        if (prompt["kind"] != 16 or prompt["raw"][1] != me or not chain_options(prompt["raw"])
                or "不连锁" not in prompt["choices"]
                or any(self.state[key] != state[key] for key in self.state if key != "phase")):
            return None
        step = self.steps[0]
        hint = priority_hint(self.state, state, self.events, me)
        if (not hint or hint[0] != step["hint"] or prompt["timing"] != step["timing"]
                or prompt['raw'][3] != step.get('key_count', 0)):
            return None
        side1, side2 = prompt["timing"]
        if ((side1 | side2) & hint[1]) != hint[1]:
            return None
        if self.previous_options is not None and (
                prompt["raw"][12:] != self.previous_options or prompt["choices"] != self.previous_choices):
            return None
        if any(step[key] != prompt[key] for key in ("choices", "effect_ids") if key in step):
            return None
        self.previous_options = prompt["raw"][12:]
        self.previous_choices = prompt["choices"]
        self.state = deepcopy(state)
        self.steps.pop(0)
        self.events.clear()
        return {"choice": prompt["choices"].index("不连锁"), "reason": self.reason, "priority_hint": hint[0]}
