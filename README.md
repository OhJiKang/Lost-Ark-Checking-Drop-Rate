# Drop Rate Finder

`find_item_drop_rates.py` traces a Lost Ark item through local `EFTable_*.db` SQLite tables and prints its acquisition methods and drop rates.

## Files

- `find_item_drop_rates.py`
- `.env`
- `.env.example`

## Quick Start

```powershell
cd D:/Mangot5/LOSTARK/EFGame/data2.lpk.files/EFGame_Extra/ClientData/TableData/drop-rate-finder
C:/Users/ADMIN/.local/bin/python3.14.exe find_item_drop_rates.py
```

By default, the script reads `.env` from this folder. If you are setting up a fresh checkout, copy `.env.example` to `.env` and adjust `TABLE_DATA_DIR`.

## Environment Configuration

Example `.env`:

```env
URL=https://lostarkcodex.com/us/item/65200505
ITEM_ID=65200505
# NO_UNION=false

TABLE_DATA_DIR=D:/Mangot5/LOSTARK/EFGame/data2.lpk.files/EFGame_Extra/ClientData/TableData

ITEM_DB=EFTable_Item.db
ITEM_UNION_DB=EFTable_ItemUnion.db
ITEM_DICTIONARY_ACQUISITION_DB=EFTable_ItemDictionaryAcquisition.db
GAME_MSG_DB=EFTable_GameMsg.db
DROP_ENTITY_DB=EFTable_DropEntity.db
DROP_BASE_DB=EFTable_DropBase.db
STAGE_PER_REWARD_DB=EFTable_StagePerReward.db
ZONE_EPIC_GATE_DB=EFTable_ZoneEpicGate.db
MOD_MAIN_DB=EFTable_ModMain.db
CONTENTS_REWARD_DISPLAY_DB=EFTable_ContentsRewardDisplay.db
CONTENTS_REQUIREMENT_DB=EFTable_ContentsRequirement.db
```

Usually you only need to change `URL` and `ITEM_ID`.

## CLI Examples

Run by item id:

```powershell
C:/Users/ADMIN/.local/bin/python3.14.exe find_item_drop_rates.py --item-id 66150010
```

Run by LostArkCodex URL:

```powershell
C:/Users/ADMIN/.local/bin/python3.14.exe find_item_drop_rates.py --url https://lostarkcodex.com/us/item/66150010/
```

Disable `ItemUnion` expansion:

```powershell
C:/Users/ADMIN/.local/bin/python3.14.exe find_item_drop_rates.py --item-id 65200505 --no-union
```

Use a different environment file:

```powershell
$env:DROP_RATE_ENV="D:/path/to/other.env"
C:/Users/ADMIN/.local/bin/python3.14.exe find_item_drop_rates.py
```

## Behavior Notes

- Output is printed to the console.
- `pandas` is optional. If installed, it is used for nicer table formatting.
- Generic relic engraving wrapper items, such as `201292`, have special generic-pool handling.
- For Cube engraving rewards, the client tables may list Legendary/Relic engraving entries without exposing the true internal roll split. In that case, the script prints `Unknown` instead of inventing a probability.

## Optional Pandas Install

Install `pandas` into the same Python runtime used to run the script:

```powershell
C:/Users/ADMIN/.local/bin/python3.14.exe -m pip install pandas
```
