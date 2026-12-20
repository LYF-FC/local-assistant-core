"""Local-folder filing destination for the synthetic invoice pilot (spec 081; design in specs/081.../design.md).

Writes one PDF into a dedicated, marked root that the filing worker alone mounts. Synthetic data only.

A publication is proven only at the exact approved name: that name must be the same inode as the intact
evidence file (``.evidence/<proof>``) it was hard-linked from, holding the exact approved bytes. Before the
link is ever attempted an empty marker (``.evidence/<proof>.publishing``) is written and synced; once it
exists the filing is never written again automatically. Retry is allowed only when non-publication is
proven: no marker, and the evidence is either confirmed absent or an intact, never-linked staged copy.
Anything unreadable, malformed or unsafe fails closed and is left in place. Extended attributes are not used
(unsupported on the observed Mac Docker bind mount). Matching bytes alone are never accepted as ownership.
All access is descriptor-relative with symlinks refused.
"""

import argparse
import errno
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import time
import unicodedata
import uuid
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from app import family_profile, filing
from app.config import settings
from app.upload_limits import MAX_PDF_BYTES

MARKER = ".butler-filing-pilot-root-v1"
LOCK = ".butler-filing-pilot.lock"
EVIDENCE = ".evidence"
AUTHORITY = (
    ".butler-filing-write-authority-v1"  # current write epoch, outside every database backup
)
PUBLISHING = ".publishing"  # suffix: the link may have been attempted
STAGING = ".staging-"  # infix: scratch copy that has not become evidence; never a proof
PURPOSE = "synthetic invoice filing pilot; test data only"
MAX_PDF = MAX_PDF_BYTES
MAX_EVIDENCE = 5000
LOCK_WAIT_SECONDS = 5.0
PART = re.compile(r"[a-z0-9][a-z0-9_.-]{0,159}")
PROOF = re.compile(r"[a-f0-9]{64}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# Non-blocking so that a FIFO put in place of a proof or an export cannot stall the worker.
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
# Failures that happen before any link exists: retrying later is safe.
BEFORE_LINK = {
    errno.ENOSPC,
    errno.EACCES,
    errno.EPERM,
    errno.EROFS,
    errno.EXDEV,
    errno.EMLINK,
    errno.EDQUOT,
    errno.ENOENT,
    errno.EMFILE,
    errno.ENFILE,
}


class Seen(StrEnum):
    """What one inspection of a proof or of the approved name established."""

    ABSENT = "absent"  # confirmed missing (ENOENT), nothing else
    GOOD = "good"  # readable and exactly what it must be
    FOREIGN = "foreign"  # approved name only: held by something that is not our evidence
    BAD = "bad"  # unreadable, malformed or unsafe: proves nothing in either direction


class FolderError(RuntimeError):
    """Fixed, non-sensitive refusal; never carries a path, name or content."""


class Unavailable(FolderError):
    """The recognised root cannot be used right now (missing mount, wrong marker, busy lock)."""


def no_hook(point):
    return None


def guard_environment():
    if not family_profile.folder_environment_ok():
        raise FolderError(
            "The local-folder pilot exists only in development, test or a configured family installation"
        )


def parts_of(path):
    """Validated components below ``invoices/`` for an already canonical (lower-case NFC) path."""
    text = unicodedata.normalize("NFC", path)
    parts = text.split("/")
    if (
        text != path
        or len(parts) < 3
        or len(parts) > 4
        or parts[0] != "invoices"
        or not all(PART.fullmatch(part) and ".." not in part for part in parts)
        or not parts[-1].endswith(".pdf")
    ):
        raise FolderError("The destination name is not allowed")
    return parts


def proof_of(name):
    """The proof an evidence-directory entry belongs to; any other name stands for itself."""
    head, rest = name[:64], name[64:]
    if PROOF.fullmatch(head) and (rest in ("", PUBLISHING) or rest.startswith(STAGING)):
        return head
    return name


def digest(data):
    return hashlib.sha256(data).hexdigest()


def acceptable_original(data, sha256, size, consented=False):
    """The exact approved original: a PDF within the bound, of the recorded size and hash.

    The hash must be a published fixture, unless the request carries its own family-alpha consent and the
    mode is ``family_alpha`` (spec 114). The consent itself is judged by ``filing.consent_authorizes``.
    """
    permitted = family_profile.folder_environment_ok() and (
        (consented and filing.folder_mode() == filing.MODE_ALPHA)
        or (sha256 in filing.folder_allowed_hashes())
    )
    return (
        isinstance(data, bytes)
        and 0 < len(data) <= MAX_PDF
        and len(data) == size
        and data.startswith(b"%PDF-")
        and digest(data) == sha256
        and permitted
    )


def same_file(a, b):
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def fsync_directory(fd):
    os.fsync(fd)


def read_all(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        if sum(map(len, chunks)) > MAX_PDF + 1:
            return b"x" * (MAX_PDF + 2)


class FolderDestination:
    kind = "local_folder"

    def __init__(self, root=None, root_id=None, hook=no_hook):
        guard_environment()
        self.root = Path(root if root is not None else settings.filing_folder_root or "")
        self.root_id = root_id if root_id is not None else settings.filing_folder_root_id
        if not self.root.is_absolute() or not self.root_id:
            raise FolderError("A local-folder root and its identity are required")
        self.hook = hook

    # ------------------------------------------------------------------ root and lock
    def open_root(self):
        """Open the recognised root or raise Unavailable. Never creates anything."""
        try:
            fd = os.open(self.root, DIRECTORY)
        except OSError as error:
            raise Unavailable("The local-folder root is unavailable") from error
        try:
            marker = os.open(MARKER, READ, dir_fd=fd)
            try:
                info = os.fstat(marker)
                if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
                    raise Unavailable("The local-folder root is not recognised")
                value = json.loads(read_all(marker))
            finally:
                os.close(marker)
            if (
                value.get("schema") != 1
                or value.get("purpose") != PURPOSE
                or value.get("root_id") != self.root_id
            ):
                raise Unavailable("The local-folder root is not recognised")
        except (OSError, ValueError, AttributeError) as error:
            os.close(fd)
            raise Unavailable("The local-folder root is not recognised") from error
        except Unavailable:
            os.close(fd)
            raise
        return fd

    @contextmanager
    def locked(self):
        """Exclusive access to the recognised root. The wait is bounded; a busy root is unavailable."""
        rfd = self.open_root()
        try:
            try:
                lock = os.open(LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=rfd)
            except OSError as error:
                raise Unavailable("The local-folder root is unavailable") from error
            try:
                deadline = time.monotonic() + LOCK_WAIT_SECONDS
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError as error:
                        if error.errno not in {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES}:
                            raise Unavailable("The local-folder root is unavailable") from error
                        if time.monotonic() > deadline:
                            raise Unavailable("The local-folder root is busy") from error
                        time.sleep(0.05)
                yield rfd
            finally:
                os.close(lock)  # releases the flock
        finally:
            os.close(rfd)

    def evidence_directory(self, rfd):
        try:
            return os.open(EVIDENCE, DIRECTORY, dir_fd=rfd)
        except OSError as error:
            raise Unavailable("The local-folder evidence directory is unavailable") from error

    # ------------------------------------------------------------------ write authority
    def held_epoch(self, rfd):
        """The write epoch recorded in this root, or None for anything missing, unreadable or foreign."""
        try:
            seen, _, data = self.regular(rfd, AUTHORITY)
            if seen != Seen.GOOD:
                return None
            value = json.loads(data)
            epoch = value["epoch"]
            if (
                value["schema"] != 1
                or value["root_id"] != self.root_id
                or not isinstance(epoch, str)
                or not PROOF.fullmatch(epoch)
            ):
                return None
        except (ValueError, KeyError, TypeError):
            return None
        return epoch

    def authority_epoch(self):
        try:
            with self.locked() as rfd:
                return self.held_epoch(rfd)
        except (Unavailable, OSError):
            return None

    def write_authority(self, epoch):
        """Replace the folder side of the authority, durably, under the root lock."""
        payload = {"schema": 1, "root_id": self.root_id, "epoch": epoch}
        try:
            with self.locked() as rfd:
                scratch = AUTHORITY + STAGING + uuid.uuid4().hex
                fd = os.open(
                    scratch,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                    0o644,
                    dir_fd=rfd,
                )
                try:
                    os.write(fd, json.dumps(payload, sort_keys=True).encode())
                    os.fchmod(fd, 0o644)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                os.rename(scratch, AUTHORITY, src_dir_fd=rfd, dst_dir_fd=rfd)
                fsync_directory(rfd)
        except OSError as error:
            raise Unavailable("The folder write authority could not be recorded") from error

    def remove_authority(self):
        try:
            with self.locked() as rfd:
                try:
                    os.unlink(AUTHORITY, dir_fd=rfd)
                except FileNotFoundError:
                    return
                fsync_directory(rfd)
        except OSError as error:
            raise Unavailable("The folder write authority could not be removed") from error

    # ------------------------------------------------------------------ path walking
    def walk(self, rfd, parts, create=False):
        """Descriptor of the parent directory of ``parts``; None if absent and not created.

        A symbolic link or a non-directory in a position of the path raises FolderError (a foreign entry).
        """
        fd = os.dup(rfd)
        try:
            for name in parts[:-1]:
                try:
                    child = os.open(name, DIRECTORY, dir_fd=fd)
                except FileNotFoundError:
                    if not create:
                        os.close(fd)
                        return None
                    os.mkdir(name, 0o755, dir_fd=fd)
                    fsync_directory(fd)
                    child = os.open(name, DIRECTORY, dir_fd=fd)
                except OSError as error:
                    if error.errno in {errno.ELOOP, errno.ENOTDIR}:
                        raise FolderError("A path component is not a plain directory") from error
                    raise
                os.close(fd)
                fd = child
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def entry(pfd, name):
        try:
            return os.stat(name, dir_fd=pfd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    @staticmethod
    def regular(dfd, name):
        """(Seen, descriptor stat, bytes) of one regular file; only ENOENT means absent."""
        try:
            fd = os.open(name, READ, dir_fd=dfd)
        except FileNotFoundError:
            return Seen.ABSENT, None, None
        except OSError:
            return Seen.BAD, None, None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PDF:
                return Seen.BAD, info, None
            return Seen.GOOD, info, read_all(fd)
        except OSError:
            return Seen.BAD, None, None
        finally:
            os.close(fd)

    def evidence(self, efd, proof, sha256, size):
        seen, info, data = self.regular(efd, proof)
        if seen == Seen.GOOD and (len(data) != size or digest(data) != sha256):
            seen = Seen.BAD
        return seen, info

    def publication_marker(self, efd, proof):
        seen, _, data = self.regular(efd, proof + PUBLISHING)
        return Seen.BAD if seen == Seen.GOOD and data else seen

    def approved_name(self, rfd, parts, evidence_info, sha256, size):
        """The state of the exact approved pathname, relative to the (intact or absent) evidence."""
        try:
            pfd = self.walk(rfd, parts)
        except (FolderError, OSError):
            return Seen.BAD
        if pfd is None:
            return Seen.ABSENT
        try:
            try:
                entry = self.entry(pfd, parts[-1])
            except OSError:
                return Seen.BAD
            if entry is None:
                return Seen.ABSENT
            if not stat.S_ISREG(entry.st_mode):
                return Seen.BAD
            if evidence_info is None or not same_file(entry, evidence_info):
                return Seen.FOREIGN
            seen, info, data = self.regular(pfd, parts[-1])
            if (
                seen != Seen.GOOD
                or not same_file(info, evidence_info)
                or len(data) != size
                or digest(data) != sha256
            ):
                return Seen.BAD
            return Seen.GOOD
        finally:
            os.close(pfd)

    def inspect(self, rfd, efd, proof, parts, sha256, size):
        """(marker, evidence, evidence stat, approved name), all read under the root lock."""
        marker = self.publication_marker(efd, proof)
        evidence, info = self.evidence(efd, proof, sha256, size)
        known = info if evidence == Seen.GOOD else None
        return marker, evidence, info, self.approved_name(rfd, parts, known, sha256, size)

    @staticmethod
    def judge(marker, evidence, info, name):
        """The single decision table (design.md, section 3)."""
        if Seen.BAD in (marker, evidence):
            return filing.Lookup.UNPROVEN
        if marker == Seen.GOOD:
            # The link may have happened. Filed only with proof at the approved name; otherwise hold.
            return filing.Lookup.FILED if name == Seen.GOOD else filing.Lookup.UNPROVEN
        # No marker: this software never attempted the link.
        if evidence == Seen.ABSENT:
            return filing.Lookup.ABSENT if name == Seen.ABSENT else filing.Lookup.UNPROVEN
        if info.st_nlink != 1 or name in (Seen.BAD, Seen.GOOD):
            return filing.Lookup.UNPROVEN
        return filing.Lookup.ABSENT if name == Seen.ABSENT else filing.Lookup.COLLISION

    # ------------------------------------------------------------------ publication
    def publish(self, proof, path, data, epoch):
        """Publish ``data`` once under the canonical ``path``; returns a ``filing.Outcome``.

        ``epoch`` is the authority the request was bound to. Nothing is staged, marked or linked unless
        this root holds exactly that epoch, checked under the same lock as the effect."""
        parts = parts_of(path)
        if not PROOF.fullmatch(proof):
            raise FolderError("The intent proof is invalid")
        sha256, size = digest(data), len(data)
        begun = False  # True once the publication marker may exist
        try:
            with self.locked() as rfd:
                efd = self.evidence_directory(rfd)
                try:
                    self.hook("before_stage")
                    marker, evidence, info, name = self.inspect(
                        rfd, efd, proof, parts, sha256, size
                    )
                    verdict = self.judge(marker, evidence, info, name)
                    if marker != Seen.ABSENT:
                        # An earlier attempt may have linked. Nothing is ever written again.
                        if verdict == filing.Lookup.FILED:
                            return filing.Outcome.ACCEPTED
                        return filing.Outcome.TIMEOUT
                    if epoch is None or self.held_epoch(rfd) != epoch:
                        return filing.Outcome.TRANSIENT  # provably before any effect
                    if evidence == Seen.BAD or (evidence == Seen.GOOD and info.st_nlink != 1):
                        return filing.Outcome.TIMEOUT  # unusable proof: held, never replaced
                    if name == Seen.FOREIGN:
                        return filing.Outcome.COLLISION
                    if name != Seen.ABSENT:
                        return self.blocked(rfd, parts)
                    if evidence == Seen.ABSENT:
                        self.stage(efd, proof, data)
                    self.hook("after_stage")
                    pfd = self.walk(rfd, parts, create=True)
                    try:
                        if self.entry(pfd, parts[-1]) is not None:
                            return filing.Outcome.COLLISION
                        begun = True
                        self.mark_publishing(efd, proof)
                        self.hook("after_intent")
                        try:
                            os.link(
                                proof,
                                parts[-1],
                                src_dir_fd=efd,
                                dst_dir_fd=pfd,
                                follow_symlinks=False,
                            )
                        except FileExistsError:
                            return filing.Outcome.COLLISION  # the call proves nothing was published
                        fsync_directory(pfd)
                    finally:
                        os.close(pfd)
                    self.hook("after_link")
                    after = self.inspect(rfd, efd, proof, parts, sha256, size)
                    if self.judge(*after) != filing.Lookup.FILED:
                        return filing.Outcome.TIMEOUT
                    return filing.Outcome.ACCEPTED
                finally:
                    os.close(efd)
        except Unavailable:
            return filing.Outcome.TIMEOUT if begun else filing.Outcome.TRANSIENT
        except FolderError:
            return filing.Outcome.TIMEOUT if begun else filing.Outcome.COLLISION
        except OSError as error:
            if not begun and error.errno in BEFORE_LINK:
                return filing.Outcome.TRANSIENT
            return filing.Outcome.TIMEOUT

    def blocked(self, rfd, parts):
        """Nothing was attempted: a foreign entry in the way is a collision, an unreadable one may pass."""
        try:
            pfd = self.walk(rfd, parts)
            if pfd is None:
                return filing.Outcome.TRANSIENT
            try:
                self.entry(pfd, parts[-1])
            finally:
                os.close(pfd)
        except FolderError:
            return filing.Outcome.COLLISION
        except OSError:
            return filing.Outcome.TRANSIENT
        return filing.Outcome.COLLISION

    def stage(self, efd, proof, data):
        """Write a complete, durable evidence file. A partial copy never takes the proof's name.

        The scratch name is unique per attempt; a copy left by a killed attempt is not proof and is
        left where it is. The rename happens under the root lock after ``proof`` was confirmed absent.
        """
        scratch = proof + STAGING + uuid.uuid4().hex
        fd = os.open(
            scratch,
            os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o644,
            dir_fd=efd,
        )
        try:
            half = len(data) // 2
            os.write(fd, data[:half])
            self.hook("during_stage")
            offset = half
            while offset < len(data):
                offset += os.write(fd, data[offset:])
            os.fchmod(fd, 0o644)
            os.fsync(fd)
            if digest(read_all(fd)) != digest(data):
                raise OSError(errno.EIO, "read-back mismatch")
        finally:
            os.close(fd)
        os.rename(scratch, proof, src_dir_fd=efd, dst_dir_fd=efd)
        fsync_directory(efd)

    def mark_publishing(self, efd, proof):
        """Durably record that the link may be attempted. Never removed. Its presence ends blind retry."""
        fd = os.open(
            proof + PUBLISHING,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o644,
            dir_fd=efd,
        )
        try:
            os.fchmod(fd, 0o644)
            os.fsync(fd)
        finally:
            os.close(fd)
        # The reused evidence of an earlier attempt and the marker must both be durable before the link.
        fsync_directory(efd)

    # ------------------------------------------------------------------ recovery lookup
    def lookup(self, proof, path, sha256, size):
        """Answer from the proofs and the approved name alone (design.md, section 3)."""
        try:
            parts = parts_of(path)
            with self.locked() as rfd:
                efd = self.evidence_directory(rfd)
                try:
                    return self.judge(*self.inspect(rfd, efd, proof, parts, sha256, size))
                finally:
                    os.close(efd)
        except (Unavailable, FolderError, OSError):
            return filing.Lookup.UNAVAILABLE

    # ------------------------------------------------------------------ restore quarantine
    def unknown_evidence(self, known):
        """Evidence names this database does not know: the folder is newer than the database."""
        try:
            with self.locked() as rfd:
                efd = self.evidence_directory(rfd)
                try:
                    names = os.listdir(efd)
                finally:
                    os.close(efd)
        except (Unavailable, OSError):
            return None
        if len(names) > MAX_EVIDENCE:
            return names[:5]
        return sorted({proof_of(name) for name in names} - set(known))

    def summary(self):
        """Counts only: no file name, path or content."""
        with self.locked() as rfd:
            efd = self.evidence_directory(rfd)
            try:
                names = os.listdir(efd)
            finally:
                os.close(efd)
        return {
            "write_authority_present": self.authority_epoch() is not None,
            "evidence_files": sum(1 for name in names if PROOF.fullmatch(name)),
            "publication_markers": sum(1 for name in names if name.endswith(PUBLISHING)),
            "scratch_files": sum(1 for name in names if STAGING in name),
            "root_id": self.root_id,
        }


def initialize(root):
    """Mark an empty directory as the pilot root. Returns the new root id; refuses anything else.

    On ``family_alpha`` the root id does not exist yet, so only the mode and the empty hash list are required here
    (``folder_init_environment_ok``); every runtime use of the root still requires its real id.
    """
    if not family_profile.folder_init_environment_ok():
        raise FolderError(
            "The local-folder pilot exists only in development, test or a configured family installation"
        )
    root = Path(root)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise FolderError("An existing absolute directory is required")
    if any(root.iterdir()):
        raise FolderError("Only an empty directory can become the pilot root")
    root_id = str(uuid.uuid4())
    fd = os.open(root, DIRECTORY)
    try:
        os.mkdir(EVIDENCE, 0o755, dir_fd=fd)
        lock = os.open(LOCK, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=fd)
        os.close(lock)
        marker = os.open(MARKER, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=fd)
        try:
            payload = {"schema": 1, "root_id": root_id, "purpose": PURPOSE}
            os.write(marker, json.dumps(payload, sort_keys=True).encode())
            os.fsync(marker)
        finally:
            os.close(marker)
        fsync_directory(fd)
    finally:
        os.close(fd)
    return root_id


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Synthetic local-folder filing pilot root; test data only"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    start = sub.add_parser("init")
    start.add_argument("--root", required=True)
    sub.add_parser("status")
    args = parser.parse_args(argv)
    try:
        if args.action == "init":
            print(json.dumps({"root_id": initialize(args.root)}))
        else:
            print(json.dumps(FolderDestination().summary(), sort_keys=True))
    except FolderError as error:
        print(f"Refused: {error}", file=sys.stderr)
        raise SystemExit(2) from error


if __name__ == "__main__":
    main()
