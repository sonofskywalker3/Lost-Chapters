using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Whisperwind 0xC8's giant beavers (scripts/soc_beavers.py builds the map's side):
/// - the sage's counts R and L (each 1-the most) are rolled when he first asks after a fresh load of the
///   floor (the wrong answer's reload clears the rolled flag), and his two lines are written from the ROM's
///   templates; a flag says whether the beavers in the rooms match;
/// - a beaver sent into a room or back out walks Dawn of Souls' 0x81 path (Core/BeaverLogic) when the script
///   sets the walk cue; once it is off the camera it stands at the path's end at once, as the original does;
///   then it wanders in its room (the room's move area) or in the open again, and the cue is cleared;
/// - loaded onto the same floor (a save), each beaver held in a room is put back in it (0x80's restore).
/// A beaver in a room: its gone flag; in the right one: its right flag too.
/// </summary>
internal static class Beavers
{
    private static int map, goneFirst, rightFirst, matchFlag, rolledFlag, rightVar, leftVar, most, walkFlag;
    private static int markFirst, markBits, floorNumber;
    private static int[] beavers = Array.Empty<int>(), entityIds = Array.Empty<int>(), roomAreas = Array.Empty<int>();
    private static BeaverRooms? rooms;
    private static string askKey = "", againKey = "", askTemplate = "", againTemplate = "";
    private static readonly System.Random random = new();
    private const int TickFrames = 10;
    private const float CellSize = 16f; // world units
    private const float WalkSecondsMost = 8f; // the script waits 10 s at most; end the walk before it gives up

    private static readonly Dictionary<int, FieldEntity> entities = new(); // npc -> its entity, this map
    private static readonly Dictionary<int, Rect> openAreas = new(); // npc -> its own area in the open
    private static readonly Dictionary<int, bool> seenInRoom = new();
    private static bool restorePending;
    private static Walk? walking;

    private sealed class Walk
    {
        public int Npc;
        public FieldEntity Entity = null!;
        public (int X, int Y) End;
        public Queue<(int X, int Y)> Corners = null!; // still to walk to
        public int Side, Mode, Frames, Moves;
        public float Began;
        public bool Collides;
    }

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "visits.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("beavers", out JsonElement b))
            {
                return;
            }
            int[] Ints(string name) => b.GetProperty(name).EnumerateArray().Select(e => e.GetInt32()).ToArray();
            map = b.GetProperty("map").GetInt32();
            beavers = Ints("beavers");
            entityIds = Ints("entities");
            goneFirst = b.GetProperty("gone_first").GetInt32();
            rightFirst = b.GetProperty("right_first").GetInt32();
            matchFlag = b.GetProperty("match_flag").GetInt32();
            rolledFlag = b.GetProperty("rolled_flag").GetInt32();
            walkFlag = b.GetProperty("walk_flag").GetInt32();
            rightVar = b.GetProperty("vars")[0].GetInt32();
            leftVar = b.GetProperty("vars")[1].GetInt32();
            most = b.GetProperty("most").GetInt32();
            askKey = b.GetProperty("ask_key").GetString() ?? "";
            againKey = b.GetProperty("again_key").GetString() ?? "";
            askTemplate = b.GetProperty("templates").GetProperty("ask").GetString() ?? "";
            againTemplate = b.GetProperty("templates").GetProperty("again").GetString() ?? "";
            roomAreas = Ints("room_areas");
            markFirst = b.GetProperty("floor_mark")[0].GetInt32();
            markBits = b.GetProperty("floor_mark")[1].GetInt32();
            floorNumber = b.GetProperty("floor_number").GetInt32();
            var boxes = b.GetProperty("room_boxes").EnumerateArray()
                .Select(x => (x[0].GetInt32(), x[1].GetInt32(), x[2].GetInt32(), x[3].GetInt32())).ToArray();
            var ends = b.GetProperty("out_ends").EnumerateArray().Select(x => (x[0].GetInt32(), x[1].GetInt32())).ToArray();
            rooms = new BeaverRooms(b.GetProperty("left_max_x").GetInt32(), boxes, Ints("path_columns"), ends,
                b.GetProperty("slots_per_row").GetInt32());
        }
        harmony.Patch(
            AccessTools.Method(typeof(MessageManager), nameof(MessageManager.GetMessage)),
            prefix: new HarmonyMethod(typeof(Beavers), nameof(TextPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Beavers), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Beavers), nameof(Tick))
        );
        Plugin.Log.LogInfo($"beavers: the sage's task on map {map}, {beavers.Length} beavers");
    }

    private static int Flag(int n) => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, n);

    private static void SetFlag(int n, int v) => ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, n, v);

    private static int Var(int n) => DataStorage.Instance.Get(DataStorage.Category.kScenarioVariable, n);

    private static bool InRoom(int npc) => Flag(goneFirst + npc) != 0;

    private static int SideOfFlags(int npc) => Flag(rightFirst + npc) != 0 ? BeaverRooms.Right : BeaverRooms.Left;

    /// <summary>The floor kept in the floor-mark flags is this one: the room flags belong to this floor (a save
    /// loaded on it, or the wrong answer's reload), not to a floor before it (the map script resets them).</summary>
    private static bool SameFloor()
    {
        int kept = 0;
        for (int i = 0; i < markBits; i++)
        {
            kept |= (Flag(markFirst + i) != 0 ? 1 : 0) << i;
        }
        return kept == floorNumber;
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            Beavers.entities.Clear();
            openAreas.Clear();
            if (walking != null && DataStorage.Instance != null)
            {
                SetFlag(walkFlag, 0); // its floor was left in mid-walk
            }
            walking = null;
            restorePending = false;
            if ((UserDataManager.Instance()?.CurrentMapId ?? -1) != map || entities == null || DataStorage.Instance == null)
            {
                return;
            }
            var byId = new Dictionary<int, int>();
            for (int i = 0; i < beavers.Length && i < entityIds.Length; i++)
            {
                byId[entityIds[i]] = beavers[i];
            }
            foreach (FieldEntity e in entities)
            {
                if (e?.Property != null && byId.TryGetValue(e.Property.EntityId, out int npc))
                {
                    Beavers.entities[npc] = e;
                }
            }
            SetFlag(walkFlag, 0); // no walk carries over a load
            bool same = SameFloor();
            foreach (int npc in beavers)
            {
                seenInRoom[npc] = same && InRoom(npc);
            }
            restorePending = same && beavers.Any(InRoom);
            Plugin.Log.LogInfo($"beavers: map {map} set up, {Beavers.entities.Count} beavers; restore {restorePending}");
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"beavers: setup: {ex}");
        }
    }

    /// <summary>A cell's middle, at the depth the beaver is drawn at. The game's conversion takes a layer
    /// number for z and gives back 0 for any position: the bottom layer, behind the floor's picture.</summary>
    internal static Vector3 World(FieldController fc, (int X, int Y) cell, FieldEntity e)
    {
        Vector3 at = fc.ConvertCellPositionToWorldPosition(new Vector3(cell.X, cell.Y, 0));
        at.z = e.transform.position.z;
        return at;
    }

    /// <summary>The cell the beaver is on; the game's conversion gives whole cells.</summary>
    internal static (int X, int Y) Cell(FieldController fc, FieldEntity e)
    {
        Vector3 c = fc.ConvertWorldPositionToCellPosition(e.transform.position);
        return ((int)c.x, (int)c.y);
    }

    /// <summary>Where the beaver stands in cells, between two of them while it moves.</summary>
    private static (float X, float Y) At(FieldController fc, FieldEntity e)
    {
        var (x, y) = Cell(fc, e);
        Vector3 middle = World(fc, (x, y), e), at = e.transform.position;
        return (x + (at.x - middle.x) / CellSize, y - (at.y - middle.y) / CellSize);
    }

    private static FieldNonPlayerAreaMoveController? AreaController(FieldController fc, FieldEntity e)
    {
        FieldNonPlayer? npc = e.TryCast<FieldNonPlayer>();
        return npc == null ? null : fc.nonPlayerControllerManager?.GetTargetController(npc)?.TryCast<FieldNonPlayerAreaMoveController>();
    }

    /// <summary>The beaver wanders in its room (side) or, side -1, in its own area in the open again.</summary>
    private static void GiveArea(FieldController fc, int npc, FieldEntity e, int side)
    {
        FieldNonPlayerAreaMoveController? c = AreaController(fc, e);
        if (c == null)
        {
            return;
        }
        if (!openAreas.ContainsKey(npc))
        {
            openAreas[npc] = c.moveArea;
        }
        Rect area = side < 0 ? openAreas[npc] : fc.nonPlayerControllerManager.GetPropertyMapArea(roomAreas[side]).MoveArea;
        // the controller's box only: the sprite's own area (SetMovementArea) is the world map's edge, and a move
        // to a cell outside it goes a whole area's width or height the other way
        c.moveArea = area;
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now || DataStorage.Instance == null || rooms == null || (UserDataManager.Instance()?.CurrentMapId ?? -1) != map)
        {
            return;
        }
        try
        {
            FieldController? fc = __instance?.fieldController;
            if (fc == null)
            {
                return;
            }
            if (restorePending && fc.nonPlayerControllerManager != null)
            {
                Restore(fc);
            }
            if (walking != null)
            {
                StepWalk(fc, walking);
            }
            else if (Flag(walkFlag) != 0)
            {
                StartWalk(fc);
            }
            if (UnityEngine.Time.frameCount % TickFrames == 0 && Flag(rolledFlag) != 0)
            {
                Match();
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"beavers: tick: {e}");
            Walk? w = walking;
            walking = null;
            SetFlag(walkFlag, 0); // never leave the script waiting
            Abandon(__instance, w);
        }
    }

    /// <summary>A save loaded on the floor: each beaver held in a room stands in it and wanders there.</summary>
    private static void Restore(FieldController fc)
    {
        restorePending = false;
        var held = beavers.Where(InRoom).ToDictionary(n => n, SideOfFlags);
        foreach (var (npc, cell) in rooms!.Restored(held))
        {
            if (entities.TryGetValue(npc, out FieldEntity? e) && e != null)
            {
                e.transform.position = World(fc, cell, e);
                GiveArea(fc, npc, e, held[npc]);
            }
        }
        Plugin.Log.LogInfo($"beavers: {held.Count} beavers back in their rooms");
    }

    /// <summary>The script set the cue: the beaver whose room flag changed walks 0x81's path.</summary>
    private static void StartWalk(FieldController fc)
    {
        int npc = beavers.FirstOrDefault(n => seenInRoom.GetValueOrDefault(n) != InRoom(n), -1);
        if (npc < 0 || !entities.TryGetValue(npc, out FieldEntity? e) || e == null)
        {
            Plugin.Log.LogError("beavers: walk cue with no beaver to walk");
            SetFlag(walkFlag, 0);
            return;
        }
        bool into = InRoom(npc);
        seenInRoom[npc] = into;
        var (x, y) = Cell(fc, e);
        int mode = into ? SideOfFlags(npc) : BeaverRooms.Out;
        int n = into ? beavers.Count(o => o != npc && InRoom(o) && SideOfFlags(o) == mode) : 0;
        List<(int X, int Y)> path = rooms!.Path((x, y), mode, n);
        e.ClearAutoMove(true); // its own wandering step, which can leave it between two cells: onto its cell first
        walking = new Walk
        {
            Npc = npc, Entity = e, End = path[^1], Side = into ? mode : -1, Mode = mode,
            Corners = new Queue<(int X, int Y)>(path.Prepend((x, y))),
            Began = Time.realtimeSinceStartup, Collides = e.IsOnCollision,
        };
        e.IsOnCollision = false; // with it on, the game refuses a move to a cell another sprite stands on
        Move(fc, walking);
        Plugin.Log.LogInfo($"beavers: beaver {npc} walks from {x},{y} to {path[^1].X},{path[^1].Y} (mode {mode})");
    }

    /// <summary>The standing beaver sets off for the next corner; false: it stands at the path's end.</summary>
    private static bool Move(FieldController fc, Walk w)
    {
        if (BeaverRooms.NextMove(At(fc, w.Entity), w.Corners) is not var (to, seconds))
        {
            return false;
        }
        w.Moves++;
        w.Entity.MoveTo(World(fc, to, w.Entity),
            new Il2CppSystem.Nullable<FieldEntityConstants.FieldSpriteSpeedID>(FieldEntityConstants.FieldSpriteSpeedID.Quadruple),
            "", false, new Il2CppSystem.Nullable<Vector2>(), seconds);
        return true;
    }

    private static void StepWalk(FieldController fc, Walk w)
    {
        w.Frames++;
        bool there = !w.Entity.IsMoving && !Move(fc, w);
        bool unseen = w.Frames > 1 && !Visible(w.Entity);
        if (!there && !unseen && Time.realtimeSinceStartup - w.Began < WalkSecondsMost)
        {
            return;
        }
        Finish(fc, w); // off the camera it is put at the path's end, as 0x81 does
        walking = null;
        SetFlag(walkFlag, 0);
        Plugin.Log.LogInfo($"beavers: beaver {w.Npc} at {w.End.X},{w.End.Y} ({(there ? "walked" : unseen ? "off the camera" : "timed out")}, {w.Frames} frames, {w.Moves} moves)");
    }

    /// <summary>The walk is over: the beaver stands at its end, solid again, and wanders in its new area.</summary>
    private static void Finish(FieldController fc, Walk w)
    {
        w.Entity.ClearAutoMove(true);
        w.Entity.IsOnCollision = w.Collides;
        w.Entity.transform.position = World(fc, w.End, w.Entity);
        GiveArea(fc, w.Npc, w.Entity, w.Side);
    }

    /// <summary>A walk that failed: its beaver is put at the walk's end, if it can be.</summary>
    private static void Abandon(FieldMap? field, Walk? w)
    {
        try
        {
            if (w != null && field?.fieldController is { } fc)
            {
                Finish(fc, w);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"beavers: beaver {w!.Npc} could not be put at its walk's end: {e}");
        }
    }

    /// <summary>In the field camera's frame. Not Renderer.isVisible: that is true for any camera, the minimap's too.</summary>
    private static bool Visible(FieldEntity e)
    {
        if (Clouds.View() is not var (cam, w, h))
        {
            return true;
        }
        Vector3 d = e.transform.position - cam.transform.position;
        return BeaverRooms.InFrame(d.x, d.y, w, h, CellSize);
    }

    private static void Match()
    {
        int right = 0, left = 0;
        foreach (int n in beavers)
        {
            if (!InRoom(n))
            {
                continue; // out in the open
            }
            if (SideOfFlags(n) == BeaverRooms.Right)
            {
                right++;
            }
            else
            {
                left++;
            }
        }
        bool match = right == Var(rightVar) - 1 && left == Var(leftVar) - 1;
        SetFlag(matchFlag, match ? 1 : 0);
    }

    /// <summary>The sage's two lines with R and L written in. Whatever the state, no placeholder reaches the
    /// screen: either count missing rolls both, and if anything fails the "%d" lines are taken
    /// out of the line.</summary>
    private static void TextPrefix(MessageManager __instance, string key)
    {
        if (key == null || (key != askKey && key != againKey))
        {
            return;
        }
        Il2CppSystem.Collections.Generic.Dictionary<string, string>? text = null;
        try
        {
            text = __instance.GetMessageDictionary();
            if (Flag(rolledFlag) == 0 || Var(rightVar) == 0 || Var(leftVar) == 0)
            {
                // R and L, rolled when he first names them after a fresh load (Dawn of Souls: on the load)
                SetFlag(rolledFlag, 1);
                ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioVariable, rightVar, random.Next(most) + 2);
                ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioVariable, leftVar, random.Next(most) + 2);
            }
            string template = text[key == askKey ? askTemplate : againTemplate];
            text[key] = TrialText.Numbers(template, Var(rightVar) - 1, Var(leftVar) - 1);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"beavers: text: {e}");
            try
            {
                if (text != null && text.ContainsKey(key))
                {
                    text[key] = TrialText.WithoutPlaceholders(text[key]);
                }
            }
            catch (Exception e2)
            {
                Plugin.Log.LogError($"beavers: text fallback: {e2}");
            }
        }
    }
}
