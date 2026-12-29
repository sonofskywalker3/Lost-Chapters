using System;
using System.Collections.Generic;
using HarmonyLib;
using Last.Data.PictureBooks;
using Last.Management;
using SoulOfChaos.Core;
using Entries = Il2CppSystem.Collections.Generic.List<Last.Data.PictureBooks.PictureBookData>;

namespace SoulOfChaos;

/// <summary>
/// The game's achievements for kinds of monsters met (12, 64, 128) count the game's monsters only, not the mod's.
/// <c>AchievementManager.UpdatePictureBook</c> (FF1 PR 1.2.1.0, decompiled) counts the met entries of
/// <c>PictureBookClient.GetPictureBooks</c>, which has the mod's too; while it runs, that list comes without them.
/// The bestiary asks for the same list at other times and gets all of it. Progress never goes down
/// (<c>AchievementManager.SetProgress</c> keeps the highest), so nothing reached before is lost.
/// No other achievement needs a hook: those for
/// chests and places read table rows the mod does not add or marks as not counted.
/// </summary>
internal static class Achievements
{
    private static bool counting;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(PictureBookClient), nameof(PictureBookClient.GetPictureBooks)),
            postfix: new HarmonyMethod(typeof(Achievements), nameof(EntriesPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(AchievementManager), "UpdatePictureBook"),
            prefix: new HarmonyMethod(typeof(Achievements), nameof(CountPrefix)),
            finalizer: new HarmonyMethod(typeof(Achievements), nameof(CountFinalizer))
        );
    }

    private static void CountPrefix() => counting = true;

    private static void CountFinalizer() => counting = false;

    private static void EntriesPostfix(ref Entries __result)
    {
        if (!counting || __result == null)
        {
            return;
        }
        try
        {
            var kept = new Entries(); // never the game's own list
            foreach (PictureBookData entry in __result)
            {
                if (!OwnRows.IsOwnEntry(RowIds(entry)))
                {
                    kept.Add(entry);
                }
            }
            __result = kept;
        }
        catch (Exception e)
        {
            // none counted this time: progress stays where it is, and one given wrongly could not be taken back
            __result = new Entries();
            Plugin.Log.LogError($"achievements: kinds met not counted: {e}");
        }
    }

    private static List<int> RowIds(PictureBookData? entry)
    {
        var ids = new List<int>();
        if (entry?.PictureBooks != null)
        {
            foreach (var row in entry.PictureBooks)
            {
                ids.Add(row.Id);
            }
        }
        return ids;
    }
}
