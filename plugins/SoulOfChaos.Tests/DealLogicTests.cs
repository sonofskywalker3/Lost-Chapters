using System.Collections.Generic;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class DealLogicTests
{
    [Fact]
    public void A_shuffle_deals_every_script_once_and_changes_with_the_visit()
    {
        var placeholders = Enumerable.Range(0, 23).Select(i => $"p{i}").ToList();
        var scripts = Enumerable.Range(0, 23).Select(i => $"s{i}").ToList();
        var deal = new DealMap(placeholders, scripts, new List<IReadOnlyDictionary<string, string>>());
        List<string?> Dealt(uint seed) => placeholders.Select(p => DealLogic.Answer(deal, p, seed, 968)).ToList();
        Assert.Equal(scripts.OrderBy(s => s), Dealt(1).OrderBy(s => s));
        Assert.Equal(Dealt(1), Dealt(1));
        Assert.Contains(Enumerable.Range(2, 20), seed => !Dealt((uint)seed).SequenceEqual(Dealt(1)));
        Assert.Null(DealLogic.Answer(deal, "elsewhere", 1, 968));
    }

    [Fact]
    public void A_script_built_per_npc_runs_the_copy_of_the_npc_dealt_it()
    {
        var deal = new DealMap(
            new List<string> { "sc_soc_deal_b7_n02_dealt" },
            new List<string> { "sc_soc_ev_2364_b7", "sc_soc_ev_2363_b7" },
            new List<IReadOnlyDictionary<string, string>>(),
            new HashSet<string> { "sc_soc_ev_2364_b7" });
        Assert.Equal("sc_soc_ev_2364_b7_at_n02", DealLogic.ForNpc(deal, "sc_soc_ev_2364_b7", "sc_soc_deal_b7_n02_dealt"));
        Assert.Equal("sc_soc_ev_2363_b7", DealLogic.ForNpc(deal, "sc_soc_ev_2363_b7", "sc_soc_deal_b7_n02_dealt"));
    }

    [Fact]
    public void The_deal_keeps_values_from_zero_as_dawn_of_souls_does()
    {
        // seed 1, ten dwarves: the handler's own order, 0 met last
        Assert.Equal(new[] { 1, 8, 2, 7, 3, 9, 6, 4, 5, 0 }, DealLogic.Shuffle(1, 10));
    }

    [Fact]
    public void The_robots_take_one_configuration_for_every_map_of_the_visit()
    {
        var configs = Enumerable.Range(0, 10)
            .Select(k => (IReadOnlyDictionary<string, string>)new Dictionary<string, string> { ["robot"] = $"k{k}" })
            .ToList();
        var deal = new DealMap(new List<string>(), new List<string>(), configs);
        for (uint seed = 0; seed < 50; seed++)
        {
            string expected = $"k{DealLogic.Config(seed, 10)}";
            Assert.Equal(expected, DealLogic.Answer(deal, "robot", seed, 973));
            Assert.Equal(expected, DealLogic.Answer(deal, "robot", seed, 909));
        }
        Assert.Equal(10, Enumerable.Range(0, 400).Select(s => DealLogic.Config((uint)s, 10)).Distinct().Count());
    }

    [Fact]
    public void The_holder_of_a_script_is_the_npc_the_deal_gives_it_to()
    {
        var deal = new DealMap(new[] { "a", "b", "c" }, new[] { "s0", "s1", "s2" }, new List<IReadOnlyDictionary<string, string>>());
        foreach (uint seed in new uint[] { 1, 7, 99 })
        {
            foreach (string script in deal.Scripts)
            {
                string? holder = DealLogic.HolderOf(deal, script, seed, 968);
                Assert.NotNull(holder);
                Assert.Equal(script, DealLogic.Answer(deal, holder!, seed, 968));
            }
        }
    }
}
