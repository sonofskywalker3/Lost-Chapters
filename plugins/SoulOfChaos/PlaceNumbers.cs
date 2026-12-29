using System;
using HarmonyLib;
using SoulOfChaos.Core;
using UnityEngine;
using UnityEngine.UI;
using KeyInfo = Last.UI.KeyInput.GpsMenuInfoController;
using TouchInfo = Last.UI.Touch.GpsMenuInfoController;

namespace SoulOfChaos;

/// <summary>
/// Makes room for a three-digit number of treasures below the map's list (Core/NumberRoom.cs says why). Each menu,
/// with keys and by touch, fills that part in its info controller's UpdateView as another place is picked.
/// </summary>
internal static class PlaceNumbers
{
    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(KeyInfo), nameof(KeyInfo.UpdateView)),
            postfix: new HarmonyMethod(typeof(PlaceNumbers), nameof(KeyPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(TouchInfo), nameof(TouchInfo.UpdateView)),
            postfix: new HarmonyMethod(typeof(PlaceNumbers), nameof(TouchPostfix))
        );
    }

    private static void KeyPostfix(KeyInfo __instance)
    {
        if (__instance.view is { } v)
        {
            Fit(v.fixedChestText, v.numChestText, v.fixedSeparationChestText, v.maxChestText);
        }
    }

    private static void TouchPostfix(TouchInfo __instance)
    {
        if (__instance.view is { } v)
        {
            Fit(v.fixedChestText, v.numChestText, v.fixedSeparationChestText, v.maxChestText);
        }
    }

    private static void Fit(Text label, Text found, Text separator, Text total)
    {
        try
        {
            if (label == null || found == null || separator == null || total == null)
            {
                return;
            }
            var layout = total.transform.parent.GetComponent<HorizontalLayoutGroup>();
            var now = new NumberRow(Of(label), Of(found), Of(separator), Of(total));
            NumberRow fit = NumberRoom.Fit(now, found.text ?? "", total.text ?? "", layout != null && layout.enabled);
            if (fit == now)
            {
                return;
            }
            Set(label, now.Label, fit.Label);
            Set(found, now.Found, fit.Found);
            Set(separator, now.Separator, fit.Separator);
            Set(total, now.Total, fit.Total);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"places: numbers: {e}");
        }
    }

    private static Box Of(Text text) => new(text.rectTransform.anchoredPosition.x, text.rectTransform.sizeDelta.x);

    private static void Set(Text text, Box was, Box now)
    {
        if (was == now)
        {
            return;
        }
        RectTransform rect = text.rectTransform;
        rect.anchoredPosition = new Vector2(now.X, rect.anchoredPosition.y);
        rect.sizeDelta = new Vector2(now.Width, rect.sizeDelta.y);
    }
}
