using System;
using HarmonyLib;
using Il2CppSystem.Fade;
using Last.Management;
using UnityEngine;
using UnityEngine.UI;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// The way from a lost battle to the dungeon's entrance stays dark. FF1 PR comes back to the floor after a
/// battle and only then can be told to change the map (<see cref="WipeOut"/>): it has begun to show the floor when the
/// entrance takes its place, so the floor was seen for some frames and the entrance came with a jump. Dawn of Souls
/// goes from the battle straight to the entrance. A black picture of the mod's own lies over the screen from the end
/// of the battle's fade until the entrance is there and the game's own fade is over, and then lifts as fast as a map
/// change of FF1 PR's does. One that is not lifted in time goes by itself.
/// </summary>
internal static class Curtain
{
    private const string Name = "SoulOfChaosCurtain";
    private const float Dark = 0.99f;
    private const float Clear = 0.01f;
    private const float LiftSeconds = 0.2f; // FF1 PR's own fade at a map change
    private const float LongestSeconds = 20f;
    private const int OverEverything = short.MaxValue;

    private enum Step
    {
        Away,
        BattleEnds, // until the battle's own fade has reached black
        Hangs, // the floor, and then the entrance, are under it
        Lifts, // the entrance comes to light
    }

    private static Step step;
    private static int entrance;
    private static float since;
    private static GameObject? picture;
    private static Image? black;

    internal static void Install(Harmony harmony) =>
        harmony.Patch(
            AccessTools.Method(typeof(FadeManager), nameof(FadeManager.Update)),
            postfix: new HarmonyMethod(typeof(Curtain), nameof(UpdatePostfix))
        );

    /// <summary>A battle is lost, and its fade to black begins; <paramref name="map"/> is where the party wakes.</summary>
    internal static void BattleLost(int map)
    {
        Fall(); // one that still hangs
        step = Step.BattleEnds;
        entrance = map;
        since = Time.realtimeSinceStartup;
    }

    private static void UpdatePostfix(FadeManager __instance)
    {
        if (step == Step.Away)
        {
            return;
        }
        try
        {
            if (Time.realtimeSinceStartup - since > LongestSeconds)
            {
                Plugin.Log.LogWarning("wipe-out: the dark between battle and entrance did not lift in time");
                Fall();
                return;
            }
            float fade = __instance.canvasRenderer.GetAlpha();
            switch (step)
            {
                case Step.BattleEnds when fade >= Dark:
                    Hang();
                    step = Step.Hangs;
                    break;
                case Step.Hangs when fade <= Clear && UserDataManager.Instance()?.CurrentMapId == entrance:
                    step = Step.Lifts;
                    break;
                case Step.Lifts:
                    Lift(Time.deltaTime / LiftSeconds);
                    break;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"wipe-out: curtain: {e}");
            Fall();
        }
    }

    private static void Hang()
    {
        picture = new GameObject(Name);
        Object.DontDestroyOnLoad(picture);
        Object.Destroy(picture, LongestSeconds); // whatever happens to the game's fades meanwhile
        Canvas canvas = picture.AddComponent<Canvas>();
        canvas.renderMode = RenderMode.ScreenSpaceOverlay;
        canvas.sortingOrder = OverEverything;
        // an image without a sprite is a plain rectangle; on the canvas itself it has the screen's size
        black = picture.AddComponent<Image>();
        black.color = Color.black;
        black.raycastTarget = false;
    }

    private static void Lift(float share)
    {
        float left = black == null ? 0f : black.color.a - share;
        if (left <= 0f)
        {
            Fall();
            return;
        }
        black!.color = new Color(0f, 0f, 0f, left);
    }

    private static void Fall()
    {
        step = Step.Away;
        if (picture != null)
        {
            Object.Destroy(picture);
        }
        picture = null;
        black = null;
    }
}
