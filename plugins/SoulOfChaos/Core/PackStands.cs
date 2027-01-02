using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace SoulOfChaos.Core;

/// <summary>How much of a picture is covered: one byte a pixel, the top row first.</summary>
public sealed record Alpha(int Width, int Height, byte[] Of)
{
    /// <summary>The smallest box around all that is at least so solid, its right and lower ends not in it; none when
    /// nothing is. Within the rows from <paramref name="top"/> to before <paramref name="end"/>.</summary>
    public (int Left, int Top, int Right, int Low)? Box(byte least, int top = 0, int end = int.MaxValue)
    {
        (int Left, int Top, int Right, int Low)? box = null;
        for (int y = Math.Max(0, top); y < Math.Min(Height, end); y++)
        {
            for (int x = 0; x < Width; x++)
            {
                if (Of[y * Width + x] >= least)
                {
                    var b = box ?? (x, y, x + 1, y + 1);
                    box = (Math.Min(b.Left, x), b.Top, Math.Max(b.Right, x + 1), y + 1);
                }
            }
        }
        return box;
    }
}

/// <summary>A table as Magicite has merged it: its first line, and id -> the rest of the row.</summary>
public sealed record MergedTable(string Header, IDictionary Rows)
{
    private readonly string[] names = Header.Split(',');

    /// <summary>A row's numbers in these columns; null when it has none there.</summary>
    public int[]? Numbers(string id, params string[] columns)
    {
        if (Rows[id] is not string row)
        {
            return null;
        }
        string[] cells = row.Split(',');
        var found = new int[columns.Length];
        for (int n = 0; n < columns.Length; n++)
        {
            int at = Array.IndexOf(names, columns[n]) - 1; // the id is not in the rest of the row
            if (at < 0 || at >= cells.Length || !int.TryParse(cells[at], NumberStyles.Integer, CultureInfo.InvariantCulture, out found[n]))
            {
                return null;
            }
        }
        return found;
    }

    /// <summary>Written as the game reads it, whatever signs the PC's region has.</summary>
    public void Put(string id, string column, int number)
    {
        string[] cells = ((string)Rows[id]!).Split(',');
        cells[Array.IndexOf(names, column) - 1] = number.ToString(CultureInfo.InvariantCulture);
        Rows[id] = string.Join(",", cells);
    }
}

/// <summary>
/// Where a big boss stands, and the hand that points at it, when a sprite pack has given it another picture
/// (what is read here is written by scripts/soc_packs.py). The build lowers a boss inside its own picture until it
/// stands on the ground, and works the hand's two numbers out from that picture. A pack's picture may have other empty
/// rows. So the same two rules are put to the picture in use: the party's row sets the boss lower by the rows that are
/// too many, and the monster's row gets the hand's numbers for it.
///
/// A pack that brings a table of its own has chosen its numbers: each of the two tables is left as it is when any boss
/// has other numbers in it than the build's. A party a pack adds is its own, and is left too. The hand counts from the picture, so either can be right without the other.
/// </summary>
public static class PackStands
{
    private const string StandsFile = "stands.json";
    private const string HandX = "cursor_x_position", HandY = "cursor_y_position";
    private const byte Anything = 1;

    /// <summary>One boss with another's picture: how many rows it is set lower, and the hand's numbers for it.</summary>
    public sealed record Stand(int Monster, int Down, int X, int Y);

    /// <param name="Stands">What was worked out for the bosses with another's picture.</param>
    /// <param name="Places">Whether the party table was the build's, and so was put right.</param>
    /// <param name="Hands">The same of the monsters' table.</param>
    public sealed record Done(IReadOnlyList<Stand> Stands, bool Places, bool Hands);

    private sealed record Rule(int Feet, byte Solid, int Units, int Short, int Above, int Nose, int NoseUp)
    {
        /// <summary>Rows to lower a boss by (soc_monsters.lowered_by). Without a shadow picture the shadow may be drawn
        /// into the boss: then as far as the build's own drawing goes.</summary>
        internal int Down(Alpha body, Alpha? shadow, int free)
        {
            int under = body.Height - body.Box(Anything)!.Value.Low;
            int down = shadow?.Box(Anything) is { } dark
                ? Math.Min(under - Feet, Math.Min(under, shadow.Height - dark.Low))
                : under - free;
            return Math.Max(0, down);
        }

        /// <summary>The hand's numbers (soc_hand.cursor): left of the body at its middle's height; or, for the one that
        /// comes in from the screen's left edge, before its nose.</summary>
        internal (int X, int Y) Hand(Alpha body, bool front)
        {
            var box = body.Box(Solid)!.Value;
            int row = front ? box.Low - NoseUp : (box.Top + box.Low) / 2 - Above;
            (int Left, int Top, int Right, int Low)? line = null;
            for (int near = 0; line == null; near++) // the body is somewhere
            {
                line = body.Box(Solid, row - near, row + near + 1);
            }
            int column = front ? line.Value.Right + Nose : line.Value.Left - Short;
            return ((column + Short) * Units, (body.Height / 2 - Above - row) * Units);
        }
    }

    /// <param name="inUse">The file Magicite takes for an address; null when it has none.</param>
    /// <param name="read">A picture file's alpha; null when it cannot be read.</param>
    public static Done PutRight(string modFolder, Func<string, string?> inUse, Func<string, Alpha?> read, MergedTable? monsters, MergedTable? parties)
    {
        string file = Path.Combine(modFolder, PackPictures.Folder, StandsFile);
        var stands = new List<Stand>();
        if (!File.Exists(file))
        {
            return new Done(stands, false, false);
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(file));
        JsonElement said = doc.RootElement.GetProperty("rule");
        int Of(string name) => said.GetProperty(name).GetInt32();
        var rule = new Rule(Of("feet"), (byte)Of("solid"), Of("units"), Of("short"), Of("above"), Of("nose"), Of("nose_up"));
        JsonElement[] bosses = doc.RootElement.GetProperty("bosses").EnumerateArray().ToArray();
        bool hands = monsters != null && bosses.All(b => HasBuildsHand(b, monsters));
        bool places = parties != null && bosses.All(b => HasBuildsPlaces(b, parties));
        if (!hands && !places)
        {
            return new Done(stands, false, false);
        }
        var lower = new Dictionary<int, JsonElement>();
        foreach (JsonElement boss in bosses)
        {
            string Said(string name) => boss.GetProperty(name).GetString() ?? "";
            if (inUse(Said("body")) is not { } picture || PackPictures.IsBuilds(picture, Said("body_sha256"))
                || !WholeFromTheBottom(picture, out int width, out int height)
                || read(picture) is not { } body || (body.Width, body.Height) != (width, height) || body.Box(rule.Solid) == null)
            {
                continue;
            }
            Alpha? shadow = inUse(Said("shadow")) is { } dark ? read(dark) : null;
            int down = boss.GetProperty("hangs").GetBoolean() ? 0 : rule.Down(body, shadow, boss.GetProperty("free").GetInt32());
            (int x, int y) = rule.Hand(body, boss.GetProperty("front").GetBoolean());
            int monster = boss.GetProperty("monster").GetInt32();
            stands.Add(new Stand(monster, down, x, y));
            lower[monster] = boss;
        }
        // all is worked out: only now is anything changed
        foreach (Stand stand in stands)
        {
            if (hands)
            {
                monsters!.Put(stand.Monster.ToString(), HandX, stand.X);
                monsters.Put(stand.Monster.ToString(), HandY, stand.Y);
            }
            foreach (var (party, slot, _, _) in places ? Places(lower[stand.Monster]) : Array.Empty<(string, int, int, int)>())
            {
                parties!.Put(party, PlaceY(slot), parties.Numbers(party, PlaceY(slot))![0] - stand.Down);
            }
        }
        return new Done(stands, places, hands);
    }

    private static string PlaceX(int slot) => $"monster{slot}_x_position";

    private static string PlaceY(int slot) => $"monster{slot}_y_position";

    private static (string Party, int Slot, int X, int Y)[] Places(JsonElement boss) =>
        boss.GetProperty("places").EnumerateArray()
            .Select(p => (p[0].GetInt32().ToString(), p[1].GetInt32(), p[2].GetInt32(), p[3].GetInt32())).ToArray();

    private static bool HasBuildsHand(JsonElement boss, MergedTable monsters)
    {
        JsonElement hand = boss.GetProperty("hand");
        return monsters.Numbers(boss.GetProperty("monster").GetInt32().ToString(), HandX, HandY) is { } have
            && (have[0], have[1]) == (hand[0].GetInt32(), hand[1].GetInt32());
    }

    /// <summary>The one at the screen's edge may be a column further left, by the mod's own hand (edge.json).</summary>
    private static bool HasBuildsPlaces(JsonElement boss, MergedTable parties) =>
        Places(boss).All(p => parties.Numbers(p.Party, $"monster{p.Slot}", PlaceX(p.Slot), PlaceY(p.Slot)) is { } have
            && have[0] == boss.GetProperty("monster").GetInt32() && have[2] == p.Y
            && (have[1] == p.X || (boss.GetProperty("front").GetBoolean() && have[1] == p.X - 1)));

    /// <summary>Is the picture shown whole, a pixel for a pixel, and hung by the middle of its lower edge, as the
    /// build's are? Of one that is not, nothing here is true.</summary>
    private static bool WholeFromTheBottom(string picture, out int width, out int height)
    {
        width = height = 0;
        string how = Path.ChangeExtension(picture, ".spritedata");
        if (!File.Exists(how))
        {
            return false;
        }
        var said = new Dictionary<string, float[]>(StringComparer.OrdinalIgnoreCase);
        foreach (string line in File.ReadAllLines(how))
        {
            string[] two = line.Split('=');
            if (two.Length == 2 && Numbers(two[1]) is { } numbers)
            {
                said[two[0].Trim()] = numbers;
            }
        }
        float[] Said(string key, params float[] otherwise) => said.TryGetValue(key, out float[]? found) ? found : otherwise;
        float[] rect = Said("Rect");
        if (rect.Length != 4 || rect[0] != 0 || rect[1] != 0 || rect[2] != (int)rect[2] || rect[3] != (int)rect[3])
        {
            return false;
        }
        (width, height) = ((int)rect[2], (int)rect[3]);
        return Said("Pivot").SequenceEqual(new[] { 0.5f, 0f }) && Said("PixelsPerUnit", 1f).SequenceEqual(new[] { 1f });
    }

    /// <summary>A line's numbers, in any form the loader takes ("112" or "112.0"); null when it has others.</summary>
    private static float[]? Numbers(string text)
    {
        string[] cells = text.Trim().Trim('[', ']').Split(',');
        var found = new float[cells.Length];
        for (int n = 0; n < cells.Length; n++)
        {
            if (!float.TryParse(cells[n], NumberStyles.Float, CultureInfo.InvariantCulture, out found[n]))
            {
                return null;
            }
        }
        return found;
    }
}
