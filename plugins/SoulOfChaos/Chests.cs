using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using SoulOfChaos.Core;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// A chest position a visit does not roll shows no chest, as on Dawn of Souls. FF1 PR draws a chest
/// in the map's tiles; its region (the TileAnimRegion the chest links to) animates the chest's cell
/// closed -> opened, holding one MapTileUVData per animated layer. The builder recorded the tiles
/// under each chest (visits.json <c>chest_floors</c>); here that region gets frames of those tiles and
/// its last frame is shown, so the cell is drawn as floor, and the chest entity is switched off, so
/// nothing blocks or answers there. A town-tiled floor has no chest art (its chests are undrawn
/// treasure spots): there only the entity is switched off.
///
/// When: a postfix on <c>FieldController.EntitiesSetup</c>, where FF1 PR 1.2.1.0 itself opens the
/// chests whose flag is set, forces their regions' last frame and has the map's renderers reflect
/// it (read in its code), so this runs after the game's own drawing on every map setup (arrival,
/// reload, a loaded save).
///
/// The frame list is new for that region: FF1 PR shares one list among all regions of the same
/// tile, and editing it redrew every chest on the map (seen 2026-11-29, FF1 PR 1.2.1.0, harness
/// <c>tileanim</c>). Changing tiles at run time through their per-cell data is also what
/// ff6pr-t-edition's TedTiles does in FF6 PR (no licence: learned from, no code taken).
/// </summary>
internal static class Chests
{
    // What this plugin changed, to put back: FF1 PR keeps a map's entities and their frame data
    // when the map is set up again (seen 2026-11-29: a reload under another visit still showed the
    // earlier visit's empty slot; it also caches the maps of an area), so each setup first undoes
    // what was changed. One record per chest, holding the objects themselves (no address can be
    // reused while recorded); it goes when its change is undone or the game destroys the chest.
    private sealed class Changed
    {
        internal FieldTresureBox Box = null!;
        internal readonly List<(MapTileUVData Cell, Il2CppReferenceArray<TileMapTileAnimData> Frames)> Frames = new();
    }

    private static readonly Dictionary<IntPtr, Changed> changed = new();

    // FF1 PR's icon over a chest that can be opened; FieldTresureBox.UpdateEntity swaps this one, and no
    // other, for the opened chest's (8) once the flag is set
    private const int ShutChestIcon = 5;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Chests), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EventProcedure), nameof(EventProcedure.EventOpenTresureBox)),
            prefix: new HarmonyMethod(typeof(Chests), nameof(OpenPrefix))
        );
        Plugin.Log.LogInfo("chests: positions a visit does not roll show no chest");
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            if (entities == null)
            {
                return;
            }
            var (regions, boxes) = Split(entities);
            Restore(regions, boxes);
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            Close(regions, boxes, here);
            EventChests(regions, boxes, here);
            VisitState? visit = Visits.Current();
            DungeonData? d = visit == null ? null : Visits.Dungeon(visit.Dungeon);
            if (d == null)
            {
                return;
            }
            Dictionary<int, IReadOnlyList<int>> empty = VisitLogic.EmptySlots(d, VisitLogic.Floors(d, visit!.Seed), here);
            if (empty.Count > 0)
            {
                Hide(regions, boxes, empty, here);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"chests: {e}");
        }
    }

    /// <summary>A chest opened in an earlier visit and filled again by this one is shut. FF1 PR 1.2.1.0 only
    /// ever opens a chest at set-up, by its flag (<c>FieldController.EntitiesSetup</c>); its own are never
    /// filled again, and a map it kept still has the chest open, with the opened chest's icon.</summary>
    private static void Close(Dictionary<int, FieldTileAnimRegionEntity> regions, List<FieldTresureBox> boxes, int here)
    {
        if (Visits.DungeonOf(here) < 0)
        {
            return;
        }
        int shut = 0;
        foreach (FieldTresureBox box in boxes)
        {
            PropertyTresureBox? prop = box.tresureBoxProperty;
            if (prop == null || !box.isOpen || DataStorage.Instance.Get(DataStorage.Category.kTreasureFlag1, prop.FlagId) != 0)
            {
                continue;
            }
            box.isOpen = false;
            if (box.isOffIcon)
            {
                box.isOffIcon = false;
                box.ChangeIconType(ShutChestIcon);
            }
            if (regions.TryGetValue(prop.LinkObjectId, out FieldTileAnimRegionEntity? region) && region.animationUVDatas != null)
            {
                foreach (MapTileUVData cell in region.animationUVDatas)
                {
                    cell?.Reset();
                }
            }
            shut++;
        }
        if (shut > 0)
        {
            foreach (BaseMapRenderer r in Object.FindObjectsOfType<BaseMapRenderer>())
            {
                r.ReflectUvDatas();
            }
            Plugin.Log.LogInfo($"chests: map {here}: {shut} chests opened in an earlier visit are shut again");
        }
    }

    /// <summary>A chest that runs an event (Seahold's, where Gilgamesh hides) stands in one task stage
    /// only, as on Dawn of Souls; it follows the map alone, so a save from the fixed order has it too.</summary>
    private static void EventChests(Dictionary<int, FieldTileAnimRegionEntity> regions, List<FieldTresureBox> boxes, int here)
    {
        DungeonData? d = Visits.Dungeon(Visits.DungeonOf(here));
        if (d?.EventChests?.Any(c => c.Map == here) != true)
        {
            return;
        }
        foreach (FieldTresureBox box in boxes.Where(b => d.EventChests.Any(c => c.Flag == b.tresureBoxProperty?.FlagId)))
        {
            Silence(box);
        }
        Dictionary<int, IReadOnlyList<int>> absent = VisitLogic.AbsentEventChests(d, here, Visits.Stage(here));
        if (absent.Count > 0)
        {
            Hide(regions, boxes, absent, here);
        }
    }

    /// <summary>The event opens its chest once it is over, with the chest's flag set just before.</summary>
    private static void OpenPrefix(FieldTresureBox tresureBoxEntity)
    {
        try
        {
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            int flag = tresureBoxEntity?.tresureBoxProperty?.FlagId ?? -1;
            if (Visits.Dungeon(Visits.DungeonOf(here))?.EventChests?.Any(c => c.Map == here && c.Flag == flag) == true)
            {
                Silence(tresureBoxEntity!);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"chests: event chest: {e}");
        }
    }

    /// <summary>An event's chest answers nothing once its flag is set, as on Dawn of Souls: FF1 PR's own rule
    /// for a hidden item, which shows no talk icon (<c>FieldTresureBox.NearTarget</c>) and refuses the action
    /// (<c>get_CanAction</c>). Before that it must not be one: the action button only reaches an object whose
    /// icon is shown (<c>FieldPlayerKeyController.OnKeyDown</c>, FF1 PR 1.2.1.0).</summary>
    private static void Silence(FieldTresureBox box)
    {
        bool open = DataStorage.Instance.Get(DataStorage.Category.kTreasureFlag1, box.tresureBoxProperty.FlagId) != 0;
        box.isHiddenItem = open;
        if (open)
        {
            box.InteractiveIcon?.Hide(); // one already shown would stay: a hidden item's is left alone from here on
        }
        Plugin.Log.LogInfo($"chests: event chest {box.tresureBoxProperty.FlagId} {(open ? "is open and silent" : "is shut")}");
    }

    private static (Dictionary<int, FieldTileAnimRegionEntity> Regions, List<FieldTresureBox> Boxes) Split(
        Il2CppReferenceArray<FieldEntity> entities)
    {
        var regions = new Dictionary<int, FieldTileAnimRegionEntity>();
        var boxes = new List<FieldTresureBox>();
        foreach (FieldEntity e in entities)
        {
            if (e == null)
            {
                continue;
            }
            FieldTileAnimRegionEntity? region = e.TryCast<FieldTileAnimRegionEntity>();
            if (region?.Property != null)
            {
                regions[region.Property.ObjectId] = region;
            }
            FieldTresureBox? box = e.TryCast<FieldTresureBox>();
            if (box != null)
            {
                boxes.Add(box);
            }
        }
        return (regions, boxes);
    }

    private static void Hide(
        Dictionary<int, FieldTileAnimRegionEntity> regions,
        List<FieldTresureBox> boxes,
        Dictionary<int, IReadOnlyList<int>> empty,
        int map)
    {
        int gone = 0, redrawn = 0;
        foreach (FieldTresureBox box in boxes)
        {
            PropertyTresureBox? prop = box.tresureBoxProperty;
            if (prop == null || !empty.TryGetValue(prop.FlagId, out IReadOnlyList<int>? floor))
            {
                continue;
            }
            var record = new Changed { Box = box };
            if (floor.Count > 0)
            {
                if (regions.TryGetValue(prop.LinkObjectId, out FieldTileAnimRegionEntity? region) && ShowFloor(region, floor, record))
                {
                    redrawn++;
                }
                else
                {
                    Plugin.Log.LogWarning($"chests: map {map} flag {prop.FlagId}: region {prop.LinkObjectId} not redrawn (expected {floor.Count} animated cells)");
                }
            }
            box.gameObject.SetActive(false);
            changed[box.Pointer] = record;
            gone++;
        }
        if (redrawn > 0)
        {
            foreach (BaseMapRenderer r in Object.FindObjectsOfType<BaseMapRenderer>())
            {
                r.ReflectUvDatas();
            }
        }
        Plugin.Log.LogInfo($"chests: map {map}: {gone} of {empty.Count} chests not there this visit ({redrawn} redrawn as floor)");
    }

    /// <summary>The chests among <paramref name="boxes"/> that an earlier setup changed, put back as
    /// the game draws them: an opened chest at its region's last frame, a closed one at its first.
    /// Records of chests the game has destroyed are dropped.</summary>
    private static void Restore(Dictionary<int, FieldTileAnimRegionEntity> regions, List<FieldTresureBox> boxes)
    {
        if (changed.Count == 0)
        {
            return;
        }
        foreach (IntPtr key in changed.Where(kv => kv.Value.Box == null).Select(kv => kv.Key).ToList())
        {
            changed.Remove(key);
        }
        int restored = 0;
        foreach (FieldTresureBox box in boxes)
        {
            if (!changed.Remove(box.Pointer, out Changed? record))
            {
                continue;
            }
            box.gameObject.SetActive(true);
            restored++;
            foreach (var (cell, frames) in record.Frames)
            {
                cell.tileAnimDatas = frames;
                cell.Reset();
            }
            PropertyTresureBox? prop = box.tresureBoxProperty;
            if (record.Frames.Count > 0 && prop != null && regions.TryGetValue(prop.LinkObjectId, out FieldTileAnimRegionEntity? region)
                && DataStorage.Instance.Get(DataStorage.Category.kTreasureFlag1, prop.FlagId) != 0)
            {
                region.ForceUpdateAnimationLastFrame();
            }
        }
        if (restored > 0)
        {
            Plugin.Log.LogInfo($"chests: {restored} chests of an earlier visit put back");
        }
    }

    /// <summary>The region's cells drawn as <paramref name="floor"/> (one gid per animated cell, in the
    /// region's order), each with a frame list of its own; the original lists go in
    /// <paramref name="record"/>. False (nothing changed) when the region does not hold exactly that
    /// many animated cells.</summary>
    private static bool ShowFloor(FieldTileAnimRegionEntity region, IReadOnlyList<int> floor, Changed record)
    {
        var datas = region.animationUVDatas;
        if (datas == null || datas.Length != floor.Count)
        {
            return false;
        }
        for (int i = 0; i < datas.Length; i++)
        {
            if (datas[i]?.tileAnimDatas == null || datas[i].tileAnimDatas.Length == 0)
            {
                return false;
            }
        }
        for (int i = 0; i < datas.Length; i++)
        {
            var frames = datas[i].tileAnimDatas;
            record.Frames.Add((datas[i], frames));
            var own = new Il2CppReferenceArray<TileMapTileAnimData>(frames.Length);
            for (int f = 0; f < own.Length; f++)
            {
                own[f] = new TileMapTileAnimData { duration = frames[f].duration, tileid = floor[i] };
            }
            datas[i].tileAnimDatas = own;
        }
        region.ForceUpdateAnimationLastFrame();
        return true;
    }
}
