using System.Buffers.Binary;

namespace PlayerBridge;

// GPS and TimerHandler already use local coordinates. Only raw engine packets
// go through OcgCore.LocalPlayer. RoomServant.SelfType is a lobby seat.
internal static class DuelView
{
    public const int Self = 0;

    public static bool Visible(int side, int zone, int position) =>
        side == Self || (side == 1 && zone is 4 or 8 or 16 or 32 && position is 1 or 4 or 5);

    public static int? RemainingMs(int player, int seconds, int? limitMs) =>
        player == Self && limitMs.HasValue ? Math.Max(0, seconds) * 1000 : null;
}

internal sealed class PublicPlace
{
    public int side { get; }
    public int zone { get; }
    public int slot { get; }
    public PublicPlace(int side, int zone, int slot) => (this.side, this.zone, this.slot) = (side, zone, slot);
}

internal sealed class PublicEvent
{
    public long seq { get; }
    public string type { get; }
    public int? controller { get; }
    public int? code { get; }
    public PublicEvent(long seq, string type, int? controller, int? code) =>
        (this.seq, this.type, this.controller, this.code) = (seq, type, controller, code);
}

internal sealed class PublicLink
{
    public int Link;
    public int Controller;
    public int? Code;
    public int OriginZone;
    public bool Resolving;
    public bool Solved;
    public bool Negated;
    public long TargetAt;
    public List<PublicPlace> Targets = new();
}

internal sealed class PublicDuel
{
    public readonly List<PublicLink> Chain = new();
    public readonly List<PublicEvent> Events = new();
    public long Sequence { get; private set; }
    public bool Started { get; private set; }
    public DateTimeOffset? TurnAt { get; private set; }
    public string EndReason { get; private set; }

    public void Read(int kind, byte[] data, Func<int, int> local, DateTimeOffset now)
    {
        switch (kind)
        {
            case 4: // Start, with any previous replay/side change discarded.
                Chain.Clear();
                Events.Clear();
                Started = true;
                TurnAt = null;
                EndReason = null;
                Add("start");
                return;
            case 5 when data.Length >= 2:
                EndReason = data[1] switch
                {
                    0 => "concede", 1 => "lose_lp", 2 => "deck_out", 3 => "timeout", 4 => "disconnect", _ => null,
                };
                Add("result");
                return;
            case 1: Add("retry"); return;
            case 2 or 3 or 6 or 7: // Hints, waiting, and field refreshes.
                return;
            case 40 when data.Length >= 1:
                TurnAt = now;
                Add("turn", local(data[0]));
                return;
            case 41: Add("phase"); return;
            case 50 when data.Length >= 12:
                // A move can contain hidden cards. The event carries no card code or hidden slot.
                Add("move");
                return;
            case 60 or 62 or 64 when data.Length >= 7:
                Add("summon", local(data[4]));
                return;
            case 70 when data.Length >= 16:
                int index = data[15];
                if (index == 0 || index > Chain.Count + 1) { Started = false; Add("untracked"); return; }
                Chain.RemoveAll(link => link.Link >= index);
                int code = BinaryPrimitives.ReadInt32LittleEndian(data);
                var added = new PublicLink
                {
                    Link = index, Controller = local(data[8]), Code = code > 0 ? code : null, OriginZone = data[5],
                };
                Chain.Add(added);
                Add("activate", added.Controller, added.Code);
                return;
            case 71: return;
            case 72 or 73 or 75 or 76 when data.Length > 0:
                var current = Chain.Find(link => link.Link == data[0]);
                if (current != null)
                {
                    if (kind is 72 or 73)
                    {
                        current.Resolving = kind == 72;
                        current.Solved = kind == 73;
                    }
                    else current.Negated = true;
                }
                Add(kind switch { 72 => "solving", 73 => "solved", _ => "negated" }, current?.Controller, current?.Code);
                return;
            case 74: Chain.Clear(); Add("chainEnd"); return;
            case 83 when data.Length > 0:
                var link = Chain.FindLast(x => x.Resolving) ?? Chain.LastOrDefault();
                for (int i = 0, q = 1; i < data[0] && q + 3 < data.Length; i++, q += 4)
                    link?.Targets.Add(new PublicPlace(local(data[q]), data[q + 1], data[q + 2]));
                Add("target");
                if (link != null) link.TargetAt = Sequence;
                return;
            case 90 when data.Length >= 1: Add("draw", local(data[0])); return;
            case 91 or 92 or 94 or 100 when data.Length >= 1:
                Add("life", local(data[0]));
                return;
            case 110 when data.Length >= 8: Add("attack", local(data[0])); return;
            // Native decision prompts are tracked by the bridge ticket, not gameplay events.
            case >= 10 and <= 26 or >= 140 and <= 144: return;
            default: Add("engine"); return;
        }
    }

    private void Add(string type, int? controller = null, int? code = null)
    {
        Events.Add(new PublicEvent(++Sequence, type, controller, code));
        if (Events.Count > 128) Events.RemoveAt(0);
    }
}
