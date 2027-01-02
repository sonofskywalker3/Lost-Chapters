using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using Last.Management;
using SoulOfChaos.Core;
using MagiciteFiles = Il2CppSystem.Collections.Generic.Dictionary<string, Il2CppSystem.Collections.Generic.Dictionary<string, string>>;

namespace SoulOfChaos;

/// <summary>
/// The plugin part of the Soul of Chaos mod for FF1 Pixel Remaster. Its maps are new assets, which
/// the game's Addressables catalog does not have: FF1 1.2.1.0 records such an address in
/// ResourceManager.completeAssetDic with no asset, and Magicite's postfix on CheckCompleteAsset then
/// throws on it, so the map never finishes loading. Just before Magicite's postfix, this drops an
/// empty entry for one of this mod's own files (named in its lists: maps, monster AI scripts,
/// monster images) and Magicite loads the file as a new asset. An entry the game filled (a file the
/// mod replaces) is never empty, so it is left alone. The lists of the mod's files reach Magicite through
/// this plugin too, and it looks for the files themselves only where this plugin sends it, so that without
/// it the game stays as it was (Core/PluginKeys.cs, Core/ModFolder.cs).
/// </summary>
[BepInPlugin(Guid, "Soul of Chaos", "0.1.6")]
// not a hard one: without Magicite the player is told what is missing, which needs this plugin loaded
[BepInDependency(MagiciteGuid, BepInDependency.DependencyFlags.SoftDependency)]
public sealed class Plugin : BasePlugin
{
    public const string Guid = "sonofskywalker3.ffpr.soulofchaos";
    public const string MagiciteGuid = "silvris.magicite";

    internal static ManualLogSource Log = null!;
    // the kinds of new asset the mod adds
    private static readonly string[] NewAssetExtensions = { ".json", ".png", ".atlas" };

    private static IDictionary? magiciteFiles;
    private static PropertyInfo? magiciteLists;
    private static Dictionary<string, List<KeyValuePair<string, string>>> ownKeys = new();
    private static HashSet<string> ownMaps = new(StringComparer.Ordinal);
    private static bool handedOver;
    private static int cleared;

    private const string InstallAgain = "install it again";
    private const int NamedFiles = 10; // of the missing ones, in the log

    private const string LoadingPart = "loading", WarningPart = "mod saves warning";

    private static string failPart = ""; // the test switch
    private static readonly List<Harmony> gameParts = new(); // what is taken out again when the files stay out

    public override void Load()
    {
        Log = base.Log;
        string? version = typeof(Plugin).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        Report.Begin(version ?? "");
        failPart = Config.Bind("Testing", "FailPart", "",
            "Test only: the name of a part that is to fail as if the game lacked what it hooks into. Leave empty.").Value;
        bool band = false;
        try
        {
            band = LoadMod();
        }
        catch (Exception e)
        {
            Log.LogError($"loading: {e}");
            Report.NotLoaded($"loading failed ({e.GetType().Name}: {e.Message})");
        }
        Part("failure message", harmony => ReportPlay.InstallMessage(harmony, band), matters: false);
        Part("log of places", ReportPlay.InstallPlaces, matters: false);
        Part("log of events", ReportPlay.InstallEvents, matters: false);
        Part("log of talks", ReportPlay.InstallTalks, matters: false);
        Part("log of battles", ReportPlay.InstallBattles, matters: false);
        Report.Say("fit", LeaveOutUnfit);
        Report.End();
    }

    /// <summary>
    /// Takes out each hook that cannot run in this copy of the game (<see cref="GameFit"/>), so that it does not fail
    /// inside the game's own calls, and says in one line what the game lacks. A method that is no hook stays: what
    /// calls it says so when it does.
    /// </summary>
    private static string? LeaveOutUnfit()
    {
        Dictionary<MethodBase, string> unfit = GameFit.Unfit(AccessTools.GetTypesFromAssembly(typeof(Plugin).Assembly));
        if (unfit.Count == 0)
        {
            return null;
        }
        foreach (MethodBase original in Harmony.GetAllPatchedMethods().ToList())
        {
            Patches info = Harmony.GetPatchInfo(original);
            List<Patch> hooks = info.Prefixes.Concat(info.Postfixes).Concat(info.Finalizers).ToList();
            // a class's hooks on one method belong together: what its prefix changes, its finalizer puts back
            HashSet<Type?> broken = hooks.Where(h => unfit.ContainsKey(h.PatchMethod)).Select(h => h.PatchMethod.DeclaringType).ToHashSet();
            foreach (Patch hook in hooks.Where(h => broken.Contains(h.PatchMethod.DeclaringType)))
            {
                new Harmony(hook.owner).Unpatch(original, hook.PatchMethod);
                Report.Result.Failed($"{hook.PatchMethod.DeclaringType?.Name}.{hook.PatchMethod.Name}", true);
            }
        }
        return "this copy of the game lacks what these use, so they are left out: "
            + string.Join("; ", unfit.Select(u => $"{u.Key.DeclaringType?.Name}.{u.Key.Name} ({u.Value})"));
    }

    /// <summary>Hooks the mod into the game; false when the message band's hooks are not in.</summary>
    private bool LoadMod()
    {
        Type? creator = AccessTools.TypeByName("Magicite.ResourceCreator");
        magiciteFiles = creator?.GetProperty("OurFilePaths", BindingFlags.Public | BindingFlags.Static)?.GetValue(null) as IDictionary;
        magiciteLists = creator?.GetProperty("OurFiles", BindingFlags.Public | BindingFlags.Static);
        MethodInfo? lister = AccessTools.Method(creator, "GenOurFiles");
        MethodInfo? finder = AccessTools.Method(creator, "FillOurFiles");
        if (magiciteFiles == null || magiciteLists == null || lister == null || finder == null)
        {
            Report.NotLoaded(creator == null ? "Magicite is not installed, or did not load" : "Magicite's file table not found: another version of Magicite");
            return false;
        }
        string? mod = ModDataFolder();
        if (mod == null)
        {
            Report.NotLoaded($"no {ModFolder.Mod}/{ModFolder.Files} folder in Magicite's folder", InstallAgain);
            return false;
        }
        ownKeys = PluginKeys.Read(mod);
        var (listed, missing) = PluginKeys.Files(mod);
        if (missing.Count == 0)
        {
            // the lists of another build may name what this one lacks
            missing = PluginKeys.Missing(mod, ownKeys);
        }
        Report.Say("files", () => $"files: {listed} listed, {listed - missing.Count} found, {ownKeys.Count} groups"
            + (missing.Count > 0 ? $"; missing: {string.Join(", ", missing.Take(NamedFiles))}" : ""));
        if (missing.Count > 0)
        {
            // a map list that names a picture nobody can load would stop the game's own maps too
            Report.NotLoaded($"{missing.Count} of the mod's files are missing (first: {missing[0]})", InstallAgain);
            return false;
        }
        ownMaps = OwnMapAssets(mod);
        if (ownMaps.Count == 0)
        {
            Report.NotLoaded($"no {PluginKeys.Folder} lists in the mod's folder", InstallAgain);
            return false;
        }
        // told by the bundles, before anything is hooked in; AddOwnFiles asks the game itself
        if (!TextFits(group => TextGroups.HasBundle(BundleFolder(), group)))
        {
            return false;
        }
        // before the loading, which asks it for the folders
        Part("other mods' pictures", harmony => Packs.Install(harmony, mod, finder, magiciteFiles));
        if (!Part(LoadingPart, harmony => InstallLoading(harmony, lister, finder)))
        {
            Report.NotLoaded("the game or Magicite could not be made to load the mod's files");
            return false;
        }
        Log.LogInfo($"ready: {ownMaps.Count} of the mod's assets may load through Magicite");
        return InstallParts(mod);
    }

    private static string BundleFolder() => Path.Combine(Report.DataFolder() ?? "", "StreamingAssets", "aa", "StandaloneWindows64");

    /// <summary>Whether the mod's text is for this copy of the game; said in the log, and refused, when it is not.</summary>
    private static bool TextFits(Func<string, bool> inGame)
    {
        TextGroups.Verdict text = TextGroups.Judge(inGame, ownKeys.Keys);
        Report.Say("text group", () => text.Line);
        if (!text.Fits)
        {
            Report.NotLoaded("the mod's files were built from another copy of the game (Steam or Xbox app)", InstallAgain);
        }
        return text.Fits;
    }

    private static void InstallLoading(Harmony harmony, MethodInfo lister, MethodInfo finder)
    {
        foreach (string method in new[] { nameof(ResourceManager.CheckCompleteAsset), nameof(ResourceManager.IsLoadAssetCompleted) })
        {
            harmony.Patch(
                AccessTools.Method(typeof(ResourceManager), method, new[] { typeof(string) }),
                postfix: new HarmonyMethod(typeof(Plugin), nameof(DropEmptyEntry)) { before = new[] { MagiciteGuid }, priority = Priority.First }
            );
        }
        harmony.Patch(finder, transpiler: new HarmonyMethod(typeof(Plugin), nameof(LookInOwnFolder)));
        // last of the loading hooks: when one above cannot hook in, the mod's files stay out of the game
        harmony.Patch(lister, postfix: new HarmonyMethod(typeof(Plugin), nameof(AddOwnFiles)));
    }

    private bool InstallParts(string mod)
    {
        // each part on its own: one that cannot hook in (a changed game build) leaves the rest
        Part("loading a file", Loading.Install); // the parts below ask it
        Part("wipe-outs", harmony => WipeOut.Install(harmony, mod));
        Part("the dark between a lost battle and the entrance", Curtain.Install, matters: false);
        Part("field menu", harmony => FieldMenu.Install(harmony));
        Part("visits", harmony => Visits.Install(harmony, mod));
        Part("return points", harmony => ReturnPoints.Install(harmony, mod));
        Part("oasis return", harmony => OasisReturn.Install(harmony, mod));
        Part("migration", harmony => Migration.Install(harmony, mod));
        Part("ids", harmony => Ids.Install(harmony, mod));
        Part("shops", harmony => Shops.Install(harmony, mod));
        Part("choices", harmony => Choices.Install(harmony, mod));
        Part("raising", harmony => Raising.Install(harmony));
        Part("battles", harmony => Battles.Install(harmony, mod));
        Part("trial", harmony => Trial.Install(harmony, mod));
        Part("items", harmony => Items.Install(harmony, mod));
        Part(Casts.Name, harmony => Casts.Install(harmony, mod));
        Part("gear", harmony => Gear.Install(harmony, mod));
        Part("gear attacks", harmony => GearAttacks.Install(harmony, mod));
        Part("people", harmony => People.Install(harmony, mod));
        Part("beavers", harmony => Beavers.Install(harmony, mod));
        Part("deals", harmony => Deals.Install(harmony, mod));
        Part("stairs", harmony => Stairs.Install(harmony, mod));
        Part("walkers", harmony => Walkers.Install(harmony, mod));
        Part("reveals", harmony => Reveals.Install(harmony, mod));
        Part("drifts", harmony => Drifts.Install(harmony, mod));
        Part("offsets", harmony => Offsets.Install(harmony, mod));
        Part("loops", harmony => Loops.Install(harmony, mod));
        Part("clouds", harmony => Clouds.Install(harmony, mod));
        Part("vehicles", harmony => Vehicles.Install(harmony, mod));
        Part("minimap", harmony => Minimap.Install(harmony, mod));
        Part("canoe floors", harmony => CanoeFloors.Install(harmony, mod));
        Part("ship doors", harmony => ShipDoors.Install(harmony, mod));
        if (Part("backgrounds", harmony => Backgrounds.Install(harmony, mod)))
        {
            // apart: it hooks into two classes the compiler named, which another build of the game may name differently
            Part("bestiary backgrounds", harmony => BestiaryBackgrounds.Install(harmony));
        }
        Part("hits", harmony => Hits.Install(harmony, mod));
        Part("hands", harmony => Hands.Install(harmony, mod));
        Part("bestiary", harmony => Bestiary.Install(harmony, mod));
        Part("dos battle", harmony => DosBattle.Install(harmony, mod));
        Part("save list", harmony => SaveList.Install(harmony));
        Part("doors", harmony => Doors.Install(harmony));
        Part("chests", harmony => Chests.Install(harmony));
        Part("chest lines", harmony => ChestLines.Install(harmony));
        Part("places on the map", harmony => Places.Install(harmony, mod));
        Part("numbers on the map", harmony => PlaceNumbers.Install(harmony));
        Part("achievements", harmony => Achievements.Install(harmony));
        bool treatAsAbsent = Config.Bind("Testing", "TreatModSavesAsAbsent", false,
            "Test only: show the missing-Mod-Saves warning although Mod Saves is installed. Leave off.").Value;
        return Part(WarningPart, harmony => SaveWarning.Install(harmony, treatAsAbsent));
    }

    private static string? ModDataFolder()
    {
        foreach (string data in Directory.GetDirectories(Paths.GameRootPath, "*_Data"))
        {
            if (ModFolder.FilesIn(Path.Combine(data, "StreamingAssets", "Magicite")) is { } files)
            {
                return files;
            }
        }
        return null;
    }

    /// <summary>Installs a part under a name of its own, so that one that cannot hook in is taken out whole: half
    /// a part could keep something of the player's aside and never give it back. (Taking out goes by the patch method:
    /// two parts may not put the same one into the same place.)</summary>
    private static bool Part(string name, Action<Harmony> install, bool matters = true) => Report.Part(name, () =>
    {
        var harmony = new Harmony($"{Guid}.{name.Replace(' ', '-')}");
        try
        {
            install(harmony);
            if (name == failPart)
            {
                throw new InvalidOperationException("the test switch (Testing/FailPart)");
            }
        }
        catch
        {
            try
            {
                harmony.UnpatchSelf();
            }
            catch (Exception e)
            {
                Log.LogError($"{name}: could not be taken out whole: {e}");
            }
            throw;
        }
        // the log's own parts stay, and the warning's message band, which the failure message uses
        if (matters && name is not (LoadingPart or WarningPart))
        {
            gameParts.Add(harmony);
        }
    }, matters);

    /// <summary>The mod's files stay out of the game after all, so what its parts do to the game goes too.</summary>
    private static void TakeOutParts()
    {
        foreach (Harmony part in gameParts)
        {
            try
            {
                part.UnpatchSelf();
            }
            catch (Exception e)
            {
                Log.LogError($"{part.Id}: could not be taken out: {e}");
            }
        }
        gameParts.Clear();
    }

    /// <summary>This mod's new assets: the addresses its lists name for .json, .png and .atlas files.</summary>
    private static HashSet<string> OwnMapAssets(string mod)
    {
        var found = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (group, entries) in ownKeys)
        {
            foreach (var (_, address) in entries)
            {
                foreach (string ext in NewAssetExtensions)
                {
                    if (File.Exists(Path.Combine(mod, group, address + ext)))
                    {
                        found.Add(address);
                    }
                }
            }
        }
        return found;
    }

    /// <summary>After Magicite has listed the other mods' files, before it looks them up on disk: this mod's
    /// (Core/PluginKeys.cs says why Magicite does not find them itself).</summary>
    private static void AddOwnFiles()
    {
        var undo = new Stack<Action>();
        try
        {
            var game = Il2CppSystem.Asset.AssetBundlePathMatch.Instance?.originalData;
            if (!TextFits(group => game?.ContainsKey(group) == true))
            {
                TakeOutParts();
                return;
            }
            var files = magiciteLists?.GetValue(null) as MagiciteFiles;
            if (files == null)
            {
                files = new MagiciteFiles();
                magiciteLists!.SetValue(null, files);
                undo.Push(() => magiciteLists!.SetValue(null, null));
            }
            foreach (var (group, entries) in ownKeys)
            {
                if (!files.ContainsKey(group))
                {
                    files.Add(group, new Il2CppSystem.Collections.Generic.Dictionary<string, string>());
                    undo.Push(() => files.Remove(group));
                }
                var list = files[group];
                foreach (var (key, address) in entries)
                {
                    string? before = list.ContainsKey(key) ? list[key] : null;
                    undo.Push(() => _ = before == null ? list.Remove(key) : (list[key] = before) != null);
                    list[key] = address;
                }
            }
            handedOver = true;
            Log.LogInfo($"files of {ownKeys.Count} groups handed to Magicite");
        }
        catch (Exception e)
        {
            Log.LogError($"the mod's files could not be handed to Magicite: {e}");
            Report.NotLoaded("the mod's files could not be handed to Magicite");
            TakeOutParts();
            TakeBack(undo);
        }
    }

    /// <summary>Half of the mod's lists in Magicite's would have its files looked for where they are not.</summary>
    private static void TakeBack(Stack<Action> undo)
    {
        while (undo.Count > 0)
        {
            try
            {
                undo.Pop()();
            }
            catch (Exception e)
            {
                Log.LogError($"one of the mod's files could not be taken back from Magicite: {e}");
            }
        }
    }

    /// <summary>Magicite's FillOurFiles asks once for the mods' folders; it now gets them from <see cref="ModFolders"/>.</summary>
    internal static IEnumerable<CodeInstruction> LookInOwnFolder(IEnumerable<CodeInstruction> code)
    {
        MethodInfo asks = AccessTools.Method(typeof(Directory), nameof(Directory.GetDirectories), new[] { typeof(string) });
        List<CodeInstruction> all = code.ToList();
        CodeInstruction call = all.Single(i => i.Calls(asks)); // another Magicite: refused, the plugin stays out
        call.operand = AccessTools.Method(typeof(Plugin), nameof(ModFolders));
        return all;
    }

    public static string[] ModFolders(string importDirectory)
    {
        string[] mods = Directory.GetDirectories(importDirectory);
        return handedOver ? Packs.Folders(ModFolder.WithFiles(mods, Casts.Work)) : mods;
    }

    private static void DropEmptyEntry(string addressName, ResourceManager __instance)
    {
        if (addressName == null || magiciteFiles == null || !ownMaps.Contains(addressName) || !magiciteFiles.Contains(addressName))
        {
            return;
        }
        var dict = __instance.completeAssetDic;
        if (dict != null && dict.ContainsKey(addressName) && dict[addressName] == null)
        {
            dict.Remove(addressName);
            if (++cleared <= 50)
            {
                Log.LogInfo($"new asset: {addressName}");
            }
        }
    }
}
