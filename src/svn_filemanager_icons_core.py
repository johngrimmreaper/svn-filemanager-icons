#!/usr/bin/env python3
"""Core SVN status logic for svn-filemanager-icons.

This module is intentionally pure Python and does not import GI.  The file
manager extension imports it, and unit tests can exercise it without Nautilus,
Nemo, or Caja installed.
"""
from __future__ import annotations

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import unquote, urlparse

PROJECT_NAME = "svn-filemanager-icons"
CONFIG_DIR = os.path.join(os.getenv("XDG_CONFIG_HOME", os.path.join(os.getenv("HOME", ""), ".config")), PROJECT_NAME)
BLACKLIST_FILE = os.path.join(CONFIG_DIR, "blacklist.conf")

BLACKLIST_TEMPLATE = """# svn-filemanager-icons blacklist file.
#
# The extension ignores files in any directories listed in this file and in
# their subdirectories.
#
# Blank lines and lines beginning with '#' are ignored. End-of-line comments
# are not supported; a '#' inside a line is treated as part of the path.
#
# Example:
# /home/reaper/vendor/huge-svn-working-copy
"""


class SvnError(RuntimeError):
    """Base class for SVN status errors."""


class SvnNotAvailable(SvnError):
    """Raised when the svn command is unavailable."""


class SvnNotAWorkingCopy(SvnError):
    """Raised when a path is not inside an SVN working copy."""


@dataclass(frozen=True)
class SvnStatus:
    """Collapsed SVN status for one path."""

    item: str = "none"
    props: str = "none"
    tree_conflicted: bool = False
    wc_locked: bool = False
    switched: bool = False

    @property
    def severity(self) -> int:
        return status_severity(self)

    @property
    def emblem(self) -> Optional[str]:
        return status_to_emblem(self)


STATUS_SEVERITY = {
    "none": 0,
    "normal": 1,
    "external": 2,
    "ignored": 3,
    "unversioned": 4,
    "added": 5,
    "deleted": 6,
    "missing": 6,
    "incomplete": 6,
    "replaced": 7,
    "modified": 8,
    "obstructed": 9,
    "conflicted": 10,
}


def _bool_attr(value: Optional[str]) -> bool:
    return str(value).lower() in {"true", "yes", "1"}


def status_severity(status: SvnStatus) -> int:
    if status.tree_conflicted or status.item == "conflicted":
        return STATUS_SEVERITY["conflicted"]
    if status.props == "conflicted":
        return STATUS_SEVERITY["conflicted"]
    if status.props == "modified" and status.item in {"none", "normal"}:
        return STATUS_SEVERITY["modified"]
    return STATUS_SEVERITY.get(status.item, STATUS_SEVERITY["obstructed"])


def status_to_emblem(status: SvnStatus, *, repo_root: bool = False) -> Optional[str]:
    """Map a parsed SVN status to an emblem name.

    The names deliberately match installed hicolor emblem basenames, without
    filename suffixes.
    """
    if status.tree_conflicted or status.item == "conflicted" or status.props == "conflicted":
        return "svn-conflicted"
    if status.wc_locked:
        return "svn-locked"
    if status.switched:
        return "svn-external"
    if status.item in {"modified", "replaced", "obstructed"} or status.props == "modified":
        return "svn-modified"
    if status.item == "added":
        return "svn-added"
    if status.item in {"deleted", "missing", "incomplete"}:
        return "svn-deleted"
    if status.item == "unversioned":
        return "svn-unversioned"
    if status.item == "ignored":
        return "svn-ignored"
    if status.item == "external":
        return "svn-external"
    if status.item in {"normal", "none"}:
        return "svn-repo" if repo_root else "svn-clean"
    return "svn-error"


def strongest_status(statuses: Iterable[SvnStatus]) -> SvnStatus:
    statuses = list(statuses)
    if not statuses:
        return SvnStatus("normal")
    return max(statuses, key=lambda s: s.severity)


def ensure_blacklist_file() -> None:
    try:
        os.makedirs(os.path.dirname(BLACKLIST_FILE), exist_ok=True)
        if not os.path.exists(BLACKLIST_FILE):
            with open(BLACKLIST_FILE, "w", encoding="utf-8") as f:
                f.write(BLACKLIST_TEMPLATE)
    except OSError:
        # A broken home/config directory should not break the file manager.
        return


def read_blacklist() -> List[str]:
    ensure_blacklist_file()
    paths: List[str] = []
    try:
        with open(BLACKLIST_FILE, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                paths.append(os.path.abspath(os.path.expanduser(line)).rstrip(os.sep) + os.sep)
    except OSError:
        return []
    return paths


def blacklisted(path: str, blacklist: Optional[Sequence[str]] = None) -> bool:
    path = os.path.abspath(path).rstrip(os.sep) + os.sep
    for entry in blacklist if blacklist is not None else read_blacklist():
        if path.startswith(entry):
            return True
    return False


def get_filepath_from_uri(uri: str) -> Optional[str]:
    """Extract an absolute local path from a file-manager URI."""
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    netloc = unquote(parsed.netloc)
    path = unquote(parsed.path)
    return os.path.abspath(os.path.join(os.sep + netloc, path.lstrip(os.sep)))


def get_filepath(file_info) -> Optional[str]:
    """Extract an absolute local path from a Nautilus/Nemo/Caja FileInfo."""
    try:
        return get_filepath_from_uri(file_info.get_uri())
    except Exception:
        return None


def find_svn_admin_ancestor(path: str) -> Optional[str]:
    """Return nearest ancestor containing a .svn admin directory, if any.

    This is a fast precheck only; Subversion 1.7+ working copies usually have a
    single .svn directory at the working-copy root.
    """
    current = Path(path).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".svn").is_dir():
            return str(candidate)
    return None


def svn_call(args: Sequence[str], cwd: Optional[str] = None) -> str:
    cmd = ["svn", *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise SvnNotAvailable("svn command is not installed") from exc

    if proc.returncode != 0:
        raise SvnNotAWorkingCopy((proc.stderr or proc.stdout or "svn command failed").strip())
    return proc.stdout


def working_copy_root(path: str) -> Optional[str]:
    if blacklisted(path):
        return None
    if find_svn_admin_ancestor(path) is None:
        return None
    try:
        xml = svn_call(["info", "--xml", path])
    except SvnError:
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    value = root.findtext(".//wc-info/wcroot-abspath")
    return os.path.abspath(value) if value else None


def parse_svn_status_xml(xml_text: str, base_dir: str) -> Dict[str, SvnStatus]:
    """Parse `svn status --xml` output into absolute path statuses."""
    base_dir = os.path.abspath(base_dir)
    root = ET.fromstring(xml_text)
    statuses: Dict[str, SvnStatus] = {}

    for entry in root.findall(".//entry"):
        path_attr = entry.attrib.get("path", "")
        path = path_attr if os.path.isabs(path_attr) else os.path.join(base_dir, path_attr)
        path = os.path.abspath(path)
        wc_status = entry.find("wc-status")
        if wc_status is None:
            continue
        statuses[path] = SvnStatus(
            item=wc_status.attrib.get("item", "none"),
            props=wc_status.attrib.get("props", "none"),
            tree_conflicted=_bool_attr(wc_status.attrib.get("tree-conflicted")),
            wc_locked=_bool_attr(wc_status.attrib.get("wc-locked")),
            switched=_bool_attr(wc_status.attrib.get("switched")),
        )
    return statuses


def svn_status_snapshot(path: str) -> Dict[str, SvnStatus]:
    """Return a recursive local status snapshot for a path.

    `svn status` is local by default. `--verbose` includes clean versioned
    items, which lets the extension draw subtle clean/repo emblems too.
    """
    xml = svn_call(["status", "--xml", "--verbose", path])
    return parse_svn_status_xml(xml, path)


def _immediate_child(directory: str, path: str) -> Optional[str]:
    directory = os.path.abspath(directory)
    path = os.path.abspath(path)
    if path == directory:
        return directory
    try:
        rel = os.path.relpath(path, directory)
    except ValueError:
        return None
    if rel.startswith("..") or rel == os.curdir:
        return None
    first = rel.split(os.sep, 1)[0]
    return os.path.join(directory, first)


def aggregate_directory_statuses(directory: str, snapshot: Mapping[str, SvnStatus], *, repo_root: Optional[str] = None) -> Dict[str, str]:
    """Aggregate a recursive SVN status snapshot to immediate children."""
    directory = os.path.abspath(directory)
    grouped: Dict[str, List[SvnStatus]] = {}

    for path, status in snapshot.items():
        child = _immediate_child(directory, path)
        if child is None:
            continue
        grouped.setdefault(child, []).append(status)

    results: Dict[str, str] = {}
    for child, statuses in grouped.items():
        status = strongest_status(statuses)
        emblem = status_to_emblem(status, repo_root=(repo_root is not None and os.path.abspath(child) == os.path.abspath(repo_root)))
        if emblem:
            results[child] = emblem
    return results


def directory_status(directory: str) -> Dict[str, str]:
    """Return emblem names for immediate children of a displayed directory."""
    directory = os.path.abspath(directory)
    if blacklisted(directory):
        return {}

    root = working_copy_root(directory)
    if root is None:
        # Not itself inside a working copy; still detect SVN working-copy roots
        # directly below the displayed folder.
        results: Dict[str, str] = {}
        try:
            names = os.listdir(directory)
        except OSError:
            return {}
        for name in names:
            child = os.path.join(directory, name)
            if not os.path.isdir(child):
                continue
            child_root = working_copy_root(child)
            if child_root and os.path.abspath(child_root) == os.path.abspath(child):
                try:
                    snapshot = svn_status_snapshot(child)
                    aggregate = aggregate_directory_statuses(child, snapshot, repo_root=child_root)
                    root_status = strongest_status(snapshot.values())
                    results[child] = status_to_emblem(root_status, repo_root=True) or "svn-repo"
                except SvnError:
                    results[child] = "svn-repo"
        return results

    try:
        snapshot = svn_status_snapshot(directory)
    except SvnError:
        return {}
    return aggregate_directory_statuses(directory, snapshot, repo_root=root)
