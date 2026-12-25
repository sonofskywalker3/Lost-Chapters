using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>A map's deal (deals.json, scripts/soc_deals.py): a shuffle of its events' scripts over
/// its NPCs' placeholders, or for the robots one placeholder -> script table per configuration.
/// <c>PerNpc</c>: dealt scripts built once per NPC (named <c>script_at_nNN</c>), because the event
/// names the NPC that runs it (0xB7's traders put a "!" balloon over themselves).</summary>
public sealed record DealMap(
    IReadOnlyList<string> Placeholders,
    IReadOnlyList<string> Scripts,
    IReadOnlyList<IReadOnlyDictionary<string, string>> Configs,
    IReadOnlyCollection<string>? PerNpc = null
);

/// <summary>
/// Dawn of Souls' NpcRandInit (opcode 0x74, handler 0x08061678): on a fresh arrival a floor's
/// event-less NPCs are dealt their events. The faeries and dwarves get the floor generator's shuffle
/// (seed (rand &amp; 0xFF) | 1, modulus 256, values 0 to count - 1) of their table, in NPC order; the robots one of ten
/// configurations, (rand &gt;&gt; 16) % 10. Here the numbers come from the visit's seed, so a deal holds
/// for the whole visit (saved and loaded with it) and the robot town and its houses agree.
/// </summary>
public static class DealLogic
{
    private const int ShuffleModulus = 256;
    private const int ShuffleMultiplier = 13;
    private const int ConfigShift = 16;
    private const uint MapSalt = 0x9E3779B9;  // spreads map ids over the seed
    private const uint ConfigSalt = 0x0000_0074;  // the robots' roll: one for every map of theirs

    /// <summary>The visit's number for a map's shuffle, or for the robots' configuration.</summary>
    public static uint Random(uint visitSeed, uint salt)
    {
        uint state = visitSeed ^ salt;
        return Generator.Next(ref state);
    }

    /// <summary>NPC i (in the placeholders' order) gets script index Order[i].</summary>
    public static List<int> Order(uint visitSeed, int map, int count)
    {
        uint rand = Random(visitSeed, unchecked((uint)map * MapSalt));
        return Shuffle((int)(rand & 0xFF) | 1, count);
    }

    /// <summary>The deal's own shuffle (handler 0x08061678, 0x080616FC-0x0806171A): x = 13x + seed mod 256
    /// from 0, keeping values below the count as they come. Unlike the floor generator's it keeps 0
    /// (met last, at the 256th step), so the table's first event goes to the last NPC.</summary>
    public static List<int> Shuffle(int seed, int count)
    {
        var values = new List<int>();
        int x = 0;
        for (int i = 0; i < ShuffleModulus && values.Count < count; i++)
        {
            x = (x * ShuffleMultiplier + seed) % ShuffleModulus;
            if (x < count)
            {
                values.Add(x);
            }
        }
        return values;
    }

    public static int Config(uint visitSeed, int configs) =>
        configs <= 0 ? 0 : (int)((Random(visitSeed, ConfigSalt) >> ConfigShift) % (uint)configs);

    /// <summary>The script a placeholder stands for this visit, or null if it is not the map's.</summary>
    public static string? Answer(DealMap deal, string placeholder, uint visitSeed, int map)
    {
        if (deal.Configs.Count > 0)
        {
            var table = deal.Configs[Config(visitSeed, deal.Configs.Count)];
            return table.TryGetValue(placeholder, out string? s) ? s : null;
        }
        int i = IndexOf(deal.Placeholders, placeholder);
        if (i < 0)
        {
            return null;
        }
        var order = Order(visitSeed, map, deal.Scripts.Count);
        return i < order.Count ? deal.Scripts[order[i]] : deal.Scripts[i % deal.Scripts.Count];
    }

    /// <summary>The script the NPC behind <paramref name="placeholder"/> runs for <paramref name="dealt"/>:
    /// its own copy when the deal builds one per NPC (<c>sc_soc_deal_b7_n02_dealt</c> runs
    /// <c>script_at_n02</c>), else the dealt script itself.</summary>
    public static string ForNpc(DealMap deal, string dealt, string placeholder)
    {
        if (deal.PerNpc == null || !deal.PerNpc.Contains(dealt) || !placeholder.EndsWith(PlaceholderEnd))
        {
            return dealt;
        }
        string stub = placeholder.Substring(0, placeholder.Length - PlaceholderEnd.Length);
        return $"{dealt}_at_{stub.Substring(stub.LastIndexOf('_') + 1)}";
    }

    public const string PlaceholderEnd = "_dealt";  // soc_deals.placeholder

    /// <summary>The placeholder (NPC) that holds <paramref name="script"/> this visit, or null.</summary>
    public static string? HolderOf(DealMap deal, string script, uint visitSeed, int map)
    {
        foreach (string placeholder in deal.Placeholders)
        {
            if (Answer(deal, placeholder, visitSeed, map) == script)
            {
                return placeholder;
            }
        }
        return null;
    }

    private static int IndexOf(IReadOnlyList<string> list, string value)
    {
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i] == value)
            {
                return i;
            }
        }
        return -1;
    }
}
