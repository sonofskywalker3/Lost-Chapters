using System;
using System.Collections.Generic;
using System.Linq;
using FfprShared;

namespace SoulOfChaos.Core;

/// <summary>
/// What became of the mod at this start: not loaded at all, or loaded with each of its parts in or out. When
/// anything is wrong the player is told once in the game, with the name of the file to send.
/// </summary>
public sealed class StartResult
{
    private const string Folder = "BepInEx";

    private static readonly Dictionary<int, string> notLoaded = new()
    {
        [MessageLanguage.En] =
            "Soul of Chaos could not start. Your own game is not changed.\n"
            + $"To get help, please send the file {PlayerLog.FileName}\n"
            + $"from the {Folder} folder in the game's folder.",
        [MessageLanguage.De] =
            "Soul of Chaos konnte nicht starten. Dein eigenes Spiel ist unverändert.\n"
            + $"Schicke für Hilfe bitte die Datei {PlayerLog.FileName}\n"
            + $"aus dem Ordner {Folder} im Ordner des Spiels.",
        [MessageLanguage.Fr] =
            "Soul of Chaos n'a pas pu démarrer. Votre jeu n'est pas modifié.\n"
            + $"Pour obtenir de l'aide, envoyez le fichier {PlayerLog.FileName}\n"
            + $"du dossier {Folder}, dans le dossier du jeu.",
        [MessageLanguage.It] =
            "Soul of Chaos non si è avviata. Il tuo gioco non è cambiato.\n"
            + $"Per ricevere aiuto, invia il file {PlayerLog.FileName}\n"
            + $"dalla cartella {Folder} nella cartella del gioco.",
        [MessageLanguage.Es] =
            "Soul of Chaos no ha podido iniciarse. Tu juego no ha cambiado.\n"
            + $"Para recibir ayuda, envía el archivo {PlayerLog.FileName}\n"
            + $"de la carpeta {Folder}, en la carpeta del juego.",
        [MessageLanguage.Ja] =
            "Soul of Chaosを開始できませんでした。ゲーム本編はそのまま遊べます。\n"
            + $"お問い合わせの際は、ゲームのフォルダ内の{Folder}フォルダにある\n"
            + $"{PlayerLog.FileName}を送ってください。",
    };

    private static readonly Dictionary<int, string> partsFailed = new()
    {
        [MessageLanguage.En] =
            "Some parts of Soul of Chaos could not start, so its dungeons may not work as they should.\n"
            + $"To get help, please send the file {PlayerLog.FileName}\n"
            + $"from the {Folder} folder in the game's folder.",
        [MessageLanguage.De] =
            "Teile von Soul of Chaos konnten nicht starten. Seine Dungeons laufen vielleicht nicht richtig.\n"
            + $"Schicke für Hilfe bitte die Datei {PlayerLog.FileName}\n"
            + $"aus dem Ordner {Folder} im Ordner des Spiels.",
        [MessageLanguage.Fr] =
            "Des parties de Soul of Chaos n'ont pas pu démarrer : ses donjons peuvent mal fonctionner.\n"
            + $"Pour obtenir de l'aide, envoyez le fichier {PlayerLog.FileName}\n"
            + $"du dossier {Folder}, dans le dossier du jeu.",
        [MessageLanguage.It] =
            "Alcune parti di Soul of Chaos non si sono avviate: i suoi dungeon potrebbero non funzionare bene.\n"
            + $"Per ricevere aiuto, invia il file {PlayerLog.FileName}\n"
            + $"dalla cartella {Folder} nella cartella del gioco.",
        [MessageLanguage.Es] =
            "Partes de Soul of Chaos no han podido iniciarse: sus mazmorras pueden no funcionar bien.\n"
            + $"Para recibir ayuda, envía el archivo {PlayerLog.FileName}\n"
            + $"de la carpeta {Folder}, en la carpeta del juego.",
        [MessageLanguage.Ja] =
            "Soul of Chaosの一部を開始できませんでした。ダンジョンが正しく動かないことがあります。\n"
            + $"お問い合わせの際は、ゲームのフォルダ内の{Folder}フォルダにある\n"
            + $"{PlayerLog.FileName}を送ってください。",
    };

    private readonly List<string> failed = new();
    private int parts;
    private string? refused;

    public void Started(string part) => parts++;

    /// <param name="matters">False for a part only the log itself needs: the player is not told of it.</param>
    public void Failed(string part, bool matters = true)
    {
        parts++;
        if (matters)
        {
            failed.Add(part);
        }
    }

    /// <summary>A part that went in, or did not, turns out not to do its work.</summary>
    public void NotWorking(string part)
    {
        if (!failed.Contains(part))
        {
            failed.Add(part);
        }
    }

    /// <summary>The mod stays out of the game; the first reason stands.</summary>
    public void NotLoaded(string reason) => refused ??= reason;

    public bool Loaded => refused == null;

    /// <summary>One line for the end of the start report.</summary>
    public string Summary =>
        refused != null ? $"RESULT: NOT LOADED: {refused}"
        : failed.Count > 0 ? $"RESULT: {failed.Count} of {parts} parts FAILED: {string.Join(", ", failed)}"
        : $"RESULT: OK, all {parts} parts installed";

    /// <summary>What the player is told in the game, or null when all is well.</summary>
    public string? Message(int language) =>
        refused != null ? MessageLanguage.Pick(notLoaded, language)
        : failed.Count > 0 ? MessageLanguage.Pick(partsFailed, language)
        : null;

    /// <summary>Why a part failed, in one line: what the hook library said of a missing method, then the exception.</summary>
    public static string Reason(Exception e, IEnumerable<string> said)
    {
        Exception first = e.GetBaseException();
        string message = first.Message.Split('\n')[0].Trim();
        return string.Join("; ", said.Select(s => s.Split('\n')[0].Trim()).Append($"{first.GetType().Name}: {message}"));
    }
}
