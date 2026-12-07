"""Verify two retained capsules with their real, isolated e59 compiler.

The new runtime never claims the old compiler identity. This finite route only
returns source-verified historical compilations; it grants no payment or verdict.
"""

from contextlib import contextmanager
from hashlib import sha256
import importlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import sys
import threading

from .contract import digest

POLICY = "aps-e59-frozen-capsule-history-route/1"
RELEASE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
KNOWN = {
    "6172b816da72d5f0440a5e43f00aeec29e776057234bcffd5f6efff32b37620b": (
        "2ef58c70ee3b8f5363a433e203f009d9e2edc2d91913307a5af324ef7c3c4e0f",
        "10.1103/cbbg-r8ns",
        "aps_laniga_context_overlay",
    ),
    "1b571bcb1c9765e228e19b0f59fe006c34b9cd2ae61ff26c507e8442f74f833f": (
        "0f8a129c79f4fae9080b5a1b9243af6b6bf06fe6d37ad8f5a7e050ae5b18900f",
        "10.1103/cbw7-hg35",
        "aps_relative_pressure_overlay",
    ),
}
PREFIX = "_sclib_aps_history_" + RELEASE
_LOCK = threading.Lock()


def require(ok, reason):
    if not ok:
        raise ValueError("aps_e59_history_" + reason)


def checked(root, path):
    path = Path(path)
    require(
        path.is_relative_to(root)
        and path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_size < 32 * 1024**2,
        "artifact_path",
    )
    return path


def _manifest(root):
    folder = root.parent / "materials-aps-ner-software/releases" / RELEASE
    raw = checked(folder, folder / "manifest.json").read_bytes()
    require(sha256(raw).hexdigest() == RELEASE, "manifest_changed")
    manifest = json.loads(raw)
    require(len(manifest["files"]) == 269, "manifest_scope_changed")
    for name, pin in manifest["files"].items():
        require(not Path(name).is_absolute() and ".." not in Path(name).parts, "manifest_path")
        path = checked(folder / "site", folder / "site" / name)
        require(sha256(path.read_bytes()).hexdigest() == pin, "frozen_file_changed")
    return folder, manifest


class _PinnedModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Load original source bytes, never pyc or the new ingestion namespace."""

    def __init__(self, folder, manifest):
        self.site = folder / "site"
        self.files = manifest["files"]
        self.loaded = {}

    def find_spec(self, fullname, path=None, target=None):
        if fullname != PREFIX and not fullname.startswith(PREFIX + "."):
            return None
        parts = fullname.split(".")[1:]
        relative = "ingestion/ingestion" + ("/" + "/".join(parts) if parts else "")
        package = relative + "/__init__.py"
        name = package if package in self.files else relative + ".py"
        require(name in self.files, "unlisted_history_module")
        filename = checked(self.site, self.site / name)
        return importlib.util.spec_from_file_location(
            fullname,
            filename,
            loader=self,
            submodule_search_locations=[str(filename.parent)] if name == package else None,
        )

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        path = checked(self.site, Path(module.__spec__.origin))
        name = str(path.relative_to(self.site))
        raw = path.read_bytes()
        require(sha256(raw).hexdigest() == self.files[name], "loaded_source_changed")
        self.loaded[name] = self.files[name]
        exec(compile(raw, str(path), "exec"), module.__dict__)


@contextmanager
def _runtime(root):
    require(_LOCK.acquire(blocking=False), "concurrent_history_route")
    finder = None
    try:
        require(not any(n == PREFIX or n.startswith(PREFIX + ".") for n in sys.modules), "namespace_occupied")
        folder, manifest = _manifest(root)
        finder = _PinnedModules(folder, manifest)
        before = {n: m for n, m in sys.modules.items() if n == "ingestion" or n.startswith("ingestion.")}
        search_path = list(sys.path)
        sys.meta_path.insert(0, finder)
        yield finder
        require(sys.path == search_path and all(sys.modules.get(n) is m for n, m in before.items()), "current_runtime_replaced")
        for name, pin in finder.loaded.items():
            require(sha256(checked(finder.site, finder.site / name).read_bytes()).hexdigest() == pin, "history_changed_during_replay")
    finally:
        if finder is not None:
            sys.meta_path.remove(finder)
            for name in tuple(sys.modules):
                if name == PREFIX or name.startswith(PREFIX + "."):
                    del sys.modules[name]
        _LOCK.release()


def verify_packet(root, workdir, path, packet, *, with_evidence=False):
    root, workdir, path = Path(root), Path(workdir), Path(path)
    pin = packet.get("offline_repair")
    require(pin in KNOWN, "unknown_capsule")
    packet_pin, doi, compiler_name = KNOWN[pin]
    require(
        root.resolve(strict=True) == root
        and workdir == root / "ner/campaign"
        and path.is_relative_to(workdir / "papers")
        and path.name == "packet-" + packet_pin + ".json"
        and digest(packet) == packet_pin
        and packet.get("doi") == doi
        and json.loads(checked(root, path).read_bytes()) == packet,
        "fixed_historical_packet_required",
    )
    capsule_path = workdir / "repairs" / pin / "repair.json"
    capsule = json.loads(checked(root, capsule_path).read_bytes())
    require(digest(capsule) == pin, "capsule_changed")
    with _runtime(root) as runtime:
        base = PREFIX + ".materials_ner."
        compiler = importlib.import_module(base + compiler_name)
        repair = importlib.import_module(base + "aps_candidate_repair")
        require(capsule["compiler"] == compiler.compiler_identity(), "actual_historical_compiler_changed")
        found = repair.verify_packet(root, workdir, path, packet)
        # Cross the namespace boundary only as retained paths and JSON data.
        result = {i: (Path(p), json.loads(json.dumps(c))) for i, (p, c) in found.items()}
        evidence = dict(
            schema=POLICY,
            historical_release=RELEASE,
            packet_sha256=packet_pin,
            capsule_sha256=pin,
            actual_compiler=compiler.compiler_identity(),
            loaded_original_modules=dict(sorted(runtime.loaded.items())),
            windows={str(i): dict(path=str(p.relative_to(root)), compilation_sha256=digest(c)) for i, (p, c) in result.items()},
            current_compiler_relabelled=False,
            historical_capsule_rewritten=False,
            provider_calls=0,
            new_source_verdict=None,
        )
    return (result, evidence) if with_evidence else result
