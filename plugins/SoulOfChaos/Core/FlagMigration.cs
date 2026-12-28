using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>A save's flag bits, as FF1 PR keeps them: 1024 scenario and 1024 treasure bits.</summary>
public interface IFlagBits
{
    int Scenario(int bit);
    void SetScenario(int bit, int value);
    int Treasure(int bit);
    void SetTreasure(int bit, int value);
    /// <summary>Puts back one of FF1 PR's own treasure bits (513-520) that the old layout rewrote.</summary>
    void RepairTreasure(int bit, int value);
}

/// <summary>How the mod's flags moved (scripts/soc_flags.py <c>migration()</c>, visits.json).</summary>
public sealed record MigrationPlan(
    int LayoutFlag,
    IReadOnlyList<(int Old, int New)> ScenarioMoves,
    int SharedFirst,
    int SharedLast,
    IReadOnlyList<(int Old, int New)> ChestMoves,
    IReadOnlyList<(int Bit, int Story)> TreasureRepairs,
    IReadOnlyList<int> OldWhisperwindChests
);

/// <summary>What <see cref="FlagMigration.Run"/> found.</summary>
public enum MigrationResult
{
    /// <summary>In the new layout already.</summary>
    AlreadyNew,
    /// <summary>It held nothing of the old layout (a new game's first save, or one from before the mod): marked only.</summary>
    NothingToMove,
    Moved,
}

/// <summary>
/// Moves a save made before 2026-11-30 into the mod's new flag layout, once. The old layout kept the
/// mod's scenario flags at 800-1023, where 901-927 are also FF1 PR's world-map place flags, and four
/// chest flags on the game's vehicle flags (treasure 516-519), which a Whisperwind visit rewrote.
/// <list type="bullet">
/// <item>A save already in the new layout (its layout flag set) is left alone.</item>
/// <item>The mod-only old bits: each set one sets its new bit and is cleared (a bit the new build
/// already set stays set, so a save the new build touched loses nothing).</item>
/// <item>The old bits that are also place flags: on a floor of a visit in progress they are the
/// mod's (it cleared them when the visit began, and no place map can be entered during one), so they
/// are copied; anywhere else they are the game's and only the game's.</item>
/// <item>The chest flags of a visit in progress move with them.</item>
/// <item>If a Whisperwind visit ever ran on the old layout, the eight treasure bits it rewrote are
/// set back from the story flags the game sets with them (vehicles, the warp cube...).</item>
/// </list>
/// </summary>
public static class FlagMigration
{
    public const int Always = -1;

    /// <summary>Migrates if needed, and says what it found. <paramref name="onVisitFloor"/>: the save is on a
    /// floor (not the entrance) of a visit in progress.</summary>
    public static MigrationResult Run(IFlagBits f, MigrationPlan p, bool onVisitFloor)
    {
        if (f.Scenario(p.LayoutFlag) != 0)
        {
            return MigrationResult.AlreadyNew;
        }
        bool whisperwindTouched = p.OldWhisperwindChests.Any(b => f.Treasure(b) != 0);
        bool Shared(int old) => old >= p.SharedFirst && old <= p.SharedLast;
        bool held = whisperwindTouched
            || p.ScenarioMoves.Any(m => (onVisitFloor || !Shared(m.Old)) && f.Scenario(m.Old) != 0)
            || (onVisitFloor && p.ChestMoves.Any(m => f.Treasure(m.Old) != 0));
        foreach (var (old, @new) in p.ScenarioMoves)
        {
            if (Shared(old))
            {
                if (onVisitFloor)
                {
                    f.SetScenario(@new, f.Scenario(old));
                }
                continue;
            }
            if (f.Scenario(old) != 0)
            {
                f.SetScenario(@new, 1);
                f.SetScenario(old, 0);
            }
        }
        if (onVisitFloor)
        {
            foreach (var (old, @new) in p.ChestMoves)
            {
                f.SetTreasure(@new, f.Treasure(old));
            }
        }
        if (whisperwindTouched)
        {
            foreach (var (bit, story) in p.TreasureRepairs)
            {
                f.RepairTreasure(bit, story == Always ? 1 : f.Scenario(story));
            }
        }
        f.SetScenario(p.LayoutFlag, 1);
        return held ? MigrationResult.Moved : MigrationResult.NothingToMove;
    }
}
