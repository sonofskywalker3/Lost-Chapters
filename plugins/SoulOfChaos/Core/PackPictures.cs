using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace SoulOfChaos.Core;

/// <summary>
/// Room for another mod's pictures of the restored monsters (what is read here is written by
/// scripts/soc_packs.py). A sprite pack made for 0.1.5 or before brings a monster's picture with its shadow drawn in,
/// as the mod's own had it then, and nothing for the second picture. The mod's shadow would be a second one under it.
/// So: where the monster's picture in use is not the one this build made, and the shadow in use is, no shadow is drawn.
/// A picture counts as this build's by its content, so one copied over the mod's file is told as well as one in a
/// folder of its own.
/// </summary>
public static class PackPictures
{
    public const string Folder = "packs";
    private const string PicturesFile = "pictures.json";
    private const string EdgeFile = "edge.json", EdgeFolder = "edge", Picture = ".png", Place = ".spritedata";

    /// <summary>What was found: the monsters with a picture of another mod's or the player's, and of these the
    /// shadow files to put in place of the mod's own, by address.</summary>
    public sealed record Found(int Replaced, Dictionary<string, string> Empty);

    /// <param name="modFolder">The folder of the mod's files.</param>
    /// <param name="inUse">The file Magicite takes for an address; null when it has none.</param>
    public static Found Shadows(string modFolder, Func<string, string?> inUse)
    {
        var empty = new Dictionary<string, string>(StringComparer.Ordinal);
        string list = Path.Combine(modFolder, Folder, PicturesFile);
        int replaced = 0;
        if (!File.Exists(list))
        {
            return new Found(replaced, empty);
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(list));
        foreach (JsonElement monster in doc.RootElement.EnumerateArray())
        {
            string Said(string name) => monster.GetProperty(name).GetString() ?? "";
            string shadow = Said("shadow");
            if (inUse(Said("body")) is not { } body || IsBuilds(body, Said("body_sha256")))
            {
                continue;
            }
            replaced++;
            string none = Path.Combine(modFolder, Said("empty"));
            if (inUse(shadow) is { } file && IsBuilds(file, Said("shadow_sha256")) && File.Exists(none))
            {
                empty[shadow] = none;
            }
        }
        return new Found(replaced, empty);
    }

    internal static bool IsBuilds(string file, string sha256)
    {
        using FileStream stream = File.OpenRead(file);
        using var hash = SHA256.Create();
        return string.Equals(Convert.ToHexString(hash.ComputeHash(stream)), sha256, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Magicite's folders, and after the mod's own the one that puts the Phantom Train a column further left,
    /// when the picture in use is as wide as Dawn of Souls' and so has no column to spare at the screen's edge. Not
    /// when another has put a party table of its own over the mod's: the place is then that one's business.</summary>
    public static string[] WithEdge(string[] folders, string modFolder)
    {
        string file = Path.Combine(modFolder, Folder, EdgeFile);
        // full paths: in Magicite's own, Unity's half has the other slashes
        int own = Array.FindIndex(folders, f => string.Equals(Path.GetFullPath(f), Path.GetFullPath(modFolder), StringComparison.OrdinalIgnoreCase));
        if (own < 0 || !File.Exists(file))
        {
            return folders;
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(file));
        JsonElement edge = doc.RootElement;
        string Said(string name) => edge.GetProperty(name).GetString() ?? "";
        string? picture = Chosen(folders, Said("group"), Said("body"));
        if (picture == null || Width(picture) != edge.GetProperty("width").GetInt32())
        {
            return folders;
        }
        var table = new HashSet<string>(File.ReadLines(Path.Combine(modFolder, Said("table"))), StringComparer.Ordinal);
        if (!edge.GetProperty("lines").EnumerateArray().All(line => table.Contains(line.GetString() ?? "")))
        {
            return folders;
        }
        var all = folders.ToList();
        all.Insert(own + 1, Path.Combine(modFolder, Folder, EdgeFolder));
        return all.ToArray();
    }

    /// <summary>The picture Magicite will take for an address, by its own rule and with its own search, so that the order
    /// is the same (ResourceCreator.FillOurFiles, 2.2.0): the first file of all folders; but when that is the lines
    /// that say how a picture is placed, the last picture.</summary>
    private static string? Chosen(string[] folders, string group, string address)
    {
        List<string> all = folders.Select(f => Path.Combine(f, group))
            .Where(f => Directory.Exists(Path.Combine(f, Path.GetDirectoryName(address) ?? "")))
            .SelectMany(f => Directory.GetFiles(f, address + ".*", SearchOption.AllDirectories))
            .Where(f => Path.GetExtension(f) is Picture or Place).ToList();
        return all.FirstOrDefault() is { } first && Path.GetExtension(first) == Picture
            ? first
            : all.LastOrDefault(f => Path.GetExtension(f) == Picture);
    }

    /// <summary>A PNG's width, from its first chunk; 0 when the file is no PNG.</summary>
    private static int Width(string png)
    {
        const int WidthAt = 16;
        var head = new byte[WidthAt + 4];
        using FileStream stream = File.OpenRead(png);
        bool whole = stream.Read(head, 0, head.Length) == head.Length;
        return whole && head[1] == 'P' && head[2] == 'N' && head[3] == 'G'
            ? BinaryPrimitives.ReadInt32BigEndian(head.AsSpan(WidthAt))
            : 0;
    }
}
