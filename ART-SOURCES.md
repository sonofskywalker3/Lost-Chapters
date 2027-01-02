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
| [soc_water.py](scripts/soc_water.py) | The pictures that tell the game which water is a river on Hellfire Chasm's three small overworlds | Painted by AI-written code from the kinds of ground in DoS's maps: green where a river is, paler where the sea is shallow. PR draws its own water from them; nothing is copied from PR's picture of its world |
| [soc_mends.py](scripts/soc_mends.py) | 15 tiles on Hellfire Chasm's three small overworlds | PR's own world tiles, not redrawn: where DoS's map has a tile that does not fit its neighbours, AI-written code puts the one whose edges fit best. Each is listed in the [pictures guide](docs/soul-of-chaos-pictures.md#map-tiles-i-corrected) |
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
| [soc_monsters.py](scripts/soc_monsters.py), [sprites.py](scripts/legacy/ff1/sprites.py) | The 67 new monsters and bosses, and their shadows | DoS's drawings; no pixel of a monster is redrawn or recoloured. The shadow DoS draws into 59 of them is taken out into a picture of its own, in the dark grey of PR's shadows, and PR shows it see-through. The big bosses that stand on the ground are set lower on their canvas. The Phantom Train has its first column of pixels twice and an empty one at the other side |
| [Hands.cs](plugins/SoulOfChaos/Hands.cs) | The pointing hand at the Phantom Train | PR's own hand, turned round left to right while the game runs; not redrawn or recoloured |
| [soc_hits.py](scripts/soc_hits.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs), [EffectChange.cs](plugins/SoulOfChaos/EffectChange.cs) | The small red slash when the Assassin Dagger hits | PR's own small pink slash, given three of the colours DoS has for that hit while the game runs; its shape and movement are PR's, and PR's own weapons keep the pink |
| [soc_hits.py](scripts/soc_hits.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs), [EffectChange.cs](plugins/SoulOfChaos/EffectChange.cs), [Fields.cs](plugins/SoulOfChaos/Fields.cs) | The Phantom Train's Acid Rain | PR's own Scourge in the blues of DoS's splash, smaller and without its dark ring, with the grains of PR's ice storm darkened and falling, on a paler field; all while the game runs |
| [soc_hits.py](scripts/soc_hits.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs), [EffectChange.cs](plugins/SoulOfChaos/EffectChange.cs) | Atomos's Wormhole | No picture: PR's own way of moving a target, on a path written after DoS's. The light of the effect it is taken from is left out |
| [soc_hits.py](scripts/soc_hits.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs), [EffectChange.cs](plugins/SoulOfChaos/EffectChange.cs), [Fields.cs](plugins/SoulOfChaos/Fields.cs) | Rubicante's Scorch | PR's own Fire, a quarter as large, in white and yellow, many times around the one it strikes, on a field gone red; all while the game runs |
| [soc_hits.py](scripts/soc_hits.py), [Hits.cs](plugins/SoulOfChaos/Hits.cs), [EffectChange.cs](plugins/SoulOfChaos/EffectChange.cs), [Fields.cs](plugins/SoulOfChaos/Fields.cs) | Barbariccia's Ray | PR's own stone gaze with the pillar of its Fira three times, made thin and coloured white and violet, on a field half as bright; all while the game runs |
| [soc_thumbnails.py](scripts/soc_thumbnails.py), [sprites.py](scripts/legacy/ff1/sprites.py) | The 67 new monsters' small square pictures in the bestiary's See Map | DoS's drawings with the shadow on the ground taken out, three times as large, cut to PR's square; nothing redrawn |

PR's own weapons, spells and abilities keep their looks: each change is made to a copy.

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
welcome. Every picture's name, size and place is in the [pictures guide](docs/soul-of-chaos-pictures.md).
