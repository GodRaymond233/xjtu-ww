"""Versioned team snapshots. The existing live directory remains the runtime contract."""
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

from ok.util.config import Config
from src.char.CustomCharLoader import (
    TEAM_CODE_MODE_IMPORT, TEAM_CODE_STATE_NONE, TEAM_MANIFEST_FILE, _team_code_transaction,
    drifted_team_members, get_custom_team_folder, get_team_key, import_custom_team, normalize_team,
    read_team_import_code, read_team_manifest, team_code_state,
)

VARIANT_FOLDER = "custom_team_variants"


def get_variant_root(team):
    return Path(Config.config_folder) / VARIANT_FOLDER / get_team_key(team)


def script_digest(codes):
    digest = hashlib.sha256()
    for name, source in sorted(codes.items()):
        digest.update(name.encode() + b"\0" + source.replace("\r\n", "\n").encode() + b"\0")
    return digest.hexdigest()


def _identity(info):
    # Two authors can publish the same scripts with different slot or build instructions.
    manifest = {k: v for k, v in info["manifest"].items() if k not in ("code_mode", "builtin_sha256")}
    data = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(script_digest(info["codes"]).encode() + data).hexdigest()


def _live_info(team):
    if team_code_state(team) == TEAM_CODE_STATE_NONE:
        return None
    return dict(team=team, manifest=read_team_manifest(team),
                codes={name: read_team_import_code(team, name) for name in team})


def active_variant_id(team):
    info = _live_info(normalize_team(team))
    return _identity(info) if info else None


def _stored_info(team, variant_id):
    if not re.fullmatch(r"[0-9a-f]{64}", variant_id):
        raise ValueError("Invalid rotation ID")
    folder = get_variant_root(team) / variant_id
    manifest = json.loads((folder / TEAM_MANIFEST_FILE).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Stored rotation has no manifest")
    info = dict(team=team, manifest=manifest, codes={
        name: (folder / f"{name}.py").read_text(encoding="utf-8") for name in team
    })
    if _identity(info) != variant_id:
        raise ValueError("Stored rotation has changed")
    return info


def _current_files(team):
    return dict(team=team, manifest=read_team_manifest(team), codes={
        name: (get_custom_team_folder(team) / f"{name}.py").read_text(encoding="utf-8") for name in team
    })


def rotation_info(team, folder=None):
    if folder:
        path = Path(folder).resolve()
        if path.parent != get_variant_root(team).resolve():
            raise ValueError("Rotation folder does not belong to this team")
        info = _stored_info(team, path.name)
    else:
        if team_code_state(team) != TEAM_CODE_MODE_IMPORT:
            raise ValueError("Incomplete imported rotation")
        info = _current_files(team)
    manifest = info["manifest"]
    return _identity(info), " · ".join(str(manifest.get(k) or "") for k in ("name", "author", "version")).strip(" ·")


@_team_code_transaction
def list_variants(team):
    team = normalize_team(team)
    active = _live_info(team)
    entries = []
    current = _identity(active) if active else None
    if active:
        entries.append((current, active["manifest"]))
    root = get_variant_root(team)
    if root.is_dir():
        for folder in sorted(root.iterdir()):
            if folder.name == current or not re.fullmatch(r"[0-9a-f]{64}", folder.name):
                continue
            try:
                entries.append((folder.name, _stored_info(team, folder.name)["manifest"]))
            except (ValueError, OSError, TypeError):
                continue
    return entries


def _store(info):
    team = normalize_team(info["team"])
    root = get_variant_root(team)
    variant_id = _identity(info)
    target = root / variant_id
    if target.is_dir():
        _stored_info(team, variant_id)
        return variant_id, False
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".staging-") as tmp:
        folder = Path(tmp) / "snapshot"
        folder.mkdir()
        for name in team:
            (folder / f"{name}.py").write_text(info["codes"][name], encoding="utf-8", newline="\n")
        manifest = dict(info["manifest"], code_mode=TEAM_CODE_MODE_IMPORT)
        (folder / TEAM_MANIFEST_FILE).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        folder.rename(target)
    return variant_id, True


@_team_code_transaction
def add_variant_from_archive(info):
    return _store(info)


@_team_code_transaction
def pin_rotation(team, variant_id, live):
    """Freeze the plan's scripts so edits during a run apply only to the next plan."""
    team = normalize_team(team)
    if live:
        info = _current_files(team)
        if _identity(info) != variant_id or team_code_state(team) != TEAM_CODE_MODE_IMPORT:
            raise ValueError("Selected rotation changed. Refresh the plan.")
        _store(info)
    else:
        _stored_info(team, variant_id)
    return str((get_variant_root(team) / variant_id).resolve())


@_team_code_transaction
def stash_current(team):
    team = normalize_team(team)
    live = _live_info(team)
    folder = get_custom_team_folder(team)
    if live:
        _store(live)
    if folder.is_dir() and (not live or drifted_team_members(team)):
        manifest = read_team_manifest(team)
        codes = {name: (folder / f"{name}.py").read_text(encoding="utf-8") for name in team}
        if any(hashlib.sha256(code.encode()).hexdigest() != manifest.get("builtin_sha256", {}).get(name)
               for name, code in codes.items()):
            _store(dict(team=team, codes=codes, manifest=manifest))


@_team_code_transaction
def activate_variant(team, variant_id):
    team = normalize_team(team)
    info = _stored_info(team, variant_id)
    import_custom_team(info)


@_team_code_transaction
def delete_variant(team, variant_id):
    if variant_id == active_variant_id(team):
        raise ValueError("Switch to another rotation before deleting this one")
    _stored_info(normalize_team(team), variant_id)
    shutil.rmtree(get_variant_root(team) / variant_id)
