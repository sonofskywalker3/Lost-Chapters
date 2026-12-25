using System;
using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>One point of an added sprite's path: from <see cref="Frame"/> (60 a second, counted from
/// where its event put it) it stands <see cref="X"/>, <see cref="Y"/> PR units (one a Dawn of Souls
/// pixel, y up) from that place.</summary>
public readonly record struct DriftStep(int Frame, int X, int Y);

/// <summary>
/// Dawn of Souls moves an added sprite by single pixels (the giant's Star Ruby, event 0x2362: 1 right
/// and 1 up every 4 frames, 8 times); FF1 PR's scripts move objects only by whole cells. One object
/// per map follows a path (drifts.json, scripts/soc_event_kinds.drift_path): this tracks it. The
/// object is off the map until its event puts it on a cell; from then on it stands at that cell plus
/// the path's offset for the time gone; when the script moves it again (taken away, or put elsewhere)
/// the drift ends or starts over from the new place.
/// </summary>
public sealed class DriftTrack
{
    public const float FramesPerSecond = 60f;
    private const float Same = 0.01f;  // PR units: the script did not move it
    private readonly IReadOnlyList<DriftStep> path;
    private (float X, float Y)? anchor;
    private (float X, float Y)? written;
    private float start;

    public DriftTrack(IReadOnlyList<DriftStep> path) => this.path = path;

    /// <summary>The place the script put it, while it drifts.</summary>
    public (float X, float Y)? Anchor => anchor;

    /// <summary>The offset of the path after <paramref name="frames"/> frames: the last step reached,
    /// none before the first.</summary>
    public static (int X, int Y) At(IReadOnlyList<DriftStep> path, int frames)
    {
        (int X, int Y) at = (0, 0);
        foreach (DriftStep s in path)
        {
            if (s.Frame > frames)
            {
                break;
            }
            at = (s.X, s.Y);
        }
        return at;
    }

    /// <summary>Called every frame with where the object is now, whether that is on the map, and the
    /// time in seconds: where to put it, or null to leave it alone.</summary>
    public (float X, float Y)? Step(bool onMap, (float X, float Y) now, float seconds)
    {
        if (!onMap)
        {
            anchor = null;
            written = null;
            return null;
        }
        if (anchor == null || (written is (float wx, float wy) && (Math.Abs(now.X - wx) > Same || Math.Abs(now.Y - wy) > Same)))
        {
            anchor = now;  // put on the map by its event, or moved there again
            start = seconds;
        }
        int frames = (int)Math.Floor((seconds - start) * FramesPerSecond + Same);
        (int dx, int dy) = At(path, frames);
        written = (anchor.Value.X + dx, anchor.Value.Y + dy);
        return written;
    }
}

/// <summary>
/// The pictures of the party puppets (-1001..-1004) moved by single pixels while FF1 PR's own <c>Move</c> walks
/// them (the inns' rest, events 0x233C / 0x23F4: the stand-ins walk two cells up or down while they shift 1 pixel
/// sideways every 8 frames, 16 times; later the same way back). Only the picture is moved: FF1 PR's walk goes to
/// a list of cells fixed at its start (FieldEntity.MoveTo decompile), so a puppet pushed off its column turned
/// round and walked back to it. The offset a cue ends on stays until the map's next cue starts from it.
/// </summary>
public sealed class PuppetOffsets
{
    private const float Same = 0.01f;  // of a frame
    private readonly Dictionary<int, (int X, int Y)> from = new();
    private readonly Dictionary<int, (int X, int Y)> at = new();
    private IReadOnlyDictionary<int, List<DriftStep>>? cue;
    private float start;

    /// <summary>A cue is running: the script waits for its end.</summary>
    public bool Running => cue != null;

    /// <summary>Each puppet a cue has moved and its picture's offset now, in PR units.</summary>
    public IReadOnlyDictionary<int, (int X, int Y)> Offsets => at;

    /// <summary>A map was set up: no cue, every picture in its place.</summary>
    public void Clear()
    {
        cue = null;
        from.Clear();
        at.Clear();
    }

    /// <summary>Starts a cue (puppet id -> path) at the time in seconds, from the offsets the last one left.</summary>
    public void Start(IReadOnlyDictionary<int, List<DriftStep>> paths, float seconds)
    {
        cue = paths;
        start = seconds;
        foreach (int id in paths.Keys)
        {
            from[id] = at[id] = at.GetValueOrDefault(id);
        }
    }

    /// <summary>Called every frame: moves the offsets along the running cue's paths; the cue ends when every
    /// path is over.</summary>
    public void Step(float seconds)
    {
        if (cue == null)
        {
            return;
        }
        int frames = (int)Math.Floor((seconds - start) * DriftTrack.FramesPerSecond + Same);
        foreach (var (id, path) in cue)
        {
            (int dx, int dy) = DriftTrack.At(path, frames);
            at[id] = (from[id].X + dx, from[id].Y + dy);
        }
        if (cue.Values.All(p => p.Count == 0 || frames >= p[^1].Frame))
        {
            cue = null;
        }
    }
}

/// <summary>
/// Moves a picture from where the game has it. The party's pictures stand 6 PR units below the base that
/// <c>FieldCharaEntity.ChangeOffset</c> counts from, so that call lifted them off their shadows and out of the
/// inns' beds. A place other than the one last written is the game's own: it is the new rest.
/// </summary>
public sealed class PictureShift
{
    private const float Same = 0.01f;  // PR units
    private (float X, float Y) rest;
    private (float X, float Y)? written;

    /// <summary>Where to put a picture that is at <paramref name="now"/> so it is shifted by x, y.</summary>
    public (float X, float Y) Move((float X, float Y) now, int x, int y)
    {
        // each axis by itself: the game may change one and leave the other as written
        rest = (Rest(now.X, written?.X, rest.X), Rest(now.Y, written?.Y, rest.Y));
        written = (rest.X + x, rest.Y + y);
        return written.Value;
    }

    private static float Rest(float now, float? wrote, float rest)
    {
        return wrote is float w && Math.Abs(now - w) <= Same ? rest : now;
    }
}
