using System.Collections.Generic;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class DriftLogicTests
{
    // the giant's Star Ruby (0x2362): 1 right and 1 up every 4 frames, 8 times (drifts.json)
    private static readonly List<DriftStep> Ruby =
        Enumerable.Range(0, 8).Select(i => new DriftStep(4 * i, i + 1, i + 1)).ToList();

    [Fact]
    public void An_object_put_on_the_map_drifts_along_its_path_and_stops_when_taken_away()
    {
        var t = new DriftTrack(Ruby);
        float Frame(int f) => f / DriftTrack.FramesPerSecond;
        Assert.Null(t.Step(false, (-48, 0), Frame(0)));  // off the map: left alone
        Assert.Equal((101f, 201f), t.Step(true, (100, 200), Frame(10)));  // put on the leader
        Assert.Equal((101f, 201f), t.Step(true, (101, 201), Frame(13)));
        Assert.Equal((102f, 202f), t.Step(true, (101, 201), Frame(14)));
        Assert.Equal((108f, 208f), t.Step(true, (102, 202), Frame(38)));
        Assert.Equal((108f, 208f), t.Step(true, (108, 208), Frame(200)));  // the path's end held
        Assert.Null(t.Step(false, (-16, -16), Frame(201)));  // SetPos away
        Assert.Null(t.Anchor);
        Assert.Equal((51f, 61f), t.Step(true, (50, 60), Frame(300)));  // put on again: from the start
    }

    [Fact]
    public void A_script_that_moves_the_object_while_it_drifts_starts_the_path_again_there()
    {
        var t = new DriftTrack(Ruby);
        t.Step(true, (0, 0), 0f);
        t.Step(true, (1, 1), 8 / DriftTrack.FramesPerSecond);
        Assert.Equal((17f, 1f), t.Step(true, (16, 0), 9 / DriftTrack.FramesPerSecond));
    }

    [Fact]
    public void Before_its_first_step_the_path_is_no_offset()
    {
        var late = new List<DriftStep> { new(5, 3, -2) };
        Assert.Equal((0, 0), DriftTrack.At(late, 4));
        Assert.Equal((3, -2), DriftTrack.At(late, 5));
    }

    // the inn's shifts (0x233C): 1 pixel left every 8 frames, 16 times, then back every 4
    private const int Leader = -1001;

    private static Dictionary<int, List<DriftStep>> Inn(int every, int way) =>
        new() { [Leader] = Enumerable.Range(1, 16).Select(i => new DriftStep(every * i, way * i, 0)).ToList() };

    private static float F(int frame) => frame / DriftTrack.FramesPerSecond;

    [Fact]
    public void A_puppets_picture_follows_its_cue_keeps_the_end_and_comes_back_with_the_next()
    {
        var p = new PuppetOffsets();
        p.Start(Inn(8, -1), F(0));
        p.Step(F(7));
        Assert.Equal((0, 0), p.Offsets[Leader]);
        p.Step(F(64));
        Assert.Equal((-8, 0), p.Offsets[Leader]);
        Assert.True(p.Running);
        p.Step(F(130));
        Assert.False(p.Running);
        p.Step(F(900));
        Assert.Equal((-16, 0), p.Offsets[Leader]);  // beside the bed until the walk back
        p.Start(Inn(4, 1), F(1000));
        Assert.Equal((-16, 0), p.Offsets[Leader]);
        p.Step(F(1032));
        Assert.Equal((-8, 0), p.Offsets[Leader]);
        p.Step(F(1064));
        Assert.Equal((0, 0), p.Offsets[Leader]);
        Assert.False(p.Running);
    }

    [Fact]
    public void A_new_map_starts_with_no_cue_and_no_offsets()
    {
        var p = new PuppetOffsets();
        p.Start(Inn(8, -1), F(0));
        p.Step(F(64));
        p.Clear();
        Assert.False(p.Running);
        Assert.Empty(p.Offsets);
    }

    [Fact]
    public void A_picture_is_shifted_from_where_the_game_has_it()
    {
        var s = new PictureShift();
        Assert.Equal((0f, -6f), s.Move((0f, -6f), 0, 0));
        Assert.Equal((-8f, -6f), s.Move((0f, -6f), -8, 0));
        Assert.Equal((-16f, -6f), s.Move((-8f, -6f), -16, 0));
        Assert.Equal((-16f, -6f), s.Move((0f, -6f), -16, 0));  // the game put it back
        Assert.Equal((-16f, -8f), s.Move((-16f, -8f), -16, 0));  // the game moved one axis
    }
}
