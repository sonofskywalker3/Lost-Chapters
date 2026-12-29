"""What the player reads, except short labels. Plain words, no names of options or scripts."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from . import packs
from .packs import Game, Pack, RomNeed

if TYPE_CHECKING:
    from .gamefiles import GameFolder

NOTHING_CHANGED = "Nothing was changed."

ABOUT = (
    "An unofficial restoration mod for the FINAL FANTASY Pixel Remasters. Not affiliated with Square Enix. "
    "It builds the mod on this PC from your own game and your own ROM; it contains neither."
)
STEAM_WARNING = (
    "This is the Steam version. I only own these games on the Microsoft Store and can't test on Steam myself. One "
    "player has run version 0.1.0 on Steam, as far as the entrance of the first dungeon; past that I know nothing yet. "
    "Your Steam saves are copied to a safe place first."
)
STEAM_ACCEPT = "I understand that it is hardly tested on Steam. Install it anyway."
STEAM_NOT_ACCEPTED = (
    "This is the Steam version, on which the mod is hardly tested. Tick the box under the game's name first if "
    f"you want to try it. {NOTHING_CHANGED}"
)
STEAM_AFTER = (
    'After you have played, please send me the file from "Save a report", even if all went well: it is how I '
    "can fix a version that I can't run myself."
)
WINE = (
    "On a Steam Deck or Linux, set this in Steam as the game's launch options, or no mod will load:\n"
    'WINEDLLOVERRIDES="winhttp=n,b" %command%'
)
FIRST_START = (
    "The first start of the game needs the internet and takes a few minutes: the mod loader, BepInEx, gets some "
    "files of the game engine and sets itself up. Later starts are normal, and need no internet. If the first start "
    "was offline, the game most likely starts without the mod: close it, go online and start it again."
)
LICENCES = (
    "The package brings the mod loader along: BepInEx, Magicite and the .NET runtime. By installing you accept their "
    'licences, which are in the folder "notices".'
)
NOT_PROVEN = "(test build, not proven in the game yet)"
ALREADY_OPEN = "Lost Chapters is already open. Use that window, or close it first. Two at once could damage the game."
GAME_CHANGED = f"The game was updated while the mod was being built. Please start again. {NOTHING_CHANGED}"
CONSOLE_OFF = (
    "The mod loader's black text window is switched off in this game. If you want to see it, set Enabled = true under "
    "[Logging.Console] in BepInEx\\config\\BepInEx.cfg. This program does not change it again."
)
NOTHING_INSTALLED = "This program has put nothing in this game."
ALL_GOOD = "Every file is in place. Nothing needed repair."

SAVES_QUESTION = "Where should saves go while the mod is installed?"
SAVES_APART = "Keep modded saves apart (installs my small plugin Mod Saves)"
SAVES_APART_WHY = (
    "The list of saves starts empty, and your normal saves are not touched. They are back when you take "
    "Mod Saves out."
)
SAVES_NORMAL = "Use my normal saves"
SAVES_NORMAL_WHY = (
    "Saves made with the mod join your normal ones, and sync to the cloud and to a console. A game without the mod "
    "cannot open a save that needs it. On this PC a second small plugin, Save Rescue, opens such a save outside "
    "the mod's dungeons and without its items; a console has no such help."
)
SAVES_STEAM = "I can't test Mod Saves on Steam, and saves kept apart are probably not in Steam Cloud."
SAVES_CHOOSE = "Please choose first where saves should go while the mod is installed."
SAVES_THERE = (
    "Mod Saves is installed: saves made with mods are kept apart from your normal ones."
)

RESCUE_WHY = (
    "It opens saves made with the mod after the mod is gone: outside its "
    'dungeons, without its items. Without it, such a save hangs at "Now Loading".'
)
MOD_SAVES_WHY = (
    "It keeps saves made with mods apart from your normal ones. Without it "
    "the game shows only your normal saves; the others are not deleted, and are back when you install it again."
)
STAY_WHY = "What is not ticked stays, and the mod loader with it, because it is needed for that."
RESCUE_STAYS = (
    "The small plugin Save Rescue stays, so that saves made with the mod still open: outside its dungeons, without "
    'its items. "Remove everything" can take it out too.'
)
REPORT_SAVED = (
    "The report is saved. It is a text file, so you can read it before you send it. Your name, account numbers and "
    "the places of your files are taken out."
)
CLOSE_BUSY = "The work is not finished. Stop it and close?"
NO_GAME = "FINAL FANTASY (Pixel Remaster) was not found on this PC. Choose its folder yourself."
LANGUAGES = (
    "Each needs its own ROM: the European one for German, French, Italian and Spanish, the Japanese one for "
    "Japanese. The game shows the mod's text in the language the game is set to, or else in English."
)


def join(names: Iterable[str]) -> str:
    items = list(names)
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def languages_text(pack: Pack, languages: Iterable[str]) -> str:
    return join(["English", *(pack.languages[c][0] for c in languages)])


def tells_languages(languages: Iterable[str]) -> bool:
    """Whether the player hears about languages: while none are offered, only one who has some."""
    return packs.OTHER_LANGUAGES_OFFERED or bool(tuple(languages))


# --- why it cannot be done --------------------------------------------------------------------------------


def wrong_game(pack: Pack, game: Game) -> str:
    return f"{pack.title} is for {pack.game.title}; this is {game.title}. {NOTHING_CHANGED}"


def unknown_store(game: GameFolder) -> str:
    known = join(game.game.builds.values())
    return (
        f"This version of {game.game.title} is not known to this program (it knows {known}). The game was "
        "probably updated. Please look for a newer version of Lost Chapters. Removing the mod still works. "
        f"{NOTHING_CHANGED}"
    )


def cannot_write(folder: Path, error: OSError) -> str:
    return (
        f"Windows does not let this program write in the game's folder ({folder}). Close this program, "
        'right-click it, choose "Run as administrator", and try again. If that does not help, your virus '
        f"scanner may be protecting the folder. {NOTHING_CHANGED} ({error.strerror})"
    )


def no_room(game: GameFolder) -> str:
    return f"Drive {game.root.drive} needs 300 MB of free space. {NOTHING_CHANGED}"


def rom_problem(need: RomNeed, problem: str, languages: list[str], always: bool) -> str:
    why = "It is always needed" if always else f"It is needed for {join(languages)}"
    if always:
        other = ""
    elif packs.OTHER_LANGUAGES_OFFERED:
        other = f", or untick {join(languages)}"
    else:  # it is there already, and there is no box to untick
        other = (
            ", or remove the mod first and install it again to have it in English only"
        )
    return (
        f"The {need.label}: {problem}\n\n{why}. Choose your own copy of {need.title}{other}. "
        f"{NOTHING_CHANGED}"
    )


def other_loader(name: str, wanted: str) -> str:
    return (
        f"This game has another mod loader, or another version of it ({name}). This mod needs {wanted}. Update "
        f"yours to exactly that, or take it out, then try again. {NOTHING_CHANGED}"
    )


def magicite_elsewhere(place: str, settings: Path) -> str:
    return (
        f'Magicite is set to read its mods from {place}. Set "Import Directory" in {settings} back to its '
        f"default, or this mod would not be found. {NOTHING_CHANGED}"
    )


def failed_recover(error: OSError) -> str:
    return (
        f"An earlier change was cut off, and that could not be put right yet ({error}). Close the game, "
        "restart the PC if needed, and open this program again."
    )


def not_installed(pack: Pack) -> str:
    return (
        f"{pack.title} was not installed here by this program, so it does not know what to remove. "
        f"{NOTHING_CHANGED}"
    )


def nothing_to_remove(users: list[str]) -> str:
    return f"There is nothing left to remove. The mod loader stays, because these need it: {join(users)}."


def windows_error(error: OSError) -> str:
    return (
        f'Windows reported an error: {error}. {NOTHING_CHANGED} If it comes again, press "Save a report" and '
        "send me that file."
    )


def unexpected(error: BaseException) -> str:
    return (
        f'Something went wrong that this program does not know ({type(error).__name__}: {error}). Press "Save a '
        'report" and send me that file.'
    )


# --- what was done -----------------------------------------------------------------------------------------


def installed(
    pack: Pack,
    before: str | None,
    languages: tuple[str, ...],
    reused: bool,
    loader_ready: bool,
) -> str:
    if before is None:
        what = "is installed"
    elif before == pack.version:
        what = "is installed again" if not reused else "is up to date"
    else:
        what = f"is updated from {before}"
    text = f"{pack.title} {pack.version} {what}."
    if tells_languages(languages):
        text += f" Its text is in {languages_text(pack, languages)}."
    return text if loader_ready else f"{text}\n\n{FIRST_START}"


def repaired(
    before: dict[str, dict[str, list[str]]], outdated: list[str], console_off: bool
) -> str:
    text = what_repaired(before, outdated)
    return f"{text}\n\n{CONSOLE_OFF}" if console_off else text


def what_repaired(before: dict[str, dict[str, list[str]]], outdated: list[str]) -> str:
    count = sum(len(n) for parts in before.values() for n in parts.values())
    if count:
        return f"Repaired: {count} file{'s were' if count > 1 else ' was'} missing or changed."
    if outdated:
        return (
            f"{join(outdated)} was built again for the game and version you have now."
        )
    return "Repaired."


def removed(pack: Pack, mod_saves: bool) -> str:
    stays = "Save Rescue and Mod Saves stay" if mod_saves else "Save Rescue stays"
    return (
        f"{pack.title} is removed. {stays}, with the mod loader, so that saves made with the mod still open: "
        'outside its dungeons, without its items. "Remove everything" can take these out as well.'
    )


NAMED = 10  # of the files that stay, so that the message fits the window


def all_removed(
    game: GameFolder, users: list[str], had_loader: bool, left: list[str]
) -> str:
    if users:
        return f"Removed. The mod loader stays, because these need it: {join(users)}."
    if left:
        more = len(left) - NAMED
        return (
            "Everything this program put in is removed. These stay, because it did not put them there:\n"
            + "\n".join(left[:NAMED])
            + (
                f"\nand {more} more, all listed in this program's log"
                if more > 0
                else ""
            )
        )
    if had_loader:
        return f"Everything is removed. {game.game.title} is as it was before."
    return "Everything this program put in is removed. The mod loader was there before it, and stays."


UNFINISHED = (
    "Another program still holds some of the old files, so they are not cleared away yet. The game is not affected. "
    "Restart the PC, then open this program and choose the game once more: that clears them away."
)


def kept_note(kept: list[Path]) -> str:
    places = {str(p) for p in kept}
    return (
        "Files that were not this program's, or that were changed, were moved here, not deleted:\n"
        + "\n".join(sorted(places))
    )
