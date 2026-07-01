#!/usr/bin/env python3
"""Nautilus/Nemo/Caja extension entrypoint for SVN status emblems."""
from __future__ import annotations

import os
import pathlib
import socket
import sys
import tempfile
import threading
from binascii import hexlify
from multiprocessing.connection import Connection
from subprocess import Popen

# Development tree import path, then installed Debian path.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.abspath(os.path.join(_THIS_DIR, "..", "src"))
for _path in (_SRC_DIR, "/usr/lib/svn-filemanager-icons"):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from svn_filemanager_icons_core import directory_status, get_filepath  # noqa: E402

WORKER_ARG = "svn-filemanager-icons-worker"
SEND_READY = 0
STILL_WORKING = 1
ALL_DONE = 2
ACK = 4
DEBUG = bool(os.getenv("SVN_FILEMANAGER_ICONS_DEBUG"))

if WORKER_ARG not in sys.argv:
    import gi  # noqa: E402
    from gi.repository import GObject  # noqa: E402

    # Match the multi-file-manager import model used by git-nautilus-icons.
    argv0 = os.path.basename(sys.argv[0])
    if argv0 == "nemo":
        gi.require_version("Nemo", "3.0")
        from gi.repository import Nemo as FileManager  # noqa: E402
    elif argv0 == "caja":
        gi.require_version("Caja", "2.0")
        from gi.repository import Caja as FileManager  # noqa: E402
    else:
        try:
            gi.require_version("Nautilus", "4.1")
        except ValueError:
            try:
                gi.require_version("Nautilus", "4.0")
            except ValueError:
                gi.require_version("Nautilus", "3.0")
        from gi.repository import Nautilus as FileManager  # noqa: E402


def _debug(*args) -> None:
    if DEBUG:
        print("svn-filemanager-icons:", *args, file=sys.stderr)


class WorkerProcess:
    """Helper process for SVN status calls.

    A helper process keeps SVN subprocess calls away from the file-manager UI
    process.  The worker batches incoming paths and answers when status results
    are ready.
    """

    TIMEOUT = 0.01

    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        self.pending = set()
        self.ready = set()
        self.lock = threading.Lock()
        self.processing_required = threading.Event()
        self.status_thread = threading.Thread(target=self.status_loop, daemon=True)
        self.status_thread.start()

    def status_loop(self) -> None:
        while True:
            self.processing_required.wait()
            self.processing_required.clear()
            while self.pending:
                pending = self.pending.copy()
                for filepath in pending:
                    directory = os.path.dirname(filepath)
                    icon = directory_status(directory).get(filepath)
                    if icon:
                        with self.lock:
                            self.ready.add((filepath, icon))
                    with self.lock:
                        self.pending.discard(filepath)

    def run(self) -> None:
        timeout = None
        while True:
            if self.conn.poll(timeout):
                try:
                    message = self.conn.recv()
                except EOFError:
                    return
                if message == SEND_READY:
                    with self.lock:
                        status = STILL_WORKING if self.pending else ALL_DONE
                        self.conn.send((self.ready, status))
                        self.ready = set()
                else:
                    with self.lock:
                        self.pending.add(message)
                    self.conn.send(ACK)
                    timeout = self.TIMEOUT
            else:
                self.processing_required.set()
                timeout = None


def start_worker_process():
    sock_addr = os.path.join(
        tempfile.gettempdir(),
        "svn-filemanager-icons-%s" % hexlify(os.urandom(8)).decode("ascii"),
    )
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(sock_addr)
    sock.listen(1)
    child = Popen([sys.executable, __file__, WORKER_ARG, sock_addr])
    client, _ = sock.accept()
    os.unlink(sock_addr)
    sock.close()
    conn = Connection(client.detach())
    assert conn.recv() == "hello"
    conn.send("hello")
    return conn, child


def setup_connection_with_parent():
    sock_addr = sys.argv[sys.argv.index(WORKER_ARG) + 1]
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(sock_addr)
    conn = Connection(sock.detach())
    conn.send("hello")
    assert conn.recv() == "hello"
    return conn


if WORKER_ARG not in sys.argv:

    class SvnFileManagerIcons(GObject.GObject, FileManager.InfoProvider):
        """InfoProvider implementation shared by Nautilus, Nemo, and Caja."""

        INTERVAL_MS = 50

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.timeout_id = None
            self.conn, self.child = start_worker_process()

        def update_file_info(self, file):
            filepath = get_filepath(file)
            if filepath is None:
                return
            _debug("queue", filepath)
            self.conn.send(filepath)
            assert self.conn.recv() == ACK
            if self.timeout_id is None:
                self.timeout_id = GObject.timeout_add(self.INTERVAL_MS, self.timeout)

        def timeout(self):
            self.conn.send(SEND_READY)
            files, worker_status = self.conn.recv()
            for filepath, icon in files:
                self.set_icon(filepath, icon)
            if worker_status == ALL_DONE:
                GObject.source_remove(self.timeout_id)
                self.timeout_id = None
                return False
            if worker_status == STILL_WORKING:
                return True
            raise ValueError(worker_status)

        def set_icon(self, filepath, icon):
            try:
                uri = pathlib.Path(filepath).as_uri()
                file_info = FileManager.FileInfo.create_for_uri(uri)
                file_info.add_emblem(icon)
            except Exception as exc:
                _debug("failed to add emblem", filepath, icon, exc)

else:
    conn = setup_connection_with_parent()
    sys.argv.remove(WORKER_ARG)
    WorkerProcess(conn).run()
