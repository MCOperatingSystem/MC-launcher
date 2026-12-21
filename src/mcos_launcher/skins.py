# SPDX-License-Identifier: GPL-3.0-or-later
"""Skin and cape of the signed-in Minecraft account, through Minecraft's own services with the
token Prism keeps for the account (the launcher has no sign-in of its own)."""

import json
import os
import time
import urllib.request
import uuid

from . import net

API = "https://api.minecraftservices.com/minecraft/profile"


class SkinError(Exception):
    pass


def token_ok(account):
    return bool(account and account.get("token")) and (account.get("expires") or 0) > time.time() + 60


def refresh(prism, timeout=40):
    """Prism refreshes its accounts when it starts: start it out of sight for a moment."""
    before = os.path.getmtime(os.path.join(prism.data_dir, "accounts.json")) if os.path.exists(
        os.path.join(prism.data_dir, "accounts.json")) else 0
    prism.prepare()
    proc = prism.start_hidden([])
    try:
        until = time.time() + timeout
        while time.time() < until:
            time.sleep(1)
            path = os.path.join(prism.data_dir, "accounts.json")
            if os.path.exists(path) and os.path.getmtime(path) > before and token_ok(prism.playable_account()):
                return prism.playable_account()
    finally:
        from . import procs
        procs.stop_tree(proc.pid)
    return prism.playable_account()


def _call(method, url, token, body=None, headers=None):
    h = {"Authorization": f"Bearer {token}", "User-Agent": net.USER_AGENT, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise SkinError("Your sign-in ran out. Press Play once (it signs in again), then try again.") from e
        if e.code == 400:
            raise SkinError("Minecraft didn't accept that picture. A skin is a 64×64 (or 64×32) PNG.") from e
        raise SkinError(f"Minecraft's skin service had a problem ({e.code}). Try again in a bit.") from e
    except OSError as e:
        raise SkinError("Couldn't reach Minecraft's skin service. Check the internet connection.") from e


def profile(token):
    return _call("GET", API, token)


def upload(token, png_path, slim=False):
    with open(png_path, "rb") as f:
        data = f.read()
    if not data.startswith(b"\x89PNG"):
        raise SkinError("That file isn't a PNG picture.")
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"variant\"\r\n\r\n"
            f"{'slim' if slim else 'classic'}\r\n--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"file\"; filename=\"skin.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return _call("POST", API + "/skins", token, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def set_variant(token, url, slim):
    body = json.dumps({"variant": "slim" if slim else "classic", "url": url}).encode()
    return _call("POST", API + "/skins", token, body, {"Content-Type": "application/json"})


def reset(token):
    return _call("DELETE", API + "/skins/active", token)


def set_cape(token, cape_id):
    if cape_id:
        return _call("PUT", API + "/capes/active", token, json.dumps({"capeId": cape_id}).encode(),
                     {"Content-Type": "application/json"})
    return _call("DELETE", API + "/capes/active", token)


def texture(url):
    return net.get_bytes(url)
