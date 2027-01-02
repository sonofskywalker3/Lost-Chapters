using System;
using System.Collections.Generic;
using System.Text.Json;
using HarmonyLib;
using Last.Battle;
using Last.UI;
using UnityEngine;
using Cursor = Last.UI.Cursor;

namespace SoulOfChaos;

/// <summary>
/// The pointing hand at the Phantom Train. FF1 PR's hand stands left of its target and points right;
/// the train comes in from the screen's left edge and has no room there. In Dawn of Souls the hand stands before its
/// nose and points back at it, and so it does here, for this one monster. <c>hands.json</c>
/// (scripts/soc_hand.py) has the monster and the two numbers of its row, which bring the fingertip to the place.
///
/// Every hand in a battle is put in its place by one of three routines, each time it is shown or moves: at an enemy, at
/// a party member, at the one whose turn it is. Each time it is turned or turned back, so nothing has to be undone
/// after the battle. The game itself scales only the picture inside the hand (Cursor.SetScale, rva 0x94ff60).
/// </summary>
internal static class Hands
{
    private const string File = "hands.json";
    /// <summary>From the end of the hand's box to its fingertip, in units of the UI: two pixels of a picture.</summary>
    private const float Short = 10f;
    private static readonly Dictionary<int, (int X, int Y)> turned = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = System.IO.Path.Combine(modFolder, File);
        if (!System.IO.File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(System.IO.File.ReadAllText(path)))
        {
            foreach (JsonProperty monster in doc.RootElement.EnumerateObject())
            {
                turned[int.Parse(monster.Name)] = (monster.Value[0].GetInt32(), monster.Value[1].GetInt32());
            }
        }
        // these first: a hand turned at the train must be turned back wherever it goes
        foreach (string player in new[] { nameof(BattleCursorUtility.SetTargetPlayer), nameof(BattleCursorUtility.SetSelectedPlayer) })
        {
            harmony.Patch(AccessTools.Method(typeof(BattleCursorUtility), player), postfix: new HarmonyMethod(typeof(Hands), nameof(AtPlayer)));
        }
        harmony.Patch(
            AccessTools.Method(typeof(BattleCursorUtility), nameof(BattleCursorUtility.SetTargetEnemy)),
            postfix: new HarmonyMethod(typeof(Hands), nameof(AtEnemy)));
    }

    /// <summary>The two numbers of the row, when they were put right for a sprite pack's picture (Packs.cs).</summary>
    internal static void Moved(int monster, int x, int y)
    {
        if (turned.ContainsKey(monster))
        {
            turned[monster] = (x, y);
        }
    }

    private static void AtPlayer(Cursor targetCursor) => Turn(targetCursor, null);

    private static void AtEnemy(Cursor targetCursor, BattleEnemyData data) => Turn(targetCursor, data);

    private static void Turn(Cursor hand, BattleEnemyData? enemy)
    {
        try
        {
            if (hand == null)
            {
                return;
            }
            Transform place = hand.transform;
            Vector3 scale = place.localScale;
            bool left = PointsLeft(enemy);
            if (left != scale.x < 0)
            {
                scale.x = -scale.x;
                place.localScale = scale;
            }
            if (left)
            {
                // turned about its middle; on, so that the fingertip is where it was
                Vector3 at = place.localPosition;
                at.x += hand.Rect.sizeDelta.x - 2 * Short;
                place.localPosition = at;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hands: {e}");
        }
    }

    /// <summary>Not when the row has other numbers: a sprite pack's own table places the hand for the pack's picture.</summary>
    private static bool PointsLeft(BattleEnemyData? enemy) =>
        enemy?.MonsterMaster is { } monster
        && turned.TryGetValue(monster.Id, out (int X, int Y) own)
        && (monster.CursorXPosition, monster.CursorYPosition) == own;
}
