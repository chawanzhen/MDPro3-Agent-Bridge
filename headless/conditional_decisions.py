"""Execute explicit short GPT plans until an engine window changes their assumptions."""

import re

from priority_windows import priority_pass


PLAN_INSTRUCTIONS = """
除 choice 和 repeat_pass 外，输出 plan 数组，最多 8 个后续动作，可为空。
你可以在同一阶段一次安排自己的一小段操作，例如盖卡并选格子，或发动陷阱后连锁白银姬、选待盖陷阱。
计划仅在对手没有新动作、阶段没变时执行；按接下来实际需要思考的弹窗顺序写。
每步写 prompt（主要、战斗、连锁、发动效果、选卡、位置、攻守、选项、是非等）、action（候选标签）、others（通常为空）。
猜不到手牌槽位/卡组序号时，用 * 仅代替 @我H、@我D、@我M、@我S 等位置后的数字，例「盖魔陷 次元障壁@我H*」。
例「白银之城的拉比林斯@我D*」明确授权从同编号的己方卡组副本中任选一张。
位置用「我S0」或「我M2」，攻守用「攻 迷宫城的白银姬」。检索、盖放、召唤对象都明确给卡名。
计划步骤要跳过可选连锁时，action 写「不连锁」，others 中列出在该次计划里你同意放弃的其他候选标签；
如果出现未列出的可选效果就会回到你这里。唯一合法的操作由引擎桥接自动处理，可省略。
战斗阶段可连续明确授权两次不连锁。第二次遇到常规「战斗阶段中」提示时，只有牌面、连锁和可选效果没有新变化才会执行。
你还可以预先安排下一只怪兽直击。桥接只在上一只直击造成了预期伤害、场上卡片和连锁没有新变化时继续。
主要阶段候选格式为「盖魔陷 完整卡名@我H*」「发动 完整卡名@我H* 效果标签」等。
等对方新操作、抽到新牌、改变阶段、选项出乎预料时，你会看到新局面重新决定。计划是对后续动作的明确授权。
"""

PLAN_STEP = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string"},
        "action": {"type": "string"},
        "others": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["prompt", "action", "others"],
    "additionalProperties": False,
}


def event_blocker(packet, me):
    kind = packet[0]
    if kind in (3, 6, 7, 61, 63, 65, 71, 72, 73, 74):
        return None
    if kind == 2 and len(packet) == 7:
        return None if packet[1] in (1, 2, 3, 4, 11) and packet[2] == me else "unexpected_hint"
    if kind == 70 and len(packet) >= 10:
        return None if packet[9] == me else "opponent_event"
    if kind == 50 and len(packet) >= 13:
        own_move = all(not packet[i + 1] or packet[i] == me for i in (5, 9))
        return None if own_move else "opponent_event"
    if kind in (53, 54, 60, 62, 64) and len(packet) >= 6:
        return None if packet[5] == me else "opponent_event"
    if kind in (32, 33, 110) and len(packet) >= 2:
        return None if packet[1] == me else "opponent_event"
    if kind == 31 and len(packet) >= 4 and len(packet) == 4 + 7 * packet[3]:
        return None if all(packet[i] == me for i in range(8, len(packet), 7)) else "opponent_event"
    if kind in (40, 41):
        return "phase_changed"
    if kind == 90:
        return "new_draw"
    return "unexpected_event"


def matches(pattern, label):
    if "*" not in pattern:
        return pattern == label
    token = re.search(r"@[我敌][DHMSGE]\*(?= |$)", pattern)
    if not token or pattern.count("*") != 1:
        return False
    start = token.end() - 1
    return re.fullmatch(re.escape(pattern[:start]) + r"[0-9]+" + re.escape(pattern[start + 1:]), label) is not None


def interchangeable_deck_copies(raw, indices, me):
    if raw[0] != 15 or raw[3:5] != b"\x01\x01":
        return False
    return same_deck_copies(raw, indices, me)


def same_deck_copies(raw, indices, me):
    positions = [6 + 8 * (index - bool(raw[2])) for index in indices]
    return all(raw[p + 4:p + 6] == bytes((me, 1)) for p in positions) and len({
        raw[p:p + 4] for p in positions
    }) == 1


def completed_direct_attack(previous, current, me):
    from session import i32
    before, after = previous["state"], current["state"]
    if (previous["choice"] != "不连锁" or before["active"] != "我"
            or before["phase"] != "战斗开始" or before["chain"] or after["chain"]
            or before["cards"] != after["cards"] or not before["recent"]):
        return False
    attack = re.fullmatch(r"攻击 (我M([0-6])) → 直接", before["recent"][-1])
    if not attack or before["recent"] != after["recent"]:
        return False
    stats = re.search(r" 攻 ([0-9]+)/-?[0-9]+$", before["cards"].get(attack[1], ""))
    if not stats:
        return False
    damage = int(stats[1])
    if not damage or after["lp"] != [before["lp"][0], before["lp"][1] - damage]:
        return False

    damage_events = []
    for packet in current["between"]:
        if packet[0] in (3, 6, 7) or packet in (b"\x71", b"\x72"):
            continue
        if len(packet) == 7 and packet[:3] == bytes((2, 1, me)) and 40 <= packet[3] <= 44 and not any(packet[4:]):
            continue
        if packet[0] == 111 and len(packet) == 27 and packet[1:5] == bytes((me, 4, int(attack[2]), 1)):
            if packet[5:9] == i32(damage) and not any(packet[13:]):
                damage_events.append(111)
                continue
        if packet == bytes((91, 1 - me)) + i32(damage):
            damage_events.append(91)
            continue
        return False
    return damage_events == [111, 91]


def planned_choice(previous, current, step, me):
    action = step["action"]
    expected_damage = (
        step["prompt"] == current["prompt"] == "战斗"
        and action.startswith("攻击 ") and action.endswith(" 可直击")
        and completed_direct_attack(previous, current, me)
    )
    if not expected_damage:
        for packet in current["between"]:
            if blocker := event_blocker(packet, me):
                return None, blocker

    state_before, state = previous["state"], current["state"]
    if any(state_before[key] != state[key] for key in ("turn", "phase", "active")):
        return None, "phase_changed"
    if not expected_damage and state_before["lp"] != state["lp"]:
        return None, "life_points_changed"
    enemy_before = {k: v for k, v in state_before["cards"].items() if k.startswith("敌")}
    enemy_now = {k: v for k, v in state["cards"].items() if k.startswith("敌")}
    if enemy_before != enemy_now:
        return None, "opponent_state_changed"
    if state_before["targets"] != state["targets"]:
        return None, "targets_changed"
    if step["prompt"] != current["prompt"]:
        return None, "unexpected_prompt"
    indices = [index for index, option in enumerate(current["legal"]) if matches(action, option)]
    if not indices:
        return None, "action_unavailable"
    if len(indices) > 1 and not (action.endswith("@我D*") and interchangeable_deck_copies(current["raw"], indices, me)):
        return None, "action_ambiguous"
    if action == "不连锁":
        if any(option != action and not any(matches(known, option) for known in step["others"])
               for option in current["legal"]):
            return None, "unexpected_chain_option"
        if previous["choice"] == action and (previous["raw"] != current["raw"] or current["between"]):
            prompt = {**current, "events": current.get("events") or current["between"]}
            if not priority_pass(previous, prompt, ("战斗阶段中",), me):
                return None, "new_pass_timing"
    return indices[0], None
