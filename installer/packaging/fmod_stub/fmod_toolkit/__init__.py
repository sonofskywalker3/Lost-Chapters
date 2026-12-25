"""Stands in for fmod_toolkit in the package: UnityPy imports it to read sound, which no build here does, and FMOD itself may not be passed on."""


def raw_to_wav(*a, **k):
    raise RuntimeError("sound is not read by this build")
