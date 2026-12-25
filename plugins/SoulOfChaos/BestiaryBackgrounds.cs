using HarmonyLib;
using Last.Scene;

namespace SoulOfChaos;

/// <summary>
/// The mod's backgrounds in the bestiary, the title screen's and the menu's (the pictures: Backgrounds.cs). The two
/// classes hooked here are coroutines the compiler named and numbered, so another build of the game may not have
/// them under these names. A class that names a missing one cannot be used at all: they are named in this one only.
/// </summary>
internal static class BestiaryBackgrounds
{
    internal static void Install(Harmony harmony)
    {
        if (!Backgrounds.Any)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(ExtraLibraryInfo._LoadBackgroundAsset_d__38), "MoveNext"),
            postfix: new HarmonyMethod(typeof(BestiaryBackgrounds), nameof(BestiaryPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(MenuExtraLibraryInfo._LoadBackgroundAsset_d__37), "MoveNext"),
            postfix: new HarmonyMethod(typeof(BestiaryBackgrounds), nameof(MenuBestiaryPostfix))
        );
    }

    /// <summary>The bestiary's coroutine has put its background in place (its last step returns false).</summary>
    private static void BestiaryPostfix(ExtraLibraryInfo._LoadBackgroundAsset_d__38 __instance, bool __result)
    {
        if (!__result)
        {
            Backgrounds.SwapInBestiary(__instance.backgroundId, () => __instance.__4__this?.backgroundObject);
        }
    }

    private static void MenuBestiaryPostfix(MenuExtraLibraryInfo._LoadBackgroundAsset_d__37 __instance, bool __result)
    {
        if (!__result)
        {
            Backgrounds.SwapInBestiary(__instance.backgroundId, () => __instance.__4__this?.backgroundObject);
        }
    }
}
