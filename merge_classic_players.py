#!/usr/bin/env python3
"""Merge ICON/HERO players between RDBM22 exported TXT table folders.

This script works only with table TXT exports (no binary DB access).
It reads icon player IDs from source `editplayernames` and copies/updates
related rows from source tables into destination tables while preserving each
file's delimiter, encoding, column names and column order.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

PLAYER_ID_HINTS = (
    "playerid",
    "player_id",
    "personid",
    "fromplayerid",
    "toplayerid",
)

TEAMPLAYERLINKS_MODES = ("copy", "clone-destination")


@dataclass
class TableFile:
    name: str
    path: Path
    delimiter: str
    encoding: str
    newline: str
    headers: list[str]
    rows: list[dict[str, str]]


def detect_encoding(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return "utf-16"
    return "utf-8"


def detect_newline(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text:
        return "\r"
    return "\n"


def detect_delimiter(header_line: str) -> str:
    candidates = ["\t", ",", ";"]
    counts = {d: header_line.count(d) for d in candidates}
    return max(candidates, key=lambda d: counts[d])


def load_table(path: Path) -> TableFile:
    encoding = detect_encoding(path)
    text = path.read_text(encoding=encoding, errors="strict")
    newline = detect_newline(text)
    first_line = text.splitlines()[0] if text.splitlines() else ""
    delimiter = detect_delimiter(first_line)

    with path.open("r", encoding=encoding, newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        headers = reader.fieldnames or []
        rows = [dict(r) for r in reader]

    return TableFile(
        name=path.stem.lower(),
        path=path,
        delimiter=delimiter,
        encoding=encoding,
        newline=newline,
        headers=headers,
        rows=rows,
    )


def write_table(table: TableFile) -> None:
    with table.path.open("w", encoding=table.encoding, newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=table.headers,
            delimiter=table.delimiter,
            lineterminator=table.newline,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(table.rows)


def backup_file(path: Path) -> Path:
    backup_path = path.with_suffix(path.suffix + ".bak")
    shutil.copy2(path, backup_path)
    return backup_path


def find_table_path(folder: Path, table_name: str) -> Path | None:
    target = table_name.lower() + ".txt"
    for p in folder.glob("*.txt"):
        if p.name.lower() == target:
            return p
    return None


def candidate_player_columns(headers: list[str]) -> list[str]:
    cols: list[str] = []
    for h in headers:
        low = h.lower()
        if low in PLAYER_ID_HINTS or "playerid" in low or "personid" in low:
            cols.append(h)
    return cols


def extract_icon_playerids(source_editplayernames: TableFile, id_column: str = "playerid") -> set[str]:
    col = None
    for h in source_editplayernames.headers:
        if h.lower() == id_column.lower():
            col = h
            break
    if not col:
        raise ValueError("No se encontró columna playerid en editplayernames del source")
    return {r[col].strip() for r in source_editplayernames.rows if (r.get(col) or "").strip()}


def row_matches_playerids(row: dict[str, str], cols: Iterable[str], ids: set[str]) -> bool:
    for c in cols:
        value = (row.get(c) or "").strip()
        if value in ids:
            return True
    return False


def make_playerid_index(rows: list[dict[str, str]], player_col: str) -> dict[str, int]:
    idx: dict[str, int] = {}
    for i, r in enumerate(rows):
        pid = (r.get(player_col) or "").strip()
        if pid and pid not in idx:
            idx[pid] = i
    return idx


def clone_teamplayerlink_row(dest_table: TableFile, playerid_col: str, playerid: str, teamid_destino: str) -> dict[str, str] | None:
    teamid_col = next((h for h in dest_table.headers if h.lower() == "teamid"), None)
    if not teamid_col:
        return None
    template = next((r for r in dest_table.rows if (r.get(teamid_col) or "").strip() == teamid_destino), None)
    if not template:
        return None
    cloned = dict(template)
    cloned[playerid_col] = playerid
    return cloned


def process_table(
    source_table: TableFile,
    dest_table: TableFile,
    icon_ids: set[str],
    mode: str,
    teamplayerlinks_mode: str,
    teamid_destino: str | None,
) -> tuple[int, int, set[str], set[str]]:
    matched_cols_src = candidate_player_columns(source_table.headers)
    matched_cols_dest = candidate_player_columns(dest_table.headers)

    if not matched_cols_src or not matched_cols_dest:
        return 0, 0, set(), set()

    src_matches = [r for r in source_table.rows if row_matches_playerids(r, matched_cols_src, icon_ids)]
    if not src_matches:
        return 0, 0, set(), set()

    dest_player_col = matched_cols_dest[0]
    src_player_col = next((c for c in matched_cols_src if c.lower() == "playerid"), matched_cols_src[0])
    dest_idx = make_playerid_index(dest_table.rows, dest_player_col)

    copied, updated = 0, 0
    present, existed = set(), set()
    for src_row in src_matches:
        pid = (src_row.get(src_player_col) or "").strip()
        if not pid:
            continue
        present.add(pid)

        if pid in dest_idx:
            existed.add(pid)
            if mode == "update":
                dest_table.rows[dest_idx[pid]] = {h: src_row.get(h, "") for h in dest_table.headers}
                updated += 1
            continue

        if source_table.name == "teamplayerlinks" and teamplayerlinks_mode == "clone-destination":
            if not teamid_destino:
                continue
            new_row = clone_teamplayerlink_row(dest_table, dest_player_col, pid, teamid_destino)
            if not new_row:
                continue
            dest_table.rows.append(new_row)
            copied += 1
            continue

        new_row = {h: src_row.get(h, "") for h in dest_table.headers}
        dest_table.rows.append(new_row)
        copied += 1

    return copied, updated, present, existed


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Merge ICON/HERO players across RDBM22 TXT exports")
    p.add_argument("--source-dir", required=True, type=Path, help="Carpeta TXT del squad iconos/prime")
    p.add_argument("--dest-dir", required=True, type=Path, help="Carpeta TXT del squad base (se modifica)")
    p.add_argument("--mode", choices=["skip", "update"], default="skip", help="Si playerid existe: saltar o actualizar")
    p.add_argument("--playerids-file", type=Path, help="TXT con un playerid por línea; si no se indica, usa source/editplayernames.txt")
    p.add_argument("--teamplayerlinks-mode", choices=TEAMPLAYERLINKS_MODES, default="copy")
    p.add_argument("--teamid-destino", help="TeamID destino para teamplayerlinks en modo clone-destination")
    p.add_argument("--dry-run", action="store_true", help="No escribe cambios, solo valida y log")
    p.add_argument("--log-file", type=Path, default=Path("merge_log.json"), help="Ruta log JSON")
    p.add_argument("--limit-playerids", type=int, help="Limita cantidad de playerids (útil para prueba con 1 jugador)")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    source_files = {p.name.lower(): p for p in args.source_dir.glob("*.txt")}
    dest_files = {p.name.lower(): p for p in args.dest_dir.glob("*.txt")}

    edit_src_path = source_files.get("editplayernames.txt")
    if not edit_src_path:
        raise FileNotFoundError("Falta editplayernames.txt en source-dir")

    edit_src = load_table(edit_src_path)

    if args.playerids_file:
        ids = {ln.strip() for ln in args.playerids_file.read_text(encoding="utf-8").splitlines() if ln.strip()}
    else:
        ids = extract_icon_playerids(edit_src)

    if args.limit_playerids:
        ids = set(sorted(ids)[: args.limit_playerids])

    logs: dict[str, object] = {
        "copied_by_table": {},
        "updated_by_table": {},
        "tables_missing_in_dest": [],
        "playerids_requested": sorted(ids),
        "playerids_present_any_table": [],
        "playerids_existing_in_dest": [],
        "playerids_not_found_in_source_tables": [],
        "backups": [],
    }

    present_all, existing_all = set(), set()

    for src_name, src_path in sorted(source_files.items()):
        dest_path = dest_files.get(src_name)
        if not dest_path:
            logs["tables_missing_in_dest"].append(src_name)
            continue

        src_table = load_table(src_path)
        dest_table = load_table(dest_path)

        copied, updated, present, existing = process_table(
            src_table,
            dest_table,
            ids,
            mode=args.mode,
            teamplayerlinks_mode=args.teamplayerlinks_mode,
            teamid_destino=args.teamid_destino,
        )
        present_all |= present
        existing_all |= existing

        if copied or updated:
            if not args.dry_run:
                backup = backup_file(dest_path)
                logs["backups"].append(str(backup))
                write_table(dest_table)
            logs["copied_by_table"][src_table.name] = copied
            logs["updated_by_table"][src_table.name] = updated

    logs["playerids_present_any_table"] = sorted(present_all)
    logs["playerids_existing_in_dest"] = sorted(existing_all)
    logs["playerids_not_found_in_source_tables"] = sorted(ids - present_all)

    args.log_file.write_text(json.dumps(logs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Merge completado. Log: {args.log_file}")


if __name__ == "__main__":
    main()
