"""The tables ``soc_event_cmp`` compares by: each Dawn of Souls command kind's group of FF1 PR
commands that does it on screen, which groups are pacing or presence-only, and the events built
another way (FF1 PR's own flow, or a part of the mod other than the event's script)."""

from __future__ import annotations

from typing import Any

# Dawn of Souls kind -> the group of FF1 PR commands that does it on screen
GROUPS: dict[str, str] = {
    "load_text": "text",
    "yes_no": "select",
    "check_flag": "branch",
    "check_item": "branch",
    "set_flag": "flag",
    "give_item": "give",
    "take_item": "take",
    "battle": "battle",
    "battle_formation": "battle",
    "load_map": "map",
    "unknown_4c": "map",
    "music": "sound",
    "music:fade": "musicfade",
    "music:wait": "sync",
    "delay": "wait",
    "fade": "fade",
    "move_npc": "move",
    "move_party": "move",
    "shift_npc": "move",
    # 0x08 NpcJump: a sprite's hop, FF1 PR's Move up and down, hand up (the inns' rest)
    "unknown_08": "move",
    "face_party": "leader",
    "show_leader": "leader",
    "load_pc_sprite": "leader",
    "jump_by_facing": "leader",  # only in 0x236E, to pick the stand-in's pose by facing
    "unknown_21": "pose",
    "set_npc_frame": "pose",
    "unknown_20": "pose",  # NpcWaitCancel: a held frame let go, back to its facing
    "unknown_68": "effect",
    "unknown_23": "balloon",
    # the giant's ruby: put on the leader and taken away by SetPos, drifted by the plugin
    "drift:add_npc": "balloon",
    "drift:remove_npc": "balloon",
    "drift:shift_npc": "move",
    "add_npc": "show",
    "remove_npc": "show",
    "remove_trigger": "show",
    "change_npc_sprite": "show",
    # EvtNpcDispOff / On (handlers 0x08065D9C / 0x08065DDC): clear / set bit 0x0002 ("shown") of
    # the sprite that started the event: the flicker of a beaten lost soul or trial dragon
    "unknown_89": "show",
    "unknown_88": "show",
    # 0x9D EvtNpcGone and 0x96 (Whisperwind's soul slot filled): the talker gone for the visit, built
    # as its gone flag and a Hide (soc_npcs, soc_trial.GONE / SLOT_FILLED)
    "unknown_9d": "show",
    "unknown_96": "show",
}
PR_GROUPS: dict[str, frozenset[str]] = {
    "text": frozenset({"Msg", "MsgFunfare"}),
    "select": frozenset({"Select"}),
    "branch": frozenset({"Branch"}),
    "flag": frozenset({"SetFlag", "Calc"}),
    "give": frozenset({"GetItem"}),
    "take": frozenset({"UseItem"}),
    "battle": frozenset({"Encount", "EncountBoss"}),
    "map": frozenset({"ChangeMap"}),
    "sound": frozenset({"PlaySE", "PlayBGM", "MsgFunfare", "ReplayBgm", "StopSE"}),
    "musicfade": frozenset({"PauseBGM", "StopBGM"}),
    "sync": frozenset(
        {"SyncSE", "SyncBGM", "MsgFunfare"}
    ),  # MsgFunfare waits for its jingle
    "wait": frozenset({"Wait"}),
    "fade": frozenset({"FadeOut", "FadeIn", "ColorFade"}),
    "move": frozenset({"Move", "MoveTo", "SetPos"}),
    "leader": frozenset(
        {
            "PlayAnim",
            "CueAnim",
            "LookAt",
            "Orient",
            "Show",
            "Hide",
            "BranchByPlayerDirection",
        }
    ),
    "pose": frozenset({"PlayAnim", "Orient", "LookAt"}),
    "effect": frozenset({"PlayAnim"}),
    "show": frozenset({"Show", "Hide", "HidePlayer"}),
    # the balloon put over its NPC and taken away (soc_event_kinds.balloon_on / balloon_off), and
    # an added sprite put on the leader and taken away (soc_event_kinds.drift_on)
    "balloon": frozenset({"SetPos"}),
}
# kinds that only run the event (its flow, its text box) and have no PR command of their own
FLOW = frozenset(
    {"end", "jump", "call", "show_dialog", "close_dialog", "set_repeat", "repeat"}
)
# pacing and animation: compared, but reported apart from content (C41's "timing, walks, poses")
PACING = frozenset({"wait", "fade", "move", "leader", "pose", "sync"})
# groups where FF1 PR does with one command what Dawn of Souls does with several (the party
# leader's item pose: the raised hand for its stand-in sprite's frames): present or not
PRESENCE = frozenset({"leader", "pose", "fade", "move", "musicfade"})
# Sound modes (HMS Jayne, 0x11): 5 fades the music and 4 brings it back (built as FF1 PR's PauseBGM pair,
# 0 1 and 0 0), 6 and 10 wait for the fade (counted as delays: soc_event_kinds.music_waits); 9 waits for
# the effect
MUSIC_FADES, MUSIC_WAITS = frozenset({4, 5, 6, 10}), frozenset({9})
# Dawn of Souls' stand-in sprites for the party (load_pc_sprite puts member n in as NPC 32 + n)
STAND_INS = range(32, 36)
LEADER_OPS = frozenset(
    {"set_npc_frame", "remove_npc", "move_npc", "unknown_20", "unknown_21"}
)
# events whose built script is FF1 PR's own flow, not a translation (the reason is printed)
OWN_FLOWS: dict[int, str] = {
    0x138A: "FF1 PR's own chapel, a base-game event reused",
    0x23D1: "FF1 PR's own airship scene, PR map 899 (A15)",
    0x23D2: "FF1 PR's own airship scene, PR map 899 (A15)",
    0x23D3: "FF1 PR's own airship scene, PR map 899 (A15)",
    # one warp per arrival on Dawn of Souls, one Branch on the plugin's route flag here
    **dict.fromkeys(
        (0x2493, 0x2494, 0x2495), "FF1 PR's warp tile, arrival by the route flag (C53)"
    ),
}
# (event, kind) done by another part of the mod, not by a command in the event's script
SUBSTITUTED: dict[tuple[int, str], str] = {
    # Feyhome's trickster: the faerie's sprite becomes the trickster once its event has played
    **{
        (
            e,
            "change_npc_sprite",
        ): "the plugin shows the trickster twin (Reveals.cs, C33)"
        for e in (0x2353, 0x2354, 0x23FA, 0x23FB, 0x23FE, 0x23FF)
    },
    # the beavers' wrong answer reloads the floor: every beaver put back out (soc_beavers.reset)
    (0x2347, "load_map"): "the beavers put back out (soc_beavers.reset)",
}
# event -> the single commands (every field but the offset) FF1 PR's engine does itself; any other
# command of the event, and one of these a second time, is still compared
DONE_BY_ENGINE: dict[int, tuple[dict[str, Any], ...]] = {
    # Gilgamesh's chest is an FF1 PR chest: spoken to, it plays its own opening sound (se_id 909,
    # open_box, as all of the game's 249 chests), opens its lid and then runs the script, waiting for
    # neither (EventActionTreasure.EventOpenTresureBox, decompiled, 1.2.1.0). Dawn of Souls' event sets
    # the chest's open frame and plays 0x68, the sound of its own normal chests (event 0x1388), and
    # does not wait for it either
    0x2421: (
        {"op": "set_npc_frame", "npc": 29, "frame": 1},
        {"op": "music", "mode": 0, "id": 0x68},
    ),
}
