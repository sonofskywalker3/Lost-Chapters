using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// The log a player sends (<see cref="PlayerLog"/>): what the game, its mods and this one's parts were at the start,
/// then what happens (ReportPlay.cs), with every problem BepInEx is told of, this mod's or not. It reads what is
/// logged anyway, so the parts say things once, through <see cref="Plugin.Log"/>. Nothing here may disturb the
/// game: without a file to write to, the mod runs without this log.
/// </summary>
internal static class Report
{
    private const string WineVersionExport = "wine_get_version";
    private static readonly string[] GameFiles = { "GameAssembly.dll" };
    private const string Metadata = "il2cpp_data/Metadata/global-metadata.dat";

    private static readonly LineLimiter limiter = new();
    private static readonly HookReasons hookReasons = new();
    private static PlayerLog? log;
    private static bool ended;

    internal static StartResult Result { get; } = new();

    /// <summary>Where the party is, for problems from any thread: kept up to date by ReportPlay.cs.</summary>
    internal static volatile string Where = "start-up";

    internal static void Begin(string version)
    {
        try
        {
            var privacy = new Privacy(Paths.GameRootPath, new[] { Environment.UserName, Environment.UserDomainName, Environment.MachineName });
            log = PlayerLog.Open(Paths.BepInExRootPath, privacy.Clean, () => DateTime.Now);
        }
        catch (Exception e)
        {
            Plugin.Log.LogWarning($"log: {PlayerLog.FileName} cannot be written: {e.Message}");
        }
        Say("game copy", () => $"mod: Soul of Chaos {ShortVersion(version)}");
        Say("game version", () => $"game: {Application.productName} {Application.version}, Unity {Application.unityVersion}, {GameCopy.Describe(Paths.GameRootPath)}");
        Say("game files", () => "game files: " + string.Join(", ", GameFiles.Append(Path.Combine(DataFolder() ?? "", Metadata)).Select(f => GameCopy.Size(Paths.GameRootPath, f))));
        Say("system", () => $"system: {RuntimeInformation.OSDescription}{Wine()}");
        Say("folder", () => $"game folder: {Path.GetFileName(Paths.GameRootPath)}, its path is {Paths.GameRootPath.Length} characters long{(Paths.GameRootPath.All(char.IsAscii) ? "" : ", not all plain letters")}");
        Say("loader", () => $"BepInEx {Paths.BepInExVersion}");
        Say("earlier problems", EarlierProblems);
        BepInEx.Logging.Logger.Listeners.Add(new Listener());
        // the plugins after this one are not loaded yet
        Say("mods", () => { IL2CPPChainloader.Instance.Finished += OtherMods; return null; });
    }

    /// <summary>One line of the log, whose own failure is one too.</summary>
    internal static void Say(string what, Func<string?> line)
    {
        try
        {
            if (line() is { } text)
            {
                log?.Line(text);
            }
        }
        catch (Exception e)
        {
            log?.Line($"{what}: not known ({e.GetType().Name}: {e.Message})");
        }
    }

    internal static void NewMap() => limiter.NewMap();

    internal static string? DataFolder() => Directory.GetDirectories(Paths.GameRootPath, "*_Data").FirstOrDefault();

    /// <summary>Installs one part and writes down how that went.</summary>
    internal static bool Part(string name, Action install, bool matters = true)
    {
        hookReasons.Start();
        try
        {
            install();
            Result.Started(name);
            log?.Line($"part {name}: installed"); // that it does its work shows only in play
            return true;
        }
        catch (Exception e)
        {
            string reason = StartResult.Reason(e, hookReasons.Said);
            Result.Failed(name, matters);
            log?.Line($"part {name}: FAILED: {reason}");
            Plugin.Log.LogError($"{name}: not installed: {e}");
            return false;
        }
        finally
        {
            hookReasons.Stop();
        }
    }

    /// <summary>Found out after the start: a part does not do its work.</summary>
    /// <param name="line">What that means for the player.</param>
    internal static void NotWorking(string part, string line)
    {
        Result.NotWorking(part);
        Plugin.Log.LogError(line);
        if (ended)
        {
            End();
        }
    }

    /// <summary>The mod stays out of the game.</summary>
    /// <param name="advice">What the player can do about it.</param>
    internal static void NotLoaded(string reason, string? advice = null)
    {
        Result.NotLoaded(reason);
        Plugin.Log.LogError($"{reason}: Soul of Chaos is not loaded{(advice == null ? "" : $"; {advice}")}");
        if (ended)
        {
            End();
        }
    }

    /// <summary>The start report is whole; what is found out later brings its result line again.</summary>
    internal static void End()
    {
        ended = true;
        log?.Line(Result.Summary);
    }

    /// <summary>What went wrong before this plugin was loaded (Magicite comes first), from BepInEx's own log.</summary>
    private static string? EarlierProblems()
    {
        DiskLogListener? disk = BepInEx.Logging.Logger.Listeners.OfType<DiskLogListener>().FirstOrDefault();
        if (disk == null)
        {
            return "earlier problems: not known, BepInEx writes no log file";
        }
        disk.LogWriter.Flush();
        using var reader = new StreamReader(new FileStream(PathOf(disk.LogWriter), FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete));
        foreach (string problem in EarlierLog.Problems(reader))
        {
            if (limiter.Take(problem, true) is { } line)
            {
                log?.Problem($"[before this mod] {line}");
            }
        }
        return null;
    }

    /// <summary>The file this launch logs to: another number than the usual when a second copy of the game holds that.</summary>
    private static string PathOf(TextWriter writer)
    {
        const string Wrapped = "_out"; // what TextWriter.Synchronized wraps, by .NET's name for it
        var inner = writer as StreamWriter ?? AccessTools.Field(writer.GetType(), Wrapped)?.GetValue(writer) as StreamWriter;
        return (inner?.BaseStream as FileStream)?.Name ?? Path.Combine(Paths.BepInExRootPath, "LogOutput.log");
    }

    private static string ShortVersion(string version)
    {
        const int CommitLength = 12;
        int plus = version.IndexOf('+');
        return plus < 0 || version.Length <= plus + CommitLength
            ? version
            : $"{version[..plus]}, commit {version.Substring(plus + 1, CommitLength)}";
    }

    /// <summary>Under Proton (Linux, Steam Deck) the system calls itself Windows; its ntdll knows better.</summary>
    private static string Wine()
    {
        if (!NativeLibrary.TryLoad("ntdll", out IntPtr ntdll) || !NativeLibrary.TryGetExport(ntdll, WineVersionExport, out IntPtr export))
        {
            return "";
        }
        var version = Marshal.GetDelegateForFunctionPointer<WineVersion>(export);
        return $", run by Wine or Proton {Marshal.PtrToStringAnsi(version())}";
    }

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate IntPtr WineVersion();

    private static void OtherMods() => Say("mods", () =>
    {
        IL2CPPChainloader loader = IL2CPPChainloader.Instance;
        IEnumerable<string> mods = loader.Plugins.Values.Select(p => $"{p.Metadata.Name} {p.Metadata.Version}{(p.Instance == null ? " (NOT RUNNING)" : "")}");
        string problems = string.Join("; ", loader.DependencyErrors);
        return $"mods: {string.Join(", ", mods)}{(problems.Length > 0 ? $"\nnot loaded: {problems}" : "")}";
    });

    /// <summary>What Harmony says while a part is installed: it names the method it did not find, the exception does not.</summary>
    private sealed class HookReasons
    {
        internal const string Source = "HarmonyX";
        private readonly List<string> said = new();
        private bool on;

        internal IReadOnlyList<string> Said => said;

        internal void Start()
        {
            said.Clear();
            on = true;
        }

        internal void Stop() => on = false;

        internal void Add(string text)
        {
            if (on)
            {
                said.Add(text);
            }
        }
    }

    /// <summary>Reads along with BepInEx's own log.</summary>
    private sealed class Listener : ILogListener
    {
        private const LogLevel Problems = LogLevel.Fatal | LogLevel.Error;
        private const string Unity = "Unity";
        // the mods this one works with, whose ordinary lines say what they did with it
        private static readonly HashSet<string> Partners = new(StringComparer.Ordinal) { "Soul of Chaos", "Save Rescue", "Mod Saves", "Magicite Loader", "Syldra" };

        public LogLevel LogLevelFilter => Problems | LogLevel.Warning | LogLevel.Message | LogLevel.Info;

        public void LogEvent(object sender, LogEventArgs e)
        {
            try
            {
                string source = e.Source.SourceName, text = $"{e.Data}";
                if (source == HookReasons.Source)
                {
                    hookReasons.Add(text);
                }
                bool problem = (e.Level & Problems) != 0;
                // the game itself warns of much that is of no use here
                bool wanted = problem || Partners.Contains(source) || (e.Level == LogLevel.Warning && source != Unity);
                if (!wanted || limiter.Take(text, problem) is not { } line)
                {
                    return;
                }
                if (problem)
                {
                    log?.Problem($"[{Where}] [{source}] {line}");
                }
                else
                {
                    log?.Line($"[{source}] {line}");
                }
            }
            catch (Exception)
            {
                // a line that cannot be written may not stop what is being logged; logging it here would come back here
            }
        }

        public void Dispose() => log?.Close();
    }
}
