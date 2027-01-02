# Soul of Chaos: its pictures, for sprite packs

This page lists every picture my Soul of Chaos mod adds to FF1 Pixel Remaster, so that a sprite pack can
cover them. The names below are stable: I will not rename a group or a file. The mod comes with none of
these pictures. The installer makes them on the player's machine from their own game and their own Dawn of
Souls ROM, so there is nothing of the original in the download to start from; run the mod's installer and
look in `<game>/FINAL FANTASY_Data/StreamingAssets/Magicite/SoulOfChaos/plugin-files/`.

## How a pack replaces one

For monsters, weapons, field sprites and map tiles, a pack is an ordinary
[Magicite](https://github.com/Silvris/Magicite) mod with the same group and the same path:

```
Magicite/<your pack>/mn_ff1_s155/Assets/GameAssets/Serial/Res/Battle/Monster/MN_FF1_S155/MN_FF1_S155_C00.png
Magicite/<your pack>/mn_ff1_s155/Assets/GameAssets/Serial/Res/Battle/Monster/MN_FF1_S155/MN_FF1_S155_C00.spritedata
Magicite/<your pack>/wp_ff1_n41_c00/Assets/GameAssets/Serial/Res/Battle/BattleWeapon/WP_FF1_N41_C00/Default_00.png
Magicite/<your pack>/mo_ff1_n200_c00/Assets/GameAssets/Serial/Res/Chara/Map/MO_FF1_N200_C00/MO_FF1_N200_C00.atlas
```

- **Your pack's folder has to come before `SoulOfChaos`.** Pictures are not merged: Magicite takes the first
  file it finds, going through the mod folders in the order Windows lists them, which is by name. `HD Sprites`
  or `A Sprite Pack` is found first; `Sprite Pack` comes after `SoulOfChaos` and is not.
- **Bring the `.spritedata` beside each `.png`.** Magicite makes a sprite only when the picture's own folder
  has one, and a plain texture otherwise. Copy mine and keep its pivot. If your picture has another size, change
  the size in `Rect` too.
- **A field sprite is replaced whole.** Its `.atlas` names all of its pictures, and Magicite reads them from
  the mod that the `.atlas` came from. So copy the group's folder and change the pictures in it.
- **A monster has two pictures of one size**: `..._C00` is the monster, `..._Shadow` its shadow. Draw the shadow
  solid, in the dark grey (24, 24, 24) of the game's own: the game makes it see-through. Eight of mine are empty,
  because Dawn of Souls gives those monsters no shadow. Until 0.1.5 all of them were empty, and the shadow was part
  of `..._C00`.
- **You may bring your own shadow, or none.** With a `..._Shadow` in your pack, yours is shown. With `..._C00` alone,
  none of mine is drawn under it: a pack made for 0.1.5, with the shadow in the monster's picture, looks as it did
  then. (The bestiary's small picture is another file, see below.)
- **A big boss's feet belong 5 rows above the lower edge** of its 112x120 picture, and its shadow may reach down to the
  edge. In Dawn of Souls' own pictures most of them stand higher, with empty rows below. If yours do too, leave them so:
  for a boss with your picture, my plugin sets the party lower by the rows that are too many and puts the hand at the
  body it finds in your picture. It never sets one higher, and Echidna and Shinryu, whose pictures begin at the upper
  edge, stay where they are. It reads the picture only when your `.spritedata` shows it whole, one pixel to a pixel,
  hung by the middle of its lower edge, as mine do. Only my own battle parties are set lower: if another mod adds a party
  with one of my big bosses in it, and your picture has empty rows below, the boss floats in that party by those rows.
  Whoever makes such a party sets its `monster<n>_y_position` lower for your picture.
- **The Phantom Train is 114 wide, not 112**: it comes in from the screen's left edge, so its first column is there
  twice and the last one is empty. The game shakes it by a column as it dies, and that would show the ground beside
  it. One that is 112 wide works too: I then set it one column further left. With any other width, leave a column to
  spare at the left, beyond the screen's edge.
- **You may move a monster, or the hand that points at it**, with your own copy of `monster_party.csv` or `monster.csv`
  over mine. Then your numbers count: as soon as one big boss has another place, or another hand, than in mine, my plugin
  leaves that whole table as you made it. Make it from the version your players have. The numbers of weaknesses and
  ailments in `monster.csv` change between my versions, so my plugin puts those two columns right by itself. At the
  Phantom Train the hand stands before its nose and points left; with other hand numbers in that row, it points right like every other.
- **The bestiary's See Map shows a small one**, `Thumbnail` in a group `mt_...` of its own: the monster three times as
  large on a clear 226x226 square, without a shadow, as the game's own are. It is made from the same drawing as
  the monster's picture, so a pack that replaces one has to bring the other, or See Map still shows the old
  monster.
- **The world's tiles are there twice**: `Map_10010_soc00` in `map_10010` is the world the party walks on, and
  the same picture in `map_00000` is the one See Map shows. A pack that replaces one has to bring the other.
- **You need no `keys` folder** for my groups; my plugin tells Magicite about them.
- **Battle backgrounds and drifting clouds are different.** My plugin loads those itself from
  `plugin-files/backgrounds` and `plugin-files/clouds`, so Magicite never sees them. The only way to replace
  one today is to overwrite that file, and installing my mod again puts mine back.

I read these rules in the source of Magicite (commit 30f0d5d: `ResourceCreator.cs`, `ResourceGeneration.cs`) and
of my plugin. Test runs of the game had two packs by Yosituna in place and one made up for the test, with the
monsters' pictures alone: every monster stood there in the pack's picture with one shadow.

## Map tiles I corrected

Dawn of Souls draws 15 tiles wrongly on the three small overworlds of Hellfire Chasm. I corrected them, so these
places differ from the original on purpose. Only the picture changes: where you can walk and what you meet there is
the original's. gvdn spotted the first one. Cells are counted from 0, across and then down. The tile numbers are Dawn
of Souls' own; on the screen you see the Pixel Remaster's tile for each.

| Map | Cell | Original tile | Tile now | What was wrong |
| --- | --- | --- | --- | --- |
| `Map_10010_2` | 71, 10 | 146 | 68 | a mountain range cut off flat at its top |
| `Map_10010_2` | 45, 35 | 424 | 408 | a desert that ended in a straight line |
| `Map_10010_2` | 44, 36 | 424 | 423 | the same |
| `Map_10010_2` | 30, 58 | 424 | 408 | the same |
| `Map_10010_1` | 62, 24 | 247 | 87 | a wood that ended in a straight line |
| `Map_10010_1` | 27, 20 | 164 | 180 | a strip of grass across a marsh |
| `Map_10010_1` | 16, 32 | 244 | 196 | a marsh that ended in a straight line above the mountains |
| `Map_10010_1` | 17, 32 | 245 | 196 | the same |
| `Map_10010_1` | 39, 51 | 236 | 423 | a desert that ended in a straight line |
| `Map_10010_1` | 19, 58 | 160 | 501 | grass behind mountains where a river is |
| `Map_10010_1` | 81, 71 | 0 | 54 | open sea against the grass, with no shore |
| `Map_10010_3` | 84, 8 | 180 | 164 | a marsh that ended in a straight line under the shore |
| `Map_10010_3` | 80, 12 | 504 | 395 | mountains cut off flat over a river |
| `Map_10010_3` | 66, 23 | 84 | 68 | a mountain range cut off flat |
| `Map_10010_3` | 94, 23 | 198 | 182 | the missing end of a marsh |

## Reading the tables

- **Asset row**: the id of the picture's row in the game's table (`monster_asset`, `battle_equipment_asset`,
  `mapobject`, `battle_background_asset`). A pack does not need it.
- **Drawing**: "recolours `mn_ff1_048`" means the picture has the same drawing as that one of the game's own, in
  other colours, so a pack that already covers the game's can start from there. The game keeps all colours of
  one monster drawing in one group, as `_C00`, `_C01` and so on; the name is that of the first of them. For
  monsters and weapons this is read from the ROM, where two pictures of one drawing use the same tiles. "Its own drawing" means no
  older monster or weapon uses those tiles.
- The mod adds no icons. Its items use the game's.
- Two pictures are only there for players who own FF4 Pixel Remaster and ask for them: the bosses' blue flame,
  `mo_ff1_b203_c00`, and a version of `Map_20140_socc1` with FF4's own tiles.

## Monsters

| Group | Files (size) | Asset row | What it is | Dawn of Souls number | Drawing |
| --- | --- | --- | --- | --- | --- |
| `mn_ff1_s128` | `MN_FF1_S128_C00`, `MN_FF1_S128_Shadow` (112x120) | 20128 | Echidna | 128 | its own drawing |
| `mn_ff1_s129` | `MN_FF1_S129_C00`, `MN_FF1_S129_Shadow` (112x120) | 20129 | Cerberus | 129 | its own drawing |
| `mn_ff1_s130` | `MN_FF1_S130_C00`, `MN_FF1_S130_Shadow` (112x120) | 20130 | Ahriman | 130 | its own drawing |
| `mn_ff1_s131` | `MN_FF1_S131_C00`, `MN_FF1_S131_Shadow` (112x120) | 20131 | 2-Headed Dragon | 131 | its own drawing |
| `mn_ff1_s132` | `MN_FF1_S132_C00`, `MN_FF1_S132_Shadow` (112x120) | 20132 | Scarmiglione | 132 | its own drawing |
| `mn_ff1_s133` | `MN_FF1_S133_C00`, `MN_FF1_S133_Shadow` (112x120) | 20133 | Scarmiglione | 133 | its own drawing |
| `mn_ff1_s134` | `MN_FF1_S134_C00`, `MN_FF1_S134_Shadow` (112x120) | 20134 | Cagnazzo | 134 | its own drawing |
| `mn_ff1_s135` | `MN_FF1_S135_C00`, `MN_FF1_S135_Shadow` (112x120) | 20135 | Barbariccia | 135 | its own drawing |
| `mn_ff1_s136` | `MN_FF1_S136_C00`, `MN_FF1_S136_Shadow` (112x120) | 20136 | Rubicante | 136 | its own drawing |
| `mn_ff1_s137` | `MN_FF1_S137_C00`, `MN_FF1_S137_Shadow` (112x120) | 20137 | Gilgamesh | 137 | its own drawing |
| `mn_ff1_s138` | `MN_FF1_S138_C00`, `MN_FF1_S138_Shadow` (112x120) | 20138 | Omega | 138 | its own drawing |
| `mn_ff1_s139` | `MN_FF1_S139_C00`, `MN_FF1_S139_Shadow` (112x120) | 20139 | Shinryu | 139 | its own drawing |
| `mn_ff1_s140` | `MN_FF1_S140_C00`, `MN_FF1_S140_Shadow` (112x120) | 20140 | Atomos | 140 | its own drawing |
| `mn_ff1_s141` | `MN_FF1_S141_C00`, `MN_FF1_S141_Shadow` (112x120) | 20141 | Typhon | 141 | its own drawing |
| `mn_ff1_s142` | `MN_FF1_S142_C00`, `MN_FF1_S142_Shadow` (112x120) | 20142 | Orthros | 142 | its own drawing |
| `mn_ff1_s143` | `MN_FF1_S143_C00`, `MN_FF1_S143_Shadow` (114x120) | 20143 | Phantom Train | 143 | its own drawing |
| `mn_ff1_s144` | `MN_FF1_S144_C00`, `MN_FF1_S144_Shadow` (112x120) | 20144 | Death Gaze | 144 | its own drawing |
| `mn_ff1_s145` | `MN_FF1_S145_C00`, `MN_FF1_S145_Shadow` (32x32) | 20145 | Devil Wizard | 145 | recolours `mn_ff1_051` (Dark Wizard) |
| `mn_ff1_s146` | `MN_FF1_S146_C00`, `MN_FF1_S146_Shadow` (48x48) | 20146 | Abyss Worm | 146 | recolours `mn_ff1_019` (Purple Worm) |
| `mn_ff1_s147` | `MN_FF1_S147_C00`, `MN_FF1_S147_Shadow` (48x48) | 20147 | Elm Gigas | 147 | recolours `mn_ff1_004` (Hill Gigas) |
| `mn_ff1_s148` | `MN_FF1_S148_C00`, `MN_FF1_S148_Shadow` (48x48) | 20148 | Flare Gigas | 148 | recolours `mn_ff1_004` (Hill Gigas) |
| `mn_ff1_s149` | `MN_FF1_S149_C00`, `MN_FF1_S149_Shadow` (48x48) | 20149 | Unicorn | 149 | recolours `mn_ff1_052` (Crazy Horse) |
| `mn_ff1_s150` | `MN_FF1_S150_C00`, `MN_FF1_S150_Shadow` (48x48) | 20150 | Yellow Ogre | 150 | recolours `mn_ff1_012` (Ogre) |
| `mn_ff1_s151` | `MN_FF1_S151_C00`, `MN_FF1_S151_Shadow` (48x48) | 20151 | Mad Ogre | 151 | recolours `mn_ff1_012` (Ogre) |
| `mn_ff1_s152` | `MN_FF1_S152_C00`, `MN_FF1_S152_Shadow` (48x48) | 20152 | Mage Chimera | 152 | recolours `mn_ff1_044` (Chimera) |
| `mn_ff1_s153` | `MN_FF1_S153_C00`, `MN_FF1_S153_Shadow` (48x48) | 20153 | Yellow Dragon | 153 | recolours `mn_ff1_047` (Green Dragon) |
| `mn_ff1_s154` | `MN_FF1_S154_C00`, `MN_FF1_S154_Shadow` (48x48) | 20154 | Holy Dragon | 154 | recolours `mn_ff1_047` (Green Dragon) |
| `mn_ff1_s155` | `MN_FF1_S155_C00`, `MN_FF1_S155_Shadow` (48x48) | 20155 | Mythril Golem | 155 | recolours `mn_ff1_048` (Clay Golem) |
| `mn_ff1_s156` | `MN_FF1_S156_C00`, `MN_FF1_S156_Shadow` (48x48) | 20156 | Killer Shark | 156 | recolours `mn_ff1_007` (Shark) |
| `mn_ff1_s157` | `MN_FF1_S157_C00`, `MN_FF1_S157_Shadow` (48x48) | 20157 | Death Manticore | 157 | recolours `mn_ff1_031` (Manticore) |
| `mn_ff1_s158` | `MN_FF1_S158_C00`, `MN_FF1_S158_Shadow` (48x48) | 20158 | Blood Tiger | 158 | recolours `mn_ff1_024` (Lesser Tiger) |
| `mn_ff1_s159` | `MN_FF1_S159_C00`, `MN_FF1_S159_Shadow` (48x48) | 20159 | Dark Eye | 159 | recolours `mn_ff1_008` (Bigeyes) |
| `mn_ff1_s160` | `MN_FF1_S160_C00`, `MN_FF1_S160_Shadow` (48x48) | 20160 | Bloody Eye | 160 | recolours `mn_ff1_020` (Evil Eye) |
| `mn_ff1_s161` | `MN_FF1_S161_C00`, `MN_FF1_S161_Shadow` (32x32) | 20161 | Flood Gigas | 161 | recolours `mn_ff1_010` (Gigas Worm) |
| `mn_ff1_s162` | `MN_FF1_S162_C00`, `MN_FF1_S162_Shadow` (32x32) | 20162 | Poison Eagle | 162 | recolours `mn_ff1_034` (Cockatrice) |
| `mn_ff1_s163` | `MN_FF1_S163_C00`, `MN_FF1_S163_Shadow` (32x32) | 20163 | Black Goblin | 163 | recolours `mn_ff1_001` (Goblin) |
| `mn_ff1_s164` | `MN_FF1_S164_C00`, `MN_FF1_S164_Shadow` (32x32) | 20164 | Knocker | 164 | recolours `mn_ff1_001` (Goblin) |
| `mn_ff1_s165` | `MN_FF1_S165_C00`, `MN_FF1_S165_Shadow` (32x32) | 20165 | Desertpede | 165 | recolours `mn_ff1_014` (Scorpion) |
| `mn_ff1_s166` | `MN_FF1_S166_C00`, `MN_FF1_S166_Shadow` (32x32) | 20166 | Gloom Widow | 166 | recolours `mn_ff1_030` (Black Widow) |
| `mn_ff1_s167` | `MN_FF1_S167_C00`, `MN_FF1_S167_Shadow` (32x32) | 20167 | Duel Knight | 167 | recolours `mn_ff1_049` (Black Knight) |
| `mn_ff1_s168` | `MN_FF1_S168_C00`, `MN_FF1_S168_Shadow` (32x32) | 20168 | Squidraken | 168 | recolours `mn_ff1_045` (Piscodemon) |
| `mn_ff1_s169` | `MN_FF1_S169_C00`, `MN_FF1_S169_Shadow` (32x32) | 20169 | Pharaoh | 169 | recolours `mn_ff1_033` (Mummy) |
| `mn_ff1_s170` | `MN_FF1_S170_C00`, `MN_FF1_S170_Shadow` (32x32) | 20170 | Bonesnatch | 170 | recolours `mn_ff1_009` (Skeleton) |
| `mn_ff1_s171` | `MN_FF1_S171_C00`, `MN_FF1_S171_Shadow` (48x48) | 20171 | Silver Dragon | 171 | recolours `mn_ff1_028` (White Dragon) |
| `mn_ff1_s172` | `MN_FF1_S172_C00`, `MN_FF1_S172_Shadow` (48x48) | 20172 | Black Dragon | 172 | recolours `mn_ff1_028` (White Dragon) |
| `mn_ff1_s173` | `MN_FF1_S173_C00`, `MN_FF1_S173_Shadow` (48x48) | 20173 | Blue Troll | 173 | recolours `mn_ff1_016` (Troll) |
| `mn_ff1_s174` | `MN_FF1_S174_C00`, `MN_FF1_S174_Shadow` (48x48) | 20174 | Earth Troll | 174 | recolours `mn_ff1_016` (Troll) |
| `mn_ff1_s175` | `MN_FF1_S175_C00`, `MN_FF1_S175_Shadow` (48x48) | 20175 | Poison Naga | 175 | recolours `mn_ff1_043` (Water Naga) |
| `mn_ff1_s176` | `MN_FF1_S176_C00`, `MN_FF1_S176_Shadow` (48x48) | 20176 | Earth Plant | 176 | recolours `mn_ff1_039` (Ochu) |
| `mn_ff1_s177` | `MN_FF1_S177_C00`, `MN_FF1_S177_Shadow` (48x48) | 20177 | Yamatano Orochi | 177 | recolours `mn_ff1_040` (Hydra) |
| `mn_ff1_s178` | `MN_FF1_S178_C00`, `MN_FF1_S178_Shadow` (48x48) | 20178 | Dark Elemental | 178 | recolours `mn_ff1_027` (Earth Elemental) |
| `mn_ff1_s179` | `MN_FF1_S179_C00`, `MN_FF1_S179_Shadow` (48x48) | 20179 | Devil Hound | 179 | recolours `mn_ff1_011` (Hyenadon) |
| `mn_ff1_s180` | `MN_FF1_S180_C00`, `MN_FF1_S180_Shadow` (48x48) | 20180 | Sekhret | 180 | recolours `mn_ff1_015` (Minotaur) |
| `mn_ff1_s181` | `MN_FF1_S181_C00`, `MN_FF1_S181_Shadow` (48x48) | 20181 | Catoblepas | 181 | recolours `mn_ff1_003` (Lizard) |
| `mn_ff1_s182` | `MN_FF1_S182_C00`, `MN_FF1_S182_Shadow` (48x48) | 20182 | Hundlegs | 182 | recolours `mn_ff1_023` (Ankheg) |
| `mn_ff1_s183` | `MN_FF1_S183_C00`, `MN_FF1_S183_Shadow` (48x48) | 20183 | Undergrounder | 183 | recolours `mn_ff1_023` (Ankheg) |
| `mn_ff1_s184` | `MN_FF1_S184_C00`, `MN_FF1_S184_Shadow` (32x32) | 20184 | Death Elemental | 184 | recolours `mn_ff1_042` (Water Elemental) |
| `mn_ff1_s185` | `MN_FF1_S185_C00`, `MN_FF1_S185_Shadow` (32x32) | 20185 | Wild Nakk | 185 | recolours `mn_ff1_002` (Wolf) |
| `mn_ff1_s186` | `MN_FF1_S186_C00`, `MN_FF1_S186_Shadow` (32x32) | 20186 | Dark Wolf | 186 | recolours `mn_ff1_002` (Wolf) |
| `mn_ff1_s187` | `MN_FF1_S187_C00`, `MN_FF1_S187_Shadow` (32x32) | 20187 | Rock Gargoyle | 187 | recolours `mn_ff1_026` (Gargoyle) |
| `mn_ff1_s188` | `MN_FF1_S188_C00`, `MN_FF1_S188_Shadow` (32x32) | 20188 | Sahagin Queen | 188 | recolours `mn_ff1_005` (Sahagin) |
| `mn_ff1_s189` | `MN_FF1_S189_C00`, `MN_FF1_S189_Shadow` (32x32) | 20189 | Reaper | 189 | recolours `mn_ff1_017` (Shadow) |
| `mn_ff1_s190` | `MN_FF1_S190_C00`, `MN_FF1_S190_Shadow` (32x32) | 20190 | Python | 190 | recolours `mn_ff1_013` (Cobra) |
| `mn_ff1_s191` | `MN_FF1_S191_C00`, `MN_FF1_S191_Shadow` (32x32) | 20191 | Skuldier | 191 | recolours `mn_ff1_009` (Skeleton) |
| `mn_ff1_s192` | `MN_FF1_S192_C00`, `MN_FF1_S192_Shadow` (32x32) | 20192 | Red Flan | 192 | recolours `mn_ff1_029` (Green Slime) |
| `mn_ff1_s193` | `MN_FF1_S193_C00`, `MN_FF1_S193_Shadow` (32x32) | 20193 | Prototype | 193 | recolours `mn_ff1_041` (Guardian) |
| `mn_ff1_s194` | `MN_FF1_S194_C00`, `MN_FF1_S194_Shadow` (32x32) | 20194 | Revenant | 194 | recolours `mn_ff1_018` (Zombie) |

## Monsters, small pictures in the bestiary's See Map

| Group | Files (size) | Made from |
| --- | --- | --- |
| `mt_ff1_s128_c00` | `Thumbnail` (226x226) | `mn_ff1_s128` |
| `mt_ff1_s129_c00` | `Thumbnail` (226x226) | `mn_ff1_s129` |
| `mt_ff1_s130_c00` | `Thumbnail` (226x226) | `mn_ff1_s130` |
| `mt_ff1_s131_c00` | `Thumbnail` (226x226) | `mn_ff1_s131` |
| `mt_ff1_s132_c00` | `Thumbnail` (226x226) | `mn_ff1_s132` |
| `mt_ff1_s133_c00` | `Thumbnail` (226x226) | `mn_ff1_s133` |
| `mt_ff1_s134_c00` | `Thumbnail` (226x226) | `mn_ff1_s134` |
| `mt_ff1_s135_c00` | `Thumbnail` (226x226) | `mn_ff1_s135` |
| `mt_ff1_s136_c00` | `Thumbnail` (226x226) | `mn_ff1_s136` |
| `mt_ff1_s137_c00` | `Thumbnail` (226x226) | `mn_ff1_s137` |
| `mt_ff1_s138_c00` | `Thumbnail` (226x226) | `mn_ff1_s138` |
| `mt_ff1_s139_c00` | `Thumbnail` (226x226) | `mn_ff1_s139` |
| `mt_ff1_s140_c00` | `Thumbnail` (226x226) | `mn_ff1_s140` |
| `mt_ff1_s141_c00` | `Thumbnail` (226x226) | `mn_ff1_s141` |
| `mt_ff1_s142_c00` | `Thumbnail` (226x226) | `mn_ff1_s142` |
| `mt_ff1_s143_c00` | `Thumbnail` (226x226) | `mn_ff1_s143` |
| `mt_ff1_s144_c00` | `Thumbnail` (226x226) | `mn_ff1_s144` |
| `mt_ff1_s145_c00` | `Thumbnail` (226x226) | `mn_ff1_s145` |
| `mt_ff1_s146_c00` | `Thumbnail` (226x226) | `mn_ff1_s146` |
| `mt_ff1_s147_c00` | `Thumbnail` (226x226) | `mn_ff1_s147` |
| `mt_ff1_s148_c00` | `Thumbnail` (226x226) | `mn_ff1_s148` |
| `mt_ff1_s149_c00` | `Thumbnail` (226x226) | `mn_ff1_s149` |
| `mt_ff1_s150_c00` | `Thumbnail` (226x226) | `mn_ff1_s150` |
| `mt_ff1_s151_c00` | `Thumbnail` (226x226) | `mn_ff1_s151` |
| `mt_ff1_s152_c00` | `Thumbnail` (226x226) | `mn_ff1_s152` |
| `mt_ff1_s153_c00` | `Thumbnail` (226x226) | `mn_ff1_s153` |
| `mt_ff1_s154_c00` | `Thumbnail` (226x226) | `mn_ff1_s154` |
| `mt_ff1_s155_c00` | `Thumbnail` (226x226) | `mn_ff1_s155` |
| `mt_ff1_s156_c00` | `Thumbnail` (226x226) | `mn_ff1_s156` |
| `mt_ff1_s157_c00` | `Thumbnail` (226x226) | `mn_ff1_s157` |
| `mt_ff1_s158_c00` | `Thumbnail` (226x226) | `mn_ff1_s158` |
| `mt_ff1_s159_c00` | `Thumbnail` (226x226) | `mn_ff1_s159` |
| `mt_ff1_s160_c00` | `Thumbnail` (226x226) | `mn_ff1_s160` |
| `mt_ff1_s161_c00` | `Thumbnail` (226x226) | `mn_ff1_s161` |
| `mt_ff1_s162_c00` | `Thumbnail` (226x226) | `mn_ff1_s162` |
| `mt_ff1_s163_c00` | `Thumbnail` (226x226) | `mn_ff1_s163` |
| `mt_ff1_s164_c00` | `Thumbnail` (226x226) | `mn_ff1_s164` |
| `mt_ff1_s165_c00` | `Thumbnail` (226x226) | `mn_ff1_s165` |
| `mt_ff1_s166_c00` | `Thumbnail` (226x226) | `mn_ff1_s166` |
| `mt_ff1_s167_c00` | `Thumbnail` (226x226) | `mn_ff1_s167` |
| `mt_ff1_s168_c00` | `Thumbnail` (226x226) | `mn_ff1_s168` |
| `mt_ff1_s169_c00` | `Thumbnail` (226x226) | `mn_ff1_s169` |
| `mt_ff1_s170_c00` | `Thumbnail` (226x226) | `mn_ff1_s170` |
| `mt_ff1_s171_c00` | `Thumbnail` (226x226) | `mn_ff1_s171` |
| `mt_ff1_s172_c00` | `Thumbnail` (226x226) | `mn_ff1_s172` |
| `mt_ff1_s173_c00` | `Thumbnail` (226x226) | `mn_ff1_s173` |
| `mt_ff1_s174_c00` | `Thumbnail` (226x226) | `mn_ff1_s174` |
| `mt_ff1_s175_c00` | `Thumbnail` (226x226) | `mn_ff1_s175` |
| `mt_ff1_s176_c00` | `Thumbnail` (226x226) | `mn_ff1_s176` |
| `mt_ff1_s177_c00` | `Thumbnail` (226x226) | `mn_ff1_s177` |
| `mt_ff1_s178_c00` | `Thumbnail` (226x226) | `mn_ff1_s178` |
| `mt_ff1_s179_c00` | `Thumbnail` (226x226) | `mn_ff1_s179` |
| `mt_ff1_s180_c00` | `Thumbnail` (226x226) | `mn_ff1_s180` |
| `mt_ff1_s181_c00` | `Thumbnail` (226x226) | `mn_ff1_s181` |
| `mt_ff1_s182_c00` | `Thumbnail` (226x226) | `mn_ff1_s182` |
| `mt_ff1_s183_c00` | `Thumbnail` (226x226) | `mn_ff1_s183` |
| `mt_ff1_s184_c00` | `Thumbnail` (226x226) | `mn_ff1_s184` |
| `mt_ff1_s185_c00` | `Thumbnail` (226x226) | `mn_ff1_s185` |
| `mt_ff1_s186_c00` | `Thumbnail` (226x226) | `mn_ff1_s186` |
| `mt_ff1_s187_c00` | `Thumbnail` (226x226) | `mn_ff1_s187` |
| `mt_ff1_s188_c00` | `Thumbnail` (226x226) | `mn_ff1_s188` |
| `mt_ff1_s189_c00` | `Thumbnail` (226x226) | `mn_ff1_s189` |
| `mt_ff1_s190_c00` | `Thumbnail` (226x226) | `mn_ff1_s190` |
| `mt_ff1_s191_c00` | `Thumbnail` (226x226) | `mn_ff1_s191` |
| `mt_ff1_s192_c00` | `Thumbnail` (226x226) | `mn_ff1_s192` |
| `mt_ff1_s193_c00` | `Thumbnail` (226x226) | `mn_ff1_s193` |
| `mt_ff1_s194_c00` | `Thumbnail` (226x226) | `mn_ff1_s194` |

## Weapons in battle

| Group | Files (size) | Asset row | What it is | Dawn of Souls number | Drawing |
| --- | --- | --- | --- | --- | --- |
| `wp_ff1_n41_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20041 | Ultima Weapon | 41 | its own drawing |
| `wp_ff1_n42_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20042 | Ragnarok | 42 | recolours `wp_ff1_sw09_c00` (Excalibur) |
| `wp_ff1_n43_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20043 | Murasame | 43 | recolours `wp_ff1_ka00_c00` (Sasuke's Blade) |
| `wp_ff1_n44_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20044 | Lightbringer | 44 | its own drawing |
| `wp_ff1_n45_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20045 | Rune Staff | 45 | recolours `wp_ff1_st02_c00` (Healing Staff) |
| `wp_ff1_n46_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20046 | Judgment Staff | 46 | recolours `wp_ff1_st02_c00` (Healing Staff) |
| `wp_ff1_n47_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20047 | Dark Claymore | 47 | recolours `wp_ff1_sw02_c00` (Broadsword) |
| `wp_ff1_n48_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20048 | Duel Rapier | 48 | recolours `wp_ff1_sw01_c00` (Rapier) |
| `wp_ff1_n49_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20049 | Braveheart | 49 | recolours `wp_ff1_sw02_c00` (Broadsword) |
| `wp_ff1_n50_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20050 | Deathbringer | 50 | recolours `wp_ff1_sw00_c00` (Longsword) |
| `wp_ff1_n51_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (54x46) | 20051 | Enhancer | 51 | recolours `wp_ff1_sw01_c00` (Rapier) |
| `wp_ff1_n52_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20052 | Gigantaxe | 52 | recolours `wp_ff1_ax03_c00` (Light Axe) |
| `wp_ff1_n53_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20053 | Viking Axe | 53 | its own drawing |
| `wp_ff1_n54_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20054 | Rune Axe | 54 | recolours `wp_ff1_ax03_c00` (Light Axe) |
| `wp_ff1_n55_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20055 | Ogrekiller | 55 | recolours `wp_ff1_ax01_c00` (Great Axe) |
| `wp_ff1_n56_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20056 | Kikuichimonji | 56 | recolours `wp_ff1_ka01_c00` (Masamune) |
| `wp_ff1_n57_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20057 | Asura | 57 | recolours `wp_ff1_ka00_c00` (Sasuke's Blade) |
| `wp_ff1_n58_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20058 | Kotetsu | 58 | recolours `wp_ff1_ka00_c00` (Sasuke's Blade) |
| `wp_ff1_n59_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20059 | War Hammer | 59 | recolours `wp_ff1_hm01_c00` (Thor's Hammer) |
| `wp_ff1_n60_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (32x28) | 20060 | Assassin Dagger | 60 | recolours `wp_ff1_kn00_c00` (Knife) |
| `wp_ff1_n61_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (32x28) | 20061 | Orichalcum | 61 | recolours `wp_ff1_kn00_c00` (Knife) |
| `wp_ff1_n62_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (32x28) | 20062 | Mage Masher | 62 | recolours `wp_ff1_kn00_c00` (Knife) |
| `wp_ff1_n63_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (32x28) | 20063 | Gladius | 63 | recolours `wp_ff1_kn00_c00` (Knife) |
| `wp_ff1_n64_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (52x52) | 20064 | Sage's Staff | 64 | its own drawing |

## Field sprites

| Group | Files (size) | Asset row | What it is | Dawn of Souls number | Drawing |
| --- | --- | --- | --- | --- | --- |
| `mo_ff1_n146_c00` | `Default_00`, `Default_01` (32x32) | 20000 | stone statue of Lich | - | recolours `mo_ff1_n046_c00` |
| `mo_ff1_n147_c00` | `Default_00`, `Default_01` (32x32) | 20001 | stone statue of Marilith | - | recolours `mo_ff1_n047_c00` |
| `mo_ff1_n150_c00` | `Default_00`, `Default_01` (32x32) | 20002 | stone statue of Kraken | - | recolours `mo_ff1_n050_c00` |
| `mo_ff1_n148_c00` | `Default_00`, `Default_01` (32x32) | 20003 | stone statue of Tiamat | - | recolours `mo_ff1_n048_c00` |
| `mo_ff1_n199_c00` | `Default_00` (16x16) | 20010 | nothing: an empty picture for a blocked way | - | leave it as it is |
| `mo_ff1_n200_c00` | `Default_00`, `Default_01`, `LookDown_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20100 | undead king | 0x23 | recolours `mo_ff1_n010_c00` |
| `mo_ff1_n201_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20101 | undead queen | 0x3F | recolours `mo_ff1_n011_c00` |
| `mo_ff1_n202_c00` | `Action_00` (48x32); `Action_01` (64x40); `Default_00`, `Default_01` (32x32) | 20102 | Dark Bahamut | 0x65 | recolours `mo_ff1_n045_c00` |
| `mo_ff1_n203_c00` | `Default_00`, `Default_01`, `Down_00`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20103 | undead woman | 0x87 | recolours `mo_ff1_n103_c00` |
| `mo_ff1_n204_c00` | `Default_00`, `Default_01`, `Down_00`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20104 | stone woman | 0x8C | recolours `mo_ff1_n103_c00` |
| `mo_ff1_n205_c00` | `Attack_00`, `Attack_01`, `Default_00`, `Default_01`, `Down_00`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20105 | undead soldier | 0x88 | recolours `mo_ff1_n101_c00` |
| `mo_ff1_n206_c00` | `Attack_00`, `Attack_01`, `Default_00`, `Default_01`, `Down_00`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20106 | stone soldier | 0x8E | recolours `mo_ff1_n101_c00` |
| `mo_ff1_n207_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20107 | undead man with a mohawk | 0x89 | recolours `mo_ff1_n108_c00` |
| `mo_ff1_n208_c00` | `Default_00`, `Default_01`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20108 | undead man | 0x8A | recolours `mo_ff1_n102_c00` |
| `mo_ff1_n209_c00` | `Default_00`, `Default_01`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20109 | stone man | 0x8D | recolours `mo_ff1_n102_c00` |
| `mo_ff1_n210_c00` | `Default_00`, `Default_01`, `HandsUp_00`, `LookDownB_00`, `LookDownL_00`, `LookDown_00`, `RightHandUp_00`, `RightHandUp_01`, `Surprise_00`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20110 | undead old man | 0x8B | recolours `mo_ff1_n104_c00` |
| `mo_ff1_n211_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20111 | trickster (a faerie) | 0x2A | recolours `mo_ff1_n113_c00` |
| `mo_ff1_n212_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20112 | child | 0x7F | its own drawing |
| `mo_ff1_n213_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20113 | child | 0x80 | its own drawing |
| `mo_ff1_n214_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20114 | child | 0x81 | its own drawing |
| `mo_ff1_n215_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20115 | child | 0x82 | its own drawing |
| `mo_ff1_n216_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20116 | child | 0x83 | its own drawing |
| `mo_ff1_n217_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20117 | beaver | 0x86 | its own drawing |
| `mo_ff1_n218_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20118 | wizard | 0x8F | its own drawing |
| `mo_ff1_n219_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20119 | wizard | 0x90 | its own drawing |
| `mo_ff1_n220_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20120 | wizard | 0x91 | its own drawing |
| `mo_ff1_n221_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20121 | wizard | 0x92 | its own drawing |
| `mo_ff1_n222_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20122 | wizard | 0x93 | its own drawing |
| `mo_ff1_n223_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20123 | wizard | 0x94 | its own drawing |
| `mo_ff1_n224_c00` | `Default_00` (24x40) | 20124 | palm tree | 0x7E | its own drawing |
| `mo_ff1_n225_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03`, `Default_04` (16x32) | 20125 | wandering spirit | 0x7D | its own drawing |
| `mo_ff1_n226_c00` | `Default_00` (28x26) | 20126 | crawling creature, pose 1 | 0x85 | its own drawing |
| `mo_ff1_n227_c00` | `Default_00` (28x26) | 20127 | crawling creature, pose 2 | 0x85 | its own drawing |
| `mo_ff1_n228_c00` | `Default_00` (28x26) | 20128 | crawling creature, pose 3 | 0x85 | its own drawing |
| `mo_ff1_n229_c00` | `Default_00` (28x26) | 20129 | crawling creature, pose 4 | 0x85 | its own drawing |
| `mo_ff1_n230_c00` | `Default_00` (28x26) | 20130 | crawling creature, pose 5 | 0x85 | its own drawing |
| `mo_ff1_n231_c00` | `Default_00` (28x26) | 20131 | crawling creature, pose 6 | 0x85 | its own drawing |
| `mo_ff1_n232_c00` | `Default_00` (28x26) | 20132 | crawling creature, pose 7 | 0x85 | its own drawing |
| `mo_ff1_n233_c00` | `Default_00` (28x26) | 20133 | crawling creature, pose 8 | 0x85 | its own drawing |
| `mo_ff1_n234_c00` | `Default_00` (28x26) | 20134 | crawling creature, pose 9 | 0x85 | its own drawing |
| `mo_ff1_n235_c00` | `Default_00` (16x16) | 20135 | "!" balloon | 0xB4 | its own drawing |
| `mo_ff1_n236_c00` | `Default_00`, `Default_01`, `Default_02`, `Default_03` (16x16) | 20136 | Star Ruby | 0x58 | its own drawing |
| `mo_ff1_n237_c00` | `Default_00`, `WalkB_00`, `WalkL_00` (16x16) | 20137 | dancer spinning one way | - | copies `mo_ff1_n109_c00` |
| `mo_ff1_n238_c00` | `Default_00`, `WalkB_00`, `WalkL_00` (16x16) | 20138 | dancer spinning the other way | - | copies `mo_ff1_n109_c00` |
| `mo_ff1_n239_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20139 | mermaid, purple | 0x1A | recolours `mo_ff1_n027_c00` |
| `mo_ff1_n240_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20140 | mermaid, green | 0x1C | recolours `mo_ff1_n027_c00` |
| `mo_ff1_n241_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20141 | mermaid, blue | 0x1D | recolours `mo_ff1_n027_c00` |
| `mo_ff1_n242_c00` | `Default_00`, `Default_01`, `WalkB_00`, `WalkB_01`, `WalkL_00`, `WalkL_01` (16x16) | 20142 | mermaid, pink-red | 0x1E | recolours `mo_ff1_n027_c00` |

## Battle backgrounds (files in the mod's own folder)

| File | Size | Asset row | What it is | Dawn of Souls number | Drawing |
| --- | --- | --- | --- | --- | --- |
| `soc_bg_1f.png` | 512x256 | 20031 | Lava Shrine | 0x1F | recolours `bg_ff1_15` |
| `soc_bg_20.png` | 512x256 | 20032 | Dark Woods | 0x20 | recolours `bg_ff1_05` |
| `soc_bg_21.png` | 512x256 | 20033 | plains at sunset | 0x21 | recolours `bg_ff1_01` |
| `soc_bg_22.png` | 512x256 | 20034 | lake at sunset | 0x22 | recolours `bg_ff1_08` |
| `soc_bg_23.png` | 512x256 | 20035 | forest at sunset | 0x23 | recolours `bg_ff1_03` |
| `soc_bg_24.png` | 512x256 | 20036 | desert at sunset | 0x24 | recolours `bg_ff1_11` |
| `soc_bg_25.png` | 512x256 | 20037 | marsh at sunset | 0x25 | recolours `bg_ff1_10` |
| `soc_bg_26.png` | 512x256 | 20038 | swamp at sunset | 0x26 | recolours `bg_ff1_09` |

## Drifting clouds (files in the mod's own folder)

| File | Size | Where | Drawing |
| --- | --- | --- | --- |
| `c2_0.png` | 152x32 | the sky of floor 0xA9 | its own drawing |
| `c2_1.png` | 152x32 | the sky of floor 0xA9 | its own drawing |
| `c2_2.png` | 152x32 | the sky of floor 0xA9 | its own drawing |
| `c2_3.png` | 152x32 | the sky of floor 0xA9 | its own drawing |
| `c2_4.png` | 152x32 | the sky of floor 0xA9 | its own drawing |
| `c3_0.png` | 152x32 | the sky of floor 0xC6 | its own drawing |
| `c3_1.png` | 152x32 | the sky of floor 0xC6 | its own drawing |
| `c3_2.png` | 152x32 | the sky of floor 0xC6 | its own drawing |
| `c3_3.png` | 152x32 | the sky of floor 0xC6 | its own drawing |
| `c3_4.png` | 152x32 | the sky of floor 0xC6 | its own drawing |

## Map tiles and skies

| Group | File | Size | Where | Drawing |
| --- | --- | --- | --- | --- |
| `map_00000` | `Map_10010_soc00` | 1024x512 | the world in the bestiary's See Map | the same picture as `map_10010`'s |
| `map_10010` | `Map_10010_soc00` | 1024x512 | the world map | `Map_10010` with cells changed or added |
| `map_10010` | `Map_10010_soc95` | 1024x512 | floor 0x95 | `Map_10010` with cells changed or added |
| `map_10010` | `Map_10010_socd2` | 1024x512 | floor 0xD2 | `Map_10010` with cells changed or added |
| `map_10010` | `Map_10010_socd3` | 1024x512 | floor 0xD3 | `Map_10010` with cells changed or added |
| `map_20040` | `Map_20040_soc83` | 512x512 | floor 0x83 | `Map_20040` with cells changed or added |
| `map_20060` | `Map_20060_socbc` | 512x512 | floor 0xBC | `Map_20060` with cells changed or added |
| `map_20061` | `Map_20061_2_soc9d` | 512x512 | floor 0x9D | `Map_20061_2` with cells changed or added |
| `map_20081` | `Map_20081_soca9` | 512x512 | floor 0xA9 | `Map_20081` with cells changed or added |
| `map_20090` | `Map_20090_socac` | 512x512 | floor 0xAC | `Map_20090` with cells changed or added |
| `map_20090` | `Map_20090_socc6` | 512x512 | floor 0xC6 | `Map_20090` with cells changed or added |
| `map_20110` | `Map_20110_soc80` | 512x512 | floor 0x80 | `Map_20110` with cells changed or added |
| `map_20110` | `Map_20110_soc8a` | 512x512 | floor 0x8A | `Map_20110` with cells changed or added |
| `map_20110` | `Map_20110_socb0` | 512x512 | floor 0xB0 | `Map_20110` with cells changed or added |
| `map_20140` | `Map_20140_soc8b` | 512x512 | floor 0x8B | `Map_20140` with cells changed or added |
| `map_20140` | `Map_20140_socc1` | 512x512 | floor 0xC1 | `Map_20140` with cells changed or added |
| `map_20160` | `Map_20160_soc99` | 512x512 | floor 0x99 | `Map_20160` with cells changed or added |
| `map_20160` | `Map_20160_soca1` | 512x512 | floor 0xA1 | `Map_20160` with cells changed or added |
| `map_20160` | `Map_20160_socb6` | 512x512 | floor 0xB6 | `Map_20160` with cells changed or added |
| `map_30051` | `Map_30051_soc90` | 512x512 | floor 0x90 | `Map_30051` with cells changed or added |
| `map_30051` | `Map_30051_soc92` | 512x512 | floor 0x92 | `Map_30051` with cells changed or added |
| `map_30051` | `Map_30051_soc94` | 512x512 | floor 0x94 | `Map_30051` with cells changed or added |
| `map_30051` | `Map_30051_socb1` | 512x512 | floor 0xB1 | `Map_30051` with cells changed or added |
| `map_30051` | `Map_30051_socb4` | 512x512 | floor 0xB4 | `Map_30051` with cells changed or added |
| `map_30081` | `Map_30081_socae` | 1024x512 | floor 0xAE | `Map_30081` with cells changed or added |
| `map_30091` | `Map_30091_soc7b` | 512x512 | floor 0x7B | `Map_30091` with cells changed or added |
| `map_far_background` | `soc_clouds_blue` | 256x256 | the sky behind floor 0xA9 | its own drawing |
| `map_far_background` | `soc_clouds_sunset` | 256x256 | the sky behind floor 0xC6 | its own drawing |
| `map_far_world` | `Map_10010_1_water_controller` | 1024x1024 | which water of floor 0x95 is a river, and where the sea is pale | its own drawing |
| `map_far_world` | `Map_10010_2_water_controller` | 1024x1024 | which water of floor 0xD2 is a river, and where the sea is pale | its own drawing |
| `map_far_world` | `Map_10010_3_water_controller` | 1024x1024 | which water of floor 0xD3 is a river, and where the sea is pale | its own drawing |

## Empty pictures (files in the mod's own folder)

| File | Size | What it is |
| --- | --- | --- |
| `112x120.png` | 112x120 | put in place of my shadow when a pack brings a monster's picture without one |
| `114x120.png` | 114x120 | put in place of my shadow when a pack brings a monster's picture without one |
| `32x32.png` | 32x32 | put in place of my shadow when a pack brings a monster's picture without one |
| `48x48.png` | 48x48 | put in place of my shadow when a pack brings a monster's picture without one |
