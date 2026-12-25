using System;
using System.Collections.Generic;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class CloudLogicTests
{
    // ROM 0x082160A8: 1/256 px a frame per slot
    private static readonly int[] Speeds = { 102, 81, 69, 56, 46, 38 };

    private static Func<int, int> Fixed(params int[] values)
    {
        var q = new Queue<int>(values);
        return n => q.Count > 0 ? q.Dequeue() % n : 0;
    }

    [Fact]
    public void Each_slot_moves_left_at_its_own_speed()
    {
        // start x 300 px for every slot (random gives 300, then the height 10)
        var sky = new CloudSky(Speeds, 240, 160, Fixed(Enumerable.Range(0, 6).SelectMany(_ => new[] { 300, 10 }).ToArray()));
        for (int f = 0; f < 256; f++)
        {
            sky.Step();
        }
        for (int i = 0; i < CloudSky.Slots; i++)
        {
            Assert.Equal((300 - Speeds[i], 10), sky.Slot(i));
        }
        Assert.Equal((300 - 102 - 112, 10), sky.DrawAt(0));
    }

    [Fact]
    public void Below_minus_40_a_cloud_enters_again_at_the_right_at_a_new_height()
    {
        var values = new List<int> { 0, 5 };  // slot 0: x 0, y 5
        values.AddRange(Enumerable.Range(1, 5).SelectMany(_ => new[] { 300, 10 }));
        values.Add(77);  // slot 0's new height
        var sky = new CloudSky(Speeds, 240, 160, Fixed(values.ToArray()));
        int frames = 0;
        while (sky.Slot(0).Y == 5 && frames < 1000)
        {
            Assert.InRange(sky.Slot(0).X, -40, 0);
            sky.Step();
            frames++;
        }
        // 40 px at 102/256 a frame: below -40 * 256 = -10240 first at frame 101 (-10302)
        Assert.Equal(101, frames);
        Assert.Equal((384, 77), sky.Slot(0));
    }

    [Fact]
    public void The_band_is_stretched_to_a_wider_view()
    {
        var sky = new CloudSky(Speeds, 400, 225, Fixed());
        Assert.Equal(400 + 144, sky.EnterAt);
        Assert.Equal(400 + 272, sky.StartSpan);
        var gba = new CloudSky(Speeds, 240, 160, Fixed());
        Assert.Equal(384, gba.EnterAt);
        Assert.Equal(512, gba.StartSpan);
    }

    [Fact]
    public void Heights_and_starts_stay_inside_the_view()
    {
        var rnd = new Random(7);
        var sky = new CloudSky(Speeds, 400, 225, n => rnd.Next(n));
        for (int f = 0; f < 60 * 120; f++)
        {
            sky.Step();
            for (int i = 0; i < CloudSky.Slots; i++)
            {
                var (x, y) = sky.Slot(i);
                Assert.InRange(y, 0, 224);
                Assert.InRange(x, -41, 400 + 272);
            }
        }
    }

    [Fact]
    public void Slot_0_is_drawn_in_front()
    {
        Assert.True(Enumerable.Range(1, 5).All(i => CloudSky.Rank(0) > CloudSky.Rank(i)));
        Assert.Equal(Enumerable.Range(0, 6).Select(CloudSky.Rank), Enumerable.Range(0, 6).Select(CloudSky.Rank).OrderByDescending(r => r));
    }

    [Fact]
    public void Six_speeds_are_required()
    {
        Assert.Throws<ArgumentException>(() => new CloudSky(new[] { 1, 2 }, 240, 160, Fixed()));
    }
}
