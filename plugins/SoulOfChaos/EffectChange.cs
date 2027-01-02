using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Last.Battle.Effect;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// What one row of hits.json changes in the copy <see cref="Hits"/> makes of an effect of FF1 PR's:
/// the colours of its materials, whether it still colours its target, the parts it goes without, how large its parts
/// are, parts of other effects of FF1 PR's played with it (Acid Rain's drops, Ray's pillars of light), the colour of
/// the field behind it (<see cref="Fields"/>), and a walk of the target (Wormhole: drawn to the caster and dropped).
/// The walk is FF1 PR's own reaction for it (<c>MoveEntity</c>), which puts the target back at its end; its pose and
/// its shadow on the way are <see cref="Falls"/>'s.
/// </summary>
internal sealed class EffectChange
{
    private const string GradientKeyword = "GRDIENT_ON"; // the shader's own spelling
    private const string GradientColour = "_Gradient";

    /// <param name="Late">Seconds it begins after the effect does.</param>
    internal sealed record Borrowed(int Effect, string Part, string[] Without, Vector3 At, float Turn, Vector3 Scale, float Late);

    /// <param name="By">How far, in the target's own place; the curves say what share of it at what share of the time.</param>
    /// <param name="Gone">At which share of the time the target is out of sight, and at which it is back on the ground
    /// (<see cref="Falls"/>).</param>
    internal sealed record Walk(float Seconds, Vector2 By, Vector2[] X, Vector2[] Y, Vector2 Gone);

    private readonly Dictionary<string, Dictionary<string, Color>> colours = new();
    private readonly string[] without = Array.Empty<string>();
    private readonly Dictionary<string, float> sizes = new();
    private readonly Fields.Field? field;
    private readonly Walk? walk;
    private readonly bool untinted;

    /// <summary>The parts of other effects, in the order hits.json has them.</summary>
    internal List<Borrowed> With { get; } = new();

    internal EffectChange(JsonElement row)
    {
        if (row.TryGetProperty("colours", out JsonElement materials))
        {
            foreach (JsonProperty material in materials.EnumerateObject())
            {
                colours[material.Name] = material.Value.EnumerateObject().ToDictionary(c => c.Name, c => Colour(Numbers(c.Value)));
            }
        }
        if (row.TryGetProperty("without", out JsonElement names))
        {
            without = Names(names);
        }
        untinted = row.TryGetProperty("untinted", out JsonElement plain) && plain.GetBoolean();
        if (row.TryGetProperty("sizes", out JsonElement parts))
        {
            sizes = parts.EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetSingle());
        }
        if (row.TryGetProperty("field", out JsonElement ground))
        {
            field = new Fields.Field(
                ground.GetProperty("adds").GetBoolean(),
                Colour(Numbers(ground.GetProperty("colour"))),
                ground.GetProperty("seconds").GetSingle()
            );
        }
        foreach (JsonElement with in row.TryGetProperty("with", out JsonElement list) ? list.EnumerateArray() : default)
        {
            float[] at = Numbers(with.GetProperty("at")), scale = Numbers(with.GetProperty("scale"));
            With.Add(new Borrowed(
                with.GetProperty("effect").GetInt32(),
                with.GetProperty("part").GetString()!,
                Names(with.GetProperty("without")),
                new Vector3(at[0], at[1], 0f),
                with.GetProperty("turn").GetSingle(),
                new Vector3(scale[0], scale[1], scale.Length > 2 ? scale[2] : 1f),
                with.TryGetProperty("late", out JsonElement late) ? late.GetSingle() : 0f
            ));
        }
        if (row.TryGetProperty("walk", out JsonElement told))
        {
            walk = new Walk(
                told.GetProperty("seconds").GetSingle(),
                Point(told.GetProperty("by")),
                Points(told.GetProperty("x")),
                Points(told.GetProperty("y")),
                Point(told.GetProperty("gone"))
            );
        }
    }

    /// <summary>Changes the copy; returns the materials made for it, to be let go with it.</summary>
    /// <param name="others">The effects <see cref="With"/> takes its parts of, in its order; none where one did not load.</param>
    internal List<Material> Apply(GameObject copy, IReadOnlyList<GameObject?> others)
    {
        foreach (string name in without)
        {
            Remove(copy, name);
        }
        foreach (Transform part in copy.GetComponentsInChildren<Transform>(true))
        {
            if (sizes.TryGetValue(part.name, out float size))
            {
                part.localScale *= size; // FF1 PR's particles all take their size from the part they are in
            }
        }
        for (int i = 0; i < With.Count && i < others.Count; i++)
        {
            if (others[i] is { } other)
            {
                Attach(copy, other, With[i]);
            }
        }
        if (walk is { } steps)
        {
            Move(copy, steps);
            Falls.Put(copy, steps.Gone);
        }
        if (untinted)
        {
            LeaveUntinted(copy);
        }
        if (field != null)
        {
            Fields.Put(copy, OnlyReaction(copy), field);
        }
        return Recolour(copy);
    }

    private static void Attach(GameObject copy, GameObject other, Borrowed with)
    {
        Transform source = other.transform.Find(with.Part) ?? throw new KeyNotFoundException($"{other.name} has no {with.Part}");
        GameObject part = UnityEngine.Object.Instantiate(source.gameObject, copy.transform);
        part.name = with.Part;
        foreach (string name in with.Without)
        {
            Remove(part, name);
        }
        // the game puts the part itself in its place; what is below it is turned and moved
        Transform inner = part.transform.GetChild(0);
        inner.localPosition = with.At;
        inner.localRotation = Quaternion.Euler(0f, 0f, with.Turn) * inner.localRotation; // a burst that rises stays one
        inner.localScale = with.Scale;
        if (with.Late <= 0f)
        {
            return;
        }
        foreach (ParticleSystem particles in part.GetComponentsInChildren<ParticleSystem>(true))
        {
            ParticleSystem.MainModule main = particles.main;
            main.startDelayMultiplier += with.Late;
        }
    }

    private static void Remove(GameObject from, string name)
    {
        foreach (Transform part in from.GetComponentsInChildren<Transform>(true))
        {
            if (part != null && part.name == name)
            {
                UnityEngine.Object.DestroyImmediate(part.gameObject);
            }
        }
    }

    /// <summary>The first of the effect's reactions becomes the walk; it goes without the others.</summary>
    private static void Move(GameObject copy, Walk walk)
    {
        EffectReactionInspector reaction = OnlyReaction(copy);
        EffectProperty property = reaction.effectProperty;
        MoveProperty move = property.moveProperty;
        // the curves are objects the effect holds already: changed where they are
        Draw(move.x, walk.X);
        Draw(move.y, walk.Y);
        move.isNowPosition = false;
        move.isLocalPosition = true;
        move.targetType = TargetPositionType.Target;
        move.moveValue = walk.By;
        property.moveProperty = move;
        property.isNotReset = false;
        property.delayTime = 0f;
        property.playTime = walk.Seconds;
        reaction.effectProperty = property;
        reaction.currentType = EffectReactionInspector.ReactitonType.MoveEntity;
    }

    /// <summary>The first of the effect's reactions, and the others taken away.</summary>
    private static EffectReactionInspector OnlyReaction(GameObject copy)
    {
        EffectReactionInspector[] reactions = copy.GetComponents<EffectReactionInspector>();
        EffectReactionInspector first = reactions.FirstOrDefault() ?? throw new KeyNotFoundException($"{copy.name} does nothing to its target");
        foreach (EffectReactionInspector other in reactions.Skip(1))
        {
            UnityEngine.Object.DestroyImmediate(other);
        }
        return first;
    }

    /// <summary>
    /// The effect no longer colours its target. (Its colour cannot be changed instead: writing to the gradient a
    /// reaction holds ends the game.) Many of FF1 PR's own effects have no reaction at all.
    /// </summary>
    private static void LeaveUntinted(GameObject copy)
    {
        foreach (EffectReactionInspector reaction in copy.GetComponents<EffectReactionInspector>())
        {
            if (reaction.currentType == EffectReactionInspector.ReactitonType.MultiplicationColor)
            {
                UnityEngine.Object.DestroyImmediate(reaction);
            }
        }
    }

    /// <summary>Straight lines from point to point (x: the share of the time, y: the share of the way).</summary>
    private static void Draw(AnimationCurve curve, Vector2[] points)
    {
        var keys = new Keyframe[points.Length];
        for (int i = 0; i < points.Length; i++)
        {
            float before = i > 0 ? Slope(points[i - 1], points[i]) : 0f;
            float after = i < points.Length - 1 ? Slope(points[i], points[i + 1]) : 0f;
            keys[i] = new Keyframe(points[i].x, points[i].y, before, after);
        }
        curve.keys = keys;
    }

    private static float Slope(Vector2 a, Vector2 b) => (b.y - a.y) / (b.x - a.x);

    private List<Material> Recolour(GameObject copy)
    {
        var made = new Dictionary<string, Material>();
        foreach (Renderer renderer in copy.GetComponentsInChildren<Renderer>(true))
        {
            Material? material = renderer.sharedMaterial;
            if (material == null || !colours.TryGetValue(material.name, out Dictionary<string, Color>? values))
            {
                continue;
            }
            if (!made.TryGetValue(material.name, out Material? own))
            {
                own = new Material(material) { name = material.name };
                foreach (KeyValuePair<string, Color> value in values)
                {
                    own.SetColor(value.Key, value.Value);
                    if (value.Key.StartsWith(GradientColour, StringComparison.Ordinal))
                    {
                        own.EnableKeyword(GradientKeyword); // a picture in its own colours has it off
                    }
                }
                made[material.name] = own;
            }
            renderer.sharedMaterial = own;
        }
        if (made.Count != colours.Count)
        {
            Plugin.Log.LogWarning($"hits: {copy.name} has {made.Count} of the {colours.Count} materials to recolour");
        }
        return made.Values.ToList();
    }

    private static Color Colour(float[] c) => new(c[0] / 255f, c[1] / 255f, c[2] / 255f, 1f);

    private static float[] Numbers(JsonElement list) => list.EnumerateArray().Select(n => n.GetSingle()).ToArray();

    private static string[] Names(JsonElement list) => list.EnumerateArray().Select(n => n.GetString()!).ToArray();

    private static Vector2 Point(JsonElement pair) => new(pair[0].GetSingle(), pair[1].GetSingle());

    private static Vector2[] Points(JsonElement list) => list.EnumerateArray().Select(Point).ToArray();
}
