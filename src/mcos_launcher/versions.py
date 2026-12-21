# SPDX-License-Identifier: GPL-3.0-or-later
"""Minecraft versions and mod loader versions."""

import re

from . import net

MOJANG = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FABRIC = "https://meta.fabricmc.net/v2"
QUILT = "https://meta.quiltmc.org/v3"
PRISM_META = "https://meta.prismlauncher.org/v1"

LOADERS = ("fabric", "quilt", "forge", "neoforge")


def minecraft(snapshots=False):
    """Minecraft versions, newest first: [{id, type, released}]."""
    data = net.cached_json(MOJANG, 3600)
    out = []
    for v in data.get("versions", []):
        if v.get("type") == "release" or (snapshots and v.get("type") == "snapshot"):
            out.append({"id": v["id"], "type": v["type"], "released": v.get("releaseTime", "")})
    return out


def releases():
    return [v["id"] for v in minecraft()]


def loader_versions(loader, mc):
    """Versions of a loader for a Minecraft version, best first: [{version, stable}]."""
    if loader == "fabric":
        data = net.cached_json(f"{FABRIC}/versions/loader/{mc}", 3600)
        return [{"version": v["loader"]["version"], "stable": bool(v["loader"].get("stable"))} for v in data]
    if loader == "quilt":
        data = net.cached_json(f"{QUILT}/versions/loader/{mc}", 3600)
        out = [{"version": v["loader"]["version"],
                "stable": "-" not in v["loader"]["version"]} for v in data]
        return out
    if loader in ("forge", "neoforge"):
        uid = "net.minecraftforge" if loader == "forge" else "net.neoforged"
        data = net.cached_json(f"{PRISM_META}/{uid}/index.json", 3600)
        out = []
        for v in data.get("versions", []):
            needs = [r.get("equals") for r in v.get("requires", []) if r.get("uid") == "net.minecraft"]
            if mc in needs:
                out.append({"version": v["version"], "stable": bool(v.get("recommended"))
                            or v.get("type") == "release" or "beta" not in v["version"],
                            "released": v.get("releaseTime", "")})
        out.sort(key=lambda v: v.get("released", ""), reverse=True)
        return out
    return []


def best_loader_version(loader, mc):
    """The version to use: the newest stable one (else the newest). None if there's none."""
    if not loader:
        return None
    versions = loader_versions(loader, mc)
    stable = [v for v in versions if v["stable"]]
    pick = (stable or versions or [None])[0]
    return pick["version"] if pick else None


def loader_supports(loader, mc):
    try:
        return best_loader_version(loader, mc) is not None
    except net.NetError:
        return False


def version_key(v):
    """Sort key for versions like 1.21.11, 26.1, 26.1.2."""
    return [int(p) if p.isdigit() else 0 for p in re.split(r"[.\-]", v)]


def is_release(v):
    return bool(re.fullmatch(r"\d+(\.\d+){1,2}", v or ""))
