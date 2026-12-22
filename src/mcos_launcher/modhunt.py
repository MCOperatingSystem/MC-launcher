# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding the mod that crashes a pack by halving: start a copy of the pack with half of its mods,
keep the half that works, and narrow the half that crashes down to one mod.

A mod is never on without the mods it needs, and a mod is never turned off while a turned-on mod
needs it: what is tested, and what is turned off at the end, always comes with its dependencies."""

import os
import time

from . import crash, net, paths


class HuntError(Exception):
    """The hunt couldn't run. The message is for the player."""


def _mods(pack):
    out = []
    for m in pack.content("mods"):
        if not m["disabled"]:
            out.append((m, crash.read_jar(m["path"], classes=False)))
    return out


def with_needs(chosen, mods):
    """The files of `chosen` plus every mod they need (and what those need)."""
    by_id = {}
    for m, j in mods:
        for i in j.ids:
            by_id.setdefault(i, m["file"])
    jars = {m["file"]: j for m, j in mods}
    out, todo = set(), list(chosen)
    while todo:
        f = todo.pop()
        if f in out:
            continue
        out.add(f)
        for dep in jars[f].depends:
            if dep in by_id and by_id[dep] not in out:
                todo.append(by_id[dep])
    return out


def needing(files, mods):
    """`files` plus every mod that needs one of them (they can't stay on without it)."""
    jars = {m["file"]: j for m, j in mods}
    out = set(files)
    changed = True
    while changed:
        changed = False
        gone = set().union(*(jars[f].ids for f in out)) if out else set()
        for f, j in jars.items():
            if f not in out and gone & set(j.depends):
                out.add(f)
                changed = True
    return out


def _split(suspects, good, mods):
    """About half of the suspects (by how many mods they bring along), never none."""
    half, size = [], 0
    # mods that bring the fewest others along first, so a library is tested before what needs it
    for f in sorted(suspects, key=lambda f: len(with_needs([f], mods) - good)):
        brings = len(with_needs(half + [f], mods) - good)
        if half and brings > len(suspects) // 2:
            break
        half.append(f)
        size = brings
    return half if size < len(suspects) else half[:1]


def hunt(pack, test, status=lambda s: None, cancelled=lambda: False):
    """test(files that are on) -> "works" / "crashed" / anything else (couldn't tell).
    Returns {"culprit": [files], "off": [files turned off with it], "tests": n} or {"result": why}."""
    mods = _mods(pack)
    if not mods:
        raise HuntError("This pack has no mods turned on, so no mod can be the problem.")
    files = sorted(m["file"] for m, _ in mods)
    names = {m["file"]: m.get("name") or (j.names[0] if j.names else m["file"]) for m, j in mods}
    count = [0]
    # every halving is one test, plus the two first ones and the last check
    rounds = 3 + max(1, len(files)).bit_length()

    def run(on, what):
        if cancelled():
            raise HuntError("Stopped.")
        count[0] += 1
        status(f"Test {count[0]} of about {rounds}: {what}… ({count[0]}/{rounds})")
        result = test(sorted(on))
        if result not in ("works", "crashed"):
            raise HuntError(f"A test couldn't finish ({result}), so the search stopped. Nothing was changed.")
        return result

    if run(set(), "Minecraft with every mod off") == "crashed":
        return {"result": "Minecraft crashes even with every mod off, so it isn't a mod. Look at the game's log, "
                          "or try another Java or less memory in the pack's settings.", "tests": count[0]}
    if run(set(files), f"all {len(files)} mods") == "works":
        return {"result": "The pack started fine with all its mods in the test. The crash may only happen in a "
                          "world or a server; press Play again and it'll be looked at if it happens again.",
                "tests": count[0]}
    good, suspects = set(), list(files)
    while len(suspects) > 1:
        half = _split(suspects, good, mods)
        on = with_needs(half, mods) | good
        if run(on, f"{len(on)} mods") == "works":
            good = on
            suspects = [f for f in suspects if f not in good]
        else:
            narrowed = [f for f in suspects if f in on and f not in good]
            if len(narrowed) >= len(suspects):
                break  # these can only be tested together
            suspects = narrowed
        if not suspects:
            break
    if not suspects:
        return {"result": "The crash only happens when several mods are on together, so no single mod could be "
                          "picked out. Nothing was changed.", "tests": count[0]}
    off = needing(set(suspects), mods)
    # one last start without it, to be sure
    confirmed = run(set(files) - off, f"every mod but {names[suspects[0]]}") == "works"
    for m, _ in mods:
        if m["file"] in off:
            pack.set_disabled("mods", m["file"], True)
    return {"culprit": [names[f] for f in suspects], "off": [names[f] for f in sorted(off - set(suspects))],
            "confirmed": confirmed, "tests": count[0]}


def smoke_test(pack, cancelled=lambda: False, log=lambda s: None):
    """A test function for hunt(): starts a copy of the pack, hidden, with only the given mods."""
    from .prism import Prism
    from .updater import SmokeTest, copy_pack
    prism = Prism.find()
    if not prism:
        raise HuntError("Prism Launcher isn't installed.")
    if not prism.playable_account():
        raise HuntError("The search starts the game by itself, which needs a Microsoft account that owns "
                        "Minecraft. Sign in first.")
    root = os.path.join(paths.root(), "mod-hunt")

    def test(on):
        staging = os.path.join(root, "pack")
        net.rmtree(staging)
        copy_pack(pack.folder, staging)
        mods = os.path.join(staging, "mods")
        for name in os.listdir(mods) if os.path.isdir(mods) else []:
            if name.endswith(".jar") and name not in on:
                os.replace(os.path.join(mods, name), os.path.join(mods, name + ".disabled"))
        try:
            started = time.time()
            result, detail = SmokeTest(prism, os.path.join(root, "prism"), log, cancelled).run(
                dict(pack.spec(), game_dir=staging))
            log(f"{len(on)} mods: {result} ({detail}, {int(time.time() - started)} s)")
            return result
        finally:
            net.rmtree(staging)
    return test
