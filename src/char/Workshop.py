"""A bundled catalog with an optional verified overlay from the XJTU mirror."""
import hashlib
import json
import re
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

from ok.util.config import Config
from src.char.CustomCharLoader import _atomic_write_text, get_english_char_name, inspect_team_archive
from src.char.TeamDetails import read_details

BUNDLE = Path(__file__).resolve().parents[2] / "workshop_bundle"
BASE_URL = "https://s2a.godraymond.com/workshop"
REPOSITORY = "GodRaymond233/ok-ww-char-code"
_refresh_lock = threading.Lock()


class _MirrorOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _read(path, limit=4_000_000):
    with build_opener(_MirrorOnly()).open(BASE_URL + "/" + quote(path, safe="/"), timeout=10) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Workshop download is too large")
    return data


def _cache():
    return Path(Config.config_folder) / "workshop_cache"


@lru_cache(maxsize=1)
def _samples():
    path = BUNDLE / "samples.json"
    return json.loads(path.read_text(encoding="utf-8"))["samples"] if path.is_file() else {}


def _entries(index):
    if not isinstance(index, dict) or index.get("repository") != REPOSITORY:
        raise ValueError("Unexpected workshop source")
    result = []
    for team in index["teams"]:
        for original in team["codes"]:
            code = dict(original)
            filename = code["filename"]
            if (not isinstance(filename, str) or re.search(r'[/\\:\x00]', filename)
                    or not filename.endswith(".zip") or not re.fullmatch("[0-9a-f]{64}", code["sha256"])):
                raise ValueError("Invalid workshop archive")
            code["team"] = team["team"]
            code["members"] = team["members"]
            if (not isinstance(code["members"], list) or len(code["members"]) != 3
                    or not all(isinstance(n, str) and n for n in code["members"])
                    or len(set(code["members"])) != 3 or not isinstance(code.get("timestamp", 0), int)
                    or any(not isinstance(code.get(k), str) for k in ("name", "author", "version", "description"))):
                raise ValueError("Invalid workshop members")
            code["downloadUrl"] = code["rawUrl"] = BASE_URL + "/codes/" + quote(filename)
            if not code.get("details") and code["sha256"] in _samples():
                code["details"] = _samples()[code["sha256"]]
                code["sample"] = True
            result.append(code)
    if (not result or len(index["teams"]) != index["totalTeams"] or len(result) != index["totalCodes"]
            or len({c["filename"] for c in result}) != len(result)):
        raise ValueError("Incomplete workshop index")
    return result


def fetch_all_workshop_teams(index_path=None):
    path = index_path if index_path is not None else BUNDLE / "teams.json"
    raw = path.read_text(encoding="utf-8")
    codes = _entries(json.loads(raw))
    bundled = {c["filename"]: c["sha256"] for c in codes}
    cached = _cache() / "index.json"
    if cached.is_file():
        try:
            overlay = json.loads(cached.read_text(encoding="utf-8"))
            if overlay["base"] == hashlib.sha256(raw.encode()).hexdigest():
                online = _entries(overlay["index"])
                if all(bundled.get(c["filename"]) == c["sha256"] or archive_for(c) for c in online):
                    codes = online
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            pass
    for code in codes:
        code["cached"] = bundled.get(code["filename"]) != code["sha256"]
    return sorted(codes, key=lambda c: int(c.get("timestamp") or 0), reverse=True)


def _verified(path, digest):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest


def local_code_states():
    from src.char.CustomCharLoader import (list_custom_teams, read_team_import_code,
                                          read_team_manifest, team_code_state, TEAM_CODE_MODE_IMPORT)
    from src.char.TeamVariants import script_digest
    states = {}
    for team in list_custom_teams():
        try:
            manifest = read_team_manifest(team)
            if not manifest.get("workshop_sha256"):
                continue
            digest = script_digest({name: read_team_import_code(team, name) for name in team})
            key = frozenset(get_english_char_name(name) for name in team)
            states[key] = (manifest, digest != manifest.get("script_sha256"),
                           team_code_state(team) == TEAM_CODE_MODE_IMPORT)
        except (ValueError, OSError):
            continue
    return states


def entry_state(code, states):
    current = states.get(frozenset(code.get("members", ())))
    if not current:
        return None
    manifest, edited, selected = current
    if code["sha256"] == manifest["workshop_sha256"]:
        return "Locally edited" if edited else ("Selected" if selected else "Imported")
    if code.get("filename") == manifest.get("workshop_filename") and code.get("filename"):
        return "Update available"
    if all(code.get(k) == manifest.get(k) for k in ("name", "author")):
        def version(value):
            return tuple(int(i) for i in re.findall(r"\d+", value))
        if version(code["version"]) > version(manifest["version"]):
            return "Update available"
    return None


def archive_for(code):
    digest = code.get("sha256", "")
    if not re.fullmatch("[0-9a-f]{64}", digest):
        return None
    bundled = BUNDLE / "codes" / Path(code["filename"]).name
    if _verified(bundled, digest):
        return bundled
    cached = _cache() / (digest + ".zip")
    return cached if _verified(cached, digest) else None


def inspect_entry(archive, code):
    if not _verified(archive, code["sha256"]):
        raise ValueError("Workshop checksum mismatch")
    info = inspect_team_archive(archive)
    if {get_english_char_name(name) for name in info["team"]} != set(code["members"]):
        raise ValueError("Workshop team mismatch")
    manifest = info["manifest"]
    details = read_details(manifest, info["team"]) or read_details(code, info["team"])
    if details:
        manifest["details"] = details
    manifest["workshop_sha256"] = code["sha256"]
    manifest["workshop_filename"] = code["filename"]
    from src.char.TeamVariants import script_digest
    manifest["script_sha256"] = script_digest(info["codes"])
    return info


def download_workshop_archive(code):
    archive = archive_for(code)
    if archive is None:
        raise ValueError("Workshop archive is missing or damaged. Refresh the workshop.")
    return inspect_entry(archive, code)


def refresh_workshop():
    # Publish the index only after *every* referenced package is usable. No script
    # is imported while updating. Previously verified snapshots stay available.
    with _refresh_lock:
        health = json.loads(_read("health.json", 64_000))
        index = json.loads(_read("teams.json"))
        codes = _entries(index)
        if (health.get("repository") != REPOSITORY or health.get("status") != "ok"
                or any(index[k] != health[k] for k in ("totalCodes", "totalTeams"))):
            raise ValueError("Workshop snapshot is incomplete")
        previous = fetch_all_workshop_teams()
        if max(c["timestamp"] for c in codes) < max(c["timestamp"] for c in previous):
            raise ValueError("Workshop mirror is older than the local catalog")
        root = _cache()
        root.mkdir(parents=True, exist_ok=True)
        for code in codes:
            archive = archive_for(code)
            if archive:
                inspect_entry(archive, code)
                continue
            data = _read("codes/" + code["filename"], 6_000_000)
            if hashlib.sha256(data).hexdigest() != code["sha256"]:
                raise ValueError("Workshop checksum mismatch")
            target = root / (code["sha256"] + ".zip")
            tmp = target.with_suffix(".part")
            try:
                tmp.write_bytes(data)
                inspect_entry(tmp, code)
                tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
        if json.loads(_read("health.json", 64_000)) != health:
            raise ValueError("Workshop changed during download. Try again.")
        raw = (BUNDLE / "teams.json").read_text(encoding="utf-8")
        snapshot = dict(base=hashlib.sha256(raw.encode()).hexdigest(), index=index, commit=health["commit"])
        _atomic_write_text(root / "index.json", json.dumps(snapshot, ensure_ascii=False))
        return len(codes)
