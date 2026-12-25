using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace SoulOfChaos.Core;

/// <summary>
/// Takes the player out of a line before it goes into the log they send: the user name in a path (Windows, or
/// Linux under Proton), the folder the game is in, the computer's name, e-mail addresses, and the account number
/// that names a Steam or Xbox save folder. Log lines of other mods go through it too.
/// </summary>
public sealed class Privacy
{
    private const string Game = "<game>", User = "<user>", Account = "<id>", Mail = "<mail>";
    private const int ShortestName = 3; // a shorter one would be found inside ordinary lines

    private static readonly Regex UserFolder = new(
        @"([\\/](?:Users|Documents and Settings|home|run[\\/]+media|media)[\\/]+)[^\\/\r\n""'<>|:*?]+", RegexOptions.IgnoreCase);
    // "OneDrive - <the employer>"
    private static readonly Regex OneDrive = new(@"([\\/]+OneDrive)[^\\/\r\n]*", RegexOptions.IgnoreCase);
    private static readonly Regex MailAddress = new(@"[\w.+-]+@[\w-]+(?:\.[\w-]+)+");
    private static readonly Regex SteamFolder = new(@"([\\/]+(?:Steam|userdata)[\\/]+)\d+", RegexOptions.IgnoreCase);
    // a Steam id has 17 digits, an Xbox one 16; Xbox save containers are named by 16 and more hex digits
    private static readonly Regex LongId = new(@"(?<![0-9A-Za-z])[0-9A-Fa-f]{15,}(?![0-9A-Za-z])");

    private readonly List<string> folders = new();
    private readonly Regex? names;

    /// <param name="gameFolder">The game's own folder: the player may have chosen a telling place for it.</param>
    /// <param name="privateNames">The user's and the computer's names.</param>
    public Privacy(string gameFolder, IEnumerable<string?> privateNames)
    {
        string folder = gameFolder.TrimEnd('\\', '/');
        if (folder.Length > ShortestName)
        {
            // as written, with the other slash, and as a quoted string has it
            folders.AddRange(new[] { folder, folder.Replace('\\', '/'), folder.Replace("\\", "\\\\") }.Distinct());
        }
        // the longest first: a computer is often named after its user
        string[] known = privateNames.Where(n => n is { Length: >= ShortestName }).OrderByDescending(n => n!.Length).Select(n => Regex.Escape(n!)).Distinct().ToArray();
        names = known.Length == 0 ? null : new Regex($@"(?<!\w)(?:{string.Join("|", known)})(?!\w)", RegexOptions.IgnoreCase);
    }

    public string Clean(string text)
    {
        foreach (string folder in folders)
        {
            text = text.Replace(folder, Game, StringComparison.OrdinalIgnoreCase);
        }
        text = UserFolder.Replace(text, "$1" + User);
        text = OneDrive.Replace(text, "$1");
        text = MailAddress.Replace(text, Mail);
        text = SteamFolder.Replace(text, "$1" + Account);
        text = LongId.Replace(text, Account);
        return names?.Replace(text, User) ?? text;
    }
}
