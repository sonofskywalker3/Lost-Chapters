"""What is seen and heard of an event, in one set of words for the ROM's commands and for a built script's:
the sounds and tunes, who walks how far and how fast, who is put where, who is shown and who goes, the fades, and
how long it all takes. ``soc_scenery_cmp`` holds the one to the other; ``soc_deeds_rom`` and ``soc_deeds_mod`` run
them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import soc_event_kinds as kinds
from soc_deeds_mod import ModScript
from soc_deeds_rom import STEPS, RomEvent

Command = dict[str, Any]
Seen = tuple[Any, ...]

FRAMES = 60  # a second's
# sounds, by the names the ROM's own sound test and FF1 PR's se_asset.csv give them
SOUNDS = {
    0x66: "beep",
    0x67: "door01",
    0x68: "getitem",
    0x6D: "crystal_white_out",
    0x74: "buy",
    0x86: "giant_footstep",
    0x8E: "exclamation",
    0x92: "giant_shout",
    0x93: "eat_giant_ruby",
    0xA1: "floating_stone_flashing",
    0xBB: "healing01",
    0x103: "flash",
    0x11A: "ball_1_resurrection_church",
    0x11B: "ball_2_resurrection_church",
    0x11C: "ball_3_resurrection_church",
    0x124: "church_hikari_ball_fall",
    0x126: "mindblast_after",
    0x12B: "terepo",
    0x12C: "daterepo",
    0x14E: "fall_trap",
}
# tunes an event plays, as FF1 PR's bgm_asset.csv names them. Its own scripts play 28 where the ROM's play the
# fanfare 0x20 (the canal 0x1393, sc_e_0015_2) and for a key item (sc_e_0035), and 19 at its inns
TUNES = {0x15: "bgm_19", 0x20: "bgm_28", 0x21: "bgm_28"}
WARP_SOUNDS = {0: 0x12E, 1: 0x12D}  # command 0x68's modes that play one (0x0805FF18)
WARP_SOUND = "terepo"
PLAY, SILENCE, WAIT_SOUND = 0, 5, 9
WAYS = ("up", "right", "down", "left")
LEADER, PARTY = 32, range(32, 36)  # the party's figures among the ROM's people
PR_LEADER = -1001
TALKER = (254, 255)
SPEAKER = "who is spoken to"  # one of several with the event
CAMERA = "the camera"
SHOWN, HIDDEN = 3, 2  # npc_update's actions
MEMBER = 1  # remove_npc's mode: a party member's number
# FF1 PR's paces: seconds for a cell (FieldPlayer 0.24, Half, Quarter, and twice and four times as fast)
PACES = {0: 0.24, 1: 0.48, 2: 0.12, 3: 0.96, 4: 0.06}
PLAYER_FRAMES = 16  # ... where the ROM's player takes this many
PR_FRAME = PACES[0] / PLAYER_FRAMES
# FF1 PR's own warp (sc_war_30071_2): it stands 0.35 s, the leader goes 0.8 s into the light, 0.35 s more, a fade
WARP_STANDS, WARP_FADE = 0.35 + 0.8 + 0.35, 0.7
# FF1 PR takes this long for a puppet's part that only shows or hides (seen on Map_20110_3, 2026-12-22)
PUPPET_SECONDS = 1.25 / FRAMES
AWAY_X = -1  # a cell left of the map: nobody sees it
ONTO = 3  # SetPos's operands that put one onto another: x, y, layer, 1, whom

TIMED = ("heard", "fades", "shown")


@dataclass
class Trace:
    """One way through an event."""

    heard: list[str] = field(default_factory=list)
    walks: list[Seen] = field(default_factory=list)
    shown: list[Seen] = field(default_factory=list)
    put: list[Seen] = field(default_factory=list)
    fades: list[Seen] = field(default_factory=list)
    seconds: float = 0.0
    # the second at which each of those lists' things came; None: at the game's own time
    moments: dict[str, list[float | None]] = field(
        default_factory=lambda: {kind: [] for kind in TIMED}
    )
    moved: dict[Any, tuple[int, int]] = field(
        default_factory=dict
    )  # how far in all, or posed

    def came(self, at: float | None) -> None:
        """What a command has just added came at this second."""
        for kind, moments in self.moments.items():
            moments += [at] * (len(getattr(self, kind)) - len(moments))


def _signed(value: int) -> int:
    return value - 256 if value > 127 else value


class SeenEvent(RomEvent):
    """An event of the ROM's, with what is seen of it."""

    def __init__(self, *args: Any, trace: Trace, cells: Callable[[int], Any]) -> None:
        super().__init__(*args)
        self.trace, self.cells = trace, cells
        self.walking = self.fading = self.quiet = self.sounding = 0.0
        self.since = 0.0
        self.warps = self.over = False  # over: what follows is the game's own to do

    def _who(self, npc: int) -> Any:
        if npc in TALKER:
            if self.place.npc is None:
                return SPEAKER
            npc = self.place.npc
        return f"member {npc - LEADER}" if npc in PARTY else self.cells(npc)

    def _pass(self, frames: float) -> None:
        if self.over:
            return
        self.trace.seconds += frames / FRAMES
        for left in ("walking", "fading", "quiet", "sounding"):
            setattr(self, left, max(0.0, getattr(self, left) - frames))
        self.since += frames

    def _do(self, op: str, c: Command) -> None:
        see = getattr(self, f"_see_{op}", None)
        at = self.trace.seconds
        for does in (see, partial(super()._do, op)):
            if does:
                does(c)
                self.trace.came(None if self.warps else at)

    def _fight(self, *args: Any) -> None:
        """Run from or lost, the party is back on the floor, or gone: FF1 PR's battle sees to both."""
        self.over = True
        super()._fight(*args)
        self.over = not self.beaten

    def _unknown_8c(self, c: Command) -> None:
        super()._unknown_8c(c)
        if self.beaten:
            self._shows(self._who(TALKER[0]), False)

    def _see_load_map(self, _: Command) -> None:
        """The change of map brings the picture back itself; after a warp it takes it away too."""
        if self.warps:
            self.trace.fades.append(("to", "black", WARP_FADE, "waits"))
            self._pass((WARP_STANDS + WARP_FADE) * FRAMES)
        self.over = True

    _see_unknown_4c = _see_unknown_49 = _see_load_map

    def _see_set_npc_frame(self, c: Command) -> None:
        self.trace.moved.setdefault(self._who(c["npc"]), (0, 0))

    def _see_unknown_20(self, c: Command) -> None:  # it starts to move on the spot
        self.trace.moved.setdefault(self._who(c["bytes"][0]), (0, 0))

    def _see_delay(self, c: Command) -> None:
        self._pass(c["frames"])

    def _see_unknown_04(self, _: Command) -> None:
        self._pass(self.walking)

    def _see_unknown_3f(self, _: Command) -> None:
        self._pass(self.fading)

    def _see_fade(self, c: Command) -> None:
        if self.over:
            return
        frames = c["timer"] * kinds.FADE_FRAMES_PER_TIMER or 1
        back, white, runs_on = (c["mode"] & bit for bit in (1, 2, 4))
        part = c["what"] == kinds.FADE_MAP_ONLY and c["amount"] < kinds.FADE_FULL
        self.trace.fades.append(
            (
                "dims" if part else "back from" if back else "to",
                "white" if white else "black",
                round(frames / FRAMES, 2),
                "goes on" if runs_on else "waits",
            )
        )
        if runs_on:
            self.fading = frames
        else:
            self._pass(frames)

    def _see_music(self, c: Command) -> None:
        mode, number = c["mode"], c["id"]
        if mode == PLAY:
            self.trace.heard.append(
                TUNES.get(number) or SOUNDS.get(number, f"0x{number:x}")
            )
            self.sounding, self.since = kinds.EFFECT_FRAMES.get(number, 0), 0
        elif mode == SILENCE:
            self.quiet = kinds.MUSIC_FADE_STEPS * number
        elif mode in kinds.MUSIC_WAIT_MODES:
            self._pass(self.quiet)
        elif mode == WAIT_SOUND and self.since:
            self._pass(self.sounding)

    def _walks(self, who: Any, way: str, tiles: int, frames: float) -> None:
        self.trace.walks.append((who, way, tiles, round(frames * PR_FRAME, 2)))
        x, y = self.trace.moved.get(who, (0, 0))
        dx, dy = STEPS[way]
        self.trace.moved[who] = (x + dx * tiles, y + dy * tiles)
        self.walking = max(self.walking, tiles * frames * PR_FRAME * FRAMES)

    def _see_move_npc(self, c: Command) -> None:
        frames = kinds.STEP_FRAMES[c["speed"]]
        self._walks(self._who(c["npc"]), c["direction"], c["tiles"], frames)

    def _see_unknown_08(self, c: Command) -> None:
        npc, speed, frames = c["bytes"][:3]
        speed = _signed(speed)
        tiles = abs(speed) * frames // kinds.CELL
        for way in ("up", "down") if speed < 0 else ("down", "up"):
            self._walks(self._who(npc), way, tiles, frames / tiles)
        self.walking = 2 * frames * PR_FRAME * FRAMES

    def _shows(self, who: Any, shown: bool) -> None:
        self.trace.shown.append((who, "shown" if shown else "gone"))

    def _see_unknown_94(self, _: Command) -> None:
        self._shows(self._who(TALKER[0]), False)  # beaten: gone for the visit

    def _see_move_party(self, c: Command) -> None:
        self._pass(
            self.walking
        )  # one step after the other, each at the party's own pace
        for who in ("member 0", CAMERA):  # the picture goes with the party
            self._walks(who, c["direction"], c["tiles"], PLAYER_FRAMES)

    def _see_wait_for_party(self, _: Command) -> None:
        self._pass(self.walking)

    def _see_npc_update(self, c: Command) -> None:
        if c["action"] in (SHOWN, HIDDEN):
            self._shows(self._who(c["npc"]), c["action"] == SHOWN)

    def _see_unknown_88(self, _: Command) -> None:
        self._shows(self._who(TALKER[0]), True)

    def _see_unknown_89(self, _: Command) -> None:
        self._shows(self._who(TALKER[0]), False)

    def _see_unknown_96(self, _: Command) -> None:
        self._shows(self._who(TALKER[0]), False)

    _see_unknown_9d = _see_unknown_96

    def _see_load_pc_sprite(self, c: Command) -> None:
        if c["member"]:
            self.trace.put.append(("member 0", "onto"))
            self._shows(f"member {c['member']}", True)

    def _see_add_npc(self, c: Command) -> None:
        if c["where"] in PARTY:
            self.trace.put.append((self._who(c["where"]), "onto"))

    def _see_remove_npc(self, c: Command) -> None:
        npc = c["npc"] + (LEADER if c["mode"] == MEMBER else 0)
        # the leader's own figure is there instead; a guest is a picture put away
        if npc not in {LEADER, *self.guests}:
            self._shows(self._who(npc), False)

    def _see_remove_trigger(self, c: Command) -> None:
        self._shows(("event", c["event"]), False)

    def _see_unknown_23(self, c: Command) -> None:
        if kinds.is_balloon(c):
            self.trace.put.append((self._who(TALKER[0]), "above"))

    def _see_unknown_68(self, c: Command) -> None:
        self.warps = True
        self.trace.put.append(("member 0", "onto"))
        if c["bytes"][0] in WARP_SOUNDS:
            self.trace.heard.append(WARP_SOUND)
        self._shows("member 0", False)


class SeenScript(ModScript):
    """A built script, with what is seen of it."""

    trace: Trace
    who: Callable[[int], Any]
    sound: Callable[[int], str]
    tune: Callable[[int], str]

    def __init__(self, *args: Any, **given: Any) -> None:
        super().__init__(*args)
        vars(self).update(given)
        self.parts: Counter[int] = Counter()  # seconds of each puppet's part

    def _spends(self, seconds: float) -> None:
        if self.puppet is None:
            self.trace.seconds += seconds
        else:
            self.parts[self.puppet] += seconds

    def _seen(self, op: str, c: Command) -> None:
        o = c.get("operands") or {}
        i, r = [*(o.get("iValues") or []), 0, 0, 0, 0, 0], o.get("rValues") or [0.0]
        t = self.trace
        if self.puppet is None and self.parts:  # the parts ran beside each other
            t.seconds += max(self.parts.values())
            self.parts.clear()
        who = self.who(self.puppet) if self.puppet is not None else None
        at = t.seconds + (0.0 if self.puppet is None else self.parts[self.puppet])
        self._sees(op, i, r, who)
        t.came(at)

    def _sees(self, op: str, i: list[int], r: list[float], who: Any) -> None:
        t = self.trace
        if op == "Wait":
            if not (self.pending and self.waiting):
                self._spends(r[0])
        elif op in ("FadeIn", "FadeOut", "ColorFade"):
            self._fade(op, i, r[0])
        elif op == "PlaySE":
            t.heard.append(self.sound(i[0]))
        elif op == "PlayBGM":
            t.heard.append(self.tune(i[0]))
        elif op == "MsgFunfare":
            t.heard.append(self.tune(i[2]))
        elif op == "Move":
            t.walks.append((who, WAYS[i[0]], i[1], PACES.get(i[2], i[2])))
            self._spends(i[1] * PACES.get(i[2], 0.0))
        elif op in ("Show", "Hide"):
            t.shown.append((who, "shown" if op == "Show" else "gone"))
            self._spends(PUPPET_SECONDS)
        elif op == "SetPos" and i[ONTO]:
            place = {(0, 0): "onto", (0, -1): "above"}.get((i[0], i[1]), (i[0], i[1]))
            t.put.append((self.who(i[ONTO + 1]), place))
        elif op == "SetPos" and i[0] > AWAY_X:
            t.put.append((who, (i[0], i[1])))
        elif op == "MoveTo":
            t.walks.append((who, "to", i[0], i[1]))

    def _fade(self, op: str, i: list[int], seconds: float) -> None:
        colour = "white" if any(i[:3]) else "black"
        if not seconds:  # nothing to see: what a scene or a battle starts from
            return
        way = {"FadeIn": "back from", "FadeOut": "to"}.get(op, "dims")
        self.trace.fades.append(
            (
                way,
                colour,
                round(abs(seconds), 2),
                "goes on" if seconds < 0 else "waits",
            )
        )
        self._spends(max(0.0, seconds))
