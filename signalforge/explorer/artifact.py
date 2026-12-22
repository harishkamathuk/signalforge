"""Private immutable IS artifacts and trusted local registration, no original IO.

This module deliberately imports no research reader, authority or execution
module. Owner/OS are trusted (T2); hashes protect registered bytes, not a hostile
owner rewriting every trust record. Only view.json is ever served to a browser.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from signalforge.explorer.contracts import AdapterUnavailable, AuthenticView, StrictModel

if TYPE_CHECKING:
    from signalforge.explorer.population import PopulationArtifact

Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
MAX_RECEIPT = 256 * 1024


def metadata(raw: bytes) -> object:
    """Reject duplicate keys/nonfinite constants without importing original modules."""
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise AdapterUnavailable()
            result[key] = value
        return result
    def reject(value: str) -> object:
        raise AdapterUnavailable()
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)


def encoded(value: object) -> bytes:
    """Canonical private metadata encoding, never an arbitrary object serializer."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode()


def digest(raw: bytes) -> str:
    """Hash exact bytes; original-dependent digests must stay private."""
    return hashlib.sha256(raw).hexdigest()


def private_dir(path: Path, *, create: bool = False) -> Path:
    """Require an owner-only canonical directory; do not repair existing paths."""
    if create:
        path.mkdir(mode=0o700, parents=False, exist_ok=True)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise AdapterUnavailable()
    info = path.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise AdapterUnavailable()
    return path


def read_private(path: Path, maximum: int, *,
                 modes: frozenset[int] = frozenset({0o600})) -> bytes:
    """Read bounded private local metadata without aliases, devices or hardlinks."""
    if not modes or not modes <= {0o600, 0o644}:
        raise AdapterUnavailable()
    private_dir(path.parent)
    if path.resolve(strict=True) != path:
        raise AdapterUnavailable()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or stat.S_IMODE(before.st_mode) not in modes or before.st_nlink != 1
                or not 0 < before.st_size <= maximum):
            raise AdapterUnavailable()
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
        if (len(raw) != before.st_size or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns):
            raise AdapterUnavailable()
        return raw


def sync_dir(path: Path) -> None:
    """Persist directory entries where supported by the local filesystem."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path: Path, raw: bytes) -> None:
    """Durable exclusive 0600 write; never replace an accepted file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


class Receipt(StrictModel):
    """Private provenance; inspection-visible data contains none of this metadata."""

    schema_id: Literal[
        "sf335-private-publication-v1", "sf367-representative-publication-v1",
        "sf367-population-fictional-publication-v1",
        "sf367-population-authentic-publication-v1",
    ] = Field(alias="schema")
    payload_sha256: Hex
    qualification_sha256: Hex
    selection_sha256: Hex
    creator_revision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    qualification_reference: Literal[
        "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995"
    ]
    authority: Literal[
        "APPROVE_STANDING_LOCAL_IS_RESEARCH_AND_DEVELOPMENT_AUTHORITY_V1",
        "APPROVE_SF367_REPRESENTATIVE_CHART_INTEGRATION_V1",
        "FICTIONAL_SF367_POPULATION_REVIEW_V1",
        "SF367_AUTHENTIC_POPULATION_PROPOSED_NONOPERATIVE_V1",
    ]
    # Closed projection selection and identity are validated by the creator.
    provenance: dict[str, object]

    @model_validator(mode="after")
    def compatible_authority(self) -> Receipt:
        if ((self.schema_id == "sf367-population-fictional-publication-v1")
                != (self.authority == "FICTIONAL_SF367_POPULATION_REVIEW_V1")):
            raise AdapterUnavailable()
        # A proposed authentic receipt describes evidence; it is NOT a bulk
        # publication grant or an accepted scientific assurance verdict.
        if ((self.schema_id == "sf367-population-authentic-publication-v1")
                != (self.authority == "SF367_AUTHENTIC_POPULATION_PROPOSED_NONOPERATIVE_V1")):
            raise AdapterUnavailable()
        if ((self.schema_id == "sf335-private-publication-v1")
                != (self.authority ==
                    "APPROVE_STANDING_LOCAL_IS_RESEARCH_AND_DEVELOPMENT_AUTHORITY_V1")):
            raise AdapterUnavailable()
        return self


class Registration(StrictModel):
    """Owner-local trust anchor, separate from the artifact's self-describing receipt."""

    schema_id: Literal["sf335-artifact-registration-v1"] = Field(alias="schema")
    object_key: Key
    receipt_sha256: Hex
    payload_sha256: Hex
    qualification_sha256: Hex
    selection_sha256: Hex


class Status(StrictModel):
    """Permission, qualification and supersession are distinct from acceptance."""

    schema_id: Literal["sf335-artifact-status-v1"] = Field(alias="schema")
    registration_sha256: Hex
    permission: Literal["ACTIVE", "REVOKED"]
    qualification: Literal["VALID", "INVALID"]
    superseded_by: Key | None


class QualificationStatus(StrictModel):
    """One invalidation affects every registered projection of this qualification."""

    schema_id: Literal["sf335-qualification-status-v1"] = Field(alias="schema")
    qualification_sha256: Hex
    state: Literal["VALID", "INVALID"]


class ArtifactStore:
    """Small private file store. No discovery, alternate-case fallback or original roots."""

    def __init__(self, root: Path, *, create: bool = False) -> None:
        self.root = private_dir(root, create=create)
        marker = root / "store.json"
        if create:
            try:
                write_new(marker, encoded({"schema": "sf335-private-artifact-store-v1"}))
                sync_dir(root)
            except FileExistsError:
                pass
        if metadata(read_private(marker, 4096)) != {"schema": "sf335-private-artifact-store-v1"}:
            raise AdapterUnavailable()
        for name in ("objects", "registrations", "status", "qualifications", "logs"):
            private_dir(root / name, create=create)

    @staticmethod
    def _key(key: str) -> str:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key):
            raise AdapterUnavailable()
        return key

    def load(self, case: str) -> bytes:
        """Validate current registration/status and artifact on every response."""
        case = self._key(case)
        registration_raw = read_private(self.root / "registrations" / (case + ".json"), 4096)
        reg = Registration.model_validate(metadata(registration_raw))
        status = Status.model_validate(metadata(
            read_private(self.root / "status" / (case + ".json"), 4096),
        ))
        if (status.registration_sha256 != digest(registration_raw)
                or status.permission != "ACTIVE" or status.qualification != "VALID"
                or status.superseded_by is not None):
            raise AdapterUnavailable()
        qualified = QualificationStatus.model_validate(metadata(read_private(
            self.root / "qualifications" / (reg.qualification_sha256 + ".json"), 4096,
        )))
        if qualified.qualification_sha256 != reg.qualification_sha256 or qualified.state != "VALID":
            raise AdapterUnavailable()
        if os.path.lexists(self.root / "view.revoked"):
            raise AdapterUnavailable()
        obj = private_dir(self.root / "objects" / reg.object_key)
        receipt_raw = read_private(obj / "receipt.json", MAX_RECEIPT)
        receipt = Receipt.model_validate(metadata(receipt_raw))
        if (digest(receipt_raw) != reg.receipt_sha256
                or receipt.payload_sha256 != reg.payload_sha256
                or receipt.qualification_sha256 != reg.qualification_sha256
                or receipt.selection_sha256 != reg.selection_sha256):
            raise AdapterUnavailable()
        raw = read_private(obj / "view.json", 256 * 1024)
        if digest(raw) != reg.payload_sha256:
            raise AdapterUnavailable()
        if receipt.schema_id in (
            "sf367-population-fictional-publication-v1",
            "sf367-population-authentic-publication-v1",
        ):
            from signalforge.explorer.population import PopulationArtifact

            view: AuthenticView | PopulationArtifact = PopulationArtifact.model_validate_json(raw)
        else:
            view = AuthenticView.model_validate_json(raw)
        if view.wire_bytes() != raw:
            raise AdapterUnavailable()
        return raw

    def require_available(self, case: str, qualification_sha256: str) -> None:
        """Reject duplicate/incomplete publication and invalid qualification before original IO."""
        case = self._key(case)
        if any(os.path.lexists(self.root / role / (case + ".json"))
               for role in ("registrations", "status")):
            raise FileExistsError("Case exists or is incomplete; use view or reconcile locally")
        qpath = self.root / "qualifications" / (qualification_sha256 + ".json")
        if os.path.lexists(qpath):
            state = QualificationStatus.model_validate(metadata(read_private(qpath, 4096)))
            if state.qualification_sha256 != qualification_sha256 or state.state != "VALID":
                raise AdapterUnavailable()

    def publish(self, case: str, view: AuthenticView | PopulationArtifact,
                receipt: Receipt) -> None:
        """Publish all-or-none by committing registration last, with no overwrite.

        A crash may leave an unregistered object/status. It is never viewable;
        retain it for investigation and use a new explicit case on recovery.
        Exclusive registration avoids replacing a prior accepted publication.
        """
        case = self._key(case)
        self.require_available(case, receipt.qualification_sha256)
        payload = view.wire_bytes()
        if digest(payload) != receipt.payload_sha256:
            raise AdapterUnavailable()
        qualification_path = self.root / "qualifications" / (receipt.qualification_sha256 + ".json")
        qualified = QualificationStatus.model_validate({
            "schema": "sf335-qualification-status-v1",
            "qualification_sha256": receipt.qualification_sha256, "state": "VALID",
        })
        try:
            write_new(qualification_path, qualified.model_dump_json(by_alias=True).encode())
            sync_dir(qualification_path.parent)
        except FileExistsError:
            existing = QualificationStatus.model_validate(metadata(
                read_private(qualification_path, 4096),
            ))
            if existing != qualified:
                raise AdapterUnavailable() from None
        object_key = secrets.token_hex(16)
        obj = self.root / "objects" / object_key
        obj.mkdir(mode=0o700)
        write_new(obj / "view.json", payload)
        receipt_raw = receipt.model_dump_json(by_alias=True).encode()
        if len(receipt_raw) > MAX_RECEIPT:
            raise AdapterUnavailable()
        write_new(obj / "receipt.json", receipt_raw)
        sync_dir(obj)
        sync_dir(obj.parent)
        reg = Registration.model_validate({
            "schema": "sf335-artifact-registration-v1", "object_key": object_key,
            "receipt_sha256": digest(receipt_raw), "payload_sha256": digest(payload),
            "qualification_sha256": receipt.qualification_sha256,
            "selection_sha256": receipt.selection_sha256,
        })
        reg_raw = reg.model_dump_json(by_alias=True).encode()
        status = Status.model_validate({
            "schema": "sf335-artifact-status-v1", "registration_sha256": digest(reg_raw),
            "permission": "ACTIVE", "qualification": "VALID", "superseded_by": None,
        })
        write_new(self.root / "status" / (case + ".json"),
                  status.model_dump_json(by_alias=True).encode())
        sync_dir(self.root / "status")
        # Hard-link a fully fsynced temporary registration with no replacement.
        # Readers reject the brief nlink=2 interval. Remove only our temp name.
        temp = self.root / "registrations" / ("pending-" + secrets.token_hex(16))
        write_new(temp, reg_raw)
        try:
            os.link(temp, self.root / "registrations" / (case + ".json"),
                    follow_symlinks=False)
        finally:
            temp.unlink()
        sync_dir(self.root / "registrations")

    def set_status(self, case: str, *, permission: Literal["ACTIVE", "REVOKED"],
                   qualification: Literal["VALID", "INVALID"],
                   superseded_by: str | None = None) -> None:
        """Change local viewing/invalidation state, preserving immutable acceptance."""
        case = self._key(case)
        reg_raw = read_private(self.root / "registrations" / (case + ".json"), 4096)
        reg = Registration.model_validate(metadata(reg_raw))
        qpath = self.root / "qualifications" / (reg.qualification_sha256 + ".json")
        qstatus = QualificationStatus.model_validate(metadata(read_private(qpath, 4096)))
        if qualification == "INVALID":
            qstatus = qstatus.model_copy(update={"state": "INVALID"})
            pending = qpath.parent / ("pending-" + secrets.token_hex(16))
            write_new(pending, qstatus.model_dump_json(by_alias=True).encode())
            os.replace(pending, qpath)
            sync_dir(qpath.parent)
        elif qstatus.state != "VALID":
            raise AdapterUnavailable()
        status = Status.model_validate({
            "schema": "sf335-artifact-status-v1", "registration_sha256": digest(reg_raw),
            "permission": permission, "qualification": qualification,
            "superseded_by": superseded_by,
        })
        target = self.root / "status" / (case + ".json")
        temp = target.parent / ("pending-" + secrets.token_hex(16))
        write_new(temp, status.model_dump_json(by_alias=True).encode())
        os.replace(temp, target)
        sync_dir(target.parent)


class ArtifactViewService:
    """Reload only the small private artifact; latch denial, never reopen originals."""

    def __init__(self, store: ArtifactStore, case: str) -> None:
        self.store, self.case = store, case
        self._closed = False
        self._lock = threading.Lock()
        store.load(case)

    def get_snapshot(self) -> tuple[bytes, int]:
        """Check permission, qualification and integrity without any original IO."""
        with self._lock:
            if self._closed:
                raise AdapterUnavailable()
            try:
                return self.store.load(self.case), 15_000
            except Exception:
                self._closed = True
                raise AdapterUnavailable() from None

    def close(self) -> None:
        """Stop serving; a new ordinary viewer process may reopen a valid artifact."""
        with self._lock:
            self._closed = True
