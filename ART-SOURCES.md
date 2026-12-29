# Art sources

Where every piece of new or changed art in Lost Chapters comes from.

**No game art is in this repo or in the download.** The pictures are made on your computer, from your
own copy of the game and your own ROM, when you install a pack. So the lists below link to the code
that makes each kind of picture. I design and test this, and the code is written with Claude
Code under my direction, so I count every change it makes to a picture as **changed by AI**. No picture is
generated.

I use AI only for art I need and can't make myself: I'm not an artist, and this is a free project with
no income, so I can't pay one. If you'd like to replace anything here, see the end.

The installer has no icon or logo of its own. One picture file is in the download, and it is empty: see
[The installer](#the-installer).

In the tables, "PR" is FINAL FANTASY Pixel Remaster and "DoS" is Final Fantasy I & II: Dawn of Souls
(Game Boy Advance).

## Soul of Chaos: changed by AI-written code

### Floors

| Made by | What it is | How it was made |
| --- | --- | --- |
| [soc_moods.py](scripts/soc_moods.py), [soc_lab.py](scripts/soc_lab.py), [soc_watercolour.py](scripts/soc_watercolour.py) | Four floors whose colours set their mood in DoS | PR's tiles, recoloured with DoS's own colours |
| [soc_waterbed.py](scripts/soc_waterbed.py) | The ground under the water on the floors with PR's moving water | PR's own water bed tiles laid in PR's pattern, tinted on the recoloured floors |
| [soc_romfloor.py](scripts/soc_romfloor.py) | Nine floors PR has no matching tiles for | DoS's tiles; the water cut out so that PR's moving water shows through, and the shadows made transparent |
| [soc_roomdoors.py](scripts/soc_roomdoors.py) | Shut room doors on floors whose tiles have none | PR's or DoS's own door, cut to fit, DoS's in the colours of the floor outside |
| [soc_recolour.py](scripts/soc_recolour.py) | The tile sheets these floors use | A copy of a PR tile sheet with other tiles pasted in its empty places |
| [soc_dungeon.py](scripts/soc_dungeon.py), [soc_inn_scene.py](scripts/soc_inn_scene.py) | The bed tiles in the dungeons' inns, with the party asleep under the blankets | PR's bed tiles, layered so that the blanket covers the sleeper |
| [soc_sky.py](scripts/soc_sky.py), [clouds.py](scripts/legacy/ff1/clouds.py), [Clouds.cs](plugins/SoulOfChaos/Clouds.cs) | The sky and drifting clouds under two floors | DoS's sky and clouds, saved as new pictures and moved by the plugin |

### Characters and statues

| Made by | What it is | How it was made |
| --- | --- | --- |
| [soc_fieldsprites.py](scripts/soc_fieldsprites.py) | Townsfolk and other characters whose colours mean something in DoS (undead, turned to stone, a dark dragon king, a trickster faerie, mermaids) | Palette swaps of PR's characters, in DoS's colours |
| [soc_statues.py](scripts/soc_statues.py) | The four fiends' statues at the dungeon entrances | PR's fiends turned stone grey |
| [soc_spins.py](scripts/soc_spins.py) | Dancers who spin | A copy of PR's dancer with its frames timed differently; nothing redrawn |

### Battles

| Made by | What it is | How it was made |
| --- | --- | --- |
| [soc_backgrounds.py](scripts/soc_backgrounds.py), [battle_backgrounds.py](scripts/legacy/ff1/battle_backgrounds.py) | Eight battle backgrounds: a lava shrine, dark woods and six sunsets | PR's paintings, recoloured with the colours DoS gives the same scenes |
| [soc_weaponlooks.py](scripts/soc_weaponlooks.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs) | The small red slash when the Assassin Dagger hits | PR's own small pink slash, given three of the colours DoS has for that hit while the game runs; its shape and movement are PR's, and PR's own weapons keep the pink |
| [soc_thumbnails.py](scripts/soc_thumbnails.py), [sprites.py](scripts/legacy/ff1/sprites.py) | The 67 new monsters' small square pictures in the bestiary's See Map | DoS's drawings with the shadow on the ground taken out, three times as large, cut to PR's square; nothing redrawn |

[Backgrounds.cs](plugins/SoulOfChaos/Backgrounds.cs) and
[BestiaryBackgrounds.cs](plugins/SoulOfChaos/BestiaryBackgrounds.cs) show those backgrounds in battle and in
the bestiary.

## The installer

| Made by | What it is | How it was made |
| --- | --- | --- |
| [blank_donor.py](installer/packaging/blank_donor.py) | `Magicite.bundle`, a file the mod loader Magicite needs | Magicite's own file by Silvris (MIT) with its picture replaced by an empty, see-through one of 16x16 pixels, by AI-written code |

## Soul of Chaos: copied as it is

The drawing is not changed here, only saved in the form PR uses or put in a new place.

| Made by | What it is | Taken from |
| --- | --- | --- |
| [soc_monsters.py](scripts/soc_monsters.py), [sprites.py](scripts/legacy/ff1/sprites.py) | The 67 new monsters and bosses, with a blank shadow picture | DoS |
| [weapon_sprites.py](scripts/legacy/ff1/weapon_sprites.py), [soc_weaponlooks.py](scripts/soc_weaponlooks.py) | The battle pictures of the 24 new weapons, cut to what they show and set on PR's canvas | DoS |
| [soc_fieldsprites.py](scripts/soc_fieldsprites.py), [field_sprites.py](scripts/legacy/ff1/field_sprites.py) | Characters and things PR doesn't have, such as children, beavers, wizards, spirits and robots | DoS |
| [soc_tileanim.py](scripts/soc_tileanim.py), [tileanim.py](scripts/legacy/ff1/tileanim.py) | Moving tiles on the floors drawn from DoS, and the bubbles over Lifespring Grotto on the world map | DoS |
| [soc_see_map.py](scripts/soc_see_map.py), [soc_recolour.py](scripts/soc_recolour.py) | The four dungeon entrances on the bestiary's See Map, the same as on the world map | PR's world map tiles, and DoS's bubbles over Lifespring Grotto |
| [soc_newtiles.py](scripts/soc_newtiles.py), [soc_newlooks.py](scripts/soc_newlooks.py), [soc_layout.py](scripts/soc_layout.py), [soc_tilesets.py](scripts/soc_tilesets.py) | Every other floor, laid out as in DoS | PR's tiles |
| [soc_stairs.py](scripts/soc_stairs.py) | Stairs | PR |
| [soc_world.py](scripts/soc_world.py) | Hellfire Chasm's outdoor floors | PR's world map tiles |
| [soc_effects.py](scripts/soc_effects.py) | Torch flames and light from windows | PR |

## Replacements welcome

I would rather use art made by people. If you would like to draw a replacement for any piece above, open
an issue or a pull request: it will be used with full credit to you, under the licence you choose. The 67
monsters drawn in the Pixel Remaster's style would make the biggest difference, but any single piece is
welcome.
