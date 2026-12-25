using FfprShared;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class ModSavesWarningTests
{
    [Fact]
    public void Warns_once_a_launch_at_the_first_soul_of_chaos_map_while_mod_saves_is_absent()
    {
        var w = new ModSavesWarning();
        int asked = 0;
        bool Absent() { asked++; return false; }
        Assert.False(w.ShouldWarn(1, Absent));    // the world map: not a Soul of Chaos map
        Assert.False(w.ShouldWarn(899, Absent));  // FF1 PR's own maps below 900
        Assert.Equal(0, asked);
        Assert.True(w.ShouldWarn(903, Absent));   // the first dungeon entry
        Assert.False(w.ShouldWarn(904, Absent));  // the next floor
        Assert.False(w.ShouldWarn(1, Absent));
        Assert.False(w.ShouldWarn(920, Absent));  // another dungeon, same launch
        Assert.Equal(1, asked);
    }

    [Fact]
    public void Never_warns_when_mod_saves_is_installed()
    {
        var w = new ModSavesWarning();
        Assert.False(w.ShouldWarn(903, () => true));
        Assert.False(w.ShouldWarn(904, () => true));
    }

    [Fact]
    public void The_test_switch_warns_once_although_mod_saves_is_installed()
    {
        var w = new ModSavesWarning(treatAsAbsent: true);
        Assert.False(w.ShouldWarn(1, () => true));
        Assert.True(w.ShouldWarn(900, () => true));
        Assert.False(w.ShouldWarn(901, () => true));
    }

    [Fact]
    public void Mod_saves_is_found_by_its_plugin_id_among_the_loaded_plugins()
    {
        Assert.True(ModSavesWarning.Present(new[] { "silvris.magicite", "sonofskywalker3.ffpr.modsaves" }));
        Assert.False(ModSavesWarning.Present(new[] { "silvris.magicite", "sonofskywalker3.ffpr.soulofchaos" }));
        Assert.False(ModSavesWarning.Present(System.Array.Empty<string>()));
    }

    [Theory]
    [InlineData(MessageLanguage.De, "Spielstände")]
    [InlineData(MessageLanguage.Ja, "セーブデータ")]
    [InlineData(MessageLanguage.En, "save files")]
    [InlineData(10, "save files")] // Russian: not written, so English
    public void The_message_is_in_the_games_language_or_in_English(int language, string word)
    {
        Assert.Contains(word, ModSavesWarning.Text(language));
    }

    [Theory]
    [InlineData(MessageLanguage.De)]
    [InlineData(MessageLanguage.En)]
    [InlineData(MessageLanguage.Es)]
    [InlineData(MessageLanguage.Fr)]
    [InlineData(MessageLanguage.It)]
    [InlineData(MessageLanguage.Ja)]
    public void A_failed_start_names_the_file_to_send_in_every_language(int language)
    {
        var parts = new StartResult();
        parts.Started("one");
        Assert.Null(parts.Message(language));
        parts.Failed("only for the log", matters: false);
        Assert.Null(parts.Message(language));
        parts.Failed("two");
        var none = new StartResult();
        none.NotLoaded("why");

        Assert.True(parts.Loaded);
        Assert.False(none.Loaded);
        Assert.Contains(PlayerLog.FileName, parts.Message(language));
        Assert.Contains(PlayerLog.FileName, none.Message(language));
        Assert.NotEqual(parts.Message(language), none.Message(language));
    }

    [Fact]
    public void The_result_names_the_parts_that_failed_or_the_first_reason_for_none()
    {
        var result = new StartResult();
        result.Started("one");
        result.Failed("two");
        result.Failed("three");
        Assert.Equal("RESULT: 2 of 3 parts FAILED: two, three", result.Summary);
        result.NotLoaded("first");
        result.NotLoaded("second");
        Assert.Equal("RESULT: NOT LOADED: first", result.Summary);
    }

    [Fact]
    public void The_reason_is_the_innermost_exception_after_what_the_hook_library_said()
    {
        var e = new System.Exception("outer", new System.InvalidOperationException("inner\nmore"));
        Assert.Equal("no method X; InvalidOperationException: inner", StartResult.Reason(e, new[] { "no method X\nmore" }));
    }
}
