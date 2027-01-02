using Last.Interpreter;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// The only code in the plugin that writes the save's flags and variables (the rule is
/// tests/test_soc_base_state_guard.py). <see cref="Set"/> refuses FF1 PR's own bits
/// (<see cref="BaseState"/>), so no stay, visit or roll can leave the base game changed.
/// </summary>
internal static class ModStorage
{
    /// <summary>Writes one of the mod's own flags or variables; FF1 PR's own are refused and logged.</summary>
    internal static void Set(DataStorage? storage, DataStorage.Category category, int index, int value)
    {
        if (storage == null)
        {
            return;
        }
        if (!Kind(category, out StoreKind kind) || BaseState.IsBase(kind, index))
        {
            Plugin.Log.LogError($"storage: refused a write of {value} to FF1 PR's own {category} {index}");
            return;
        }
        storage.Set(category, index, value);
    }

    // ---- RepairBase: the one block that writes FF1 PR's own state ----
    // It only puts back the PLAYER'S OWN values in a save that an older build of this mod changed:
    // Migration.cs (treasure 513-520 from their story flags, the flag layout before 2026-11-30) and
    // Vehicles.cs (the ship and airship release flags kept aside by a small-world stay saved by a build before 2026-12-01).
    // Nothing else may call it; the guard test names the callers.
    internal static void RepairBase(DataStorage storage, DataStorage.Category category, int index, int value, string why)
    {
        Plugin.Log.LogInfo($"storage: {why}: {category} {index} put back to {value}");
        storage.Set(category, index, value);
    }
    // ---- end of RepairBase ----

    private static bool Kind(DataStorage.Category category, out StoreKind kind)
    {
        kind = category switch
        {
            DataStorage.Category.kScenarioFlag1 => StoreKind.Scenario,
            DataStorage.Category.kTreasureFlag1 => StoreKind.Treasure,
            DataStorage.Category.kScenarioVariable => StoreKind.Variable,
            _ => (StoreKind)(-1),
        };
        return kind >= StoreKind.Scenario;
    }
}
