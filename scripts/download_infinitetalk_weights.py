#!/usr/bin/env python3
"""Resolve immutable model revisions or download them (only with --yes).

Run with the explicit InfiniteTalk environment interpreter:
  engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py --resolve-only
  engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py --yes

The download uses Hugging Face's resumable cache. It writes revisions, sizes,
local SHA-256, and any trusted LFS SHA-256 returned by the Hub to
<weights-dir>/download-receipt.json. Local hashes alone are not a publisher
signature. Nothing is downloaded without --yes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads(
    (ROOT / "studio_ai_lab" / "infinitetalk_manifest.json").read_text()
)


def _info(api: Any, repo_id: str, revision: str | None) -> Any:
    return api.model_info(repo_id=repo_id, revision=revision, files_metadata=True)


def _resolved(info: Any) -> str:
    sha = getattr(info, "sha", None)
    if not isinstance(sha, str) or len(sha) != 40:
        raise RuntimeError(f"Hub did not return an immutable commit for {info.id}")
    return sha


def _files(info: Any) -> dict[str, dict[str, Any]]:
    result = {}
    for sibling in getattr(info, "siblings", []):
        lfs = getattr(sibling, "lfs", None)
        trusted = getattr(lfs, "oid", None) if lfs else None
        if trusted and not str(trusted).startswith("sha256:"):
            trusted = None
        result[sibling.rfilename] = {
            "size_bytes": getattr(sibling, "size", None),
            "source_lfs_sha256": str(trusted).removeprefix("sha256:")
            if trusted
            else None,
        }
    return result


def _requests(include_quant: bool) -> list[dict[str, Any]]:
    entries = [w for w in MANIFEST["weights"] if include_quant or not w.get("optional")]
    requests: dict[tuple[str, str | None], dict[str, Any]] = {}
    for entry in entries:
        key = (entry["hf_repo"], entry.get("revision"))
        request = requests.setdefault(
            key,
            {"repo_id": key[0], "requested_ref": key[1], "components": [], "files": set()},
        )
        request["components"].append(entry["id"])
        if entry["download"]["patterns"] is None:
            request["download_all"] = True
        else:
            request["files"].update(entry["download"]["patterns"])
        request["files"].update(item["filename"] for item in entry["download"]["extra"])
    # The wav2vec2 model.safetensors is intentionally overlaid from upstream's
    # refs/pr/1; resolve and track that revision independently.
    for entry in entries:
        for extra in entry["download"]["extra"]:
            key = (entry["hf_repo"], extra["revision"])
            request = requests.setdefault(
                key,
                {
                    "repo_id": key[0],
                    "requested_ref": key[1],
                    "components": [entry["id"] + "-override"],
                    "files": set(),
                },
            )
            request["files"].add(extra["filename"])
    return list(requests.values())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _local_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and ".cache" not in path.parts
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dest",
        type=Path,
        default=Path(
            os.environ.get(
                "INFINITETALK_WEIGHTS_DIR",
                ROOT / "engines" / "infinitetalk" / "weights",
            )
        ),
    )
    parser.add_argument("--include-quant", action="store_true")
    parser.add_argument("--resolve-only", action="store_true", help="query Hub metadata; download nothing")
    parser.add_argument("--yes", action="store_true", help="authorize model downloads")
    args = parser.parse_args()
    if args.resolve_only and args.yes:
        parser.error("--resolve-only and --yes cannot be used together")
    resolve_only = args.resolve_only or not args.yes
    try:
        from huggingface_hub import HfApi, hf_hub_download, snapshot_download
    except ImportError:
        print("huggingface_hub is not installed in the InfiniteTalk Python environment.", file=sys.stderr)
        return 2
    api = HfApi()
    requests = _requests(args.include_quant)
    receipt: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "local_hash_method": "SHA-256 computed after download",
        "trusted_hash_source": "Hugging Face Hub LFS metadata (when present)",
        "repositories": [],
        "files": [],
    }
    resolved_by_ref: dict[tuple[str, str | None], tuple[str, Any]] = {}
    try:
        for request in requests:
            info = _info(api, request["repo_id"], request["requested_ref"])
            revision = _resolved(info)
            resolved_by_ref[(request["repo_id"], request["requested_ref"])] = (revision, info)
            file_info = _files(info)
            selected = (
                sorted(file_info)
                if request.get("download_all")
                else sorted(request["files"])
            )
            selected_sizes = [
                file_info[name]["size_bytes"]
                for name in selected
                if name in file_info and file_info[name]["size_bytes"] is not None
            ]
            total = sum(selected_sizes) if len(selected_sizes) == len(selected) else None
            print(
                f"{request['repo_id']} ref={request['requested_ref'] or 'default'} "
                f"commit={revision} files={len(selected)} "
                f"bytes={total if total is not None else 'unknown'}"
            )
            for name in selected:
                details = file_info.get(name, {})
                print(
                    f"  {name}: {details.get('size_bytes', 'unknown')} bytes, "
                    f"Hub LFS SHA-256={details.get('source_lfs_sha256') or 'not supplied'}"
                )
            receipt["repositories"].append(
                {
                    "repo_id": request["repo_id"],
                    "requested_ref": request["requested_ref"],
                    "resolved_revision": revision,
                    "components": request["components"],
                    "selected_files": selected,
                    "reported_size_bytes": total,
                    "files": {
                        name: file_info.get(name, {})
                        for name in selected
                    },
                }
            )
            request["hub_files"] = file_info
            request["resolved_revision"] = revision
            request["selected_files"] = selected
    except Exception as exc:
        print(f"Unable to resolve Hub metadata ({type(exc).__name__}); no download started.", file=sys.stderr)
        return 3

    if resolve_only:
        args.dest.mkdir(parents=True, exist_ok=True)
        metadata_path = args.dest / "hub-metadata.json"
        metadata_path.write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Metadata written (no model files downloaded): {metadata_path}")
        print("Metadata only; no model files downloaded.")
        return 0

    try:
        for request in requests:
            revision = request["resolved_revision"]
            info = resolved_by_ref[(request["repo_id"], request["requested_ref"])][1]
            # Requests for a single repo/revision can serve components at
            # distinct paths; preserve the upstream directory layout.
            if request.get("download_all"):
                base_entries = [
                    entry
                    for entry in MANIFEST["weights"]
                    if entry["hf_repo"] == request["repo_id"]
                    and entry.get("revision") == request["requested_ref"]
                    and (args.include_quant or not entry.get("optional"))
                ]
                for entry in base_entries:
                    target = args.dest / entry["local_subdir"]
                    target.mkdir(parents=True, exist_ok=True)
                    snapshot_download(
                        repo_id=request["repo_id"],
                        revision=revision,
                        local_dir=str(target),
                        token=os.environ.get("HF_TOKEN"),
                    )
            else:
                for entry in MANIFEST["weights"]:
                    if entry["id"] not in request["components"]:
                        continue
                    target = args.dest / entry["local_subdir"]
                    target.mkdir(parents=True, exist_ok=True)
                    for filename in request["selected_files"]:
                        hf_hub_download(
                            repo_id=request["repo_id"],
                            filename=filename,
                            revision=revision,
                            local_dir=str(target),
                            token=os.environ.get("HF_TOKEN"),
                        )
            # Fetch a PR-only override into the wav2vec2 local folder.
            for entry in MANIFEST["weights"]:
                for extra in entry["download"]["extra"]:
                    if (
                        entry["hf_repo"] == request["repo_id"]
                        and extra["revision"] == request["requested_ref"]
                        and (args.include_quant or not entry.get("optional"))
                    ):
                        target = args.dest / entry["local_subdir"]
                        target.mkdir(parents=True, exist_ok=True)
                        hf_hub_download(
                            repo_id=request["repo_id"],
                            filename=extra["filename"],
                            revision=revision,
                            local_dir=str(target),
                            token=os.environ.get("HF_TOKEN"),
                        )

        entries = [
            entry
            for entry in MANIFEST["weights"]
            if args.include_quant or not entry.get("optional")
        ]
        roots = {
            (entry["hf_repo"], entry["local_subdir"])
            for entry in entries
        }
        for repo_id, subdir in sorted(roots):
            local_root = args.dest / subdir
            if not local_root.exists():
                continue
            for path in _local_files(local_root):
                relative = path.relative_to(local_root).as_posix()
                candidates = [
                    entry
                    for entry in entries
                    if entry["hf_repo"] == repo_id
                    and entry["local_subdir"] == subdir
                    and (
                        entry["download"]["patterns"] is None
                        or relative in entry["download"]["patterns"]
                        or relative in entry["required_files"]
                    )
                ]
                if not candidates:
                    continue
                override = next(
                    (
                        extra["revision"]
                        for entry in candidates
                        for extra in entry["download"]["extra"]
                        if extra["filename"] == relative
                    ),
                    None,
                )
                requested_ref = (
                    override if override is not None else candidates[0].get("revision")
                )
                repo_request = next(
                    req for req in requests
                    if req["repo_id"] == repo_id
                    and req["requested_ref"] == requested_ref
                    and relative in req["hub_files"]
                    and (req.get("download_all") or relative in req["files"])
                )
                source = repo_request["hub_files"].get(relative, {})
                local_hash = _sha256(path)
                trusted_hash = source.get("source_lfs_sha256")
                receipt["files"].append(
                    {
                        "components": [entry["id"] for entry in candidates],
                        "path": str(path),
                        "size_bytes": path.stat().st_size,
                        "local_sha256": local_hash,
                        "source_lfs_sha256": trusted_hash,
                        "source_hash_verified": (
                            local_hash == trusted_hash if trusted_hash else None
                        ),
                        "repo_id": repo_request["repo_id"],
                        "requested_ref": repo_request["requested_ref"],
                        "resolved_revision": repo_request["resolved_revision"],
                    }
                )
        args.dest.mkdir(parents=True, exist_ok=True)
        receipt_path = args.dest / "download-receipt.json"
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(f"Receipt written: {receipt_path}")
    except Exception as exc:
        print(f"Download or receipt failed ({type(exc).__name__}); rerun to resume.", file=sys.stderr)
        return 4
    print("Download complete. Verify required files with the unified preflight.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
