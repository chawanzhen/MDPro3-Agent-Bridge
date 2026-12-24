using PlayerBridge;

static void Check(bool ok, string message)
{
    if (!ok) throw new Exception(message);
}

foreach (int zone in new[] { 1, 2, 4, 8, 16, 32, 64 })
{
    Check(DuelView.Visible(0, zone, 8), "Own card or legal candidate hidden");
    foreach (int p in new[] { 0, 2, 8, 10, 15 })
        Check(!DuelView.Visible(1, zone, p), "Hidden opponent identity exposed");
    foreach (int p in new[] { 1, 4, 5 })
        Check(DuelView.Visible(1, zone, p) == (zone is 4 or 8 or 16 or 32), "Public zone mismatch");
}
Check(!DuelView.Visible(2, 4, 1), "Invalid controller");
Check(DuelView.RemainingMs(0, 42, 600000) == 42000, "Missing own clock");
Check(DuelView.RemainingMs(1, 42, 600000) == null, "Opponent clock reported as ours");
Check(DuelView.RemainingMs(0, 42, null) == null, "Unlimited duel has a countdown");

foreach (int nativeSelf in new[] { 0, 1 })
{
    int Local(int raw) => raw ^ nativeSelf;
    var view = new PublicDuel();
    void Read(int kind, byte[] packet) => view.Read(kind, packet, Local, DateTimeOffset.UtcNow);
    Read(4, [(byte)nativeSelf]);
    Read(40, [0]);
    Check(view.Events.Last().controller == nativeSelf, "Turn perspective");
    Read(90, [1]);
    Check(view.Events.Last().controller == 1 - nativeSelf && view.Events.Last().code == null, "Draw");
    for (byte raw = 0; raw < 2; raw++)
    {
        var packet = new byte[16];
        packet[0] = 42;
        packet[8] = raw;
        packet[15] = (byte)(raw + 1);
        Read(70, packet);
        Check(view.Chain.Last().Controller == Local(raw), "Chain activation");
    }
    Read(83, [1, 0, 4, 2, 1]);
    Check(view.Chain.Last().Targets.Single().side == Local(0), "Target perspective");
    Read(50, [42,0,0,0, 0,4,2,1, 1,4,1,1]);
    Check(view.Events.Last().code == null, "Move exposed raw identity");
    Read(74, []);
    Check(view.Chain.Count == 0, "Stale chain");
}
Console.WriteLine("Duel view checks passed for both native seats.");
