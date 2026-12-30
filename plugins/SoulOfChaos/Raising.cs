using System;
using HarmonyLib;
using Last.Interpreter;
using Last.Management;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Whisperwind's chapel asks whom to raise in Dawn of Souls' words (its event 0x138A, dialogue 263, from the
/// player's ROM in each language). FF1 PR's script command for the choice of members
/// (<c>SystemCall.Current.SelectRaise</c>) plays its own line by a key written in its code; read there, FF1
/// PR 1.2.1.0. While that command runs for a script that carries a line of the mod's, the key the message
/// window is given is the mod's (<see cref="RaiseLine"/>). Nothing of FF1 PR's is changed, so its own
/// chapels keep its line and there is nothing to put back.
/// </summary>
internal static class Raising
{
    private static readonly RaiseLine line = new();

    internal static void Install(Harmony harmony)
    {
        // the window first: hooked alone it changes nothing
        harmony.Patch(
            AccessTools.Method(typeof(MessageWindowClient), nameof(MessageWindowClient.Play)),
            prefix: new HarmonyMethod(typeof(Raising), nameof(PlayPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(Last.Interpreter.Instructions.SystemCall.Current), nameof(Last.Interpreter.Instructions.SystemCall.Current.SelectRaise)),
            prefix: new HarmonyMethod(typeof(Raising), nameof(SelectPrefix)),
            finalizer: new HarmonyMethod(typeof(Raising), nameof(SelectFinalizer))
        );
        Plugin.Log.LogInfo("raising: the chapel asks whom to raise in Dawn of Souls' words");
    }

    private static void SelectPrefix(MainCore mc)
    {
        try
        {
            line.Enter((string[]?)mc?.currentInstruction?.operands?.sValues);
        }
        catch (Exception e)
        {
            line.Leave();
            Plugin.Log.LogError($"raising: {e}");
        }
    }

    // a finalizer, so that a failure in the command leaves nothing for the next chapel
    private static void SelectFinalizer() => line.Leave();

    private static void PlayPrefix(ref string messageId)
    {
        string? key = line.For(messageId);
        if (key != null && key != messageId)
        {
            Plugin.Log.LogInfo($"raising: {messageId} reads {key}");
            messageId = key;
        }
    }
}
