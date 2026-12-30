using System;
using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>The line of a chapel that asks whom to raise. FF1 PR's command for the choice of members names
/// it itself (<see cref="TheirKey"/>), the same for every chapel. The mod's chapel writes its own line's key
/// beside the command's name (scripts/soc_inns.py chapel_script), where FF1 PR's chapels have nothing: the
/// key answers for FF1 PR's once, while that command runs, so no other chapel's line changes.</summary>
public sealed class RaiseLine
{
    /// <summary>The key FF1 PR's command names (SystemCall.Current.SelectRaise, FF1 PR 1.2.1.0).</summary>
    public const string TheirKey = "MSG_MAP0A01_07";
    private const string OwnKeys = "MSG_SOC_";
    private const int KeyPlace = 1; // among the command's texts; 0 is its name

    private string? own;

    /// <summary>The command starts, or goes on (it runs again each frame until a member is chosen).</summary>
    public void Enter(IReadOnlyList<string?>? texts)
    {
        string? key = texts != null && texts.Count > KeyPlace ? texts[KeyPlace] : null;
        own = key != null && key.StartsWith(OwnKeys, StringComparison.Ordinal) ? key : null;
    }

    /// <summary>The command has returned.</summary>
    public void Leave() => own = null;

    /// <summary>The key to show for the one a message window is asked for.</summary>
    public string? For(string? asked)
    {
        if (own == null || asked != TheirKey)
        {
            return asked;
        }
        string key = own;
        own = null;
        return key;
    }
}
