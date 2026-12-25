using System.IO;

namespace SoulOfChaos.Core;

/// <summary>
/// Where the mod's files are, and how Magicite is shown them. For every file that any mod lists,
/// Magicite 2.2.0 looks in each mod's "group" folder for that address, and merges or takes what it finds: with this
/// plugin missing, another mod that lists the same table would have brought in Soul of Chaos's copy of it.
/// So all the mod's groups are one folder further down, where Magicite does not look, and only this plugin,
/// once it has handed over the mod's lists, has Magicite look there.
/// </summary>
public static class ModFolder
{
    public const string Mod = "SoulOfChaos";
    public const string Files = "plugin-files";

    /// <summary>The folder of the mod's files for a mod folder in Magicite's; null when it is not there.</summary>
    public static string? FilesIn(string importDirectory)
    {
        string files = Path.Combine(importDirectory, Mod, Files);
        return Directory.Exists(files) ? files : null;
    }

    /// <summary>Magicite's mod folders in its own order, with the mod's files' folder in the mod folder's place.</summary>
    public static string[] WithFiles(string[] mods)
    {
        var folders = (string[])mods.Clone();
        for (int i = 0; i < folders.Length; i++)
        {
            string files = Path.Combine(folders[i], Files);
            if (string.Equals(Path.GetFileName(folders[i]), Mod, System.StringComparison.OrdinalIgnoreCase) && Directory.Exists(files))
            {
                folders[i] = files;
            }
        }
        return folders;
    }
}
