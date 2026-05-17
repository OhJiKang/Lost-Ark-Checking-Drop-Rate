#!/usr/bin/env python3
import argparse
import os
import re
import sqlite3
import sys
from collections import defaultdict


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.environ.get("DROP_RATE_ENV") or os.path.join(SCRIPT_DIR, ".env")


def load_env(path=ENV_PATH):
    env = {}
    if not os.path.exists(path):
        return env
    with open(path, "r", encoding="utf-8-sig") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                env[key] = value
    return env


ENV = load_env()


def resolve_config_path(path):
    if not path:
        return ""
    expanded = os.path.expandvars(os.path.expanduser(path))
    if os.path.isabs(expanded):
        return expanded
    return os.path.abspath(os.path.join(SCRIPT_DIR, expanded))


TABLE_DATA_DIR = resolve_config_path(
    ENV.get("TABLE_DATA_DIR") or ENV.get("DATA_DIR") or SCRIPT_DIR
)

DB_ENV_KEYS = {
    "EFTable_Item.db": "ITEM_DB",
    "EFTable_ItemUnion.db": "ITEM_UNION_DB",
    "EFTable_ItemDictionaryAcquisition.db": "ITEM_DICTIONARY_ACQUISITION_DB",
    "EFTable_GameMsg.db": "GAME_MSG_DB",
    "EFTable_DropEntity.db": "DROP_ENTITY_DB",
    "EFTable_DropBase.db": "DROP_BASE_DB",
    "EFTable_StagePerReward.db": "STAGE_PER_REWARD_DB",
    "EFTable_ZoneEpicGate.db": "ZONE_EPIC_GATE_DB",
    "EFTable_ModMain.db": "MOD_MAIN_DB",
    "EFTable_ContentsRewardDisplay.db": "CONTENTS_REWARD_DISPLAY_DB",
    "EFTable_ContentsRequirement.db": "CONTENTS_REQUIREMENT_DB",
}


def db_path(name):
    configured = ENV.get(DB_ENV_KEYS.get(name, ""))
    if configured:
        expanded = os.path.expandvars(os.path.expanduser(configured))
        if os.path.isabs(expanded):
            return expanded
        return os.path.abspath(os.path.join(TABLE_DATA_DIR, expanded))
    return os.path.join(TABLE_DATA_DIR, name)


def table_exists(db_name, table):
    path = db_path(db_name)
    if not os.path.exists(path):
        return False
    with sqlite3.connect(path) as con:
        row = con.execute(
            "select 1 from sqlite_master where type='table' and name=?", (table,)
        ).fetchone()
    return row is not None


def rows(db_name, table, query, params=()):
    path = db_path(db_name)
    if not os.path.exists(path):
        return []
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(query, params).fetchall()]
    finally:
        con.close()


def table_columns(db_name, table):
    path = db_path(db_name)
    if not os.path.exists(path):
        return []
    with sqlite3.connect(path) as con:
        return [row[1] for row in con.execute(f"pragma table_info({table})")]


class TextResolver:
    def __init__(self):
        self.cache = {}
        self.available = table_exists("EFTable_GameMsg.db", "GameMsg")

    def resolve(self, key):
        if not key:
            return ""
        if key in self.cache:
            return self.cache[key]
        if not self.available:
            self.cache[key] = key
            return key
        result = rows(
            "EFTable_GameMsg.db",
            "GameMsg",
            "select MSG from GameMsg where KEY=? limit 1",
            (key,),
        )
        self.cache[key] = result[0]["MSG"] if result else key
        return self.cache[key]


def parse_item_id(item_id, url):
    if item_id:
        return int(item_id)
    if url:
        match = re.search(r"/item/(\d+)/?", url)
        if match:
            return int(match.group(1))
    raise SystemExit("Provide --item-id 66150010 or --url https://lostarkcodex.com/us/item/66150010/")


def env_bool(value, default=False):
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def get_item(item_id):
    result = rows(
        "EFTable_Item.db",
        "Item",
        """
        select PrimaryKey, SecondaryKey, Name, Desc, Category, Grade, Stack,
               BuyPrice, SellPrice, ClassifyType, ClassifyIndex, ClassifyType2,
               ClassifyIndex2, SourceRow, Milestone
        from Item
        where PrimaryKey=?
        """,
        (item_id,),
    )
    return result[0] if result else None


def get_union_item_ids(item_id):
    ids = {item_id}
    if not table_exists("EFTable_ItemUnion.db", "ItemUnion"):
        return sorted(ids)
    union_rows = rows(
        "EFTable_ItemUnion.db",
        "ItemUnion",
        "select * from ItemUnion where PrimaryKey=?",
        (item_id,),
    )
    for row in union_rows:
        for key, value in row.items():
            if key.startswith("AltItemId") and isinstance(value, int) and value:
                ids.add(value)
    return sorted(ids)


def get_acquisitions(item_id, resolver):
    result = rows(
        "EFTable_ItemDictionaryAcquisition.db",
        "ItemDictionaryAcquisition",
        "select * from ItemDictionaryAcquisition where PrimaryKey=? order by SecondaryKey",
        (item_id,),
    )
    for row in result:
        row["ResolvedAcquisition"] = " / ".join(
            text
            for text in [
                resolver.resolve(row.get("AcquisitionString1")),
                resolver.resolve(row.get("AcquisitionString2")),
                resolver.resolve(row.get("AcquisitionString3")),
            ]
            if text
        )
    return result


def find_drop_entities(item_ids):
    cols = table_columns("EFTable_DropEntity.db", "DropEntity")
    id_cols = [
        col for col in cols
        if col == "NormalId" or (col.endswith("Id") and not col.endswith("MoneyType"))
    ]
    if not id_cols:
        return []

    params = []
    clauses = []
    placeholders = ",".join("?" for _ in item_ids)
    for col in id_cols:
        clauses.append(f"[{col}] in ({placeholders})")
        params.extend(item_ids)

    result = rows(
        "EFTable_DropEntity.db",
        "DropEntity",
        "select * from DropEntity where " + " or ".join(clauses) + " order by PrimaryKey, SecondaryKey",
        params,
    )

    for row in result:
        row["MatchedColumns"] = [
            col for col in id_cols if row.get(col) in item_ids
        ]
    return result


def find_drop_bases(entity_ids):
    if not entity_ids:
        return []
    placeholders = ",".join("?" for _ in entity_ids)
    return rows(
        "EFTable_DropBase.db",
        "DropBase",
        f"""
        select * from DropBase
        where EntityIndex in ({placeholders})
        order by PrimaryKey, SecondaryKey
        """,
        entity_ids,
    )


def find_stage_rewards(drop_indexes):
    if not drop_indexes:
        return []
    cols = [
        "RewardDropIndex",
        "UnlimitRewardDropIndex",
        "PaidRewardDropIndex",
        "FirstClearRewardDropIndex",
        "SpecialNewbieDropIndex",
    ]
    existing = set(table_columns("EFTable_StagePerReward.db", "StagePerReward"))
    cols = [col for col in cols if col in existing]
    placeholders = ",".join("?" for _ in drop_indexes)
    params = []
    clauses = []
    for col in cols:
        clauses.append(f"[{col}] in ({placeholders})")
        params.extend(drop_indexes)
    result = rows(
        "EFTable_StagePerReward.db",
        "StagePerReward",
        "select * from StagePerReward where " + " or ".join(clauses) + " order by PrimaryKey, SecondaryKey",
        params,
    )
    for row in result:
        row["MatchedDropColumns"] = [col for col in cols if row.get(col) in drop_indexes]
    return result


def find_zone_epic_gates(stage_ids):
    if not stage_ids:
        return []
    placeholders = ",".join("?" for _ in stage_ids)
    return rows(
        "EFTable_ZoneEpicGate.db",
        "ZoneEpicGate",
        f"""
        select * from ZoneEpicGate
        where StagePerRewardId in ({placeholders})
        order by PrimaryKey, SecondaryKey
        """,
        stage_ids,
    )


def find_modmain_rewards(drop_indexes):
    if not drop_indexes or not table_exists("EFTable_ModMain.db", "ModMain"):
        return []
    placeholders = ",".join("?" for _ in drop_indexes)
    return rows(
        "EFTable_ModMain.db",
        "ModMain",
        f"""
        select * from ModMain
        where Reward_Iteminfo in ({placeholders})
        order by PrimaryKey, SecondaryKey
        """,
        drop_indexes,
    )


def find_reward_display_content(item_ids, resolver):
    if not item_ids:
        return []
    placeholders = ",".join("?" for _ in item_ids)
    display_rows = rows(
        "EFTable_ContentsRewardDisplay.db",
        "ContentsRewardDisplay",
        f"""
        select distinct PrimaryKey from ContentsRewardDisplay
        where RewardItemId in ({placeholders})
        """,
        item_ids,
    )
    display_ids = sorted({row["PrimaryKey"] for row in display_rows})
    if not display_ids or not table_exists("EFTable_ContentsRequirement.db", "ContentsRequirement"):
        return []
    placeholders = ",".join("?" for _ in display_ids)
    req_rows = rows(
        "EFTable_ContentsRequirement.db",
        "ContentsRequirement",
        f"""
        select PrimaryKey, Name, CustomZoneName, ContentsRewardDisplayId, MainCategory,
               OptimalItemLevelMin, SourceRow
        from ContentsRequirement
        where ContentsRewardDisplayId in ({placeholders})
        order by PrimaryKey
        """,
        display_ids,
    )
    result = []
    for row in req_rows:
        if row.get("MainCategory") not in {5, 12}:
            continue
        name = resolver.resolve(row.get("Name"))
        zone = resolver.resolve(row.get("CustomZoneName"))
        label = content_from_requirement(row["PrimaryKey"], name, zone)
        if label:
            result.append({
                "Content / Method": label,
                "Rate": "Unknown (reward preview)",
            })
    return result


def content_from_requirement(primary_key, name, zone):
    known = {
        3750100: "Kazeros Raid - Overture Normal",
        3750101: "Kazeros Raid - Overture Hard",
        3750200: "Kazeros Raid - Overture Normal",
        3750201: "Kazeros Raid - Overture Hard",
        3751100: "Kazeros Raid - Act 1 Normal",
        3751101: "Kazeros Raid - Act 1 Hard",
        3751200: "Kazeros Raid - Act 1 Normal",
        3751201: "Kazeros Raid - Act 1 Hard",
    }
    if primary_key in known:
        return known[primary_key]
    if name and name.startswith("tip."):
        name = ""
    if zone and zone.startswith("tip."):
        zone = ""
    return " - ".join(part for part in [zone, name] if part)


def build_lookup(items, key):
    lookup = defaultdict(list)
    for item in items:
        lookup[item.get(key)].append(item)
    return lookup


def zone_label(zone, resolver):
    parts = []
    for key in ("EnterUIName", "GroupIdTitle", "GroupIdTitle2", "EnterUIDesc"):
        value = zone.get(key)
        text = resolver.resolve(value)
        if text and text not in parts:
            parts.append(text)
    if not parts:
        parts.append(f"ZoneEpicGate {zone.get('PrimaryKey')}")
    return " - ".join(parts)


def print_report(item_id, include_union):
    resolver = TextResolver()
    item = get_item(item_id)
    if not item:
        raise SystemExit(f"Item {item_id} not found in EFTable_Item.db")

    if is_generic_relic_engraving_item(item):
        records = build_generic_relic_engraving_records(resolver)
        print_drop_rate_table(records)
        return

    item_ids = get_union_item_ids(item_id) if include_union else [item_id]
    item_names = {
        current_id: resolver.resolve(get_item(current_id)["Name"]) if get_item(current_id) else str(current_id)
        for current_id in item_ids
    }

    drop_entities = find_drop_entities(item_ids)
    entity_ids = sorted({row["PrimaryKey"] for row in drop_entities})

    drop_bases = find_drop_bases(entity_ids)
    stages = find_stage_rewards(sorted({row["PrimaryKey"] for row in drop_bases}))
    zones = find_zone_epic_gates(sorted({row["PrimaryKey"] for row in stages}))
    modmains = find_modmain_rewards(sorted({row["PrimaryKey"] for row in drop_bases}))
    stages_by_drop = defaultdict(list)
    for stage in stages:
        for col in stage["MatchedDropColumns"]:
            stages_by_drop[stage[col]].append(stage)
    zones_by_stage = build_lookup(zones, "StagePerRewardId")
    modmain_by_drop = build_lookup(modmains, "Reward_Iteminfo")

    records = build_drop_rate_records(drop_bases, stages_by_drop, zones_by_stage, modmain_by_drop, resolver)
    if not any("Rate" in row for row in records):
        records.extend(find_reward_display_content(item_ids, resolver))
    records = dedupe_records(records)
    print_drop_rate_table(records)


def dedupe_records(records):
    seen = set()
    result = []
    for row in records:
        key = tuple(sorted(row.items()))
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def is_generic_relic_engraving_item(item):
    return (
        item.get("PrimaryKey") == 201292
        or (
            item.get("Category") == 32500
            and item.get("Grade") == 5
            and item.get("ClassifyIndex") == 99112010
        )
    )


def get_specific_relic_engraving_ids():
    item_rows = rows(
        "EFTable_Item.db",
        "Item",
        """
        select PrimaryKey from Item
        where Category=32500 and Grade=5 and ClassifyIndex=3115100
        order by PrimaryKey
        """,
    )
    return [row["PrimaryKey"] for row in item_rows]


def build_generic_relic_engraving_records(resolver):
    specific_ids = get_specific_relic_engraving_ids()
    if not specific_ids:
        return []

    drop_entities = find_drop_entities(specific_ids)
    entity_ids = sorted({row["PrimaryKey"] for row in drop_entities})
    drop_bases = find_drop_bases(entity_ids)
    stages = find_stage_rewards(sorted({row["PrimaryKey"] for row in drop_bases}))
    zones = find_zone_epic_gates(sorted({row["PrimaryKey"] for row in stages}))
    stages_by_drop = defaultdict(list)
    for stage in stages:
        for col in stage["MatchedDropColumns"]:
            stages_by_drop[stage[col]].append(stage)
    zones_by_stage = build_lookup(zones, "StagePerRewardId")

    by_method = {}
    pool_size = len(specific_ids)
    for base in drop_bases:
        if base.get("Ratio") >= 100:
            continue
        stage_rows = stages_by_drop.get(base["PrimaryKey"], [None])
        for stage in stage_rows:
            content = content_from_stage(stage, zones_by_stage, resolver) or content_from_base(base)
            if not content:
                continue
            suffix = difficulty_suffix(base, stage)
            method = f"{content} {suffix}".strip()
            if method not in by_method:
                by_method[method] = base["Ratio"]

    sort_order = {
        "Kazeros Raid - Overture Normal": 10,
        "Kazeros Raid - Overture Hard": 20,
        "Kazeros Raid - Overture Solo": 30,
        "Epic Raid - Behemoth": 40,
        "Kazeros Raid - Act 1 Normal": 50,
        "Kazeros Raid - Act 1 Hard": 60,
    }
    records = []
    for method, specific_rate in by_method.items():
        any_relic_rate = min(100.0, specific_rate * pool_size)
        records.append({
            "Content / Method": method,
            "Any Relic Engraving": format_percent(any_relic_rate),
            "Specific Relic Engraving": format_percent(specific_rate),
            "Pool Size": pool_size,
            "_sort": sort_order.get(method, 9999),
        })
    records.sort(key=lambda row: (row["_sort"], row["Content / Method"]))
    for row in records:
        row.pop("_sort", None)
    return records


def clean_content_name(text):
    text = text.replace("\n", " ").strip()
    replacements = {
        "Phantom Legion Commander": "Legion Raid - Brelshaza",
        "Plague Legion Commander": "Legion Raid - Akkan",
        "Darkness Legion Commander": "Legion Raid - Thaemine",
        "Ivory Tower of Chaos": "Abyssal Dungeon - Ivory Tower",
        "Overture: Spiral of the Crimson Midnight Sun": "Kazeros Raid - Overture",
        "Act 1: Earth-Shattering Hellfire": "Kazeros Raid - Act 1",
        "Behemoth, the Storm Commander": "Epic Raid - Behemoth",
    }
    for source, target in replacements.items():
        if source in text:
            return target
    return text.split(" - ")[0] if " - " in text else text


def difficulty_suffix(base, stage):
    classify_index = base.get("ClassifyIndex")
    stage_id = stage.get("PrimaryKey") if stage else None
    gate = stage.get("GateIndex") if stage else None

    known = {
        10007360: "Normal",
        10007361: "Hard",
        10007370: "Normal",
        10007371: "Hard",
        10007391: "Hard",
        10007392: "Normal",
        10007400: "",
    }
    if stage_id in {202121, 216011, 217011, 218011}:
        suffix = "Normal"
    elif stage_id in {202122, 216012, 217012, 218012}:
        suffix = "Hard"
    else:
        suffix = known.get(classify_index, "")

    if stage_id == 216012 and gate in {3, 4}:
        suffix = f"{suffix} G{gate}"
    if stage_id == 217013:
        suffix = "Solo"
    return suffix


def content_from_stage(stage, zones_by_stage, resolver):
    if not stage:
        return ""
    zone_rows = zones_by_stage.get(stage["PrimaryKey"], [])
    for zone in zone_rows:
        label = clean_content_name(zone_label(zone, resolver))
        if label and not label.startswith("ZoneEpicGate"):
            return label
    stage_names = {
        10005: "Epic Raid - Behemoth",
        202121: "Abyssal Dungeon - Ivory Tower",
        202122: "Abyssal Dungeon - Ivory Tower",
        214015: "Legion Raid - Brelshaza",
        214016: "Legion Raid - Brelshaza",
        215011: "Legion Raid - Akkan",
        215012: "Legion Raid - Akkan",
        216011: "Legion Raid - Thaemine",
        216012: "Legion Raid - Thaemine",
        217011: "Kazeros Raid - Overture",
        217012: "Kazeros Raid - Overture",
        217013: "Kazeros Raid - Overture",
        218011: "Kazeros Raid - Act 1",
        218012: "Kazeros Raid - Act 1",
    }
    return stage_names.get(stage["PrimaryKey"], "")


def content_from_base(base):
    classify_names = {
        10007360: "Legion Raid - Brelshaza",
        10007361: "Legion Raid - Brelshaza",
        10007370: "Legion Raid - Akkan",
        10007371: "Legion Raid - Akkan",
        10007380: "Legion Raid - Thaemine",
        10007391: "Kazeros Raid - Overture",
        10007392: "Kazeros Raid - Overture",
        10007400: "Epic Raid - Behemoth",
        10007410: "Kazeros Raid - Act 1",
        10006340: "Abyssal Dungeon - Ivory Tower",
    }
    return classify_names.get(base.get("ClassifyIndex"), "")


def content_from_modmain(modmain, resolver):
    zone_name = resolver.resolve(f"tip.name.zonebase_{modmain.get('PrimaryKey')}")
    stage_name = resolver.resolve(modmain.get("StageLevelName"))
    stage_name = re.sub(r"<[^>]+>", "", stage_name).strip()
    if zone_name and stage_name:
        return f"{zone_name} {stage_name}"
    return zone_name or resolver.resolve(modmain.get("Name"))


def engraving_split_for_drop_group(drop_primary_key):
    group_rows = rows(
        "EFTable_DropBase.db",
        "DropBase",
        "select EntityIndex, Ratio from DropBase where PrimaryKey=?",
        (drop_primary_key,),
    )
    split = {"Legendary Engraving": 0.0, "Relic Engraving": 0.0}
    found = {"Legendary Engraving": False, "Relic Engraving": False}
    for group_row in group_rows:
        entity_rows = rows(
            "EFTable_DropEntity.db",
            "DropEntity",
            "select NormalId from DropEntity where PrimaryKey=?",
            (group_row["EntityIndex"],),
        )
        for entity_row in entity_rows:
            normal_id = entity_row.get("NormalId")
            if not normal_id:
                continue
            item_rows = rows(
                "EFTable_Item.db",
                "Item",
                "select Category, Grade from Item where PrimaryKey=?",
                (normal_id,),
            )
            if not item_rows or item_rows[0].get("Category") != 32500:
                continue
            grade = item_rows[0].get("Grade")
            if grade == 4:
                split["Legendary Engraving"] += group_row.get("Ratio", 0.0)
                found["Legendary Engraving"] = True
            elif grade == 5:
                split["Relic Engraving"] += group_row.get("Ratio", 0.0)
                found["Relic Engraving"] = True
    for key, value in split.items():
        split[key] = min(value, 100.0)
    return split, found


def format_percent(value):
    return f"{value:g}%"


def build_drop_rate_records(drop_bases, stages_by_drop, zones_by_stage, modmain_by_drop, resolver):
    records = []
    seen = set()
    sort_order = {
        "Legion Raid - Brelshaza Normal": 10,
        "Legion Raid - Brelshaza Hard": 20,
        "Legion Raid - Akkan Normal": 30,
        "Legion Raid - Akkan Hard": 40,
        "Abyssal Dungeon - Ivory Tower Normal": 50,
        "Abyssal Dungeon - Ivory Tower Hard": 60,
        "Legion Raid - Thaemine Normal": 70,
        "Legion Raid - Thaemine Hard G3": 80,
        "Legion Raid - Thaemine Hard G4": 90,
        "Kazeros Raid - Overture Normal": 100,
        "Kazeros Raid - Overture Hard": 110,
        "Epic Raid - Behemoth": 120,
        "Kazeros Raid - Act 1 Normal": 130,
        "Kazeros Raid - Act 1 Hard": 140,
    }
    for base in drop_bases:
        modmain_rows = modmain_by_drop.get(base["PrimaryKey"], [])
        if base.get("Ratio") >= 100 and not modmain_rows:
            continue
        stage_rows = stages_by_drop.get(base["PrimaryKey"], [None])
        for stage in stage_rows:
            content = content_from_stage(stage, zones_by_stage, resolver) or content_from_base(base)
            suffix = difficulty_suffix(base, stage)
            methods = [f"{content} {suffix}".strip()] if content else []
            methods.extend(content_from_modmain(modmain, resolver) for modmain in modmain_rows)
        for method in methods:
            if not method:
                continue
            split_data = engraving_split_for_drop_group(base["PrimaryKey"]) if modmain_rows else None
            key = (method, base["Ratio"], tuple(split_data[0].items()) if split_data else None)
            if key in seen:
                continue
            seen.add(key)
            record = {"Content / Method": method, "_sort": sort_order.get(method, 9999)}
            if split_data and (split_data[1]["Legendary Engraving"] or split_data[1]["Relic Engraving"]):
                split, found = split_data
                # Cube tables list reward entries as 100% even for 0-1 engraving outcomes.
                # The true Legendary-vs-Relic roll is not exposed in these client DropBase rows.
                record["Legendary Engraving"] = "Unknown" if found["Legendary Engraving"] else "Not listed"
                record["Relic Engraving"] = "Unknown" if found["Relic Engraving"] else "Not listed"
                record["Client Table Entry"] = "Listed"
            else:
                record["Rate"] = format_percent(base["Ratio"])
            records.append(record)
    records.sort(key=lambda row: (row["_sort"], row["Content / Method"]))
    for row in records:
        row.pop("_sort", None)
    return records


def print_drop_rate_table(records):
    if not records:
        print("No drop rates found.")
        return
    try:
        import pandas as pd

        columns = ["Content / Method"]
        if any("Rate" in row for row in records):
            columns.append("Rate")
        if any("Any Relic Engraving" in row for row in records):
            columns.extend(["Any Relic Engraving", "Specific Relic Engraving", "Pool Size"])
        if any("Legendary Engraving" in row or "Relic Engraving" in row for row in records):
            columns.extend(["Legendary Engraving", "Relic Engraving", "Client Table Entry"])
        df = pd.DataFrame(records, columns=columns).fillna("")
        print(df.to_string(index=False))
    except ImportError:
        headers = ["Content / Method"]
        if any("Rate" in row for row in records):
            headers.append("Rate")
        if any("Any Relic Engraving" in row for row in records):
            headers.extend(["Any Relic Engraving", "Specific Relic Engraving", "Pool Size"])
        if any("Legendary Engraving" in row or "Relic Engraving" in row for row in records):
            headers.extend(["Legendary Engraving", "Relic Engraving", "Client Table Entry"])
        widths = {
            header: max(len(header), *(len(str(row.get(header, ""))) for row in records))
            for header in headers
        }
        print("  ".join(f"{header:<{widths[header]}}" for header in headers))
        print("  ".join("-" * widths[header] for header in headers))
        for row in records:
            print("  ".join(f"{str(row.get(header, '')):<{widths[header]}}" for header in headers))


def main():
    env = ENV
    parser = argparse.ArgumentParser(
        description="Trace Lost Ark item acquisition and drop rates from local EFTable SQLite files."
    )
    parser.add_argument(
        "--item-id",
        type=int,
        help="Item id, for example 66150010. Can also be set as ITEM_ID in .env.",
    )
    parser.add_argument(
        "--url",
        help="LostArkCodex item URL; item id is extracted from /item/<id>/. Can also be set as URL or ITEM_URL in .env.",
    )
    parser.add_argument(
        "--no-union",
        action="store_true",
        default=env_bool(env.get("NO_UNION"), False),
        help="Only search the exact item id, ignoring ItemUnion alternate ids.",
    )
    args = parser.parse_args()

    cli_item_id = "--item-id" in sys.argv
    cli_url = "--url" in sys.argv
    if cli_item_id or cli_url:
        item_id = parse_item_id(args.item_id, args.url)
    else:
        env_item_id = int(env["ITEM_ID"]) if env.get("ITEM_ID") else None
        env_url = env.get("URL") or env.get("ITEM_URL")
        item_id = parse_item_id(env_item_id, env_url)

    print_report(item_id, include_union=not args.no_union)


if __name__ == "__main__":
    main()
