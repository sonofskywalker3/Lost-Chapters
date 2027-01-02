using System;
using System.Globalization;
using HarmonyLib;
using Last.Battle.Effect;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// The colour of the battlefield while an effect plays (<see cref="EffectChange"/>): Dawn of Souls colours
/// the field behind the fighters, and never them. FF1 PR's own reactions for that (Flare's dark field is one) multiply
/// a colour into the background or add it; they take the colour from a gradient the game has no way left to write. So
/// the reaction runs as ever and its colour is answered after it, for an effect that holds an empty part whose name
/// begins with <see cref="Mark"/>; every other effect is left alone. The game itself takes the colour off at the end.
/// </summary>
internal static class Fields
{
    private const string Mark = "SoulOfChaosField";
    private const string TintColour = "_TintColor", TintWeight = "_TintColorWeight";
    private const float FadeSeconds = 0.25f; // two of the pictures taken every eighth frame in the original

    /// <param name="Adds">The colour is added to the field's (and may be below 0) instead of multiplied into it.</param>
    internal sealed record Field(bool Adds, Color Colour, float Seconds);

    internal static void Install(Harmony harmony)
    {
        foreach (Type reaction in new[] { typeof(EffectReactionMultiplicationColor), typeof(EffectReactionAddColor) })
        {
            harmony.Patch(
                AccessTools.Method(reaction, nameof(EffectReactionMultiplicationColor.UpdateReaction)),
                postfix: new HarmonyMethod(typeof(Fields), nameof(UpdatePostfix))
            );
        }
    }

    /// <summary>The first of the effect's reactions becomes the field's; it goes without the others, which colour the
    /// target.</summary>
    internal static void Put(GameObject effect, EffectReactionInspector reaction, Field field)
    {
        EffectProperty property = reaction.effectProperty;
        property.targetType = TargetType.Background;
        property.isUnique = true; // once, when the effect plays on each of the party
        property.isRepert = false;
        property.isNotReset = false;
        property.delayTime = 0f;
        property.playTime = field.Seconds;
        reaction.effectProperty = property;
        reaction.currentType = field.Adds
            ? EffectReactionInspector.ReactitonType.AdditionalColor
            : EffectReactionInspector.ReactitonType.MultiplicationColor;
        Color c = field.Colour;
        var mark = new GameObject(FormattableString.Invariant($"{Mark} {c.r} {c.g} {c.b} {FadeSeconds / field.Seconds}"));
        mark.transform.SetParent(effect.transform, false);
    }

    /// <param name="time">The share of the reaction's time that is over.</param>
    private static void UpdatePostfix(EffectReaction __instance, Material material, float time)
    {
        try
        {
            if (material == null || Told(__instance.effectTransform) is not { } told)
            {
                return;
            }
            float share = Mathf.Clamp01(Mathf.Min(time, 1f - time) / told.Fade);
            Color colour = told.Colour;
            bool adds = __instance.TryCast<EffectReactionAddColor>() != null;
            colour = Color.Lerp(adds ? Color.clear : Color.white, colour, share);
            colour.a = 1f;
            material.SetColor(TintColour, colour);
            material.SetFloat(TintWeight, 1f);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}"); // the field keeps the colour the game gives it
        }
    }

    private static (Color Colour, float Fade)? Told(Transform? effect)
    {
        for (int i = 0; effect != null && i < effect.childCount; i++)
        {
            string[] told = effect.GetChild(i).name.Split(' ');
            if (told.Length == 5 && told[0] == Mark)
            {
                return (new Color(Number(told[1]), Number(told[2]), Number(told[3]), 1f), Number(told[4]));
            }
        }
        return null;
    }

    private static float Number(string text) => float.Parse(text, CultureInfo.InvariantCulture);
}
