using BepInEx;
using BepInEx.Unity.IL2CPP;
using MDPro3;
using MDPro3.Duel.YGOSharp;
using MDPro3.Servant;
using MDPro3.UI;
using System.Buffers.Binary;
using System.Text.Json;
using UnityEngine;
using UnityEngine.UI;
using Game = MDPro3.Program;

namespace PlayerBridge;

[BepInPlugin("local.mdpro3.playerbridge", "MDPro3 Player Bridge", "0.3.0")]
public class Plugin : BasePlugin
{
    public override void Load() => AddComponent<PlayerControl>();
}

public class PlayerControl : MonoBehaviour
{
    public PlayerControl(IntPtr ptr) : base(ptr) { }
    private string folder;
    private float nextPoll;
    private FileSystemWatcher requests;
    private int notified;
    private long revision;
    private string prior = "";
    private IntPtr submittedCommand;
    private string localRoomRole;
    private readonly string session = Guid.NewGuid().ToString("N");
    private PublicDuel observed = new();
    private IntPtr observedCore, observedPackage;
    private int observedCount;
    private bool observationReady;
    private int nextUid;
    private readonly Dictionary<IntPtr, string> uids = new();
    private readonly Dictionary<long, (List<BridgeCard> Cards, long EventSeq)> snapshots = new();

    internal sealed class BridgeCard
    {
        public string uid { get; }
        public int side { get; }
        public int zone { get; }
        public int slot { get; }
        public int pos { get; }
        public int? code { get; }
        public string name { get; }
        public int? atk { get; }
        public int? def { get; }
        public int? level { get; }
        public int? attribute { get; }
        public BridgeCard(string uid, int side, int zone, int slot, int pos,
            int? code, string name, int? atk, int? def, int? level, int? attribute) =>
            (this.uid, this.side, this.zone, this.slot, this.pos, this.code, this.name,
                this.atk, this.def, this.level, this.attribute) = (uid, side, zone, slot, pos, code, name, atk, def, level, attribute);
        public bool SameAs(BridgeCard card) => (uid, side, zone, slot, pos, code, name, atk, def, level, attribute)
            == (card.uid, card.side, card.zone, card.slot, card.pos, card.code, card.name, card.atk, card.def, card.level, card.attribute);
    }

    private void Observe(OcgCore core)
    {
        if (core == null || Game.instance.currentServant != core || OcgCore.isObserver ||
            OcgCore.condition.ToString() != "Duel") return;
        var packages = OcgCore.allPackages;
        var current = core.messageDispatcher?.lastPackage;
        if (packages == null || current == null) return;
        if (observedCore != core.Pointer || observedCount > packages.Count)
        {
            observedCore = core.Pointer;
            observedPackage = IntPtr.Zero;
            observedCount = 0;
            observed = new PublicDuel();
            observationReady = false;
            uids.Clear();
            snapshots.Clear();
        }
        if (current.Pointer == observedPackage) return;

        // The receive list can contain packages the client has not processed yet.
        // Read only up to the dispatcher cursor, never beyond it.
        int end = observedCount;
        while (end < packages.Count && packages[end].Pointer != current.Pointer) end++;
        if (end == packages.Count)
        {
            observationReady = false;
            return;
        }
        var now = DateTimeOffset.UtcNow;
        while (observedCount <= end)
        {
            var packet = packages[observedCount++];
            if (packet.Function == 4)
            {
                uids.Clear();
                snapshots.Clear();
            }
            observed.Read(packet.Function, packet.Data.Get().ToArray(), OcgCore.LocalPlayer, now);
        }
        observedPackage = current.Pointer;
        observationReady = observed.Started;
    }

    private string Uid(GameCard card)
    {
        if (!uids.TryGetValue(card.Pointer, out var uid)) uids[card.Pointer] = uid = $"u_{++nextUid:D6}";
        return uid;
    }

    private static bool Visible(GameCard card)
    {
        var p = card.p;
        return DuelView.Visible((int)p.controller, (int)p.location, p.position);
    }

    public void Awake()
    {
        folder = Path.Combine(Paths.BepInExRootPath, "PlayerBridge", Environment.ProcessId.ToString());
        Directory.CreateDirectory(folder);
        requests = new FileSystemWatcher(folder, "*.request");
        requests.Created += NotifyRequest;
        requests.Renamed += NotifyRequest;
        requests.EnableRaisingEvents = true;
        Application.runInBackground = true;
    }

    public void OnDestroy() => requests?.Dispose();

    [Il2CppInterop.Runtime.Attributes.HideFromIl2Cpp]
    private void NotifyRequest(object sender, FileSystemEventArgs e) => Interlocked.Exchange(ref notified, 1);

    public void Update()
    {
        Observe(Game.instance?.ocgcore);
        if (Interlocked.Exchange(ref notified, 0) == 0 && Time.realtimeSinceStartup < nextPoll) return;
        nextPoll = Time.realtimeSinceStartup + 0.12f;
        foreach (string request in Directory.GetFiles(folder, "*.request"))
        {
            string raw;
            try
            {
                using (var stream = new FileStream(request, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (var reader = new StreamReader(stream))
                    raw = reader.ReadToEnd();
                File.Delete(request);
            }
            catch (IOException) { continue; }
            object reply;
            try
            {
                using var json = JsonDocument.Parse(raw);
                var args = json.RootElement;
                if (args.GetProperty("expires").GetInt64() < DateTimeOffset.UtcNow.ToUnixTimeMilliseconds())
                    throw new BridgeError("ticket_expired", "Request expired.");
                reply = ProcessRequest(args);
            }
            catch (Exception e) { reply = new { error = e.Message, errorInfo = new { code = (e as BridgeError)?.Code ?? "retry", message = e.Message } }; }
            var response = Path.ChangeExtension(request, ".response");
            File.WriteAllText(response + ".tmp", JsonSerializer.Serialize(reply));
            File.Move(response + ".tmp", response, true);
        }
    }

    private sealed class BridgeError : Exception
    {
        public string Code { get; }
        public BridgeError(string code, string message) : base(message) => Code = code;
    }

    [Il2CppInterop.Runtime.Attributes.HideFromIl2Cpp]
    private object ProcessRequest(JsonElement args)
    {
        var game = Game.instance;
        var op = args.GetProperty("op").GetString();
        if (op == "local-room")
        {
            var role = args.GetProperty("role").GetString();
            if (role == "inspect")
            {
                bool inDuel = game?.ocgcore != null && game.currentServant == game.ocgcore &&
                    !OcgCore.isObserver && OcgCore.condition.ToString() == "Duel" && OcgCore.turns > 0;
                int? nativeSelf = inDuel ? OcgCore.playerType & 15 : null;
                return new { role = localRoomRole, seat = RoomServant.SelfType, host = RoomServant.IsHost,
                    nativeSelf, localSelf = nativeSelf.HasValue ? (int?)OcgCore.LocalPlayer(nativeSelf.Value) : null };
            }
            if (role != "host" && role != "guest") throw new InvalidOperationException("Expected host or guest.");
            if (game == null || game.currentServant != game.menu)
                throw new InvalidOperationException("Open the MDPro3 main menu first.");
            var deck = args.GetProperty("deck").GetString();
            if (string.IsNullOrWhiteSpace(deck) || Path.GetFileName(deck) != deck ||
                !File.Exists(Path.Combine(Paths.GameRootPath, "Deck", deck + ".ydk")))
                throw new InvalidOperationException("Unknown local deck.");
            var port = args.GetProperty("port").GetInt32();
            if (port < 1024 || port > 65535) throw new InvalidOperationException("Expected a port from 1024 to 65535.");
            bool host = role == "host";
            if (host && !TcpHelper.IsPortAvailable(port)) throw new InvalidOperationException("Local room port is in use.");
            MDPro3.Config.SetConfigDeck(deck, false);
            RoomServant.FromSolo = false;
            RoomServant.FromLocalHost = host;
            if (host) MDPro3.Net.YgoServer.StartServer($"{port} -1 5 0 F F F 8000 5 1 0 0");
            var name = host ? "Codex" : "DeepSeek";
            if (!TcpHelper.LinkStart("127.0.0.1", name, port.ToString(), "", host, null))
                throw new InvalidOperationException("The client did not start connecting to the local room.");
            localRoomRole = role;
            return new { connecting = true, role, port, deck };
        }
        if (op == "solo")
        {
            if (game == null || game.menu == null || (game.currentServant != game.menu && game.currentServant != game.solo))
                throw new InvalidOperationException("Start from the main menu or solo selector.");
            var deck = args.GetProperty("deck").GetString();
            if (string.IsNullOrWhiteSpace(deck) || Path.GetFileName(deck) != deck ||
                !File.Exists(Path.Combine(Paths.GameRootPath, "Deck", deck + ".ydk")))
                throw new InvalidOperationException("Unknown local deck.");
            MDPro3.Config.SetConfigDeck(deck, false);
            var bot = args.TryGetProperty("normalBot", out var normalBot) && normalBot.GetBoolean()
                ? "Random=AI_LV4" : "Name=WindBot Deck=MokeyMokey Dialog=Mokey.zh-CN";
            game.solo.LaunchWithConfig(bot,
                17931, 8000, 5, 1, false, false, false);
            return new { started = true, deck, bot };
        }

        var moves = new List<(string label, Action run)>();
        var anchors = new Dictionary<int, GameCard>();
        var picks = op == "pick" ? new Dictionary<int, PopupDuelSelectCardItem>() : null;
        var cards = new List<BridgeCard>();
        var core = game?.ocgcore;
        bool playing = core != null && game.currentServant == core && !OcgCore.isObserver
            && OcgCore.condition.ToString() == "Duel";
        var scene = game == null || game.currentServant == null ? "loading" : game.currentServant.name;
        string hint = "", message = "", identity = scene;
        if (op == "speed")
        {
            if (!playing || !(OcgCore.inPuzzle || RoomServant.FromSolo))
                throw new InvalidOperationException("Duel speed is available in puzzles and solo duels.");
            var value = args.GetProperty("value").GetInt32();
            if (value < 1 || value > 16) throw new InvalidOperationException("Expected speed 1 to 16.");
            var ui = UnityEngine.Object.FindFirstObjectByType<MDPro3.UI.ServantUI.OcgCoreUI>();
            if (ui == null) throw new InvalidOperationException("Duel UI is not ready.");
            if (value == 1) ui.OnNor();
            else
            {
                var prev = MDPro3.Config.GetFloat("DuelAcc", 2);
                try { MDPro3.Config.SetFloat("DuelAcc", value); ui.OnAcc(); }
                finally { MDPro3.Config.SetFloat("DuelAcc", prev); }
            }
            return new { speed = game.TimeScale };
        }
        if (playing)
        {
            message = OcgCore.currentMessage.ToString();
            var dispatcher = core.messageDispatcher;
            identity += $"/{core.Pointer}/{dispatcher?.lastPackage?.Pointer}/{OcgCore.allPackages.Count}";
            foreach (var c in OcgCore.cards)
            {
                var p = c.p;
                if (p.location != 2 && p.location != 4 && p.location != 8 && p.location != 16 && p.location != 32) continue;
                bool known = Visible(c);
                if (!known) uids.Remove(c.Pointer);
                var data = known ? c.GetData() : null;
                cards.Add(new BridgeCard(data != null && data.Id > 0 ? Uid(c) : null,
                    (int)p.controller, (int)p.location, (int)p.sequence, p.position,
                    data != null && data.Id > 0 ? data.Id : null,
                    data != null && data.Id > 0 ? data.Name : null,
                    data?.Attack, data?.Defense, data != null ? data.Level & 255 : null,
                    data != null ? (int)data.Attribute : null));
            }
            if (!OcgCore.duelEnded && dispatcher != null && !dispatcher.playerResponed)
            {
                var popup = core.currentPopup;
                if (popup != null && popup.gameObject.activeInHierarchy)
                {
                    hint = string.Join(" / ", popup.selections?.ToArray() ?? Array.Empty<string>());
                    identity += "/" + popup.Pointer;
                    AddPopupActions(popup, moves, picks, anchors);
                }
                else if (message == "SelectIdleCmd" || message == "SelectBattleCmd")
                {
                    var packet = dispatcher.lastPackage.Pointer;
                    if (submittedCommand != packet)
                    {
                    void Respond(int value)
                    {
                        core.SendReturn(BitConverter.GetBytes(value), 0);
                        submittedCommand = packet;
                    }
                    foreach (var c in OcgCore.cards)
                    foreach (var button in c.buttons)
                    foreach (int response in button.response)
                    {
                        var location = c.p.location is 1 or 64 ? $"{c.p.location}/-" : $"{c.p.location}/{c.p.sequence}";
                        var label = $"{button.type} {(Visible(c) ? c.GetData()?.Name ?? "未知" : "未知")} [{location}]";
                        foreach (var effect in c.effects)
                            if (Visible(c) && button.type == ButtonType.Activate && effect.ptr == response) label += " " + effect.desc;
                        anchors[moves.Count] = c;
                        moves.Add((label, () => Respond(response)));
                    }
                    void Phase(string name, int value) => moves.Add((name, () => Respond(value)));
                    if (PhaseButtonHandler.battlePhase) Phase("Battle Phase", 6);
                    if (PhaseButtonHandler.main2Phase) Phase("Main Phase 2", 2);
                    if (PhaseButtonHandler.endPhase) Phase("End Phase", message == "SelectBattleCmd" ? 3 : 7);
                    }
                }
                else if (message.StartsWith("Select"))
                {
                    foreach (var place in core.Places)
                        if (place.selecting || (place.cardSelecting && !place.cardUnselectable))
                            moves.Add(($"Select zone {place.p.controller}/{place.p.location}/{place.p.sequence}", () =>
                            {
                                bool openSelector = !place.selecting && place.cardSelecting && !place.cardSelected;
                                place.OnClick();
                                if (openSelector && place.selectButton != null && place.selectButton.showing)
                                    place.selectButton.OnClick();
                            }));
                    foreach (var b in new[] { OcgCore.btnConfirm, OcgCore.btnCancel })
                        if (b != null && b.showing && b.gameObject.activeInHierarchy) moves.Add((b.type.ToString(), b.OnClick));
                }
            }
        }
        else if (game != null && game.currentServant == game.room && (RoomServant.FromSolo || localRoomRole != null))
        {
            var room = UnityEngine.Object.FindFirstObjectByType<MDPro3.UI.ServantUI.RoomServantUI>();
            if (room != null)
            {
                var ready = room.ButtonReady;
                if (RoomServant.SelfType < 2 && RoomServant.players[RoomServant.SelfType] != null &&
                    !RoomServant.players[RoomServant.SelfType].ready && ready != null &&
                    ready.gameObject.activeInHierarchy && ready.Selectable.IsInteractable())
                    moves.Add(("Ready", room.OnReady));
                var start = room.ButtonStart;
                if (start != null && start.gameObject.activeInHierarchy && start.Selectable.IsInteractable())
                    moves.Add(("Start", room.OnStart));
            }
        }
        if (game != null && (RoomServant.FromSolo || localRoomRole != null) &&
            (!playing || (OcgCore.turns == 0 && message == "Waiting" && moves.Count == 0)))
        {
            var popup = UnityEngine.Object.FindFirstObjectByType<MDPro3.UI.Popup.PopupYesOrNo>();
            var rps = UnityEngine.Object.FindFirstObjectByType<MDPro3.UI.Popup.PopupRockPaperScissors>();
            if (popup != null || rps != null)
            {
                moves.Clear();
                if (popup != null)
                {
                    identity += "/" + popup.Pointer;
                    hint = string.Join(" / ", popup.args.ToArray());
                    moves.Add((popup.args[2], popup.OnDecide));
                    moves.Add((popup.args[3], popup.OnCancel));
                }
                else
                {
                    identity += "/" + rps.Pointer;
                    AddButtons(rps.gameObject, moves);
                }
            }
        }
        var labels = moves.Select(x => x.label).ToArray();
        var turn = playing ? OcgCore.turns : 0;
        var myTurn = playing && OcgCore.myTurn;
        var phase = playing ? OcgCore.duelPhase.ToString() : "";
        var lp = playing ? new[] { OcgCore.life0, OcgCore.life1 } : null;
        var result = playing && OcgCore.duelEnded ? OcgCore.duelResult.ToString() : null;
        var eventSeq = playing ? observed.Sequence : 0;
        var chainKnown = playing && observationReady;
        var key = JsonSerializer.Serialize(new { identity, playing, message, hint, turn, myTurn, phase, lp, result, cards, labels, eventSeq, chainKnown });
        if (key != prior) { prior = key; revision++; }
        string ticket = $"{session}-{revision}";
        if (op == "act" || op == "pick")
        {
            if (args.GetProperty("ticket").GetString() != ticket) throw new BridgeError("wrong_window", "Decision changed. Read state again.");
            if (moves.Count == 0) throw new BridgeError("timing", "There is no available action in this window.");
            int index = args.GetProperty("index").GetInt32();
            if ((uint)index >= (uint)moves.Count) throw new BridgeError("illegal_target", "Unknown action.");
            if (op == "pick")
            {
                if (!picks.TryGetValue(index, out var item) || item.selected || item.manager.SelectedCount != 0)
                    throw new BridgeError("illegal_target", "Expected an unselected card in an empty selection.");
                var dialog = item.manager;
                revision++;
                moves[index].run();
                bool confirmed = core.currentPopup == dialog && dialog.gameObject.activeInHierarchy &&
                    dialog.max == 1 && item.selected && dialog.SelectedCount == 1 && dialog.btnConfirm != null &&
                    dialog.btnConfirm.gameObject.activeInHierarchy && dialog.btnConfirm.IsInteractable();
                if (confirmed) dialog.btnConfirm.onClick.Invoke();
                return new { accepted = labels[index], confirmed };
            }
            revision++;
            moves[index].run();
            return new { accepted = labels[index] };
        }
        if (op != "state") throw new InvalidOperationException("Unknown operation.");
        return ReadState(args, core, scene, playing, ticket, message, hint, turn, myTurn, phase, lp, result,
            cards, labels, anchors, eventSeq, chainKnown);
    }

    [Il2CppInterop.Runtime.Attributes.HideFromIl2Cpp]
    private object ReadState(JsonElement args, OcgCore core, string scene, bool playing, string ticket,
        string message, string hint, int turn, bool myTurn, string phase, int[] lp, string result,
        List<BridgeCard> cards, string[] labels, Dictionary<int, GameCard> anchors, long eventSeq, bool chainKnown)
    {
        var visible = new List<BridgeCard>(cards);
        var actions = labels.Select((label, index) =>
        {
            string uid = null;
            int? side = null, zone = null, slot = null;
            if (anchors.TryGetValue(index, out var card) && card != null)
            {
                var p = card.p;
                side = (int)p.controller;
                zone = (int)p.location;
                if (Visible(card) && card.GetData() is { Id: > 0 } data)
                {
                    uid = Uid(card);
                    if (zone is not (1 or 64)) slot = (int)p.sequence;
                    if (visible.All(c => c.uid != uid))
                        visible.Add(new BridgeCard(uid, side.Value, zone.Value, slot ?? -1, p.position,
                            data.Id, data.Name, data.Attack, data.Defense, data.Level & 255, (int)data.Attribute));
                }
            }
            else if (label.StartsWith("Select zone ", StringComparison.Ordinal))
            {
                var location = label[12..].Split('/');
                if (location.Length == 3 && int.TryParse(location[0], out int s) &&
                    int.TryParse(location[1], out int z) && int.TryParse(location[2], out int f))
                {
                    (side, zone, slot) = (s, z, f);
                    uid = cards.FirstOrDefault(c => c.side == s && c.zone == z && c.slot == f)?.uid;
                }
            }
            return new { index, label, uid, side, zone, slot, anchor = uid };
        }).ToArray();
        object[] chain = !chainKnown ? Array.Empty<object>() : observed.Chain.Select(link =>
        {
            var data = link.Code.HasValue ? CardsManager.GetCard(link.Code.Value) : null;
            var type = data == null ? 0 : (int)data.Type;
            var targets = link.Targets
                .Select(place => cards.FirstOrDefault(c => c.side == place.side && c.zone == place.zone &&
                    c.slot == place.slot && c.uid != null))
                .Where(c => c != null && !observed.Events.Any(e => e.seq > link.TargetAt && e.type == "move"))
                .Select(c => new { c.side, c.zone, c.slot, c.uid }).ToArray();
            return (object)new {
                link = link.Link, controller = link.Controller, code = link.Code, cardName = data?.Name,
                effectKind = (type & 4) != 0 ? "trap" : (type & 2) != 0 ? "spell" :
                    (type & 1) != 0 ? link.OriginZone == 2 ? "hand-trap" : "monster" : null,
                isActivation = !link.Resolving && !link.Solved, isResolution = link.Resolving, negated = link.Negated,
                target = targets.FirstOrDefault(), targets,
            };
        }).ToArray();
        bool mine = playing && labels.Length != 0;
        bool chainPrompt = message == "SelectChain";
        var last = chainKnown && chainPrompt ? observed.Chain.LastOrDefault() : null;
        string respondTo = last == null ? null : last.Controller == DuelView.Self ? "self" : "opponent";
        string windowClass = !mine ? null : !chainPrompt ? "prompt" : !chainKnown ? "unknown" :
            last == null ? "priority" : last.Controller == DuelView.Self ? "prompt" : "response";
        uint? timing = null;
        var packet = playing && chainPrompt ? core.messageDispatcher?.lastPackage : null;
        if (packet != null && packet.Function == 16)
        {
            var raw = packet.Data.Get().ToArray();
            if (raw.Length >= 11)
                timing = BinaryPrimitives.ReadUInt32LittleEndian(raw.AsSpan(3)) | BinaryPrimitives.ReadUInt32LittleEndian(raw.AsSpan(7));
        }
        var timer = playing ? core.DuelBGManager?.timerHandler : null;
        int? limit = playing ? Math.Max(OcgCore.timeLimit, timer?.timeLimit ?? 0) : null;
        limit = limit > 0 ? limit * 1000 : null;
        int? timeLeft = timer != null && timer.duelStart && !timer.duelEnd
            ? DuelView.RemainingMs(timer.Player, timer.Time, limit) : null;
        long? turnElapsed = playing && observed.TurnAt is { } started
            ? Math.Max(0, (long)(DateTimeOffset.UtcNow - started).TotalMilliseconds) : null;

        var state = new Dictionary<string, object>
        {
            ["bridgeVersion"] = 3, ["revision"] = revision, ["scene"] = scene, ["playing"] = playing,
            ["ticket"] = ticket, ["message"] = message, ["hint"] = hint, ["turn"] = turn,
            ["myTurn"] = myTurn, ["phase"] = phase, ["lp"] = lp, ["result"] = result,
            ["endReason"] = result == null ? null : observed.EndReason,
            ["cards"] = cards, ["actions"] = labels, ["actionDetails"] = actions,
            ["selectableCards"] = visible.Skip(cards.Count).ToArray(),
            ["chainKnown"] = chainKnown, ["chain"] = chain, ["eventSeq"] = eventSeq,
            ["events"] = chainKnown ? observed.Events.TakeLast(32).ToArray() : Array.Empty<PublicEvent>(),
            ["priority"] = new { mine, respondTo, windowClass, timing },
            ["clock"] = new { decisionRemainingMs = timeLeft, turnElapsedMs = turnElapsed, decisionLimitMs = limit },
        };
        snapshots[revision] = (cards, eventSeq);
        if (snapshots.Count > 64) snapshots.Remove(snapshots.Keys.First());
        if (!args.TryGetProperty("since", out var since) || !since.TryGetInt64(out var baseRevision) ||
            !snapshots.TryGetValue(baseRevision, out var before)) return state;

        static string Key(BridgeCard card) => card.uid ?? $"{card.side}/{card.zone}/{card.slot}";
        if (before.Cards.Select(Key).Distinct().Count() != before.Cards.Count ||
            cards.Select(Key).Distinct().Count() != cards.Count) return state;
        var old = before.Cards.ToDictionary(Key);
        var current = cards.ToDictionary(Key);
        state.Remove("cards");
        state["baseRevision"] = baseRevision;
        var recent = chainKnown ? observed.Events.Where(e => e.seq > before.EventSeq).ToArray() : Array.Empty<PublicEvent>();
        state["events"] = recent;
        state["eventsComplete"] = chainKnown && recent.Length == eventSeq - before.EventSeq;
        state["upserted"] = current.Where(x => !old.TryGetValue(x.Key, out var prior) || !prior.SameAs(x.Value))
            .Select(x => x.Value).ToArray();
        state["removed"] = old.Keys.Where(k => !current.ContainsKey(k)).ToArray();
        state["moved"] = cards.Where(c => c.uid != null && old.TryGetValue(c.uid, out var prior) &&
            (prior.side != c.side || prior.zone != c.zone || prior.slot != c.slot))
            .Select(c => new { c.uid, from = new PublicPlace(old[c.uid].side, old[c.uid].zone, old[c.uid].slot),
                to = new PublicPlace(c.side, c.zone, c.slot) }).ToArray();
        state["revealed"] = cards.Where(c => c.uid != null && !old.ContainsKey(c.uid))
            .Select(c => new { c.uid, c.name }).ToArray();
        return state;
    }

    private static void AddPopupActions(PopupDuel popup, List<(string, Action)> moves,
        Dictionary<int, PopupDuelSelectCardItem> picks, Dictionary<int, GameCard> anchors)
    {
        var selection = popup.TryCast<PopupDuelSelectCard>();
        if (selection != null)
        {
            if (selection.cards != null && selection.monos.Count < selection.cards.Count) return;
            foreach (var item in selection.monos)
            {
                if (item == null || item.unselectable || !item.gameObject.activeInHierarchy) continue;
                picks?.Add(moves.Count, item);
                anchors[moves.Count] = item.card;
                var name = item.card != null && Visible(item.card) ? item.card.GetData()?.Name : null;
                moves.Add(($"Select {name ?? "未知"} [{item.id}] selected={item.selected}", item.OnClick));
            }
            foreach (var b in new[] { selection.btnConfirm, selection.btnCancel, selection.btnFinish })
                AddButton(b, moves);
        }
        else if (popup.TryCast<PopupDuelPosition>() is { } position)
        {
            AddButton(position.btnPositionAttack, moves,
                position.count != 3 && position.option1 == 2 ? "Face-down attack" : "Face-up attack");
            AddButton(position.btnPositionDefense, moves, "Face-up defense");
            AddButton(position.btnPositionDefenseDown, moves, "Face-down defense");
        }
        else AddButtons(popup.gameObject, moves);
    }

    private static void AddButtons(GameObject root, List<(string, Action)> moves)
    {
        foreach (var b in root.GetComponentsInChildren<Button>(false)) AddButton(b, moves);
    }

    private static void AddButton(Button b, List<(string, Action)> moves, string choice = null)
    {
        if (b == null || !b.gameObject.activeInHierarchy || !b.IsInteractable()) return;
        var label = b.GetComponentInChildren<UnityEngine.UI.Text>()?.text ??
            b.GetComponentInChildren<TMPro.TMP_Text>()?.text;
        moves.Add((choice ?? $"{b.name} {label}".Trim(), () => { b.Select(); b.onClick.Invoke(); }));
    }
}
