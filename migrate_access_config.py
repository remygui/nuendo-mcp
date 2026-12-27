#!/usr/bin/env python3
"""Copy the local Reader access policy to its Nuendo MCP Reader path.

The old file is kept as a rollback and compatibility copy. The secret is never printed.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat


def migrate(dry_run: bool = False) -> str:
    root = Path.home() / "Library" / "Application Support"
    source = root / "cubase-mcp" / "access.json"
    destination_dir = root / "Nuendo MCP Reader"
    destination = destination_dir / "access.json"

    if not source.exists():
        return "No legacy access.json found; nothing to migrate."
    source_info = source.lstat()
    if not stat.S_ISREG(source_info.st_mode) or source_info.st_uid != os.getuid():
        raise RuntimeError("Legacy access.json must be a regular file owned by the current user.")
    if source_info.st_mode & 0o077:
        raise RuntimeError("Legacy access.json grants group or other users access; fix its permissions first.")
    if destination.exists():
        raise RuntimeError("Nuendo MCP Reader/access.json already exists; no file was overwritten.")
    if dry_run:
        return "Ready to copy the access policy to Nuendo MCP Reader/; the legacy file will remain in place."

    destination_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    dir_info = destination_dir.lstat()
    if not stat.S_ISDIR(dir_info.st_mode) or dir_info.st_uid != os.getuid() or dir_info.st_mode & 0o077:
        raise RuntimeError("Nuendo MCP Reader directory must be private and owned by the current user.")

    source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        current_info = os.fstat(source_fd)
        if current_info.st_ino != source_info.st_ino or current_info.st_dev != source_info.st_dev:
            raise RuntimeError("Legacy access.json changed during migration; no file was copied.")
        dest_fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            while True:
                chunk = os.read(source_fd, 1024 * 1024)
                if not chunk:
                    break
                view = memoryview(chunk)
                while view:
                    written = os.write(dest_fd, view)
                    view = view[written:]
            os.fsync(dest_fd)
        except Exception:
            os.close(dest_fd)
            destination.unlink(missing_ok=True)
            raise
        else:
            os.close(dest_fd)
    finally:
        os.close(source_fd)
    os.chmod(destination, 0o600)
    return "Access policy copied to Nuendo MCP Reader/; legacy file retained for rollback."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="check paths and permissions without copying")
    args = parser.parse_args()
    print(migrate(args.dry_run))


if __name__ == "__main__":
    main()
