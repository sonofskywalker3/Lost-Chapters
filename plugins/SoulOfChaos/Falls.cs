using System;
using System.Collections.Generic;
using System.Globalization;
using HarmonyLib;
using Last.Battle;
using Last.Battle.Effect;
using Last.Management;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// The target of a walk (<see cref="EffectChange"/>, Wormhole). Out of sight it lies down, so that it
/// comes back already beaten as in Dawn of Souls. From its first step until it is back it has no shadow: the shadow
/// would stay on the ground where it stood (FF1 PR draws none under one who is off their place, either).
/// FF1 PR's reaction moves the target alone; its pose is changed only once the whole effect is over.
/// A walk that does this holds an empty part whose name begins with <see cref="Mark"/>; every other effect is left alone.
/// </summary>
internal static class Falls
{
    private const string Mark = "SoulOfChaosFall";

    /// <summary>The shadows this class does not let be drawn, by their picture: only those are drawn again.</summary>
    private static readonly HashSet<int> away = new();

    /// <summary>The one of the party that is drawn by the part the last walk moved, and that part.</summary>
    private static (int Part, BattlePlayerEntity? Member) last;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(EffectReactionEntityMovePosition), nameof(EffectReactionEntityMovePosition.UpdateReactionTransform)),
            postfix: new HarmonyMethod(typeof(Falls), nameof(UpdatePostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EffectReactionEntityMovePosition), nameof(EffectReactionEntityMovePosition.EndReactionTransform)),
            postfix: new HarmonyMethod(typeof(Falls), nameof(EndPostfix))
        );
    }

    /// <param name="gone">At which share of the walk's time the target is out of sight, and at which it is back on
    /// the ground.</param>
    internal static void Put(GameObject effect, Vector2 gone)
    {
        // the part draws nothing: its name carries the two shares to the effect the game makes from this copy (its
        // place does not: the game moves an effect's parts when it plays it)
        var mark = new GameObject(FormattableString.Invariant($"{Mark} {gone.x} {gone.y}"));
        mark.transform.SetParent(effect.transform, false);
    }

    private static void UpdatePostfix(EffectReactionEntityMovePosition __instance, Transform target, float time)
    {
        try
        {
            if (target == null || GoneIn(__instance) is not { } gone || Drawn(target) is not { } member)
            {
                return;
            }
            if (time >= gone.x)
            {
                Lie(member);
            }
            if (time >= gone.y)
            {
                Show(member);
            }
            else if (Picture(member) is { enabled: true } shadow)
            {
                away.Add(shadow.GetInstanceID());
                shadow.enabled = false;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}"); // the target falls as it stood
        }
    }

    /// <summary>What <see cref="Put"/> has written into the effect that moves the target; none in another effect.</summary>
    private static Vector2? GoneIn(EffectReactionEntityMovePosition move)
    {
        Transform? effect = move.effectTransform;
        for (int i = 0; effect != null && i < effect.childCount; i++)
        {
            string[] told = effect.GetChild(i).name.Split(' ');
            if (told.Length == 3 && told[0] == Mark)
            {
                return new Vector2(float.Parse(told[1], CultureInfo.InvariantCulture), float.Parse(told[2], CultureInfo.InvariantCulture));
            }
        }
        return null;
    }

    /// <summary>An effect that is taken away half way (the battle is over) ends without its last update. The end of
    /// another effect's move is not the walk's.</summary>
    private static void EndPostfix(EffectReactionEntityMovePosition __instance, Transform target)
    {
        try
        {
            if (away.Count > 0 && target != null && GoneIn(__instance) != null && Drawn(target) is { } member)
            {
                Show(member);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"hits: {e}");
        }
    }

    /// <summary>
    /// The game may refuse the pose for a frame (its <c>SetIsDown</c> plays it only while nothing else is played), so
    /// it is asked of the animator itself, until it is there. Only one that is struck is moved: FF1 PR draws no
    /// ability on a target it misses.
    /// </summary>
    private static void Lie(BattlePlayerEntity member)
    {
        BattleAnimatorBase animator = member.AnimStateController.GetAnimator();
        if (animator.GetState() is not (BattleAnimatorBase.SpriteEntityState.DownStart or BattleAnimatorBase.SpriteEntityState.Down))
        {
            member.AnimStateController.SetIsDown(true);
            animator.ChangeState(BattleAnimatorBase.SpriteEntityState.DownStart);
        }
        member.SpriteAnimBattle.UpdateAnim(); // the game draws no new pose while an effect plays
    }

    private static BattlePlayerEntity? Drawn(Transform part)
    {
        int id = part.GetInstanceID();
        if (last.Part == id && last.Member != null)
        {
            return last.Member;
        }
        foreach (BattlePlayerEntity member in UnityEngine.Object.FindObjectsOfType<BattlePlayerEntity>())
        {
            if (member.CharacterSR != null && member.CharacterSR.transform.GetInstanceID() == id)
            {
                last = (id, member);
                return member;
            }
        }
        return null;
    }

    /// <summary>The shadow's picture. (Its object is switched on by the game in every frame, so that is no use.)</summary>
    private static MeshRenderer? Picture(BattlePlayerEntity member) => member.Shadow == null ? null : member.Shadow.MeshRenderer;

    private static void Show(BattlePlayerEntity member)
    {
        if (Picture(member) is { } shadow && away.Remove(shadow.GetInstanceID()))
        {
            shadow.enabled = true;
        }
    }
}
