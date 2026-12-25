using System.Collections.Generic;
using System.Linq;
using FfprShared;

namespace SoulOfChaos.Core;

/// <summary>
/// When to warn that Mod Saves is not installed (warn, do not
/// require). Once a launch, the first time the party can be moved on a Soul of Chaos map (FF1 PR map 900 and above), and only
/// while Mod Saves is absent; never again that launch, on any floor. Mod Saves is asked about at that moment,
/// not at start-up, since BepInEx may load it after this plugin.
/// The test switch (config Testing/TreatModSavesAsAbsent, off by default) makes the warning behave as if Mod
/// Saves were absent while it stays installed: the game check must never run without Mod Saves, which is what
/// keeps the test harness off the player's real save containers.
/// </summary>
public sealed class ModSavesWarning
{
    public const int FirstSocMap = 900;
    public const string ModSavesGuid = "sonofskywalker3.ffpr.modsaves";

    private static readonly Dictionary<int, string> texts = new()
    {
        [MessageLanguage.En] =
            "Mod Saves is not installed: saves made in Soul of Chaos go to your normal save files\n"
            + "and sync to the cloud. If you remove this mod, such a save opens outside its dungeons,\n"
            + "without its items.",
        [MessageLanguage.De] =
            "Mod Saves ist nicht installiert: Spielstände aus Soul of Chaos werden bei den normalen\n"
            + "gespeichert und in die Cloud übertragen. Wird diese Mod entfernt, öffnet sich ein solcher\n"
            + "Spielstand außerhalb ihrer Dungeons und ohne ihre Gegenstände.",
        [MessageLanguage.Fr] =
            "Mod Saves n'est pas installé : les sauvegardes faites dans Soul of Chaos rejoignent\n"
            + "vos sauvegardes normales et sont mises en ligne. Si vous retirez ce mod, une telle\n"
            + "sauvegarde s'ouvre hors de ses donjons, sans ses objets.",
        [MessageLanguage.It] =
            "Mod Saves non è installata: i salvataggi fatti in Soul of Chaos vanno tra quelli normali\n"
            + "e nel cloud. Se rimuovi questa mod, un salvataggio di questo tipo si apre fuori dai suoi\n"
            + "dungeon, senza i suoi oggetti.",
        [MessageLanguage.Es] =
            "Mod Saves no está instalado: las partidas guardadas en Soul of Chaos van con las\n"
            + "normales y se suben a la nube. Si quitas este mod, esas partidas se abren fuera de\n"
            + "sus mazmorras, sin sus objetos.",
        [MessageLanguage.Ja] =
            "Mod Savesが入っていません。Soul of Chaosのセーブデータは\n"
            + "通常のセーブデータと同じ場所に保存され、クラウドにも送られます。\n"
            + "このMODを外すと、そのデータはダンジョンの外から始まり、\n"
            + "MODのアイテムはなくなります。",
    };

    /// <summary>The message in the game's language (<see cref="MessageLanguage"/>).</summary>
    public static string Text(int language) => MessageLanguage.Pick(texts, language);

    private readonly bool treatAsAbsent;
    private bool done;

    public ModSavesWarning(bool treatAsAbsent = false)
    {
        this.treatAsAbsent = treatAsAbsent;
    }

    /// <summary>Whether Mod Saves is among the loaded plugins' ids (BepInEx's plugin table).</summary>
    public static bool Present(IEnumerable<string> loadedGuids) => loadedGuids.Contains(ModSavesGuid);

    /// <summary>Whether the question is settled for this launch: nothing more to say.</summary>
    public bool Asked => done;

    /// <summary>True exactly once a launch: the first Soul of Chaos map entered while Mod Saves is absent
    /// (or treated as absent by the test switch).</summary>
    public bool ShouldWarn(int mapId, System.Func<bool> modSavesPresent)
    {
        if (done || mapId < FirstSocMap)
        {
            return false;
        }
        done = true;  // asked once: present now means present for the launch
        return treatAsAbsent || !modSavesPresent();
    }
}
