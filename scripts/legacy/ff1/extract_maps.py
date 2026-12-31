"""Write the maps, tilesets, event scripts and dialogue of the Soul of Chaos dungeons."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PIL import Image

from legacy.common.binary import Rom
from legacy.common.errors import FormatError
from legacy.common.output import write_json

from . import (
    battles,
    clouds,
    dungeons,
    events,
    layout,
    mapout,
    maps,
    tileanim,
    tilesets,
)

log = logging.getLogger(__name__)

SKY_FOLDER = (
    "sky"  # tilesets/sky/: the sky floors' atlases with the backdrop see-through
)

Row = dict[str, Any]
MAP_LEGEND: Row = {
    "layers": "atlas cell numbers of the map's tileset, row by row; -1 is an empty cell",
    "tiles": "tile ids as stored in the game",
    "collision": {
        "bit_0": "right edge cannot be crossed",
        "bit_1": "left edge cannot be crossed",
        "bit_2": "bottom edge cannot be crossed",
        "bit_3": "top edge cannot be crossed",
    },
    "terrain": "low byte of the tile property word; on dungeon maps 2-15 roll encounters "
    "and 19 damages the party",
    "room": "1 where the tile belongs to a room (dungeon maps)",
    "map_type": {"0": "world style", "1": "dungeon with rooms", "2": "town"},
    "coordinates": "tiles from the top-left corner; *_pixels are the stored pixel values",
    "floor.chest_slots": "positions a generated floor may place a chest on; see dungeons.json",
    "renders": "<id>.png is the normal view; <id>_rooms.png draws a dungeon as seen in a room",
}


def _map_ids(everything: bool) -> range:
    if everything:
        return range(layout.MAP_COUNT)
    return range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1)


def _event_ids(row: Row) -> list[int]:
    """Event numbers a map's features start."""
    numbers = [npc["event"] for npc in row["npcs"]]
    numbers += [t["event"] for t in row["triggers"] if t.get("kind") == "event"]
    return sorted(set(numbers))


def _boss_battles(rom: Rom, row: Row, event_battles: list[Row]) -> list[Row]:
    """Fights started by the events of a map's NPCs and triggers."""
    found = []
    for event_id in _event_ids(row):
        offset = events.event_offset(rom, event_id)
        if offset is None:
            continue
        commands = events.decode_script(rom, offset)
        for formation in events.formations_in(commands, event_battles):
            entry = {
                "event": event_id,
                "formation": formation,
                "monsters": [
                    group["monster"]
                    for group in battles.read_formation(rom, formation)["groups"]
                ],
            }
            if entry not in found:
                found.append(entry)
    return found


def write_maps_and_tilesets(
    rom: Rom, out_dir: Path, everything: bool
) -> dict[str, int]:
    """maps/<id>.json and .png, tilesets/<id>.json and .png."""
    exit_sizes = mapout.exit_list_sizes(rom)
    event_battles = battles.read_event_battles(rom)
    decoded: dict[int, tilesets.Tileset] = {}
    atlases: dict[int, Image.Image] = {}
    types: dict[int, int] = {}
    sky_tilesets: set[int] = set()
    count = 0
    for map_id in _map_ids(everything):
        header = maps.read_header(rom, map_id)
        if header.tileset not in decoded:
            decoded[header.tileset] = tilesets.read_tileset(rom, header.tileset)
            types[header.tileset] = header.map_type
            atlases[header.tileset] = tilesets.build_atlas(
                decoded[header.tileset], header.map_type
            )
        elif types[header.tileset] != header.map_type:
            raise FormatError(
                f"tileset {header.tileset} is used by maps of type "
                f"{types[header.tileset]} and {header.map_type}"
            )
        if map_id in clouds.OWN_MAPS:
            sky_tilesets.add(header.tileset)
        tileset = decoded[header.tileset]
        row = mapout.build_map(rom, map_id, tileset, exit_sizes.get(map_id, 0))
        row["boss_battles"] = _boss_battles(rom, row, event_battles)
        write_json(out_dir / "maps" / f"{map_id:02x}.json", row)
        for suffix, image in mapout.render_map(row, atlases[header.tileset]).items():
            path = out_dir / "maps" / f"{map_id:02x}{suffix}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path, format="PNG")
        count += 1
        log.info("map 0x%02X: %dx%d", map_id, row["width"], row["height"])
    write_json(out_dir / "maps" / "README.json", MAP_LEGEND)
    for tileset_id, tileset in sorted(decoded.items()):
        folder = out_dir / "tilesets"
        folder.mkdir(parents=True, exist_ok=True)
        atlases[tileset_id].save(folder / f"{tileset_id}.png", format="PNG")
        described = tilesets.tileset_json(tileset, types[tileset_id])
        anim = tileanim.read_animation(rom, tileset_id)
        if anim is not None:
            described["animation"] = tileanim.animation_json(tileset, anim)
            frames = tileanim.frame_atlases(tileset, anim, types[tileset_id])
            for (group, frame), image in frames.items():
                image.save(
                    folder / f"{tileset_id}_anim{group}_{frame}.png", format="PNG"
                )
        doors = tilesets.door_pictures(rom, tileset, types[tileset_id])
        if doors is not None:
            described["doors"] = f"{tileset_id}_doors.png"
            doors.save(folder / described["doors"], format="PNG")
        if tileset_id in sky_tilesets:
            described["sky"] = _write_sky(folder, tileset, types[tileset_id], anim)
        write_json(folder / f"{tileset_id}.json", described)
    added = sum(1 for tileset_id in decoded if tileset_id >= layout.FIRST_EXTRA_TILESET)
    return {"maps": count, "tilesets": len(decoded), "tilesets_added": added}


# the events of the four fiends' battles, in the dungeons' order: Lich, Marilith, Kraken, Tiamat
FIEND_EVENTS = (0x13B3, 0x13A8, 0x13A3, 0x13BB)


def fiend_scenes(rom: Rom) -> dict[str, list[Row]]:
    """The scene each fiend's event plays at a dungeon's entrance once its battle is won: entrance map ->
    the commands from the fade that leaves the fiend's room to the event's end."""
    out = {}
    for event_id in FIEND_EVENTS:
        offset = events.event_offset(rom, event_id)
        if offset is None:
            raise ValueError(f"no event {event_id:04x}")
        commands = events.script_json(rom, f"{event_id:04x}", offset)["commands"]
        at = next(
            k
            for k, c in enumerate(commands)
            if c["op"] == "load_map"
            and layout.FIRST_EXTRA_MAP <= c["map"] <= layout.LAST_EXTRA_MAP
        )
        end = next(k for k in range(at, len(commands)) if commands[k]["op"] == "end")
        out[f"{commands[at]['map']:02x}"] = commands[at - 1 : end + 1]
    return out


def write_events_and_text(rom: Rom, out_dir: Path) -> dict[str, int]:
    """events/<id>.json for every Soul of Chaos event and map-load script, text/dialogue.json."""
    wanted = {
        layout.FIRST_EXTRA_EVENT + index for index in range(layout.EXTRA_EVENT_COUNT)
    }
    for map_id in range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1):
        for feature in maps.read_features(rom, map_id):
            if feature["type"] == "npc" or feature.get("kind") == "event":
                wanted.add(feature.get("event", 0))
    scripts: list[Row] = []
    for event_id in sorted(wanted):
        offset = events.event_offset(rom, event_id)
        if offset is not None:
            scripts.append(events.script_json(rom, f"{event_id:04x}", offset))
    for map_id in range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1):
        offset = events.map_init_offset(rom, map_id)
        if offset is not None:
            scripts.append(events.script_json(rom, f"map_init_{map_id:02x}", offset))
    dialogue: dict[str, str] = {}
    unknown = 0
    commands = 0
    for script in scripts:
        write_json(out_dir / "events" / f"{script['id']}.json", script)
        unknown += script["unknown_commands"]
        commands += len(script["commands"])
        for command in script["commands"]:
            if command["op"] == "load_text":
                dialogue[f"{command['text']:04x}"] = command["string"]
    write_json(out_dir / "fiend_scenes.json", fiend_scenes(rom))
    write_json(out_dir / "text" / "dialogue.json", dict(sorted(dialogue.items())))
    write_json(out_dir / "text" / "msgsets.json", events.msgset_lines(rom))
    write_json(out_dir / "text" / "msgset_ids.json", events.msgset_ids(rom))
    names = {
        f"{map_id:02x}": list(maps.read_header(rom, map_id).names)
        for map_id in range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1)
    }
    write_json(out_dir / "text" / "map_names.json", names)
    write_json(
        out_dir / "event_items.json",
        {
            "event_items": dungeons.read_event_items(rom),
            "trade_records": dungeons.read_trade_records(rom),
        },
    )
    return {
        "events": len(scripts),
        "event_commands": commands,
        "event_commands_unknown": unknown,
        "dialogue_strings": len(dialogue),
    }


def _write_sky(
    folder: Path,
    tileset: tilesets.Tileset,
    map_type: int,
    anim: tileanim.Animation | None,
) -> str:
    """The atlas and its animation frames again with the background's colour 0 see-through, under
    tilesets/sky/ with the same names: the floors over Dawn of Souls' cloud sea (clouds.py)."""
    sky = folder / SKY_FOLDER
    sky.mkdir(parents=True, exist_ok=True)
    tilesets.build_atlas(tileset, map_type, clear_backdrop=True).save(
        sky / f"{tileset.tileset_id}.png", format="PNG"
    )
    if anim is not None:
        frames = tileanim.frame_atlases(tileset, anim, map_type, clear_backdrop=True)
        for (group, frame), image in frames.items():
            image.save(
                sky / f"{tileset.tileset_id}_anim{group}_{frame}.png", format="PNG"
            )
    return SKY_FOLDER
