using System;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>The answer for the mods' folders, looked for once while Magicite fills its list: it asks for the folders
/// again at each of some two thousand groups of files, and a look each time made the start seconds longer.</summary>
public sealed class FoldersOnce
{
    private readonly Func<string[], string[]> look;
    private string[]? asked;
    private string[] answer = Array.Empty<string>();

    public FoldersOnce(Func<string[], string[]> look) => this.look = look;

    /// <param name="looked">Whether this answer is a new one.</param>
    public string[] For(string[] folders, out bool looked)
    {
        looked = asked == null || !asked.SequenceEqual(folders);
        if (looked)
        {
            asked = answer = folders; // what stays when the look fails: it is not tried again at each group
            answer = look(folders);
        }
        return answer;
    }

    /// <summary>A new filling: files may have changed since the last, which may have failed half-way.</summary>
    public void Forget() => asked = null;
}
