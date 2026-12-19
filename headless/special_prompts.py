"""Decode compound OCG prompts without deciding their tactical choices."""

import struct


PHASE = {1:'抽卡', 2:'准备', 4:'主要1', 8:'战斗开始', 16:'战斗步', 32:'伤害步', 64:'伤害计算', 128:'战斗结束', 256:'主要2', 512:'结束'}


# Each of these local Tasteful cards has one optional trigger for the listed
# summon events. Keep other generic 221 prompts with the controller.
TASTEFUL_SUMMON_TRIGGERS = {
    31425736: (60, 62),  # 奶油蛋糕杯猫☆
    30581601: (62,),     # 点心抓取猫
    31603289: (62,),     # 奶油蛋糕杯猫★
    4215180: (60, 62),   # 棒棒糖猫☆
    68810435: (60, 62),  # 曲奇饼猫☆
    93192592: (62,),     # 棒棒糖猫★
    10966439: (60, 62),  # 棉花糖猫☆
}


class SummonTrigger:
    """Track the single completed summon immediately before an effect prompt."""

    def __init__(self):
        self.started = None
        self.completed = None

    def observe(self, packet, chain):
        kind = packet[0]
        if kind in (60, 62, 64):
            single = self.started is None and self.completed is None and len(packet) == 9
            # An empty tuple marks an ambiguous or interrupted summon batch.
            self.started = (kind, packet[1:]) if single else ()
            self.completed = None
        elif kind in (61, 63, 65):
            self.completed = self.started if self.started and kind == self.started[0] + 1 else None
            self.started = None
        elif kind in (3, 6, 7, 12):
            return
        elif kind == 16 and len(packet) == 12 and packet[2] == 0:
            return
        elif kind in (73, 74) and self.completed and chain and all(link.startswith('我:') for link in chain):
            return
        else:
            if self.started is not None:
                self.started = ()
            self.completed = None

    def consume(self, card, me):
        summon = self.completed
        self.completed = None
        if not summon or summon[1] != card or card[4:6] != bytes((me, 4)):
            return None
        code = int.from_bytes(card[:4], 'little')
        if summon[0] in TASTEFUL_SUMMON_TRIGGERS.get(code, ()):
            return 'normal' if summon[0] == 60 else 'special'
        return None


def read_order(data, label):
    if len(data) < 2 or len(data) != 2 + 7 * data[1]:
        raise ValueError("Unexpected SortCard packet size")
    return [label(struct.unpack_from("<I", data, pos)[0], data[pos + 4:pos + 7])
            for pos in range(2, len(data), 7)]


def encode_order(indices, count):
    if (not isinstance(indices, list) or any(type(i) is not int for i in indices)
            or sorted(indices) != list(range(count))):
        raise ValueError("SortCard needs every candidate index once, in desired order")
    positions = bytearray(count)
    for position, index in enumerate(indices):
        positions[index] = position
    return bytes(positions)


def read_sum(data, label):
    if len(data) < 10 or data[0] not in (0, 1):
        raise ValueError("Unexpected SelectSum packet")
    position = 8
    groups = []
    for _ in range(2):
        if position == len(data):
            raise ValueError("Missing SelectSum candidate count")
        count = data[position]
        position += 1
        if position + 11 * count > len(data):
            raise ValueError("Truncated SelectSum candidates")
        group = []
        for index in range(count):
            code = struct.unpack_from("<I", data, position)[0]
            value = struct.unpack_from("<I", data, position + 7)[0]
            if value & 0x80000000:
                values = [value & 0x7fffffff]
            else:
                values = sorted({value & 0xffff, value >> 16}) if value >> 16 else [value & 0xffff]
            group.append({"index": index, "card": label(code, data[position + 4:position + 7]),
                          "values": values})
            position += 11
        groups.append(group)
    if position != len(data):
        raise ValueError("Unexpected trailing SelectSum bytes")
    return {"mode": "exact" if data[0] == 0 else "at_least",
            "target": struct.unpack_from("<I", data, 2)[0],
            "min": data[6], "max": data[7] or None,
            "mandatory": groups[0], "choices": groups[1]}


def checked_indices(indices, count):
    if (not isinstance(indices, list)
            or any(type(i) is not int or not 0 <= i < count for i in indices)
            or len(set(indices)) != len(indices)):
        raise ValueError("Use distinct indices from the current candidate list")
    return indices
