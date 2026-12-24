"""珠泪无窗口对练，默认通过 state.json / choice.json 等待 DeepSeek 的现场动作。

用法：
  python run_tearlaments.py <run_name> [--port 17960] [--probe]
  可选 --deck <ydk 路径>  --opponent Albaz|Exosister  --player-name 名称  --policy-benchmark

机制：
  - 引擎、WindBot、回放全部沿用 session.py，不改通信层。
  - 单一合法候选由 session.py 原有的 mechanical-unique 自动通过。
  - 有选择的窗口由实际控制者提交，并以 DeepSeek live 记录。
  - --policy-benchmark 单独启用旧规则，结果仅用于脚本吞吐测试。
"""
import argparse
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import session as S  # noqa: E402

DECK = S.GAME / 'Deck/deepseek.ydk'

# ---- 预授权规则表：顺序即优先级 ----
IDLE_PRIORITY = [
    ('发动 壹世坏-珍珠世界', '场地先开：检索珠泪怪兽'),
    ('发动 简易融合', '简易融合=单卡水仙女'),
    ('发动 珠泪哀歌族·塞壬人鱼', '塞壬①手卡特召并堆3'),
    ('通召 珠泪哀歌族·雷诺哈特', '雷诺哈特①精准堆珠泪'),
    ('通召 宣告者的神巫', '神巫①堆天使族（古尖兵/古卫兵/努茨）'),
    ('通召 珠泪哀歌族·梅洛人鱼', '梅洛①堆3'),
    ('通召 珠泪哀歌族·小美人鱼', '小美人鱼铺场'),
    ('特召 俱舍怒威族·芬里尔狼', '芬里尔狼自跳'),
    ('特召 珠泪哀歌族型俱舍怒威族', '俱舍珠泪特召并堆3'),
    ('通召 古尖兵 凯尔柏克', '古尖兵落地'),
    ('通召 古卫兵 阿基多', '古卫兵落地'),
]

SEARCH_PRIORITY = [
    '珠泪哀歌族·雷诺哈特', '珠泪哀歌族·梅洛人鱼', '珠泪哀歌族·塞壬人鱼',
    '宣告者的神巫', '古尖兵', '古卫兵', '珠泪哀歌族', '壹世坏',
]

OUR_TRIGGER_HINTS = ('珠泪', '古尖兵', '古卫兵', '神巫', '朱光', '哀唱', '残响', '弦声', '水仙')


class LiveTearlaments(S.Session):
    def __init__(self, *args, player_name='DeepSeek', **kwargs):
        super().__init__(*args, **kwargs)
        self.player_name = player_name
        self.live_source = f'{player_name} live'
        self.publish_live_status = False
        self.first_player_reason = "本次测试的开局预设为先攻"


class PolicySession(LiveTearlaments):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.policy_count = 0
        self.last_key = None
        self.repeat = 0

    def choose(self, kind, pending):
        labels = pending['choices']

        def find(pred):
            for index, label in enumerate(labels):
                if pred(label):
                    return index
            return None

        if kind in (10, 11):
            for key, reason in IDLE_PRIORITY:
                index = find(lambda label, key=key: label.startswith(key))
                if index is not None:
                    return index, reason
            index = find(lambda label: label.startswith('攻击'))
            if index is not None:
                return index, '有攻击目标，进战阶'
            if kind == 11:
                index = find(lambda label: label.startswith('战斗阶段'))
                if index is not None:
                    return index, '转战阶'
            index = find(lambda label: label.startswith('结束回合'))
            if index is not None:
                return index, '结束回合'
            return None, None

        if kind in (12, 13):
            return 0, '同意该效果发动'

        if kind == 22:
            return 0, '取最小计数'

        if kind == 14:
            return 0, '取第一个选项'

        if kind == 15:
            for key in SEARCH_PRIORITY:
                index = find(lambda label, key=key: key in label)
                if index is not None:
                    return index, f'检索/选取 {key}'
            # 不要默认选「取消」：优先挑一张真卡
            index = find(lambda label: '取消' not in label and '确认' not in label)
            if index is not None:
                return index, '选第一张合法卡'
            return 0, '没有可选卡，取消'

        if kind == 16:
            no_chain = find(lambda label: '不连锁' in label)
            ours = find(lambda label: any(h in label for h in OUR_TRIGGER_HINTS))
            if ours is not None and ours != no_chain:
                return ours, '发动本家触发效果'
            if no_chain is not None:
                return no_chain, '不连锁'
            return 0, '唯一候选'

        if kind in (18, 24):
            return 0, '放第一个可用区域'

        if kind == 19:
            return 0, '表侧表示'

        if kind in (20, 26):
            return 0, '取第一项素材/解放'

        if kind == 21:
            return 0, '保持默认连锁顺序'

        return None, None

    # ---- 原始包处理：session.py 没解的消息 ----
    def raw_choice(self, kind, data):
        """返回 (reply_bytes_hex, reason) 或 None。"""
        if kind == 25:
            # SortCard: player(1) + count(1) + [id u32 + controller + location + sequence] * count
            # 回复只发 count 个字节的顺序索引（不带数量前缀，见 WindBot OnCardSorting）
            count = data[1] if len(data) > 1 else 0
            return bytes(range(count)).hex(), f'排序保持原顺序（{count} 张回到卡组底部）'
        return None

    def prompt(self, kind, data):
        if self.probe:
            return super().prompt(kind, data)
        raw = self.raw_choice(kind, data)
        if raw is not None:
            # 先让基类建立 pending，再用原始包回答
            super().prompt(kind, data)
            if self.pending is None:
                return
            packet, reason = raw
            self.policy_count += 1
            self.answer({'id': self.pending['id'], 'packet': packet, 'reason': reason},
                        'script policy benchmark')
            return
        super().prompt(kind, data)
        if self.pending is None or self.pending.get('manual_packet'):
            return
        index, reason = self.choose(kind, self.pending)
        if index is None:
            return

        # 熔断：同一动作连续重复，说明窗口在打转，改为推进阶段
        key = (kind, self.pending['choices'][index] if index < len(self.pending['choices']) else index)
        if key == self.last_key:
            self.repeat += 1
        else:
            self.repeat = 0
            self.last_key = key
        if self.repeat >= 3 and kind in (10, 11):
            for offset, label in enumerate(self.pending['choices']):
                if '结束回合' in label or '主要2' in label or '战斗阶段' in label:
                    index, reason = offset, '同一动作已重复三次，推进阶段避免死循环'
                    break

        self.policy_count += 1
        self.answer({'id': self.pending['id'], 'choice': index, 'reason': reason},
                    'script policy benchmark')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run_name')
    parser.add_argument('--port', type=int, default=17960)
    parser.add_argument('--require-loopback', action='store_true', help='Stop before sending decks if the server listens beyond loopback')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--deck', default=str(DECK))
    parser.add_argument('--player-name', default='DeepSeek')
    parser.add_argument('--opponent', default='Albaz', choices=sorted(S.OPPONENTS))
    parser.add_argument('--policy-benchmark', action='store_true', help='run the scripted benchmark instead of waiting for DeepSeek')
    args = parser.parse_args()

    if not args.run_name.isascii() or not args.run_name.replace('-', '').isalnum():
        parser.error('Invalid run name')
    player_name = args.player_name.strip()
    if not player_name or '\0' in player_name or len(player_name.encode('utf-16le')) > 38:
        parser.error('--player-name requires 1–19 UTF-16 units')

    S.MAIN_DECK = Path(args.deck).resolve()
    if not S.MAIN_DECK.is_file():
        raise SystemExit(f'卡组不存在: {S.MAIN_DECK}')
    try:
        port = S.independent_port(args.port)
    except (OSError, OverflowError) as error:
        parser.error(f'无法使用端口 {args.port}: {error}')

    runner = PolicySession if args.policy_benchmark else LiveTearlaments
    session = runner(BASE / args.run_name, port, args.probe, opponent=args.opponent, player_name=player_name)
    S.write_json(session.output / 'mode.json', {
        'mode': 'script-policy' if args.policy_benchmark else 'live-file',
        'deck': str(S.MAIN_DECK), 'opponent': args.opponent, 'player_name': player_name, 'port':port,
    })
    try:
        session.run(require_loopback=args.require_loopback)
    except Exception as error:
        S.write_json(session.output / 'error.json', {'error': str(error)})
        session.status('blocked')
        raise
    finally:
        if args.policy_benchmark:
            print(f'policy_decisions={session.policy_count}')


if __name__ == '__main__':
    main()
