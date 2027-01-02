using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// A blow's or an ability's picture as the original draws it where FF1 PR has the shape but not all of it
/// (scripts/soc_hits.py; the Assassin Dagger's red slash, Acid Rain, Wormhole, Scorch, Ray). Such a picture has
/// a battle_effect_asset row of its own naming FF1 PR's effect; hits.json says, for each new row, what is changed
/// (<see cref="EffectChange"/>). A postfix on <c>EffectAssetLoader.GetEffect</c> hands out, for a new row only, a
/// changed copy of the effect. The effect itself is never changed: FF1 PR's own weapons and spells keep theirs.
/// </summary>
internal static class Hits
{
    private const string File = "hits.json";
    private static readonly Dictionary<int, EffectChange> changes = new();
    private static readonly Dictionary<int, Copy> copies = new();
    /// <summary>The other effects a row takes parts of, by the row: loaded beside the row's own.</summary>
    private static readonly Dictionary<int, Other> others = new();
    /// <summary>Seconds a battle waits for the other effect; after that the row's own plays without its part.</summary>
    private const float Patience = 5f;
    /// <summary>Seconds an old copy is kept after a new one is made: what was made from it may still be playing.</summary>
    private const float Farewell = 10f;
    private static GameObject? holder;

    /// <summary>The loaders, one for each part, and when they were asked.</summary>
    private sealed record Other(EffectAssetLoader[] Loaders, float Asked);

    /// <summary>A changed effect and what it was made from (the game may let the effect go and load it anew).</summary>
    /// <param name="Parts">How many of the parts of other effects it has: one that came late is in the next copy.</param>
    private sealed record Copy(int Source, GameObject Effect, List<Material> Materials, int Parts);

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, File);
        if (!System.IO.File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(System.IO.File.ReadAllText(path)))
        {
            foreach (JsonProperty row in doc.RootElement.EnumerateObject())
            {
                changes[int.Parse(row.Name)] = new EffectChange(row.Value);
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(EffectAssetLoader), nameof(EffectAssetLoader.Load)),
            postfix: new HarmonyMethod(typeof(Hits), nameof(LoadPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EffectAssetLoader), nameof(EffectAssetLoader.IsCompleted)),
            postfix: new HarmonyMethod(typeof(Hits), nameof(IsCompletedPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EffectAssetLoader), nameof(EffectAssetLoader.GetEffect)),
            postfix: new HarmonyMethod(typeof(Hits), nameof(GetEffectPostfix))
        );
        Falls.Install(harmony);
        Fields.Install(harmony);
        Plugin.Log.LogInfo($"hits: {changes.Count} picture(s) as the original draws them");
    }

    private static void LoadPostfix(int effectId)
    {
        try
        {
            if (changes.TryGetValue(effectId, out EffectChange? change) && change.With.Count > 0)
            {
                var loaders = new EffectAssetLoader[change.With.Count];
                for (int i = 0; i < loaders.Length; i++)
                {
                    loaders[i] = new EffectAssetLoader();
                    loaders[i].Load(change.With[i].Effect);
                }
                others[effectId] = new Other(loaders, Time.realtimeSinceStartup);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}"); // the effect plays without the other's part
        }
    }

    /// <summary>The row's effect is ready when those it takes parts of are too.</summary>
    private static void IsCompletedPostfix(EffectAssetLoader __instance, ref bool __result)
    {
        try
        {
            if (__result && __instance.battleEffectAsset is { } row && others.TryGetValue(row.Id, out Other? other))
            {
                bool all = true;
                foreach (EffectAssetLoader loader in other.Loaders)
                {
                    loader.UpdateLoad();
                    all &= loader.IsCompleted();
                }
                __result = all || Time.realtimeSinceStartup - other.Asked > Patience;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}");
        }
    }

    private static void GetEffectPostfix(EffectAssetLoader __instance, ref GameObject __result)
    {
        try
        {
            if (__result == null || __instance.battleEffectAsset is not { } row || !changes.TryGetValue(row.Id, out EffectChange? change))
            {
                return;
            }
            __result = Changed(row.Id, __result, change);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}"); // the effect stays as the game has it
        }
    }

    private static GameObject Changed(int id, GameObject effect, EffectChange change)
    {
        GameObject?[] parts = others.TryGetValue(id, out Other? asked)
            ? Array.ConvertAll(asked.Loaders, loader => loader.IsCompleted() ? loader.GetEffect() : null)
            : Array.Empty<GameObject?>();
        int there = Array.FindAll(parts, p => p != null).Length;
        if (copies.TryGetValue(id, out Copy? old))
        {
            if (old.Effect != null && old.Source == effect.GetInstanceID() && old.Parts >= there)
            {
                return old.Effect;
            }
            Drop(old);
            copies.Remove(id);
        }
        if (holder == null)
        {
            // not active, so that the copies below it neither play nor show; what the game makes from them does
            holder = new GameObject("SoulOfChaosHits");
            holder.SetActive(false);
            UnityEngine.Object.DontDestroyOnLoad(holder);
        }
        GameObject copy = UnityEngine.Object.Instantiate(effect, holder.transform);
        copy.name = effect.name;
        List<Material> materials;
        try
        {
            materials = change.Apply(copy, parts);
        }
        catch
        {
            UnityEngine.Object.Destroy(copy);
            throw;
        }
        copies[id] = new Copy(effect.GetInstanceID(), copy, materials, there);
        Plugin.Log.LogInfo($"hits: {id}: a copy of {effect.name}, {materials.Count} materials recoloured, {there} of {change.With.Count} parts of others");
        return copy;
    }

    private static void Drop(Copy old)
    {
        if (old.Effect != null)
        {
            UnityEngine.Object.Destroy(old.Effect, Farewell);
        }
        foreach (Material material in old.Materials)
        {
            if (material != null)
            {
                UnityEngine.Object.Destroy(material, Farewell);
            }
        }
    }
}
