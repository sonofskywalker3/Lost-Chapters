using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// A blow's hit in the original's colours where FF1 PR has the shape but not the colour (scripts/soc_weaponlooks.py;
/// the Assassin Dagger's red slash). Such a hit has a battle_effect_asset row of its own naming FF1 PR's
/// effect; hits.json names, for each new row, the effect's materials and the colours they take. FF1 PR colours a
/// grey picture by two gradient colours of the material, so a postfix on <c>EffectAssetLoader.GetEffect</c> hands
/// out, for a new row only, a copy of the effect with copies of its materials. The effect itself is never changed:
/// FF1 PR's own weapons with the same one keep its colours.
/// </summary>
internal static class Hits
{
    private const string File = "hits.json";
    private static readonly Dictionary<int, Dictionary<string, Dictionary<string, Color>>> colours = new();
    private static readonly Dictionary<int, Copy> copies = new();
    private static GameObject? holder;

    /// <summary>A recoloured effect and what it was made from (the game may let the effect go and load it anew).</summary>
    private sealed record Copy(int Source, GameObject Effect, List<Material> Materials);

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
                var materials = new Dictionary<string, Dictionary<string, Color>>();
                foreach (JsonProperty material in row.Value.EnumerateObject())
                {
                    var values = new Dictionary<string, Color>();
                    foreach (JsonProperty value in material.Value.EnumerateObject())
                    {
                        JsonElement c = value.Value;
                        values[value.Name] = new Color(c[0].GetInt32() / 255f, c[1].GetInt32() / 255f, c[2].GetInt32() / 255f, 1f);
                    }
                    materials[material.Name] = values;
                }
                colours[int.Parse(row.Name)] = materials;
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(EffectAssetLoader), nameof(EffectAssetLoader.GetEffect)),
            postfix: new HarmonyMethod(typeof(Hits), nameof(GetEffectPostfix))
        );
        Plugin.Log.LogInfo($"hits: {colours.Count} hit(s) in the original's colours");
    }

    private static void GetEffectPostfix(EffectAssetLoader __instance, ref GameObject __result)
    {
        try
        {
            if (__result == null || __instance.battleEffectAsset is not { } row
                || !colours.TryGetValue(row.Id, out Dictionary<string, Dictionary<string, Color>>? materials))
            {
                return;
            }
            __result = Recoloured(row.Id, __result, materials);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}"); // the effect stays as the game has it
        }
    }

    private static GameObject Recoloured(int id, GameObject effect, Dictionary<string, Dictionary<string, Color>> materials)
    {
        if (copies.TryGetValue(id, out Copy? old))
        {
            if (old.Effect != null && old.Source == effect.GetInstanceID())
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
        var made = new Dictionary<string, Material>();
        int changed = 0;
        foreach (Renderer renderer in copy.GetComponentsInChildren<Renderer>(true))
        {
            Material? material = renderer.sharedMaterial;
            if (material == null || !materials.TryGetValue(material.name, out Dictionary<string, Color>? values))
            {
                continue;
            }
            if (!made.TryGetValue(material.name, out Material? own))
            {
                own = new Material(material) { name = material.name };
                foreach (KeyValuePair<string, Color> value in values)
                {
                    own.SetColor(value.Key, value.Value);
                }
                made[material.name] = own;
            }
            renderer.sharedMaterial = own;
            changed++;
        }
        copies[id] = new Copy(effect.GetInstanceID(), copy, new List<Material>(made.Values));
        Plugin.Log.LogInfo($"hits: hit {id}: {made.Count} of {materials.Count} materials of {effect.name} recoloured, on {changed} parts");
        return copy;
    }

    private static void Drop(Copy old)
    {
        if (old.Effect != null)
        {
            UnityEngine.Object.Destroy(old.Effect);
        }
        foreach (Material material in old.Materials)
        {
            if (material != null)
            {
                UnityEngine.Object.Destroy(material);
            }
        }
    }
}
