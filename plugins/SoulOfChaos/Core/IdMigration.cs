using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SoulOfChaos.Core;

/// <summary>One row's old and new id, and the key of its name, which tells the mod's row from any other.</summary>
public sealed record MovedRow(int Old, int New, string NameKey);

/// <summary>How the ids of the mod's rows moved (scripts/soc_oldids.py <c>plan()</c>, ids.json).</summary>
public sealed record IdPlan(
    int LayoutFlag,
    int MovedFlag,
    int VisitVariable,
    IReadOnlyDictionary<int, MovedRow> Contents,
    IReadOnlyDictionary<int, int> Conditions,
    IReadOnlyList<MovedRow> Monsters
)
{
    public static IdPlan Parse(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        JsonElement r = doc.RootElement;
        List<MovedRow> Rows(string name) => r.GetProperty(name).EnumerateArray()
            .Select(e => new MovedRow(e[0].GetInt32(), e[1].GetInt32(), e[2].GetString()!)).ToList();
        return new IdPlan(
            r.GetProperty("layout_flag").GetInt32(),
            r.GetProperty("moved_flag").GetInt32(),
            r.GetProperty("visit_variable").GetInt32(),
            Rows("contents").ToDictionary(m => m.Old),
            r.GetProperty("conditions").EnumerateArray().ToDictionary(e => e[0].GetInt32(), e => e[1].GetInt32()),
            Rows("monsters")
        );
    }
}

/// <summary>What <see cref="IdMigration.Run"/> found.</summary>
public enum IdResult
{
    /// <summary>Its ids are the new ones already (the moved flag is set).</summary>
    AlreadyNew,
    /// <summary>The party never took a dungeon's stairs, so none of its things are the mod's.</summary>
    NeverVisited,
    /// <summary>It holds things of the mod whose new rows this game does not have: left as it is, and not marked.</summary>
    RowsMissing,
    Moved,
}

/// <summary>A save's two texts afterwards (the same ones unless <see cref="IdResult.Moved"/>), and the content ids that
/// moved, or whose new rows are missing.</summary>
public sealed record MovedSave(IdResult Result, string User, string Storage, IReadOnlyCollection<int> Contents);

/// <summary>
/// Gives the mod's things in a save made with 0.1.0 or 0.1.1 the ids they have now, once. Those releases numbered new
/// rows on from the game's own, as other mods do too; the new ids are the mod's own block (scripts/soc_ids.py).
/// <list type="bullet">
/// <item>A save with the moved flag set is left alone.</item>
/// <item>So is one whose visit variable is 0. The plugin sets it at the first stairs a party takes in one of the four
/// dungeons, nothing sets it back, and nothing before those stairs gives a thing of the mod. An old id in such a save
/// is another mod's.</item>
/// <item>A thing is only moved to a row that is this mod's, by the key of its name. When one row is missing,
/// nothing is moved and the save is not marked, so a later load can still do it.</item>
/// </list>
/// In a save that did visit, an old id is taken to be this mod's: a save does not say which mod a thing came from.
/// </summary>
/// <remarks>The save's shape is told in plugins/SaveRescue/Core/SaveEdit.cs: JSON whose lists are JSON again inside a
/// string. Content ids stand under "contentId" wherever a thing is held or worn, and as plain numbers in the bag's own
/// order; condition ids as plain numbers in a character's list.</remarks>
public static class IdMigration
{
    private const string ContentId = "contentId", BagOrder = "normalOwnedItemSortIdList", Conditions = "currentConditionList";
    private const string Target = "target", ScenarioWords = "scenario", Variables = "global";
    private const int WordBits = 32;

    private static readonly JsonSerializerOptions Plain = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    /// <param name="user">SaveSlotData.userData.</param>
    /// <param name="storage">SaveSlotData.dataStorage.</param>
    /// <param name="nameKeyOf">The name's key of a content row of the running game, or null when it has no such row.</param>
    public static MovedSave Run(string user, string storage, IdPlan plan, Func<int, string?> nameKeyOf)
    {
        JsonObject flags = JsonNode.Parse(storage)!.AsObject();
        JsonArray words = flags[ScenarioWords]!.AsArray();
        int word = plan.MovedFlag / WordBits;
        uint bit = 1u << (plan.MovedFlag % WordBits);
        MovedSave Same(IdResult result, IReadOnlyCollection<int>? ids = null) => new(result, user, storage, ids ?? Array.Empty<int>());
        if ((words[word]!.GetValue<uint>() & bit) != 0)
        {
            return Same(IdResult.AlreadyNew);
        }
        if (flags[Variables]!.AsArray()[plan.VisitVariable]!.GetValue<int>() == 0)
        {
            return Same(IdResult.NeverVisited);
        }
        var walk = new Walk(plan);
        string moved = walk.Text(user);
        var missing = walk.Contents.Where(id => nameKeyOf(plan.Contents[id].New) != plan.Contents[id].NameKey).ToList();
        if (missing.Count > 0)
        {
            return Same(IdResult.RowsMissing, missing);
        }
        words[word] = words[word]!.GetValue<uint>() | bit;
        return new MovedSave(IdResult.Moved, moved, flags.ToJsonString(Plain), walk.Contents);
    }

    /// <summary>The defeat counts of the bestiary, one for all saves, that stand under an old id: moved when the
    /// running game has no monster of that id (else the count can be another mod's) and has the mod's own at the new one.</summary>
    public static List<MovedRow> CountsToMove(IdPlan plan, Func<int, bool> hasCount, Func<int, string?> nameKeyOf) =>
        plan.Monsters.Where(m => hasCount(m.Old) && nameKeyOf(m.Old) == null && nameKeyOf(m.New) == m.NameKey).ToList();

    /// <summary>Goes through a text of the save and the texts inside it; one in which nothing moved is returned as
    /// it was, letter for letter.</summary>
    private sealed class Walk
    {
        private readonly IdPlan plan;
        internal readonly SortedSet<int> Contents = new();
        internal Walk(IdPlan plan) => this.plan = plan;

        internal string Text(string text, string under = "")
        {
            if (!text.StartsWith('{'))
            {
                return text;
            }
            JsonNode node = JsonNode.Parse(text)!;
            return Go(node, under) ? node.ToJsonString(Plain) : text;
        }

        /// <param name="under">The name of the list a text or an array belongs to.</param>
        private bool Go(JsonNode? node, string under)
        {
            bool any = false;
            if (node is JsonObject o)
            {
                foreach (string name in o.Select(p => p.Key).ToList())
                {
                    if (Moved(o[name], name == ContentId ? ContentId : name == Target ? under : name) is { } now)
                    {
                        o[name] = now;
                        any = true;
                    }
                    else
                    {
                        any |= Go(o[name], name == Target ? under : name);
                    }
                }
            }
            else if (node is JsonArray a)
            {
                for (int i = 0; i < a.Count; i++)
                {
                    if (Moved(a[i], under) is { } now)
                    {
                        a[i] = now;
                        any = true;
                    }
                    else
                    {
                        any |= Go(a[i], under);
                    }
                }
            }
            return any;
        }

        /// <summary>What takes a value's place, or null when it stays.</summary>
        private JsonNode? Moved(JsonNode? node, string under)
        {
            if (node is not JsonValue value)
            {
                return null;
            }
            if (value.TryGetValue(out string? text))
            {
                string now = text.StartsWith('{') ? Text(text, under) : text;
                return ReferenceEquals(now, text) || now == text ? null : JsonValue.Create(now);
            }
            if (!value.TryGetValue(out int id))
            {
                return null;
            }
            if (under is ContentId or BagOrder && plan.Contents.TryGetValue(id, out MovedRow? row))
            {
                Contents.Add(id);
                return JsonValue.Create(row.New);
            }
            return under == Conditions && plan.Conditions.TryGetValue(id, out int condition) ? JsonValue.Create(condition) : null;
        }
    }
}
