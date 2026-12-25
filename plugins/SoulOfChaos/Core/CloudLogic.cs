using System;
using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>
/// Dawn of Souls' six drifting cloud sprites, as its code moves them (read 2026-12-01, ROM USA):
/// map load 0x080581A0: each slot x = random &gt;&gt; 23 pixels (0..511), y = (random &gt;&gt; 16) mod 160;
/// every frame 0x080599D4: x -= the slot's speed (8.8 fixed, ROM 0x082160A8), and once x is below -40 px
/// it becomes 384 px with a new y the same way. Drawn with the picture's top-left at (x - 112, y),
/// fixed to the screen, slot 0 in front (seen against the emulator).
/// The GBA screen is 240x160; FF1 PR's view is wider and taller, so the band the clouds enter from, start
/// in and fall in is stretched to the view: they enter at the view's width + 144 (384 - 240) and start
/// anywhere up to the view's width + 272 (512 - 240).
/// </summary>
public sealed class CloudSky
{
    public const int Slots = 6;
    public const int AnchorLeft = 112;  // the picture's left edge is 112 px left of the slot's x
    public const int WrapBelowPx = -40;
    public const int GbaWidth = 240;
    public const int GbaEnterPx = 384;
    public const int GbaStartSpanPx = 512;
    private const int Fixed = 256;  // 8.8

    private readonly int[] speeds;
    private readonly int[] x;  // 8.8 fixed, px
    private readonly int[] y;  // px from the view's top
    private readonly int viewWidth;
    private readonly int viewHeight;
    private readonly Func<int, int> random;

    /// <param name="speeds">per slot, 1/256 px a frame leftward</param>
    /// <param name="random">0 .. n-1 for n (the game's own source or a seeded one)</param>
    public CloudSky(IReadOnlyList<int> speeds, int viewWidth, int viewHeight, Func<int, int> random)
    {
        if (speeds.Count != Slots)
        {
            throw new ArgumentException($"{Slots} speeds, not {speeds.Count}");
        }
        this.speeds = new int[Slots];
        for (int i = 0; i < Slots; i++)
        {
            this.speeds[i] = speeds[i];
        }
        this.viewWidth = viewWidth;
        this.viewHeight = viewHeight;
        this.random = random;
        x = new int[Slots];
        y = new int[Slots];
        for (int i = 0; i < Slots; i++)
        {
            x[i] = random(StartSpan) * Fixed;
            y[i] = random(viewHeight);
        }
    }

    /// <summary>Where a cloud starts, 0 .. this - 1 px.</summary>
    public int StartSpan => viewWidth - GbaWidth + GbaStartSpanPx;

    /// <summary>Where a cloud enters again after leaving on the left, px.</summary>
    public int EnterAt => viewWidth - GbaWidth + GbaEnterPx;

    /// <summary>One frame (60 a second).</summary>
    public void Step()
    {
        for (int i = 0; i < Slots; i++)
        {
            x[i] -= speeds[i];
            if (x[i] < WrapBelowPx * Fixed)
            {
                x[i] = EnterAt * Fixed;
                y[i] = random(viewHeight);
            }
        }
    }

    /// <summary>The slot's position, px (x whole pixels as the GBA draws them).</summary>
    public (int X, int Y) Slot(int i) => (x[i] >> 8, y[i]);

    /// <summary>The picture's top-left corner in the view, px from the view's top-left, y down.</summary>
    public (int Left, int Top) DrawAt(int i) => ((x[i] >> 8) - AnchorLeft, y[i]);

    /// <summary>Sorting rank above the far layer: slot 0 highest (in front).</summary>
    public static int Rank(int slot) => Slots - slot;
}
