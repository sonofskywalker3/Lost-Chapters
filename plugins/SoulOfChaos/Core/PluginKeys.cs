using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace SoulOfChaos.Core;

/// <summary>
/// The list of the mod's files, kept where Magicite does not look. Magicite takes every group
/// folder that has a "keys" folder, and the mod's changed map lists then ask for new files that only this
/// plugin lets it load: without the plugin, FINAL FANTASY's own world map never finished loading. So the lists
/// are in "plugin-keys", and the plugin hands them to Magicite itself. No plugin, no mod: the game is untouched.
/// </summary>
public static class PluginKeys
{
    public const string Folder = "plugin-keys";
    public const string File = "soulofchaos.json";

    /// <summary>Group name (lower case, as Magicite names it) -> its files' keys and addresses, in file order.</summary>
    public static Dictionary<string, List<KeyValuePair<string, string>>> Read(string modFolder)
    {
        var groups = new Dictionary<string, List<KeyValuePair<string, string>>>(System.StringComparer.Ordinal);
        foreach (string group in Directory.GetDirectories(modFolder))
        {
            string path = Path.Combine(group, Folder, File);
            if (!System.IO.File.Exists(path))
            {
                continue;
            }
            using JsonDocument doc = JsonDocument.Parse(System.IO.File.ReadAllText(path));
            JsonElement keys = doc.RootElement.GetProperty("keys");
            JsonElement values = doc.RootElement.GetProperty("values");
            int count = keys.GetArrayLength();
            if (count != values.GetArrayLength())
            {
                throw new InvalidDataException($"{path}: {count} keys, {values.GetArrayLength()} values");
            }
            var entries = new List<KeyValuePair<string, string>>(count);
            for (int i = 0; i < count; i++)
            {
                entries.Add(new(keys[i].GetString() ?? "", values[i].GetString() ?? ""));
            }
            groups[Path.GetFileName(group).ToLowerInvariant()] = entries;
        }
        return groups;
    }

    /// <summary>The listed files that are not in the mod's folder ("group: address"), whatever their extension.</summary>
    public static List<string> Missing(string modFolder, Dictionary<string, List<KeyValuePair<string, string>>> groups)
    {
        var missing = new List<string>();
        var folders = new Dictionary<string, HashSet<string>>(System.StringComparer.OrdinalIgnoreCase);
        foreach (var (group, entries) in groups)
        {
            foreach (var (_, address) in entries)
            {
                string path = Path.Combine(modFolder, group, address);
                string folder = Path.GetDirectoryName(path)!;
                if (!folders.TryGetValue(folder, out HashSet<string>? names))
                {
                    names = new HashSet<string>(System.StringComparer.OrdinalIgnoreCase);
                    if (Directory.Exists(folder))
                    {
                        foreach (string file in Directory.GetFiles(folder))
                        {
                            names.Add(Path.GetFileNameWithoutExtension(file));
                        }
                    }
                    folders[folder] = names;
                }
                if (!names.Contains(Path.GetFileName(path)))
                {
                    missing.Add($"{group}: {address}");
                }
            }
        }
        return missing;
    }

    /// <summary>The build's list of every file in the mod's folder: the lists above do not name the plugin's own
    /// (visits.json, the battle backgrounds), nor a group that is gone with its list.</summary>
    public const string FileList = "files.json";

    /// <summary>How many files the build wrote, and those of them that are not in the mod's folder.</summary>
    public static (int Listed, List<string> Missing) Files(string modFolder)
    {
        string path = Path.Combine(modFolder, FileList);
        if (!System.IO.File.Exists(path))
        {
            return (1, new List<string> { FileList });
        }
        string[] listed = JsonSerializer.Deserialize<string[]>(System.IO.File.ReadAllText(path)) ?? System.Array.Empty<string>();
        var there = new HashSet<string>(System.StringComparer.OrdinalIgnoreCase);
        foreach (string file in Directory.EnumerateFiles(modFolder, "*", SearchOption.AllDirectories))
        {
            there.Add(Path.GetRelativePath(modFolder, file).Replace(Path.DirectorySeparatorChar, '/'));
        }
        var missing = new List<string>();
        foreach (string file in listed)
        {
            if (!there.Contains(file))
            {
                missing.Add(file);
            }
        }
        return (listed.Length, missing);
    }
}
