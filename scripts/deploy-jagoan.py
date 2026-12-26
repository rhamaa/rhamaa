#!/usr/bin/env python3
"""Pull a tested, static-only release into the Jagoan webroot. Python 3.6+."""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath

SOURCE = "https://github.com/rhamaa/rhamaa.git"
BRANCH = "jagoan-deploy"
GIT = "/usr/local/cpanel/3rdparty/lib/path-bin/git"
ALLOWED = {".html", ".css", ".js", ".mjs", ".json", ".svg", ".png", ".jpg",
           ".jpeg", ".webp", ".avif", ".gif", ".ico", ".ttf", ".otf", ".woff",
           ".woff2", ".txt", ".xml", ".pdf", ".webm", ".mp4", ".wasm", ".map"}
RESERVED = {"cgi-bin", "webmail", "cpanel", "webdisk", "whm", "mail",
            "autoconfig", "autodiscover", "cpcontacts", "cpcalendars"}
SHA = re.compile(r"^[0-9a-f]{40}$")


def git(repo, *args):
    return subprocess.check_output([GIT, "--git-dir=" + str(repo)] + list(args),
                                   timeout=120)


def safe_name(name):
    p = PurePosixPath(name)
    if (p.is_absolute() or not p.parts or p.parts[0].lower() in RESERVED or
            any(part in (".", "..") or part.startswith(".") or
                not re.match(r"^[A-Za-z0-9_@+(). -]+$", part)
                for part in name.split("/")) or p.suffix.lower() not in ALLOWED):
        raise ValueError("Unsafe release path: " + name)
    return p


def target(root, name):
    path = root.joinpath(*safe_name(name).parts)
    for part in [path] + list(path.parents):
        if part == root:
            break
        if part.is_symlink():
            raise ValueError("Symlink in webroot: " + name)
    if root not in path.parents:
        raise ValueError("Path outside webroot")
    return path


def atomic_write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".rhamaa-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def release_files(repo, revision):
    source = git(repo, "show", revision + ":.deploy-source").decode().strip()
    if not SHA.match(source):
        raise ValueError("Missing valid source commit")
    files = {}
    total = 0
    for raw in git(repo, "ls-tree", "-r", "-z", revision).split(b"\0"):
        if not raw:
            continue
        meta, name = raw.decode().split("\t", 1)
        mode, kind, blob = meta.split()
        if name == ".deploy-source":
            continue
        safe_name(name)
        if mode != "100644" or kind != "blob":
            raise ValueError("Non-regular static file: " + name)
        size = int(git(repo, "cat-file", "-s", blob))
        total += size
        if size > 40 * 1024 * 1024 or total > 250 * 1024 * 1024 or len(files) >= 5000:
            raise ValueError("Release exceeds size limit")
        files[name] = git(repo, "cat-file", "blob", blob)
    if b"<html" not in files.get("index.html", b"").lower():
        raise ValueError("Missing valid index.html")
    return source, files


def deploy(root, state_dir, revision, source, files):
    manifest = state_dir / "state.json"
    old = json.loads(manifest.read_text()) if manifest.exists() else {}
    if old.get("release_commit") == revision:
        return False
    previous = set(old.get("files", []))
    for name in set(files) | previous:
        path = target(root, name)
        if path.exists() and not path.is_file():
            raise ValueError("Not a regular file: " + name)
        if name in files and path.exists() and name not in previous:
            if not (not old and name == "index.html" and
                    b"Selamat Datang di Jagoan Hosting" in path.read_bytes()):
                raise ValueError("Refusing to overwrite unmanaged file: " + name)
    backup = Path(tempfile.mkdtemp(prefix="release-" + revision[:12] + "-",
                                   dir=str(state_dir / "backups")))
    existed = set()
    changed = set(files) | previous
    for name in changed:
        dest = target(root, name)
        if dest.is_file():
            copy = backup.joinpath(*safe_name(name).parts)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(dest), str(copy))
            existed.add(name)
    done = []
    try:
        # Publish assets before HTML; do not touch .htaccess, .well-known, or mail.
        for name in sorted(files, key=lambda n: (n.endswith(".html"), n == "index.html", n)):
            atomic_write(target(root, name), files[name])
            done.append(name)
        # Remove obsolete managed files only; their backup remains private.
        for name in sorted(previous - set(files)):
            path = target(root, name)
            if path.is_file():
                path.unlink()
                done.append(name)
        new = {"release_commit": revision, "source_commit": source,
               "files": sorted(files), "deployed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        atomic_write(manifest, (json.dumps(new, indent=2) + "\n").encode(), mode=0o600)
    except Exception:
        for name in reversed(done):
            dest = target(root, name)
            if name in existed:
                atomic_write(dest, backup.joinpath(*safe_name(name).parts).read_bytes())
            elif dest.is_file():
                dest.unlink()
        raise
    print("DEPLOYED", source, revision, len(files), "files", flush=True)
    return True


def main():
    os.umask(0o022)
    home = Path.home().resolve()
    root = home / "public_html"
    state = home / "rhamaa-deploy"
    if not root.is_dir() or root.is_symlink() or root.resolve() != root:
        raise ValueError("Unexpected Jagoan webroot")
    state.mkdir(mode=0o700, exist_ok=True)
    (state / "backups").mkdir(mode=0o700, exist_ok=True)
    repo = state / "repo.git"
    if not repo.exists():
        subprocess.check_call([GIT, "clone", "--bare", "--depth", "1", "--single-branch",
                               "--branch", BRANCH, SOURCE, str(repo)], timeout=120)
    if git(repo, "config", "--get", "remote.origin.url").decode().strip() != SOURCE:
        raise ValueError("Unexpected repository origin")
    git(repo, "fetch", "--quiet", "--depth", "1", "origin", "refs/heads/" + BRANCH)
    revision = git(repo, "rev-parse", "FETCH_HEAD").decode().strip()
    if not SHA.match(revision):
        raise ValueError("Unexpected release commit")
    manifest = state / "state.json"
    if manifest.exists() and json.loads(manifest.read_text()).get("release_commit") == revision:
        return
    source, files = release_files(repo, revision)
    deploy(root, state, revision, source, files)


if __name__ == "__main__":
    main()
