# Lost Chapters

**An unofficial restoration mod for the Final Fantasy Pixel Remasters (PC).**

I waited years for Square to make console versions of these games, and years more for them to release the
missing content. Now I'm tired of waiting, so I'm doing it for everyone.

Some of the older versions of these games had extra chapters that the Pixel Remasters left out.
Lost Chapters puts them back, one pack at a time, built to fit the Pixel Remaster as if they had
been made for it.

The first pack is **Soul of Chaos** for FINAL FANTASY. It is a beta.

| Pack | Game | Taken from | Version |
| --- | --- | --- | --- |
| Soul of Chaos | FINAL FANTASY (I) | Dawn of Souls, Game Boy Advance | 0.1.6 beta |

There is no game content in this download. The installer reads your own copy of the Pixel Remaster
and your own copy of Dawn of Souls, and builds the pack on your computer from those.

## What Soul of Chaos adds

The four bonus dungeons of Dawn of Souls:

| Dungeon | Floors | Opens after you beat | How you get in |
| --- | --- | --- | --- |
| Earthgift Shrine | 5 | Lich | by a door on the world map |
| Hellfire Chasm | 10 | Marilith | by a door on the world map |
| Lifespring Grotto | 20 | Kraken | by ship |
| Whisperwind Cove | 40 | Tiamat | by canoe |

With them come their monsters and bosses, treasure, new weapons, armour and items, and the people,
towns and shops you meet on the way down. As in Dawn of Souls, the order of the floors changes from
one visit to the next.

The new monsters are in the bestiary with their pictures, counts and locations, after the game's own. Once you have
reached a dungeon, the map lists it with its treasure count. None of it counts toward the base game's bestiary and treasure achievements; battles won in the dungeons still count toward the ones for monsters defeated.

I kept the Pixel Remaster's own rules and look wherever it has them. So these are **not** changed,
in the new dungeons or anywhere else:

- battle formulas, levelling and level caps, spell charges (no MP), menus and commands
- the text of the game's own items
- music and sounds, which are the Pixel Remaster's
- monster numbers in the bestiary: the new monsters come after the game's own

Three things people may take for faults:

- The new monsters keep their Game Boy Advance drawings, because the Pixel Remaster has none of them. If you make a sprite
  pack, the [pictures guide](docs/soul-of-chaos-pictures.md) lists every picture and how to replace it.
- A few floors are drawn with Dawn of Souls' own tiles, because the Pixel Remaster has nothing like them.
- Bosses wait on the map as the blue orb the Pixel Remaster uses, not Dawn of Souls' flame.

## What you need

- **FINAL FANTASY Pixel Remaster on PC.** I made and checked this on the Microsoft Store (Xbox app)
  version, 1.2.1.0. For Steam, read [Steam](#steam) first.
- **One Dawn of Souls ROM of your own**, from your region. One is enough: the pack is built from it alone, with that
  version's own text and values. I can't supply it or tell you where to find it.

  | Your ROM | Languages of the new text | SHA-1 |
  | --- | --- | --- |
  | Final Fantasy I & II: Dawn of Souls (USA) | English | `6472695d69661490f78245e2982e1e676c080be7` |
  | Final Fantasy I & II: Dawn of Souls (Europe) | English, French, German, Italian, Spanish | `200c4aaae84720f56c8140f7e8d0086292121c4b` |
  | Final Fantasy I, II Advance (Japan) (Rev 1) | Japanese | `3d1c580b9b3007f6f910d80f4c7421f5d2e19dbe` |

  The first print of the Japanese version isn't supported yet, because I have no copy to work from. The installer tells
  you if yours is that one.
- About 1 GB of free disk space while it builds. The finished pack takes about 140 MB, of which about
  75 MB is the mod loader.

## Languages

The installer asks for your ROM first, and then which of its languages you play the game in. The European ROM puts in
all five of its languages, and the game's own language setting decides which one you see. If the game is set to a language
your ROM doesn't have, the new text is in English, or in Japanese with the Japanese ROM.

The text is the original's own, so the European English is not quite the same as the American. Only three items about MP say what they do with this game's spell charges. Long speeches go on to the
next text box where Dawn of Souls does it. Some boxes end in the middle of a sentence, because the original's do too.

**The languages other than American English have only had a spot check in the game so far, and no whole dungeon has been
played in them.** What I know is in the notes of each [release](https://github.com/sonofskywalker3/Lost-Chapters/releases).
If a line is cut off, missing or in the wrong language, please tell me the language and where it was, with a screenshot if
you can.

## Steam

I only own these games on the Microsoft Store, so I have never been able to test Soul of Chaos on
Steam. I built it to work there as best I could from how other Steam mods work, but please expect that
something may not. If a part of it can't start on your copy, it should stay out and leave your game
playable, and a message in the game will tell you so. Either way, please send me the file
`SoulOfChaos-log.txt` from the `BepInEx` folder in the game's folder, even if all went well: it says
what worked and what didn't, and it's how I can fix a version of the game I can't run myself. Back up
your saves first.

One player, Yosituna, plays on a Steam copy (game version 1.2.0): through the whole first dungeon, Earthgift Shrine, with
0.1.1, and on through Hellfire Chasm since. Two things didn't work there as they do on my copy: the dungeons weren't places
on the map, and a lost battle ended in the game's own game over. 0.1.5 had a fix for each, and Yosituna told me that both
work on Steam now. That's all I know about Steam so far.

The installer finds a Steam copy too, but asks you to tick a box first, because I have never tested it
there. It also copies your Steam saves to `%LOCALAPPDATA%\LostChapters\save-backups` before it changes anything.

Steam Deck and Linux are not supported in this beta. I have not tried them.

This is for the PC version only. It does not work on Switch or any other console, modded or not.

## Install

1. **Back up your saves.** See [Saves](#saves).
2. Download `LostChapters-0.1.6.zip` (about 71 MB) from
   [Releases](https://github.com/sonofskywalker3/Lost-Chapters/releases) and unpack it into a folder of its own.
3. Close the game and start `LostChapters.exe`. Windows will probably warn you: see
   [The Windows warning](#the-windows-warning).
4. Choose your game (the installer usually finds it by itself), tick Soul of Chaos, choose your ROM and your language,
   choose where your saves go, and press Install. It took between 4 and 15 minutes on my computer. A slower one needs longer.
5. Start the game as you always do. **The first start is slow**, several minutes on some computers,
   and needs the internet: the mod loader prepares itself once. Leave it alone until the title screen comes up.

The installer also adds two things the pack needs, and nothing works without them:
[BepInEx](https://github.com/BepInEx/BepInEx) 6.0.0-pre.2, the mod loader, and
[Magicite](https://github.com/Silvris/Magicite) 2.2.0, which loads new content. Both are in the zip, so the
installer itself downloads nothing. If the game already has a different version of the loader, the installer
stops and changes nothing. When it puts the loader in, it switches off the loader's black text window. If you already
had BepInEx, your settings are left alone.

**To update**, run the new version's installer, choose your ROM again and press Update. You don't need a new game: a save
from an older version is moved over when you load it, and the file changes only when you save. Don't go back to an older
version with it after that. If you added languages with 0.1.0 or 0.1.1, you no longer need two ROMs: choose the one that
has the language you play in.

**Check and repair** in the installer looks at every file it put in and puts back what is missing or changed.

**After a game update**, build the pack again with the installer. If it doesn't know the new version
yet, it says so; removing still works. A pack built from a Microsoft Store copy doesn't work in a
Steam copy, or the other way round: build it again from the copy you play.

### The Windows warning

The installer is not signed, because a signature costs money every year and this is a free project.
Windows may show a blue box saying it protected your PC from an unknown publisher. To check that you
have the file I published, open PowerShell in the folder with the zip and run

```
Get-FileHash .\LostChapters-0.1.6.zip
```

It should show the SHA-256 in the notes of [the release](https://github.com/sonofskywalker3/Lost-Chapters/releases) you downloaded.

If it does, choose **More info**, then **Run anyway**. If it doesn't, delete the file and tell me. If
you would rather not run a program from a stranger, all the source is here and you can run it from that: see [Run it from source](#run-it-from-source).

### Run it from source

You need [uv](https://docs.astral.sh/uv/), git, the .NET SDK, and a FINAL FANTASY that you have started
once with BepInEx in it, because the plugins are built against files BepInEx makes there. Put these two
downloads, as they are, into one folder: `BepInEx-Unity.IL2CPP-win-x64-6.0.0-pre.2.zip` and
`Magicite-2-2-0.zip`. Mod Saves is built from its own source, which the second and third line fetch. In
PowerShell, in the folder with the source:

```
$env:GameDir = "<your game's folder>"
git clone https://github.com/sonofskywalker3/FFPR-ModSaves ../FFPR-ModSaves
git -C ../FFPR-ModSaves checkout c14d0d8daa818d6079f8694b312161271b70768a
uv sync
uv run python installer/packaging/package.py --payload-only --loader <folder with the two zips> --mod-saves ../FFPR-ModSaves
uv run python installer/LostChapters.py
```

### Test it

None of this needs the game or a ROM. With uv and the .NET SDK, in the folder with the source:

```
uv sync
uv run pytest -q -n auto
uv run ruff check .
dotnet test plugins/SoulOfChaos.Tests
dotnet test plugins/SaveRescue.Tests
```

Some tests read a real ROM; they are skipped if you have none in `experiments/roms`. The code is in three places:
`installer` is the installer, `plugins` is what runs in the game, and `scripts` builds the pack from your game and ROM.

## Saves

**Back up your saves before the first start.** On Steam they are in
`Documents\My Games\FINAL FANTASY PR\Steam\<number>\`. The Microsoft Store version keeps them in your
Xbox cloud storage instead.

**I recommend [Mod Saves](https://github.com/sonofskywalker3/FFPR-ModSaves)**, also mine, which keeps
modded saves apart from your normal ones. Version 0.2.0 is in the zip, and the installer asks whether you want it.
With it:

- If your modded list has no saves yet, Mod Saves copies your normal ones into it when you next start the game, and
  tells you what it copied. Be online for that start. Your normal saves are only read, never changed.
- If your modded list already has saves, nothing is copied, and the game tells you so once.
- If it can't keep your modded saves apart, it closes the game with a message that says why.
- If you put Mod Saves in by hand, the installer may not update it. Please get 0.2.0 from
  [its own page](https://github.com/sonofskywalker3/FFPR-ModSaves/releases).

It isn't required. Without it:

- Your saves go in with your normal ones, and to your cloud and console if you use those.
- A game without this mod can't open a save made inside one of the new dungeons, or one that holds
  their items.

The game tells you this once per start, when you first enter one of the dungeons.
Mod Saves, and its copy of your saves, has not been tried on Steam either.

### Safe floors

The dungeons are a gauntlet. You can only save, or use a Sleeping Bag, Tent or Cottage, on safe floors:
the ones with no random battles. Every boss floor is one, so you can save and rest before each boss.
Safe floors say (Safe) after their name when you arrive. Quick Save works on any floor. Safe only means
no random battles: bosses, and anyone who fights you when you talk to them, are still there. Tents don't
work while you're in a canoe, as in the base game. One floor of Lifespring Grotto is all water, so there
you can only save. This is my own design choice, not how Dawn of Souls did it: there you could save
anywhere, and tents only worked outdoors.

I'd really like to know what you think of this. Do you like the safe floors? Do they make the dungeons
too easy? Should they only let you save, with no tents anywhere inside? Tell me in the comments/issues.

## Remove

Open the installer, choose the game and press **Remove Soul of Chaos**. The loader, Mod Saves and your other
mods stay.

One small part, **Save Rescue**, is left behind on purpose, so that your modded saves still open:

- If you saved inside one of the new dungeons, the game opens with your party outside its door (in the
  canoe, or on the ship, where that is how you get there).
- The pack's items and equipment are gone from your bag.
- The save file itself doesn't change until you save over it. Put the pack back before you do and
  everything is as it was.

**Remove everything** takes out the loader as well, but asks about Save Rescue and Mod Saves first. Tick both to
have them removed too; if you leave one in, the loader stays with it, because it needs it. Files of your own in the
loader's folders are left alone, and the installer names them.

Without Save Rescue, a save made inside a new dungeon or holding its items stays at "Now Loading" and won't open.
Without Mod Saves, the game shows only your normal saves; the others are not deleted.

## If something goes wrong

Please send me **`SoulOfChaos-log.txt`** from the `BepInEx` folder in the game's folder:

1. Open an [issue](https://github.com/sonofskywalker3/Lost-Chapters/issues) and attach the file, or use the
   Bugs tab of the mod's Nexus page.
2. Say what you were doing, which floor you were on, and whether you play the Steam or the Microsoft
   Store version.

It is a plain text file covering your last three starts, so you can read it first. It lists the
versions, your other mods, which parts started, the maps you went to and any errors. It is written to leave
out your user name, computer name, account numbers and mail addresses.

If the file isn't there, send `BepInEx\LogOutput.log` instead. That one is the loader's own and may
show your Windows user name in a folder path, so have a look before you post it.

If it was the installer that went wrong, press **Save a report** in it and send me that file.

## What has been tested

The mechanics have been checked: automated runs went through the game and compared the floors, events,
monsters, items and text with Dawn of Souls. Much of that jumped from floor to floor with a strong party.

What it hasn't had is a person playing it through. I'm only just starting to play it myself, so I can't
tell you how all of it feels just yet, but so far it's just like I remember. Tell me anything that feels
off to you in the comments/issues.

All of this was on the Microsoft Store version, 1.2.1.0, and nearly all of it in English, with the USA ROM. The packs
built from the European and the Japanese ROM were compared with those ROMs file by file, but only spot-checked in the
game. On Steam, one player has played through the first dungeon and on in the second, on versions up to 0.1.5. Not tested at all: Steam Deck, Linux.

Known problems are listed in the notes of each [release](https://github.com/sonofskywalker3/Lost-Chapters/releases).

## What should come next?

Soul of Chaos is only the first one. I want to restore as many lost chapters as I can, in every Final
Fantasy Pixel Remaster. I've already started on Soul of Rebirth for FF2. After that, what would you most
like to see?

- FF3: the secret cave and the Iron Giant (DS)
- FF4: the Cave of Trials and the Lunar Ruins (GBA)
- FF5: the Sealed Temple (GBA)
- FF6: the Dragons' Den and the Soul Shrine (GBA)

The two PSP labyrinths (FF1 and FF2) and FF5's four extra jobs look much harder, and I don't know yet if
they can be done. If one of those is your pick, tell me anyway.

Reply with your pick, or with something I've missed. I can't promise all of them will work out, but your
votes will help me decide what to try first.

## AI disclosure

I design and test this, and the code is written with Claude Code under my direction and checked with automated runs and my own
playtesting. These pages were written the same way. I believe something created with AI is better than nothing, but please
support creators doing the real work of lovingly creating mods by hand, which is something I don't have the time or skill
to do. The project contains no game content: no maps, text, pictures, sound or code from any Final
Fantasy game.

No art ships with it and none is generated: the pictures are made on your PC from your own game and ROM, and
AI-written code recolours or adapts some of them. Every kind is listed, with the code that does it, in
[ART-SOURCES.md](ART-SOURCES.md).

I use AI only for art I need and can't make myself. I'm not an artist, and this is a free project with
no income, so I can't pay one. I would rather have a pixel artist's work. If you are an artist and would like to replace any of it, I'd be
thrilled, and you'd get full credit for your work.

## Thanks

Lost Chapters gets better every time someone tries it and tells me what went wrong. Thank you!

- **Yosituna**: tried the first beta on Steam, found the freeze at the Lich statue in the entrance of Earthgift
  Shrine, and sent the log that led me straight to the fix in 0.1.1. Then played the whole shrine and found that
  Optimize ignored the new gear and that the bestiary skipped number 129, both fixed in 0.1.3. And then found
  the missing scenes, the entrance doors and the two problems on Steam that 0.1.5 fixed. And then wrote down
  most of what 0.1.6 mends: the Angel's Ring, the rivers and the map of Hellfire Chasm's small overworlds, the bridge, the
  name plates, Rubicante's height, the sudden cut after a lost battle and what the Faerie Tonic says.
- **gvdn**: reported the man who wandered out to sea in Hellfire Chasm, and spotted the first of the map tiles I corrected
  there.

## Credits

- [BepInEx](https://github.com/BepInEx/BepInEx) (LGPL-2.1),
  [Il2CppInterop](https://github.com/BepInEx/Il2CppInterop) (LGPL-3.0),
  [Harmony](https://github.com/pardeike/Harmony) (MIT), which every Pixel Remaster plugin stands on, and
  [UnityDoorstop](https://github.com/NeighTools/UnityDoorstop) (LGPL-2.1), which starts BepInEx. They come
  unchanged. The source of the three LGPL ones, in the exact versions I ship, is beside each
  [release](https://github.com/sonofskywalker3/Lost-Chapters/releases).
- [Magicite](https://github.com/Silvris/Magicite) and [Syldra](https://github.com/Silvris/Syldra) by
  Silvris (MIT), which load the new content.
- [Job Fair](https://github.com/IXTLIA/Job-Fair) by IXTLIA (MIT, copyright 2026): parts of the installer's
  core come from it.
- The [HMS Jayne](https://gitlab.com/hmsjayne/docs) group's notes on how Dawn of Souls works, and the
  notes by Kea and Vennobennu they build on. I read them for facts; no text or code is copied.
- [FF1PRAP](https://github.com/wildham0/FF1PRAP) by wildham0 (MIT): how the plugin changes where a door leads and
  what a chest holds follows its code.
- [ffr-hmsj](https://github.com/hmsjayne/ffr-hmsj) by Nicole Borrelli (Apache-2.0): my names for the Game Boy
  Advance game's event commands and table fields follow its tables.
- [FF1_Tools](https://github.com/geekbozu/FF1_Tools) by Rodger "Iambian" Weisman and Timothy "Geekboy1011" Keller (MIT): how my code reads the PSP version's
  files follows its description. Soul of Chaos itself doesn't use the PSP version.
- [FF1PR-Research](https://github.com/RajinDragon/FF1PR-Research) by RajinDragon and
  [ff6pr-kit](https://github.com/thomasjteachey/ff6pr-kit) by thomasjteachey, for what they found out
  about the Pixel Remasters. I learned from them; no code is copied.
- [UnityPy](https://github.com/K0lb3/UnityPy), Pillow and NumPy, which read and write the game's files,
  and PyInstaller, which packs the installer. Their licences are in the download, in the folder `notices`.

## Licence

My code is under the [MIT licence](LICENSE), copyright 2026 sonofskywalker3. The other projects it comes with keep
their own licences, listed above. None of this covers the games: they belong to Square Enix, and nothing of theirs is
here.

Not affiliated with or endorsed by Square Enix. FINAL FANTASY is a trademark of Square Enix.
You need your own copies of the games.
