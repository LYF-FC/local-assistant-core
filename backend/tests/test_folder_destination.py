"""Spec 081: the local-folder destination on a real directory (synthetic bytes only, disposable temp roots)."""

import errno
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from app import filing, folder_destination
from app.config import settings
from app.folder_destination import FolderDestination, FolderError, initialize

BACKEND = Path(__file__).resolve().parents[1]
DATA = b"%PDF-1.4\n% synthetic fixture A\n"
PATH = "invoices/2026/synthetic-a.pdf"
PROOF = "a" * 64
OTHER = "b" * 64
EPOCH = "e" * 64  # the write authority every prepared synthetic root holds


class Crash(BaseException):
    """A stand-in for the process dying at a named point (the real kill is tested separately)."""


def prepared(folder):
    """An initialised root whose writes have been released."""
    root_id = initialize(folder)
    FolderDestination(folder, root_id).write_authority(EPOCH)
    return root_id


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "pilot"
    folder.mkdir()
    return folder, prepared(folder)


@pytest.fixture
def dest(root):
    return FolderDestination(root[0], root[1])


def sha(data):
    return folder_destination.digest(data)


def lookup(d, proof=PROOF, data=DATA, path=PATH):
    return d.lookup(proof, path, sha(data), len(data))


def stat_of(root, *parts):
    return os.stat(Path(root[0], *parts), follow_symlinks=False)


def test_publish_is_exclusive_idempotent_and_the_name_is_the_evidence_inode(root, dest):
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    published = Path(root[0], PATH)
    assert published.read_bytes() == DATA
    evidence = stat_of(root, ".evidence", PROOF)
    assert (evidence.st_dev, evidence.st_ino) == (
        stat_of(root, PATH).st_dev,
        stat_of(root, PATH).st_ino,
    )
    assert evidence.st_nlink == 2 and oct(published.stat().st_mode & 0o777) == "0o644"
    before = published.stat()
    assert (
        dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    )  # same proof: nothing to redo
    assert published.stat().st_ino == before.st_ino
    assert lookup(dest) == filing.Lookup.FILED


def test_identical_foreign_bytes_are_never_adopted(root, dest):
    Path(root[0], "invoices/2026").mkdir(parents=True)
    Path(root[0], PATH).write_bytes(DATA)  # same bytes, someone else's file
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.COLLISION
    assert lookup(dest) == filing.Lookup.UNPROVEN
    assert not Path(root[0], ".evidence", PROOF).exists()
    assert Path(root[0], PATH).read_bytes() == DATA


def test_a_second_request_for_a_taken_name_collides_and_never_replaces(root, dest):
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    first = stat_of(root, PATH)
    assert dest.publish(OTHER, PATH, DATA, EPOCH) == filing.Outcome.COLLISION
    assert stat_of(root, PATH).st_ino == first.st_ino
    assert lookup(dest, OTHER) == filing.Lookup.UNPROVEN


def test_links_and_foreign_components_are_refused_not_followed(root, dest, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (Path(root[0]) / "invoices").symlink_to(outside)
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.COLLISION
    assert list(outside.iterdir()) == []
    (Path(root[0]) / "invoices").unlink()
    Path(root[0], "invoices/2026").mkdir(parents=True)
    Path(root[0], PATH).symlink_to(outside / "elsewhere.pdf")
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.COLLISION
    assert not (outside / "elsewhere.pdf").exists()


@pytest.mark.parametrize(
    "path",
    [
        "Invoices/2026/a.pdf",
        "invoices/a.pdf",
        "invoices/2026/a/b/c.pdf",
        "invoices/../a.pdf",
        "invoices/2026/a.txt",
        "invoices/2026/.hidden.pdf",
        "invoices/2026/a b.pdf",
        "other/2026/a.pdf",
        "invoices/2026/" + "x" * 161 + ".pdf",
    ],
)
def test_only_the_expected_name_shape_is_written(dest, path):
    with pytest.raises(FolderError):
        dest.publish(PROOF, path, DATA, EPOCH)


def test_an_unrecognised_or_missing_root_is_never_written(root, tmp_path):
    wrong = FolderDestination(root[0], "11111111-1111-4111-8111-111111111111")
    assert wrong.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TRANSIENT
    assert lookup(wrong) == filing.Lookup.UNAVAILABLE
    empty = tmp_path / "empty-mount"
    empty.mkdir()
    fallback = FolderDestination(empty, root[1])  # a Docker fallback directory has no marker
    assert fallback.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TRANSIENT
    assert list(empty.iterdir()) == []
    gone = FolderDestination(tmp_path / "absent", root[1])
    assert gone.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TRANSIENT
    assert lookup(gone) == filing.Lookup.UNAVAILABLE


def test_the_root_must_be_marked_by_initialize_and_only_when_empty(tmp_path):
    folder = tmp_path / "busy"
    folder.mkdir()
    (folder / "something").write_text("x")
    with pytest.raises(FolderError):
        initialize(folder)
    with pytest.raises(FolderError):
        initialize(tmp_path / "not-there")


def test_the_pilot_exists_only_in_development_or_test(monkeypatch, root):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(FolderError):
        FolderDestination(root[0], root[1])


def test_staging_death_leaves_no_published_name_and_a_fresh_process_retries_with_the_same_proof(
    root,
):
    for point in ("before_stage", "during_stage", "after_stage"):
        folder = Path(root[0], point)
        folder.mkdir()
        rid = prepared(folder)

        def hook(name, point=point):
            if name == point:
                raise Crash

        with pytest.raises(Crash):
            FolderDestination(folder, rid, hook).publish(PROOF, PATH, DATA, EPOCH)
        fresh = FolderDestination(folder, rid)
        assert lookup(fresh) == filing.Lookup.ABSENT, point
        assert not Path(folder, PATH).exists()
        assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
        assert Path(folder, PATH).read_bytes() == DATA and lookup(fresh) == filing.Lookup.FILED


def test_death_right_after_the_link_is_recognised_by_proof_and_not_written_twice(root):
    def hook(name):
        if name == "after_link":
            raise Crash

    with pytest.raises(Crash):
        FolderDestination(root[0], root[1], hook).publish(PROOF, PATH, DATA, EPOCH)
    fresh = FolderDestination(root[0], root[1])
    assert lookup(fresh) == filing.Lookup.FILED
    inode = stat_of(root, PATH).st_ino
    assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    assert stat_of(root, PATH).st_ino == inode


def marker(root, proof=PROOF):
    return Path(root[0], ".evidence", proof + ".publishing")


def names(root):
    return sorted(os.listdir(Path(root[0], ".evidence")))


def move(root, tmp):
    Path(root[0], PATH).rename(Path(root[0], "moved-elsewhere.pdf"))


def delete(root, tmp):
    Path(root[0], PATH).unlink()


def replace_with_other_bytes(root, tmp):
    Path(root[0], PATH).unlink()
    Path(root[0], PATH).write_bytes(b"%PDF-1.4\nforeign")


def replace_with_same_bytes(root, tmp):
    Path(root[0], PATH).unlink()
    Path(root[0], PATH).write_bytes(DATA)


def replace_with_link_to_the_moved_copy(root, tmp):
    moved = Path(root[0], "moved-elsewhere.pdf")
    Path(root[0], PATH).rename(moved)
    Path(root[0], PATH).symlink_to(moved)


def replace_with_directory(root, tmp):
    Path(root[0], PATH).unlink()
    Path(root[0], PATH).mkdir()


def move_the_parent(root, tmp):
    Path(root[0], "invoices/2026").rename(Path(root[0], "invoices/archive"))


def link_the_parent(root, tmp):
    moved = tmp / "outside-parent"
    Path(root[0], "invoices/2026").rename(moved)
    Path(root[0], "invoices/2026").symlink_to(moved)


def snapshot(base):
    """Every entry below the root and outside it: names, identities and contents."""
    found = {}
    for path in sorted(base.rglob("*")):
        info = path.lstat()
        content = path.read_bytes() if path.is_file() and not path.is_symlink() else None
        found[str(path.relative_to(base))] = (info.st_ino, info.st_mode, content)
    return found


@pytest.mark.parametrize(
    "disturb",
    [
        move,
        delete,
        replace_with_other_bytes,
        replace_with_same_bytes,
        replace_with_link_to_the_moved_copy,
        replace_with_directory,
        move_the_parent,
        link_the_parent,
    ],
)
@pytest.mark.parametrize("moment", ["after_death", "before_success"])
def test_a_copy_that_is_not_at_the_approved_name_is_never_reported_or_recreated(
    root, tmp_path, disturb, moment
):
    def hook(point):
        if point == "after_link":
            if moment == "after_death":
                raise Crash
            disturb(root, tmp_path)

    writer = FolderDestination(root[0], root[1], hook)
    if moment == "after_death":
        with pytest.raises(Crash):
            writer.publish(PROOF, PATH, DATA, EPOCH)
        disturb(root, tmp_path)
    else:
        assert writer.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    before = snapshot(tmp_path)
    fresh = FolderDestination(root[0], root[1])
    for _ in range(2):
        assert lookup(fresh) == filing.Lookup.UNPROVEN
        assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    assert snapshot(tmp_path) == before  # nothing recreated, repaired, adopted or removed


def test_altered_bytes_under_the_shared_inode_are_never_reported_as_filed(root, dest):
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    Path(root[0], ".evidence", PROOF).write_bytes(DATA + b"tampered")
    assert lookup(dest) == filing.Lookup.UNPROVEN
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT


def staged_only(root):
    """Complete evidence, no marker: the state of a death between staging and the marker."""

    def hook(point):
        if point == "after_stage":
            raise Crash

    with pytest.raises(Crash):
        FolderDestination(root[0], root[1], hook).publish(PROOF, PATH, DATA, EPOCH)
    assert names(root) == [PROOF]


def unreadable_evidence(root, tmp):
    Path(root[0], ".evidence", PROOF).chmod(0)


def partial_evidence(root, tmp):
    Path(root[0], ".evidence", PROOF).write_bytes(DATA[:5])


def linked_evidence(root, tmp):
    os.link(Path(root[0], ".evidence", PROOF), tmp / "second-name")


def symlinked_evidence(root, tmp):
    path = Path(root[0], ".evidence", PROOF)
    path.rename(tmp / "evidence-elsewhere")
    path.symlink_to(tmp / "evidence-elsewhere")


def directory_evidence(root, tmp):
    path = Path(root[0], ".evidence", PROOF)
    path.unlink()
    path.mkdir()


def fifo_evidence(root, tmp):
    path = Path(root[0], ".evidence", PROOF)
    path.unlink()
    os.mkfifo(path)


def unreadable_marker(root, tmp):
    marker(root).write_bytes(b"")
    marker(root).chmod(0)


def written_marker(root, tmp):
    marker(root).write_bytes(b"something")


def dangling_marker(root, tmp):
    marker(root).symlink_to(tmp / "nowhere")


@pytest.mark.parametrize(
    "damage",
    [
        unreadable_evidence,
        partial_evidence,
        linked_evidence,
        symlinked_evidence,
        directory_evidence,
        fifo_evidence,
        unreadable_marker,
        written_marker,
        dangling_marker,
    ],
)
def test_unreadable_malformed_or_unsafe_proof_fails_closed_and_is_left_in_place(
    root, tmp_path, damage
):
    assert os.geteuid() != 0, "permission cases need an unprivileged user"
    staged_only(root)
    damage(root, tmp_path)

    def listing():
        return {
            n: (i.st_ino, i.st_mode, i.st_size)
            for n in names(root)
            for i in [Path(root[0], ".evidence", n).lstat()]
        }

    before = listing()
    fresh = FolderDestination(root[0], root[1])
    assert lookup(fresh) == filing.Lookup.UNPROVEN
    assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    assert listing() == before and not Path(root[0], PATH).exists()


@pytest.mark.parametrize("what", ["evidence", "marker", "parent"])
def test_a_published_copy_whose_proof_cannot_be_read_is_not_reported(root, dest, what):
    assert os.geteuid() != 0, "permission cases need an unprivileged user"
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    path = {
        "evidence": Path(root[0], ".evidence", PROOF),
        "marker": marker(root),
        "parent": Path(root[0], "invoices/2026"),
    }[what]
    mode = path.stat().st_mode & 0o777
    path.chmod(0)
    try:
        assert lookup(dest) == filing.Lookup.UNPROVEN
        assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    finally:
        path.chmod(mode)
    assert lookup(dest) == filing.Lookup.FILED


def test_the_marker_is_durable_before_the_link_is_attempted(root, dest, monkeypatch):
    events = []
    evidence_inode = Path(root[0], ".evidence").stat().st_ino
    real_sync, real_link = folder_destination.fsync_directory, os.link

    def sync(fd):
        if os.fstat(fd).st_ino == evidence_inode:
            events.append(("evidence-directory-synced", marker(root).exists()))
        real_sync(fd)

    def link(*args, **kwargs):
        events.append(("link", marker(root).exists()))
        real_link(*args, **kwargs)

    monkeypatch.setattr(folder_destination, "fsync_directory", sync)
    monkeypatch.setattr(folder_destination.os, "link", link)
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    assert events[-2:] == [("evidence-directory-synced", True), ("link", True)]
    assert marker(root).read_bytes() == b""


def test_a_link_failure_after_the_marker_holds_and_one_that_proves_a_taken_name_collides(
    root, monkeypatch
):
    dest = FolderDestination(root[0], root[1])

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "x")

    monkeypatch.setattr(folder_destination.os, "link", full)
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    monkeypatch.undo()
    assert lookup(dest) == filing.Lookup.UNPROVEN
    assert (
        dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
        and not Path(root[0], PATH).exists()
    )

    def taken(*args, **kwargs):
        raise FileExistsError(errno.EEXIST, "x")

    monkeypatch.setattr(folder_destination.os, "link", taken)
    assert dest.publish(OTHER, PATH, DATA, EPOCH) == filing.Outcome.COLLISION


def test_a_name_without_evidence_is_unproven_and_missing_everything_is_absent(root, dest):
    assert lookup(dest) == filing.Lookup.ABSENT
    Path(root[0], "invoices/2026").mkdir(parents=True)
    Path(root[0], PATH).write_bytes(b"%PDF-1.4\nsomething else")
    assert lookup(dest) == filing.Lookup.UNPROVEN


def test_failures_before_the_link_are_transient_and_after_it_are_not(root, monkeypatch):
    dest = FolderDestination(root[0], root[1])
    monkeypatch.setattr(
        folder_destination.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(errno.ENOSPC, "x"))
    )
    assert dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TRANSIENT
    monkeypatch.undo()
    real = os.link
    monkeypatch.setattr(
        folder_destination.os,
        "link",
        lambda *a, **k: (real(*a, **k), (_ for _ in ()).throw(OSError(errno.EIO, "x")))[1],
    )
    assert (
        dest.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
    )  # the link happened, the answer was lost
    monkeypatch.undo()
    assert lookup(dest) == filing.Lookup.FILED


def test_evidence_the_database_does_not_know_is_reported_for_quarantine(root, dest):
    assert dest.unknown_evidence({PROOF}) == []
    dest.publish(PROOF, PATH, DATA, EPOCH)
    assert dest.unknown_evidence({PROOF}) == []
    assert dest.unknown_evidence(set()) == [PROOF]
    assert (
        FolderDestination(root[0], "22222222-2222-4222-8222-222222222222").unknown_evidence(set())
        is None
    )


def test_two_writers_for_one_name_leave_exactly_one_owner(root):
    results = []

    def run(proof):
        results.append(FolderDestination(root[0], root[1]).publish(proof, PATH, DATA, EPOCH))

    threads = [threading.Thread(target=run, args=(p,)) for p in (PROOF, OTHER)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [filing.Outcome.ACCEPTED, filing.Outcome.COLLISION]
    assert stat_of(root, PATH).st_nlink == 2


KILL = f"""
import os, signal, sys
from app.folder_destination import FolderDestination
root, rid, point = sys.argv[1:4]
def hook(name):
    if name == point:
        os.kill(os.getpid(), signal.SIGKILL)
d = FolderDestination(root, rid, hook)
print(d.publish({PROOF!r}, {PATH!r}, {DATA!r}, {EPOCH!r}), flush=True)
"""


@pytest.mark.parametrize(
    "point", ["before_stage", "during_stage", "after_stage", "after_intent", "after_link"]
)
def test_a_real_process_kill_at_each_point_is_recovered_by_a_fresh_process(root, point):
    env = {**os.environ, "PYTHONPATH": str(BACKEND), "BUTLER_ENV": "test"}
    child = subprocess.run(
        [sys.executable, "-c", KILL, str(root[0]), root[1], point],
        env=env,
        cwd=BACKEND,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert child.returncode == -signal.SIGKILL, child.stderr
    fresh = FolderDestination(root[0], root[1])
    scratch = [n for n in names(root) if ".staging-" in n]
    assert len(scratch) == (1 if point == "during_stage" else 0)
    if point == "after_intent":  # nothing was published, but only the dead process could know it
        assert lookup(fresh) == filing.Lookup.UNPROVEN
        assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.TIMEOUT
        assert not Path(root[0], PATH).exists() and names(root) == [PROOF, PROOF + ".publishing"]
        return
    expected = filing.Lookup.FILED if point == "after_link" else filing.Lookup.ABSENT
    assert lookup(fresh) == expected
    assert fresh.publish(PROOF, PATH, DATA, EPOCH) == filing.Outcome.ACCEPTED
    assert Path(root[0], PATH).read_bytes() == DATA
    assert stat_of(root, PATH).st_nlink == 2
    assert names(root) == sorted([PROOF, PROOF + ".publishing", *scratch])
    assert dest_unknown(fresh) == []


def dest_unknown(destination):
    return destination.unknown_evidence({PROOF})


# ----------------------------------------------------------------------- spec 112: originals above 128 KiB
def test_an_original_far_above_the_old_limit_is_published_byte_for_byte_without_overwrite(
    root, dest
):
    from pdf_fixtures import large_pdf

    big = large_pdf(12, 3 * 1024 * 1024)
    assert len(big) > 20 * 131072
    assert dest.publish(PROOF, PATH, big, EPOCH) == filing.Outcome.ACCEPTED
    published = Path(root[0], PATH)
    assert published.read_bytes() == big and sha(published.read_bytes()) == sha(big)
    assert stat_of(root, ".evidence", PROOF).st_ino == published.stat().st_ino
    assert lookup(dest, data=big) == filing.Lookup.FILED
    # A second request for the same name never replaces it, identical bytes or not.
    assert dest.publish(OTHER, PATH, big, EPOCH) == filing.Outcome.COLLISION
    assert published.read_bytes() == big
    assert lookup(dest, data=big) == filing.Lookup.FILED
    # Other bytes than the ones that were published are never reported as filed.
    assert lookup(dest, data=big + b"0") == filing.Lookup.UNPROVEN


def test_the_exact_byte_bound_is_the_filing_limit(monkeypatch):
    from types import SimpleNamespace

    from pdf_fixtures import large_pdf

    limit = folder_destination.MAX_PDF
    assert limit == 8 * 1024 * 1024
    exact = large_pdf(12, limit)
    over = exact + b"0"
    both = sha(exact) + "," + sha(over)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", both)
    assert folder_destination.acceptable_original(exact, sha(exact), len(exact))
    assert not folder_destination.acceptable_original(over, sha(over), len(over))
    # The request-time refusal agrees with the worker-time refusal.
    monkeypatch.setattr(settings, "filing_folder_root_id", "11111111-1111-4111-8111-111111111111")
    plan = {"relative_path": "invoices/2026/report.pdf"}
    assert filing.folder_refusal(SimpleNamespace(sha256=sha(exact), byte_size=limit), plan) is None
    refused = filing.folder_refusal(SimpleNamespace(sha256=sha(over), byte_size=limit + 1), plan)
    assert refused == "filing.folder_source_refused"
    unlisted = filing.folder_refusal(SimpleNamespace(sha256="0" * 64, byte_size=limit), plan)
    assert (
        unlisted == "filing.folder_source_refused"
    )  # a hash that is not listed, whatever its size
