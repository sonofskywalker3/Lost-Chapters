using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Battle;
using Last.Scene;
using Last.UI.Common;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' own battle backgrounds, made by the builder as recolours of FF1 PR's paintings
/// (scripts/soc_backgrounds.py). Each has a battle_background_asset row of its own naming its
/// base's asset group, so the battle loads the base's prefab; backgrounds.json names the recoloured picture for
/// each new id. A prefix on <c>InstantiateManager.LoadBackground(id)</c> notes the id, and a postfix on
/// <c>BattleBackgroundController.CreateInstance</c> swaps the prefab's sprite for the recoloured one.
/// The bestiary loads its backgrounds itself (<c>LoadBackgroundAsset</c> of <c>ExtraLibraryInfo</c>, opened from
/// the title, and of <c>MenuExtraLibraryInfo</c>, opened from the field's menu: rva 0x78FBF0 and 0x891CC0,
/// 1.2.1.0), so its entries take the recolour there. The set-up screen of a fight begun from the title's
/// bestiary (<c>ArBattleTopController</c>) puts its painting in with a method of its own, <c>InstantiateBackGround</c>
/// (rva 0xADE160), which ends in StartAnimation: the id is noted there too.
/// </summary>
internal static class Backgrounds
{
    private const string File = "backgrounds.json";
    private static readonly Dictionary<int, string> pictures = new();
    private static readonly Dictionary<int, Sprite> made = new();
    private static string folder = "";
    private static int loading = -1;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, File);
        if (!System.IO.File.Exists(path))
        {
            return;
        }
        folder = modFolder;
        using (JsonDocument doc = JsonDocument.Parse(System.IO.File.ReadAllText(path)))
        {
            foreach (JsonProperty p in doc.RootElement.EnumerateObject())
            {
                pictures[int.Parse(p.Name)] = p.Value.GetString() ?? "";
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(InstantiateManager), nameof(InstantiateManager.LoadBackground), new[] { typeof(int) }),
            prefix: new HarmonyMethod(typeof(Backgrounds), nameof(LoadPrefix)),
            postfix: new HarmonyMethod(typeof(Backgrounds), nameof(LoadPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(ArBattleTopController), nameof(ArBattleTopController.InstantiateBackGround), new[] { typeof(int) }),
            prefix: new HarmonyMethod(typeof(Backgrounds), nameof(LoadPrefix)),
            postfix: new HarmonyMethod(typeof(Backgrounds), nameof(SetUpPostfix))
        );
        foreach (string m in new[]
        {
            nameof(BattleBackgroundController.CreateInstance),
            nameof(BattleBackgroundController.UpdateBackground),
            nameof(BattleBackgroundController.StartAnimation),
        })
        {
            harmony.Patch(
                AccessTools.Method(typeof(BattleBackgroundController), m),
                postfix: new HarmonyMethod(typeof(Backgrounds), nameof(TrySwap))
            );
        }
        Plugin.Log.LogInfo($"backgrounds: {pictures.Count} Dawn of Souls backgrounds as recolours");
    }

    /// <summary>How many more calls look for a sprite to swap once one was swapped (about ten seconds).</summary>
    private const int LooksAfterSwap = 600;
    private static int looksLeft; // while above 0, a sprite of the background named by LoadBackground is looked for

    private static void LoadPrefix(int __0)
    {
        loading = __0;
        looksLeft = pictures.ContainsKey(__0) ? LooksAfterSwap : 0;
    }

    /// <summary>The set-up screen's painting is whole when its method ends: once swapped, the search is over, so that
    /// it does not reach the background that is shown next.</summary>
    private static void SetUpPostfix()
    {
        looksLeft = looksLeft < LooksAfterSwap ? 0 : looksLeft;
    }

    /// <summary>FF1 PR builds the background (CreateInstance) before it names the id (LoadBackground), and
    /// the painting's sprite (BgPrefab(Clone)/SpriteParent/Sprite, filmed into the TextureRender quad) is
    /// set later still (seen 2026-12-01): so each of these hooks tries. The game takes the old background away
    /// and puts the new one in within one frame (UpdateLoad, rva 0x8A8A70: Destroy, which only takes effect at
    /// the frame's end, then Instantiate), so the sprite found first can be the old one's: the search goes on
    /// for a while after a swap.</summary>
    private static void LoadPostfix()
    {
        foreach (BattleBackgroundController c in UnityEngine.Object.FindObjectsOfType<BattleBackgroundController>())
        {
            TrySwap(c);
        }
    }

    private static void TrySwap(BattleBackgroundController __instance)
    {
        try
        {
            if (looksLeft <= 0 || !pictures.TryGetValue(loading, out string? name) || __instance == null)
            {
                return;
            }
            int swapped = Swap(__instance.gameObject, loading, name);
            if (swapped == 0)
            {
                // a sprite was swapped already: the search has an end
                looksLeft -= looksLeft < LooksAfterSwap ? 1 : 0;
            }
            else
            {
                looksLeft = LooksAfterSwap - 1;
                Plugin.Log.LogInfo($"backgrounds: background {loading}: {swapped} sprite(s) recoloured ({name})");
            }
        }
        catch (Exception e)
        {
            looksLeft = 0;
            Plugin.Log.LogError($"backgrounds: {e}");
        }
    }

    /// <summary>Whether the mod has any background to put in.</summary>
    internal static bool Any => pictures.Count > 0;

    /// <summary>The bestiary has put its background in place (BestiaryBackgrounds.cs).</summary>
    internal static void SwapInBestiary(int id, Func<GameObject?> shown)
    {
        try
        {
            loading = id;
            looksLeft = 0;
            if (!pictures.TryGetValue(id, out string? name))
            {
                return;
            }
            GameObject? background = shown();
            int swapped = background == null ? 0 : Swap(background, id, name);
            // none yet: the hooks on the background's own controller try again, as in a battle
            looksLeft = swapped == 0 ? LooksAfterSwap : 0;
            Plugin.Log.LogInfo($"backgrounds: bestiary background {id}: {swapped} sprite(s) recoloured ({name})");
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"backgrounds: bestiary: {e}");
        }
    }

    private static int Swap(GameObject background, int id, string name)
    {
        int swapped = 0;
        foreach (SpriteRenderer r in background.GetComponentsInChildren<SpriteRenderer>(true))
        {
            if (r?.sprite == null || (made.TryGetValue(id, out Sprite? mine) && r.sprite == mine))
            {
                continue;
            }
            Sprite? s = SpriteFor(id, name, r.sprite);
            if (s != null)
            {
                r.sprite = s;
                swapped++;
            }
        }
        return swapped;
    }

    private static Sprite? SpriteFor(int id, string name, Sprite like)
    {
        if (made.TryGetValue(id, out Sprite? s) && s != null)
        {
            return s;
        }
        string path = Path.Combine(folder, name);
        if (!System.IO.File.Exists(path))
        {
            return null;
        }
        var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp };
        if (!ImageConversion.LoadImage(tex, new Il2CppStructArray<byte>(System.IO.File.ReadAllBytes(path))))
        {
            return null;
        }
        Rect rect = new(0, 0, tex.width, tex.height);
        Vector2 pivot = new(like.pivot.x / like.rect.width, like.pivot.y / like.rect.height);
        s = Sprite.Create(tex, rect, pivot, like.pixelsPerUnit);
        UnityEngine.Object.DontDestroyOnLoad(tex);
        made[id] = s;
        return s;
    }
}
