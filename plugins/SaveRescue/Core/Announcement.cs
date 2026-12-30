using System.Collections.Generic;
using System.Text.Json;
using FfprShared;

namespace SaveRescue.Core;

/// <summary>
/// What to tell the player, and when: once, when the party can first be moved after a changed save is loaded. All save files are
/// read for the title's list; which one is loaded shows when the game takes in its map text, so a changed save says
/// there, in a field of its own, what was done. The game passes over a field it does not know and never writes it.
/// </summary>
public sealed class Announcement
{
    internal const string Note = "saveRescue";
    private const string Moved = "moved", Removed = "removed", Both = "moved removed";
    private string? next;

    private sealed record Lines(string Why, string Both, string Moved, string Removed, string Undo);

    // Save Rescue works with the mod gone, so it cannot take its lines from the mod's text
    private static readonly Dictionary<int, Lines> texts = new()
    {
        [MessageLanguage.En] = new(
            "This save was made with a mod that is not installed or could not start.",
            "Your party was moved outside and its items from the mod were removed.",
            "Your party was moved outside.",
            "Your party's items from the mod were removed.",
            "To undo this, get the mod working again before you save."),
        [MessageLanguage.De] = new(
            "Dieser Spielstand wurde mit einer Mod erstellt, die fehlt oder nicht starten konnte.",
            "Die Gruppe wurde nach draußen gebracht, ihre Gegenstände aus der Mod wurden entfernt.",
            "Die Gruppe wurde nach draußen gebracht.",
            "Die Gegenstände der Gruppe aus der Mod wurden entfernt.",
            "Um das rückgängig zu machen, bring die Mod wieder zum Laufen, bevor du speicherst."),
        [MessageLanguage.Fr] = new(
            "Cette sauvegarde a été faite avec un mod absent ou qui n'a pas pu démarrer.",
            "Le groupe a été placé à l'extérieur et ses objets du mod ont été retirés.",
            "Le groupe a été placé à l'extérieur.",
            "Les objets du mod que le groupe possédait ont été retirés.",
            "Pour annuler cela, faites de nouveau fonctionner le mod avant de sauvegarder."),
        [MessageLanguage.It] = new(
            "Questo salvataggio è stato fatto con una mod che manca o non si è avviata.",
            "Il gruppo è stato portato all'esterno e i suoi oggetti della mod sono stati rimossi.",
            "Il gruppo è stato portato all'esterno.",
            "Gli oggetti della mod posseduti dal gruppo sono stati rimossi.",
            "Per annullare, fai funzionare di nuovo la mod prima di salvare."),
        [MessageLanguage.Es] = new(
            "Esta partida se guardó con un mod que falta o no ha podido iniciarse.",
            "El grupo ha sido llevado al exterior y se han quitado sus objetos del mod.",
            "El grupo ha sido llevado al exterior.",
            "Se han quitado los objetos del mod que tenía el grupo.",
            "Para deshacerlo, haz que el mod vuelva a funcionar antes de guardar."),
        [MessageLanguage.Ja] = new(
            "このセーブデータは、今は入っていないか、起動しなかったMODで作られたものです。",
            "パーティを外に移動し、MODのアイテムを取り除きました。",
            "パーティを外に移動しました。",
            "MODのアイテムを取り除きました。",
            "元に戻すには、セーブする前にMODが動くようにしてください。"),
    };

    internal static string NoteFor(bool moved, bool removed) => moved && removed ? Both : moved ? Moved : Removed;

    public bool Waiting => next != null;

    public void Loaded(string? mapText)
    {
        next = null;
        if (mapText == null || !mapText.Contains(Note))
        {
            return;
        }
        using JsonDocument map = JsonDocument.Parse(mapText);
        next = map.RootElement.TryGetProperty(Note, out JsonElement note) ? note.GetString() : null;
    }

    /// <summary>The message for the save just loaded, once, in the game's language; null when there is nothing to say.</summary>
    public string? Take(int language = MessageLanguage.En)
    {
        Lines lines = MessageLanguage.Pick(texts, language);
        string? what = next switch
        {
            Both => lines.Both,
            Moved => lines.Moved,
            Removed => lines.Removed,
            _ => null,
        };
        next = null;
        return what == null ? null : $"{lines.Why}\n{what}\n{lines.Undo}";
    }
}
