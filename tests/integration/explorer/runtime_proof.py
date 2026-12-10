"""CI-only qualification of the actual clean built runtime fingerprint."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from signalforge.explorer.authority import clean_revision  # noqa: E402
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.runtime_identity import (  # noqa: E402
    fingerprint_runtime,
    output_fingerprint,
    stage_output,
)


def main() -> None:
    """Exercise the real dependency/build pin and isolated software stage."""
    revision = clean_revision(ROOT)
    with TemporaryDirectory(prefix="sf335-runtime-proof-") as tmp:
        stage_root = Path(tmp)
        excluded = (stage_root,)
        fingerprint, node, source, output = fingerprint_runtime(ROOT, revision, excluded)
        assert len(fingerprint) == 64 and node.is_file() and source.is_file()
        staged = stage_output(source.parents[1], stage_root / "output", output, lambda: None)
        assert output_fingerprint(staged.parents[1]) == output
        staged.write_bytes(b"substituted software")
        assert output_fingerprint(staged.parents[1]) != output
        staged.unlink()
        staged.symlink_to(source)
        try:
            output_fingerprint(staged.parents[1])
        except AdapterUnavailable:
            pass
        else:
            raise AssertionError("Aliased entry was accepted")
    print("SF335_SYNTHETIC_RUNTIME_IDENTITY_PASS")


if __name__ == "__main__":
    main()
