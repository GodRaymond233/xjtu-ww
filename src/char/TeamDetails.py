"""Optional v1 rotation samples, in party order (independent of the sorted team key)."""
from src.char.CustomCharLoader import get_english_char_name

SCENE_FARM = "farm4c"
SCENES = {"tower": "Tower", "matrix": "Matrix", "wastes": "Wastes", SCENE_FARM: "4C farming", "general": "General"}
FORMS = {"spectro": "Spectro", "aero": "Aero", "havoc": "Havoc", "electro": "Electro"}


def rover_form_element(form):
    from src.char.BaseChar import Elements
    return {"spectro": Elements.SPECTRO, "aero": Elements.WIND,
            "havoc": Elements.HAVOC, "electro": Elements.ELECTRIC}.get(form)


def read_details(manifest, team=None):
    data = manifest.get("details")
    if not isinstance(data, dict) or data.get("version", 1) != 1:
        return None
    scenes, members = data.get("scenes"), data.get("members")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(s, str) and s in SCENES for s in scenes):
        return None
    if not isinstance(members, list) or len(members) != 3 or not all(isinstance(m, dict) for m in members):
        return None
    names = [m.get("char") for m in members]
    if not all(isinstance(n, str) and n for n in names) or len(set(names)) != 3:
        return None
    if team and set(team) != set(names):
        return None
    if not isinstance(data.get("any_slot", False), bool):
        return None
    for member in members:
        if member["char"] == "Rover" and member.get("form") not in tuple(FORMS):
            return None
        if member.get("weapon") not in ("signature", "other", "any"):
            return None
        if not isinstance(member.get("weapon_name", ""), str):
            return None
        for key, low, high in (("chain", 0, 6), ("refine", 1, 5), ("er", 1, 500)):
            value = member.get(key)
            if value is None and key != "chain":
                continue
            if type(value) is not int or not low <= value <= high:
                return None
    return {**data, "any_slot": data.get("any_slot", False)}


def format_sample(details, tr):
    if not details:
        return tr("Unspecified")
    scenes = " · ".join(tr(SCENES[s]) for s in details["scenes"])
    lines = [scenes + (" · " + tr("Any slot") if details["any_slot"] else "")]
    for slot, member in enumerate(details["members"], 1):
        name = tr(get_english_char_name(member["char"]))
        if member["char"] == "Rover":
            name += f' ({tr(FORMS[member["form"]])})'
        weapon = {"signature": tr("Signature"), "any": tr("Any weapon"),
                  "other": member.get("weapon_name") or tr("Other")}[member["weapon"]]
        rank = f' R{member["refine"]}' if member.get("refine") else ""
        er = f' · {tr("Energy Regen")} {member["er"]}%' if member.get("er") else ""
        prefix = "" if details["any_slot"] else f"{slot}. "
        lines.append(f'{prefix}{name} · S{member["chain"]} · {weapon}{rank}{er}')
    return "\n".join(lines)
