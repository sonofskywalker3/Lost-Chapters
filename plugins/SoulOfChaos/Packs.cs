using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Management;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Other mods' pictures of the restored monsters, as they come: one made when the shadow was still drawn into the
/// monster gets none of the mod's own under it, and a Phantom Train as wide as Dawn of Souls' stands a column further
/// left (Core/PackPictures.cs). A big boss stands on the ground in it, with the hand at it (Core/PackStands.cs). A monsters' table a pack brought along has its groups put right (Core/PackGroups.cs).
/// Decided here and not by the installer: a pack may be put in before or after it, in a
/// folder of its own that the installer never touches. No file of a pack is changed.
/// </summary>
internal static class Packs
{
    private static string modFolder = "";
    private const string Monsters = "monster", Parties = "monster_party";
    private static IDictionary? files; // Magicite's: address -> the file it takes
    private static FoldersOnce? folders;
    private static PropertyInfo? tables; // Magicite's: a table's name -> the rows of all mods

    /// <param name="finder">Magicite's look for the files of all mods, which fills <paramref name="chosen"/>.</param>
    internal static void Install(Harmony harmony, string mod, MethodInfo finder, IDictionary chosen)
    {
        modFolder = mod;
        files = chosen;
        folders = new FoldersOnce(asked => PackPictures.WithEdge(asked, mod));
        tables = finder.DeclaringType?.GetProperty("PartialAssets", BindingFlags.Public | BindingFlags.Static);
        harmony.Patch(finder, prefix: new HarmonyMethod(typeof(Packs), nameof(Filling)), postfix: new HarmonyMethod(typeof(Packs), nameof(FilesChosen)));
    }

    private static void Filling() => folders?.Forget();

    private static void FilesChosen()
    {
        try
        {
            PackPictures.Found found = PackPictures.Shadows(modFolder, address => files![address] as string);
            foreach (var (address, file) in found.Empty)
            {
                files![address] = file;
            }
            if (found.Replaced > 0)
            {
                Report.Say("pictures", () => $"pictures: {found.Replaced} monsters have another mod's, {found.Empty.Count} of them without a shadow picture");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"other mods' pictures could not be looked at; the shadows stay as they are: {e}");
        }
        try
        {
            if (Table(Monsters) is { } table && PackGroups.PutRight(modFolder, table.Header, table.Rows) is > 0 and int monsters)
            {
                Report.Say("groups", () => $"monster.csv is another build's: the weaknesses and ailments of {monsters} monsters are this build's again");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"the monsters' table could not be looked at; it stays as it is: {e}");
        }
        try
        {
            PackStands.Done done = PackStands.PutRight(modFolder, address => files![address] as string, Read, Table(Monsters), Table(Parties));
            foreach (PackStands.Stand stand in done.Hands ? done.Stands : Array.Empty<PackStands.Stand>())
            {
                Hands.Moved(stand.Monster, stand.X, stand.Y);
            }
            if (done.Stands.Count > 0)
            {
                Report.Say("stands", () => $"pictures: {done.Stands.Count} big bosses have another mod's; {(done.Places ? "set on the ground" : "their places are another's own")}, "
                    + $"{(done.Hands ? "the hand put at them" : "the hand's places are another's own")}: "
                    + string.Join("; ", done.Stands.Select(s => $"{s.Monster} {s.Down} lower, hand {s.X},{s.Y}")));
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"the big bosses' pictures could not be looked at; they stand as they did: {e}");
        }
        try
        {
            SayOrder();
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"the files loaded before could not be looked at: {e}");
        }
    }

    /// <summary>A table as Magicite has merged it from all mods; none when no mod has one.</summary>
    private static MergedTable? Table(string name)
    {
        object? table = tables?.GetValue(null) is IDictionary all && all.Contains(name) ? all[name] : null;
        return table != null && AccessTools.Field(table.GetType(), "entries")?.GetValue(table) is IDictionary rows
            && AccessTools.Field(table.GetType(), "key")?.GetValue(table) is string header
            ? new MergedTable(header, rows)
            : null;
    }

    /// <summary>What is decided here counts for every file the game asks for later. Magicite itself loads at once, and
    /// before this, a file the game already had; there is none of these so early, and the log says so.</summary>
    private static void SayOrder()
    {
        var had = ResourceManager.Instance?.completeAssetDic;
        if (had == null)
        {
            return;
        }
        string[] early = files!.Keys.Cast<string>()
            .Where(a => (a.EndsWith("/" + Monsters) || a.EndsWith("/" + Parties) || a.Contains("/Battle/Monster/")) && had.ContainsKey(a)).ToArray();
        Report.Say("order", () => $"pictures: {early.Length} of the monsters' files were loaded before they were looked at {string.Join(", ", early.Take(5))}");
    }

    private static Alpha? Read(string picture)
    {
        var made = new Texture2D(2, 2, TextureFormat.RGBA32, false);
        try
        {
            if (!ImageConversion.LoadImage(made, new Il2CppStructArray<byte>(File.ReadAllBytes(picture))))
            {
                return null;
            }
            int width = made.width, height = made.height;
            Color32[] pixels = made.GetPixels32();
            var alpha = new byte[width * height];
            for (int y = 0; y < height; y++)
            {
                for (int x = 0; x < width; x++)
                {
                    alpha[y * width + x] = pixels[(height - 1 - y) * width + x].a; // Unity's first row is the lowest
                }
            }
            return new Alpha(width, height, alpha);
        }
        finally
        {
            UnityEngine.Object.DestroyImmediate(made); // at once: a pack's pictures may be large, and up to 17 are read
        }
    }

    /// <summary>Magicite's folders as they are to be, whatever goes wrong here: it has to find the files.</summary>
    internal static string[] Folders(string[] asked)
    {
        if (folders == null)
        {
            return asked;
        }
        try
        {
            string[] all = folders.For(asked, out bool looked);
            if (looked && all.Length > asked.Length)
            {
                Report.Say("edge", () => "pictures: the Phantom Train is as wide as Dawn of Souls' and stands one column further left");
            }
            return all;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"the picture at the screen's edge could not be looked at; it stays where it is: {e}");
            return asked;
        }
    }
}
