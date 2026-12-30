LOST CHAPTERS: THE WORK OF OTHERS IN THIS PACKAGE

Lost Chapters is an unofficial mod. It is not affiliated with or endorsed by Square Enix. This package holds no file,
picture, text or sound of the games and no ROM: the mod is made on your PC, from your own copies.

Lost Chapters itself is under the MIT licence, copyright (c) 2026 sonofskywalker3: LICENSE.txt, beside the program.

Everything below is free software of other people. Each one's full licence text is in this folder, under its name.


1. PUT INTO YOUR GAME'S FOLDER (the mod loader, in _internal\payload\loader)

BepInEx 6.0.0-pre.2
    LGPL-2.1, copyright 2022 BepInEx Team. Unchanged, from its own release.
    Source of this version: https://github.com/BepInEx/BepInEx/tree/v6.0.0-pre.2
    (commit 53625800b86f6c68751445248260edf0b27a71c2)

UnityDoorstop 4.3.0 (winhttp.dll)
    LGPL-2.1. Unchanged, from BepInEx's release.
    Source of this version: https://github.com/NeighTools/UnityDoorstop/tree/v4.3.0
    (commit d061d7eabe9fc36140e7239955515801e2b9db12)

Il2CppInterop 1.4.6-ci.426
    LGPL-3.0; its text and the GPL-3.0 it builds on are both in Il2CppInterop-LICENSE.txt. By knah, BepInEx and
    others. Unchanged, from BepInEx's release.
    Source of this version:
    https://github.com/BepInEx/Il2CppInterop/tree/56bf1dadede34de71f5a8f5812e7063ff553c90b
    (the project has no tag for it; this is the commit from which the version was built on 16 May 2024)

    These three are separate files that you may replace with versions of your own, in the game's folder. The
    installer then sees them as changed, and says so; it does not stop you. Their source is also offered as
    archives beside the download of Lost Chapters.

Magicite 2.2.0 and Syldra
    MIT, copyright 2026 Silvris. https://github.com/Silvris/Magicite and https://github.com/Silvris/Syldra
    Magicite.dll and Syldra.dll are unchanged, from Magicite's release.
    Magicite.bundle IS CHANGED from Magicite's release: its picture is replaced by an empty, transparent one, nine
    of its ten sprites and its animation file are taken out, and the names and outlines of the rest are new. Only
    the empty sprite atlas that Magicite clones is left. The script that makes it is
    installer/packaging/blank_donor.py in the source of Lost Chapters. Please do not report problems with this
    file to Magicite's author.

.NET runtime 6.0.7 (the folder dotnet)
    MIT, copyright .NET Foundation and contributors: dotnet-LICENSE.txt and dotnet-THIRD-PARTY-NOTICES.txt.
    msquic.dll: MIT, copyright Microsoft Corporation: msquic-LICENSE.txt.
    coreclr.dll and Microsoft.DiaSymReader.Native.amd64.dll are under Microsoft's .NET Library License:
    dotnet-library-LICENSE.txt. By using them you agree to its terms.

Harmony, copyright 2017 Andreas Pardeike, and HarmonyX 2.10.2, copyright 2020 BepInEx     MIT
MonoMod 22.5.1.1, copyright 2015-2020 0x0ade                                             MIT
Mono.Cecil 0.11.4, copyright 2008-2018 Jb Evain and Novell                               MIT
Cpp2IL (with LibCpp2IL, StableNameDotNet, WasmDisassembler), copyright Sam Byass         MIT
Disarm, copyright Sam Byass                                                              MIT
AsmResolver 5.5.0, copyright Washi                                                       MIT
AssetRipper.CIL 1.0.0 and AssetRipper.Primitives 3.1.3, copyright ds5678                 MIT
Iced 1.21.0, copyright iced project and contributors                                     MIT
Capstone.NET 2.3.1, copyright Ahmed Garhy                                                MIT
Capstone, copyright 2013 COSEINC                                                         BSD
SemanticVersioning 2.0.2, copyright 2016 Adam Reeve                                      MIT
Dobby                                                                                    Apache-2.0


2. IN THE PROGRAM ITSELF

Mod Saves 0.2.0 (ModSaves.dll), copyright 2026 Jeff Moore                                MIT
Job Fair, copyright 2026 IXTLIA                                                          MIT
    The plan of the window and of installing through one program is after its launcher.
FF1PRAP, copyright 2025 wildham                                                          MIT
    How SoulOfChaos.dll changes where a door leads and what a chest holds is after its patches.
FF1_Tools, copyright 2017 Rodger "Iambian" Weisman and Timothy "Geekboy1011" Keller      MIT
    The reading of the PSP game's compressed files is after its description.
ffr-hmsj, by Nicole Borrelli                                                             Apache-2.0
    The names of the GBA game's event commands and table fields are after its disassembler and tables; changed.
Python 3.12, copyright Python Software Foundation, with the libraries its licence names  Python-LICENSE.txt
Tcl and Tk 8.6, copyright the Regents of the University of California and others         BSD-like
libffi, copyright 1996-2024 Anthony Green, Red Hat and others                            MIT
zlib, copyright 1995-2024 Jean-loup Gailly and Mark Adler                                zlib
Expat, copyright Thai Open Source Software Center, Clark Cooper, Expat maintainers       MIT
liblzma (XZ Utils)                                                                       0BSD
PyInstaller's starter, copyright PyInstaller Development Team
    GPL-2.0 or later, with an exception that allows programs packed with it to be given out under any licence.

The Python packages are in the folder python, each with its own licence: UnityPy and its parts tpk_ar, etcpak,
texture2ddecoder, astc_encoder_py, archspec, attrs, brotli, fsspec, lz4, and NumPy, Pillow and filelock.

Pillow and NumPy bring libraries of their own, whose licences are in those two folders. Two of them ask for these words:
    Portions of this software are copyright (c) 1996-2026 The FreeType Project (https://freetype.org).
    All rights reserved.
    This software is based in part on the work of the Independent JPEG Group.

Microsoft Visual C++ runtime (VCRUNTIME140.dll, VCRUNTIME140_1.dll and the files named MSVCP140)
    Copyright Microsoft Corporation. Unchanged, as they come with Python, Pillow and NumPy, under Microsoft's terms for
    the files it allows to be given out with a program.
