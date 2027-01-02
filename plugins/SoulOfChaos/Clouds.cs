using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' six drifting cloud sprites on the maps clouds.json lists (0xA9 and 0xC6),
/// over the far layer (the cloud sea, soc_sky) and under the floor, fixed to the screen. The motion is
/// CloudSky's; this makes the six sprites from the build's pictures (cut from the player's ROM extract) and
/// puts them each frame relative to the far sky. The sorting is the far layer's renderer, with one render
/// queue per slot (slot 0 in front) under the game's colour filter; the layers' sorting is logged as they are made.
/// They are made at map setup, or, when the field's camera or the far sky is not up yet (a save loaded onto the
/// floor), on the first frame that has both.
/// </summary>
internal static class Clouds
{
    private const string CloudsFile = "clouds.json";
    private const float FrameSeconds = 1f / 60f;
    private const int UnderColorFilter = 2453; // the game's colour filter (a tent's nightfall) is drawn at 2454
    private static readonly Dictionary<int, List<string>> pictures = new();
    private static readonly List<int> speeds = new();
    private static readonly List<int> slotPicture = new();
    private static readonly Dictionary<string, Sprite> made = new();
    private static readonly List<GameObject> objects = new();
    private static string folder = "";
    private static CloudSky? sky;
    private static Vector3? centre; // the far sky
    private static readonly Dictionary<int, Material> materials = new(); // by render queue, kept from map to map
    private static int currentMap = -1;
    private static bool waiting; // the map has clouds and they are not made yet
    private static float carried;
    private static System.Random random = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, CloudsFile);
        if (!File.Exists(path))
        {
            return;
        }
        folder = modFolder;
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.GetProperty("maps").EnumerateObject())
            {
                pictures[int.Parse(m.Name)] = m.Value.GetProperty("pictures").EnumerateArray().Select(p => p.GetString() ?? "").ToList();
            }
            foreach (JsonElement s in doc.RootElement.GetProperty("sprites").EnumerateArray())
            {
                slotPicture.Add(s.GetProperty("picture").GetInt32());
                speeds.Add(s.GetProperty("px_per_frame_256").GetInt32());
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Clouds), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Clouds), nameof(Tick))
        );
        Plugin.Log.LogInfo($"clouds: {pictures.Count} maps, {speeds.Count} sprites");
    }

    private static void Clear()
    {
        foreach (GameObject o in objects)
        {
            if (o != null)
            {
                UnityEngine.Object.Destroy(o);
            }
        }
        objects.Clear();
        sky = null;
        centre = null;
        waiting = false;
    }

    /// <summary>
    /// Between the far sky and the colour filter. By render queue, not by sorting order: an order above the
    /// filter's (0, as the map's) draws the clouds after it whatever their queue, bright in a tent's nightfall.
    /// </summary>
    private static Material UnderFilter(Material plain, int rank)
    {
        int queue = UnderColorFilter - CloudSky.Slots + rank;
        if (!materials.TryGetValue(queue, out Material? m) || m == null)
        {
            m = new Material(plain) { renderQueue = queue };
            UnityEngine.Object.DontDestroyOnLoad(m);
            materials[queue] = m;
        }
        return m;
    }

    private static Sprite? Load(string name)
    {
        if (made.TryGetValue(name, out Sprite? s) && s != null)
        {
            return s;
        }
        string path = Path.Combine(folder, name);
        if (!File.Exists(path))
        {
            return null;
        }
        // no mipmaps: with them a cloud showed in pixels twice the size of the map's
        var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp };
        if (!ImageConversion.LoadImage(tex, new Il2CppStructArray<byte>(File.ReadAllBytes(path))))
        {
            return null;
        }
        UnityEngine.Object.DontDestroyOnLoad(tex);
        // pivot top-left: the position is the picture's top-left corner, as the GBA anchors it
        s = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0f, 1f), 1f);
        made[name] = s;
        return s;
    }

    /// <summary>The field's camera and its frame in world units.</summary>
    internal static (Camera Cam, float W, float H)? View()
    {
        Camera? cam = Camera.main;
        if (cam == null || !cam.orthographic)
        {
            return null;
        }
        float h = cam.orthographicSize * 2f;
        return (cam, h * cam.aspect, h);
    }

    private static void SetupPostfix()
    {
        try
        {
            Clear();
            currentMap = UserDataManager.Instance()?.CurrentMapId ?? -1;
            waiting = pictures.ContainsKey(currentMap);
            if (waiting && !Make())
            {
                Plugin.Log.LogInfo($"clouds: map {currentMap}: made once the {(View() == null ? "camera" : "far sky")} is up");
            }
        }
        catch (Exception ex)
        {
            Clear(); // no second try: it would fail, and log, on every frame
            Plugin.Log.LogError($"clouds: {ex}");
        }
    }

    /// <summary>The six sprites, once the field's camera and the far sky are there; false while they are not.</summary>
    private static bool Make()
    {
        if (View() is not var (cam, w, h))
        {
            return false;
        }
        MapMultipleScroll[] layers = UnityEngine.Object.FindObjectsOfType<MapMultipleScroll>();
        if (layers.Length == 0)
        {
            return false;
        }
        waiting = false;
        List<string> pics = pictures[currentMap];
        Renderer? far = null;
        foreach (MapMultipleScroll layer in layers)
        {
            centre ??= layer.transform.position;
            foreach (Renderer r in layer.gameObject.GetComponentsInChildren<Renderer>(true))
            {
                far ??= r;
                Plugin.Log.LogInfo($"clouds: far layer {layer.gameObject.name} renderer {r.gameObject.name} layer {r.sortingLayerName} order {r.sortingOrder} queue {r.sharedMaterial?.renderQueue} z {r.transform.position.z}");
            }
        }
        foreach (BaseMapRenderer r in UnityEngine.Object.FindObjectsOfType<BaseMapRenderer>())
        {
            Renderer? rr = r.gameObject.GetComponent<Renderer>();
            if (rr != null)
            {
                Plugin.Log.LogInfo($"clouds: tile layer {r.gameObject.name} layer {rr.sortingLayerName} order {rr.sortingOrder} queue {rr.sharedMaterial?.renderQueue} z {rr.transform.position.z}");
            }
        }
        random = new System.Random(Environment.TickCount);
        sky = new CloudSky(speeds, Mathf.RoundToInt(w), Mathf.RoundToInt(h), n => random.Next(n));
        carried = 0f;
        for (int i = 0; i < CloudSky.Slots; i++)
        {
            Sprite? s = Load(pics[slotPicture[i]]);
            if (s == null)
            {
                Plugin.Log.LogWarning($"clouds: map {currentMap}: no picture {pics[slotPicture[i]]}");
                Clear();
                return true;
            }
            var o = new GameObject($"SocCloud{i}");
            SpriteRenderer sr = o.AddComponent<SpriteRenderer>();
            sr.sprite = s;
            sr.sharedMaterial = UnderFilter(sr.sharedMaterial, CloudSky.Rank(i));
            if (far != null)
            {
                o.layer = far.gameObject.layer;
                sr.sortingLayerID = far.sortingLayerID;
                sr.sortingOrder = far.sortingOrder;
            }
            objects.Add(o);
        }
        Place(cam, w, h);
        Plugin.Log.LogInfo($"clouds: map {currentMap}: 6 clouds, view {w:0}x{h:0}");
        return true;
    }

    private static void Place(Camera cam, float w, float h)
    {
        if (sky == null)
        {
            return;
        }
        // the far sky has a camera of its own that never moves; it stands at that camera's centre
        Vector3 c = centre ?? cam.transform.position;
        float left = c.x - w / 2f, top = c.y + h / 2f;
        for (int i = 0; i < objects.Count; i++)
        {
            var (x, y) = sky.DrawAt(i);
            objects[i].transform.position = new Vector3(Mathf.Round(left) + x, Mathf.Round(top) - y, centre != null ? c.z : 0f);
        }
    }

    private static void Tick()
    {
        if (sky == null && !waiting)
        {
            return;
        }
        try
        {
            // while a file is loaded the map's number may be the new one and the sky still the old floor's
            if (!Loading.Now && (UserDataManager.Instance()?.CurrentMapId ?? -1) != currentMap)
            {
                Clear();
                return;
            }
            if (waiting && (Loading.Now || !Make()))
            {
                return;
            }
            if (sky == null)
            {
                return; // a picture was missing
            }
            carried += Time.deltaTime;
            while (carried >= FrameSeconds)
            {
                sky.Step();
                carried -= FrameSeconds;
            }
            if (View() is var (cam, w, h))
            {
                Place(cam, w, h);
            }
        }
        catch (Exception ex)
        {
            Clear(); // no second try: it would fail, and log, on every frame
            Plugin.Log.LogError($"clouds: {ex}");
        }
    }
}
