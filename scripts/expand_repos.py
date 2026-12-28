#!/usr/bin/env python3
# Copyright 2026 Duatic AG
#
# Redistribution and use in source and binary forms, with or without modification, are permitted provided that
# the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this list of conditions, and
#    the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions, and
#    the following disclaimer in the documentation and/or other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or
#    promote products derived from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED
# WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A
# PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
# ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED
# TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
# NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

"""Resolve the repository set a workspace is built from, every git repository pinned to a commit.

Every repository, the root included, lists the repositories it builds on in repos.<DISTRO>.list,
or in repos.list when it has no list for DISTRO (neither: it builds on nothing). The root's list,
read from CHECKOUT, is merged with the list every git repository it names carries, recursively,
each read at the version that entry names. Two lists naming the same repository key must agree
on its type, url and version, and one url may not appear under two keys; either is an error that
names both lists. Each git repository is pinned to the commit its version names right now.

The merged lists declare where each package comes from. Only the packages a package.xml of the
root (any depth below CHECKOUT) depends on, directly or through other packages built, are built,
and only the repositories carrying one of them are written; every other repository is left out of
all three repos files. Every *depend tag counts, test and doc dependencies included.

Usage:  expand_repos.py --root NAME URL COMMIT BRANCH --checkout CHECKOUT --distro DISTRO
                        --out DIR [--locked LOCK_FILE]

Writes, ready for `vcs import`:
  DIR/upstream.repos         the pinned repositories, without the root: what the build imports
  DIR/sources.lock.repos     the root at COMMIT and the pinned repositories: the exact source pin
  DIR/sources.repos          the root at BRANCH and every repository at the version its list
                             names: an editable, branch-tracking manifest
  DIR/unused_packages.txt    one line per package of upstream.repos that is not built: its
                             directory relative to the directory upstream.repos is imported into

--locked takes LOCK_FILE, the sources.lock.repos of an earlier build, to reproduce it: nothing is
expanded or pinned again, the root (matched by URL) is left out of upstream.repos, and both
manifests repeat LOCK_FILE.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import deque

import yaml

MANIFEST = "package.xml"
UNUSED = "unused_packages.txt"
# Tries per git command that reaches the network, and the wait before the first retry, in seconds.
NETWORK_ATTEMPTS = 3
RETRY_DELAY_S = 5
MISMATCHED_OBJECT_FORMAT = re.compile(r"mismatched algorithms: client \w+; server (\w+)")


class ObjectFormatMismatch(Exception):
    """The remote repository uses another object format than the scratch repository."""

    def __init__(self, server_format: str):
        super().__init__(server_format)
        self.server_format = server_format


def normalized_url(url):
    """Normalize a repository url so different spellings of one repository compare equal.

    :param url: the url as a repos file spells it.
    :returns: the url lowercased, without a trailing slash or ``.git``.
    """
    url = url.rstrip("/").lower()
    return url[: -len(".git")] if url.endswith(".git") else url


def spec(entry):
    """Reduce a repos entry to what two lists naming the same repository key have to agree on.

    :param entry: one entry of a repositories mapping.
    :returns: ``(type, url, version)``, the url normalized and the version a string.
    """
    return entry.get("type"), normalized_url(entry.get("url", "")), str(entry.get("version", ""))


def repositories(text):
    """Parse the repositories mapping out of a repos file.

    :param text: the repos file content.
    :returns: the repositories mapping, empty when the file names none.
    """
    return (yaml.safe_load(text) or {}).get("repositories") or {}


def package_deps(text, where):
    """Read the package a package.xml declares, and every package its ``*depend`` tags name.

    :param text: the package.xml content.
    :param where: names the file in the error when it cannot be read.
    :returns: ``(name, deps)``, deps a set of package names.
    :raises SystemExit: when the package name cannot be read.
    """
    try:
        manifest = ET.fromstring(text)
        name = manifest.findtext("name").strip()
    except (ET.ParseError, AttributeError) as e:
        raise SystemExit(f"{where}: no package name readable: {e}")
    return name, {e.text.strip() for e in manifest if e.tag.endswith("depend") and e.text}


def list_names(distro):
    """Name the files a repository may list its repositories in, in the order they are tried.

    :param distro: the ROS distro being built.
    :returns: the distro's own list, then the list every distro shares.
    """
    return f"repos.{distro}.list", "repos.list"


def resolve(url, version, lists):
    """Resolve a git repository's version to a commit and read its repos.list and packages there.

    :param url: the repository to fetch from.
    :param version: a branch, tag or commit.
    :param lists: the repos.list names to look for, as :func:`list_names` returns them.
    :returns: ``(commit, listed, text, packages)``: listed the first of lists the tree carries and
        text its content, both ``None`` when it carries none, packages every package.xml in the
        tree as its package name mapped to
        ``(directory, deps)``, the directory relative to the repository root and deps the
        packages it depends on.
    :raises SystemExit: when a git command fails or a package.xml cannot be read.
    """
    with tempfile.TemporaryDirectory() as tmp:

        def git(*args: str, attempts: int = 1) -> str:
            """Run git in the scratch repository, failing with the fetched url in the message.

            A failed attempt is retried after a wait that grows by RETRY_DELAY_S each time, with a
            note on stderr.

            :param args: the git arguments.
            :param attempts: how many times to run the command before giving up.
            :returns: git's stdout.
            :raises SystemExit: when the last attempt fails, with that attempt's stderr.
            :raises ObjectFormatMismatch: at once, when the remote has another object format.
            """
            for attempt in range(1, attempts + 1):
                r = subprocess.run(["git", *args], cwd=tmp, capture_output=True, text=True)
                if not r.returncode:
                    return r.stdout
                mismatch = MISMATCHED_OBJECT_FORMAT.search(r.stderr)
                if mismatch:
                    raise ObjectFormatMismatch(mismatch.group(1))
                if attempt < attempts:
                    print(f"{url}@{version}: git {args[0]} failed, retrying", file=sys.stderr)
                    time.sleep(attempt * RETRY_DELAY_S)
            raise SystemExit(f'{url}@{version}: git {" ".join(args)}: {r.stderr.strip()}')

        def init(object_format: str) -> None:
            """Start the scratch repository in an object format, SHA-1 or SHA-256."""
            shutil.rmtree(os.path.join(tmp, ".git"), ignore_errors=True)
            git("init", "-q", f"--object-format={object_format}")
            git("remote", "add", "origin", url)
            git("config", "remote.origin.promisor", "true")
            git("config", "remote.origin.partialclonefilter", "blob:none")

        def fetch_version() -> None:
            git(
                "fetch",
                "-q",
                "--depth",
                "1",
                "--filter=blob:none",
                "origin",
                version,
                attempts=NETWORK_ATTEMPTS,
            )

        init("sha1")
        try:
            fetch_version()
        except ObjectFormatMismatch as mismatch:
            # A repository fetches only from one of its own object format
            init(mismatch.server_format)
            fetch_version()
        commit = git("rev-parse", "FETCH_HEAD").strip()
        # ls-tree reads the fetched trees locally; only the blobs wanted below reach the network.
        listing = git("ls-tree", "-r", "-z", "FETCH_HEAD").split("\0")[:-1]
        objects = {
            path: meta.split()[2] for meta, path in (entry.split("\t", 1) for entry in listing)
        }
        manifests = {p: o for p, o in objects.items() if os.path.basename(p) == MANIFEST}
        listed = next((name for name in lists if name in objects), None)
        wanted = [*manifests.values(), *([objects[listed]] if listed else [])]
        if wanted:
            git(
                "-c", "fetch.negotiationAlgorithm=noop",
                "fetch", "-q", "--no-write-fetch-head", "origin", *wanted,
                attempts=NETWORK_ATTEMPTS,
            )
        packages = {}
        for path, obj in manifests.items():
            package, deps = package_deps(git("cat-file", "blob", obj), f"{url}@{version}:{path}")
            packages[package] = os.path.dirname(path), deps
        text = git("cat-file", "blob", objects[listed]) if listed else None
        return commit, listed, text, packages


def expand(origin, repos, root_url, lists):
    """Merge repos with the lists its git repositories carry, pinning each git repository.

    :param origin: the root's list name, for error messages.
    :param repos: the repositories mapping of the root's list.
    :param root_url: the root repository's normalized url, left out wherever a list names it.
    :param lists: the repos.list names to look for, as :func:`list_names` returns them.
    :returns: ``(merged, pinned, provides)``: the repositories at the versions their lists name,
        the same with every git repository's version replaced by its commit, and per git
        repository the packages it carries (see :func:`resolve`).
    :raises SystemExit: when two lists disagree on a key, one url appears under two keys, or
        resolving a repository fails.
    """
    queue = deque([(origin, repos)])
    merged, pinned, provides, named_by, key_of_url = {}, {}, {}, {}, {}
    while queue:
        origin, repos = queue.popleft()
        for key, entry in repos.items():
            if normalized_url(entry.get("url", "")) == root_url:
                continue
            if key in merged:
                if spec(merged[key]) != spec(entry):
                    first, second = merged[key], entry
                    raise SystemExit(
                        f"conflicting entries for {key}:\n"
                        f'  {named_by[key]}: {first.get("url")} @ {first.get("version")}\n'
                        f'  {origin}: {second.get("url")} @ {second.get("version")}'
                    )
                continue
            url = normalized_url(entry.get("url", ""))
            if url in key_of_url:
                other = key_of_url[url]
                raise SystemExit(
                    f'{entry.get("url")} is named both {other} ({named_by[other]}) and {key} ({origin})'
                )
            merged[key], named_by[key], key_of_url[url] = entry, origin, key
            if entry.get("type") != "git":
                pinned[key] = entry
                continue
            version = str(entry.get("version") or "HEAD")
            commit, listed, text, provides[key] = resolve(entry["url"], version, lists)
            pinned[key] = {**entry, "version": commit}
            if listed:
                queue.append((f"{key}/{listed}", repositories(text)))
    return merged, pinned, provides


def local_deps(directory):
    """Collect every package the package.xml files of a local checkout depend on.

    :param directory: the checkout, searched at any depth.
    :returns: the set of package names.
    :raises SystemExit: when a package.xml cannot be read.
    """
    deps = set()
    for dirpath, _, filenames in os.walk(directory):
        if MANIFEST in filenames:
            path = os.path.join(dirpath, MANIFEST)
            with open(path) as f:
                deps |= package_deps(f.read(), path)[1]
    return deps


def needed(deps, provides):
    """Find the packages deps reach, directly or through the dependencies of the packages reached.

    A package no repository carries is left to rosdep.

    :param deps: package names to start from.
    :param provides: per repository key, its packages as :func:`resolve` returns them.
    :returns: each package reached mapped to the key of the repository carrying it.
    :raises SystemExit: when two repositories carry the same package.
    """
    owner = {}
    for key, packages in provides.items():
        for name in packages:
            if name in owner:
                raise SystemExit(f"package {name} is in both {owner[name]} and {key}")
            owner[name] = key
    found, queue = {}, deque(deps)
    while queue:
        name = queue.popleft()
        if name in owner and name not in found:
            found[name] = owner[name]
            queue.extend(provides[owner[name]][name][1])
    return found


def write_unused(path, found, provides):
    """Write the directories of the packages not found, in the repositories found reaches.

    :param path: the file to write, overwritten if it exists: one directory per line, each a
        repository key joined with the package's directory in it.
    :param found: the packages built, as :func:`needed` returns them.
    :param provides: per repository key, its packages as :func:`resolve` returns them.
    """
    unused = sorted(
        os.path.join(key, directory)
        for key in set(found.values())
        for name, (directory, _) in provides[key].items()
        if name not in found
    )
    with open(path, "w") as f:
        f.writelines(f"{d}\n" for d in unused)


def write(path, repos):
    """Write a repositories mapping as a repos file.

    :param path: the file to write, overwritten if it exists.
    :param repos: the repositories mapping.
    """
    with open(path, "w") as f:
        yaml.safe_dump({"repositories": repos}, f, sort_keys=False, default_flow_style=False)


def main():
    """Write the three repos files and unused_packages.txt.

    :raises SystemExit: with the first conflict found.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", nargs=4, required=True, metavar=("NAME", "URL", "COMMIT", "BRANCH"))
    ap.add_argument("--checkout", required=True)
    ap.add_argument("--distro", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--locked", metavar="LOCK_FILE")
    args = ap.parse_args()
    name, url, commit, branch = args.root
    root_url = normalized_url(url)
    lists = list_names(args.distro)

    if args.locked:
        with open(args.locked) as f:
            repos = repositories(f.read())
        upstream = {k: e for k, e in repos.items() if normalized_url(e.get("url", "")) != root_url}
        provides = {
            k: resolve(e["url"], str(e["version"]), lists)[3]
            for k, e in upstream.items()
            if e.get("type") == "git"
        }
        found = needed(local_deps(args.checkout), provides)
        write(os.path.join(args.out, "upstream.repos"), upstream)
        write(os.path.join(args.out, "sources.lock.repos"), repos)
        write(os.path.join(args.out, "sources.repos"), repos)
        write_unused(os.path.join(args.out, UNUSED), found, provides)
        return

    listed = next((n for n in lists if os.path.exists(os.path.join(args.checkout, n))), None)
    repos = {}
    if listed:
        with open(os.path.join(args.checkout, listed)) as f:
            repos = repositories(f.read())
    merged, pinned, provides = expand(listed, repos, root_url, lists)
    found = needed(local_deps(args.checkout), provides)
    keep = set(found.values())
    merged = {k: e for k, e in merged.items() if k in keep}
    pinned = {k: e for k, e in pinned.items() if k in keep}
    root = {"type": "git", "url": url}
    write(os.path.join(args.out, "upstream.repos"), pinned)
    write(
        os.path.join(args.out, "sources.lock.repos"), {name: {**root, "version": commit}, **pinned}
    )
    write(os.path.join(args.out, "sources.repos"), {name: {**root, "version": branch}, **merged})
    write_unused(os.path.join(args.out, UNUSED), found, provides)


if __name__ == "__main__":
    main()
