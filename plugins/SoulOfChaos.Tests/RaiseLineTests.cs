using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class RaiseLineTests
{
    private const string Own = "MSG_SOC_EV_138A_4", Command = "whom";

    [Fact]
    public void The_mods_chapel_asks_in_its_own_words_and_only_while_the_command_runs()
    {
        var line = new RaiseLine();
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey)); // before it runs
        line.Enter(new[] { Command, Own, "" });
        Assert.Equal(Own, line.For(RaiseLine.TheirKey));
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey)); // once
        line.Enter(new[] { Command, Own, "" }); // the next frame, nothing played
        line.Leave();
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey));
    }

    [Theory]
    [InlineData("")] // FF1 PR's own chapels: nothing beside the command's name
    [InlineData(null)]
    [InlineData("MSG_MAP0A01_04")] // no line of the mod's
    public void Another_chapel_keeps_FF1_PRs_line_also_after_the_mods(string? beside)
    {
        var line = new RaiseLine();
        line.Enter(new[] { Command, Own });
        line.Enter(new[] { Command, beside });
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey));
    }

    [Fact]
    public void Texts_that_are_not_there_and_other_lines_change_nothing()
    {
        var line = new RaiseLine();
        line.Enter(null);
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey));
        line.Enter(new[] { Command });
        Assert.Equal(RaiseLine.TheirKey, line.For(RaiseLine.TheirKey));
        line.Enter(new[] { Command, Own });
        Assert.Equal("MSG_MAP0A01_06", line.For("MSG_MAP0A01_06"));
        Assert.Null(line.For(null));
        Assert.Equal(Own, line.For(RaiseLine.TheirKey)); // still to come
    }
}
