# SPDX-License-Identifier: GPL-3.0-or-later
"""Talking to the internet: JSON, downloads with checksums, a small cache."""

import hashlib
import json
import os
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import osdep, paths

USER_AGENT = "MCOperatingSystem/MC-launcher (MC OS Launcher)"


class NetError(Exception):
    """Something couldn't be fetched. The message is for the player."""


def _request(url, data=None, headers=None, method=None, timeout=30):
    h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    return urllib.request.Request(url, data=body, headers=h, method=method)


def _open(req, timeout):
    tries = 3
    for attempt in range(tries):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise NetError(_http_message(req.full_url, e.code)) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            host = urllib.parse.urlparse(req.full_url).hostname
            raise NetError(f"Couldn't reach {host}. Check that the computer is connected to the "
                           "internet, then try again.") from e
    raise NetError("Couldn't download")  # not reached


def _http_message(url, code):
    host = urllib.parse.urlparse(url).hostname
    if code == 404:
        return f"{host} doesn't have that anymore (404)."
    if code in (401, 403):
        return f"{host} refused the request ({code})."
    if code == 429:
        return f"{host} is busy. Wait a minute and try again."
    return f"{host} had a problem ({code}). Try again in a bit."


def get_json(url, headers=None, timeout=30):
    with _open(_request(url, headers=headers), timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def post_json(url, data, headers=None, timeout=30):
    with _open(_request(url, data=data, headers=headers, method="POST"), timeout) as r:
        raw = r.read()
        return json.loads(raw.decode("utf-8")) if raw.strip() else None


def get_bytes(url, headers=None, timeout=30):
    with _open(_request(url, headers=dict({"Accept": "*/*"}, **(headers or {}))), timeout) as r:
        return r.read()


def cached_json(url, max_age, headers=None):
    """get_json, but reuses an answer younger than max_age seconds (and an older one when offline)."""
    key = hashlib.sha1(url.encode()).hexdigest()
    folder = os.path.join(paths.cache(), "http")
    file = os.path.join(folder, key + ".json")
    try:
        if time.time() - os.path.getmtime(file) < max_age:
            with open(file, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    try:
        value = get_json(url, headers=headers)
    except NetError as error:
        try:
            with open(file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            raise error from None
    os.makedirs(folder, exist_ok=True)
    write_json(file, value)
    return value


def file_hash(path, algorithm="sha1"):
    h = hashlib.new(algorithm)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, dest, sha1=None, sha512=None, progress=None, headers=None, size=None):
    """Downloads url to dest (through a temporary file), checking the hashes it's given.

    progress(done_bytes, total_bytes) is called now and then."""
    folder = os.path.dirname(dest) or "."
    os.makedirs(folder, exist_ok=True)
    req = _request(url, headers=dict({"Accept": "*/*"}, **(headers or {})))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".download-")
    try:
        with _open(req, 60) as r, os.fdopen(fd, "wb") as out:
            total = int(r.headers.get("Content-Length") or size or 0)
            done = 0
            h1 = hashlib.sha1()
            h512 = hashlib.sha512()
            while True:
                block = r.read(1 << 16)
                if not block:
                    break
                out.write(block)
                h1.update(block)
                h512.update(block)
                done += len(block)
                if progress:
                    progress(done, total)
        name = os.path.basename(dest)
        if sha1 and h1.hexdigest().lower() != sha1.lower():
            raise NetError(f"{name} came down damaged (its checksum is wrong). Try again.")
        if sha512 and h512.hexdigest().lower() != sha512.lower():
            raise NetError(f"{name} came down damaged (its checksum is wrong). Try again.")
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return dest


def write_json(path, value):
    """Writes JSON safely: a crash halfway never leaves a broken file."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def safe_name(name):
    """A file name from the internet, refused if it could escape its folder."""
    if not name or "/" in name or "\\" in name or name.startswith(".") or "\0" in name:
        raise NetError(f"Refusing a strange file name: {name!r}")
    return name


def rmtree(path):
    if osdep.is_link(path) or os.path.isfile(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
