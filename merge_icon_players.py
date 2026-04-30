#!/usr/bin/env python3
"""Merge FIFA 22 exported TXT tables by playerid list from editplayernames.

IMPORTANT: This script only works with TXT files exported from RDBM 22.
It does not open or edit .squad binary files.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SUPPORTED_DELIMS = ["\t", ";", ","]
PRIMARY_PLAYER_TABLES = {
    "players",
    "editplayernames",
    "editedplayernames",
    "playernames",
    "teamplayerlinks",
    "smplayers",
    "appearances",
    "playerloans",
}


@dataclass
class TableData:
    header: list[str]
    rows: list[list[str]]
    delimiter: str
    newline: str
    encoding: str


def fail_if_squad_path(paths: Iterable[Path]) -> None:
    for p in paths:
        if p.suffix.lower() == ".squad":
            raise ValueError(
                "Los archivos .squad son binarios. Primero exporta las tablas como TXT desde RDBM 22."
            )


def detect_encoding(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            path.read_text(encoding=enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def detect_delimiter(sample: str) -> str:
    lines = [ln for ln in sample.splitlines() if ln.strip()][:100]
    best = "	"
    best_score = (-1, -10**9)
    for d in SUPPORTED_DELIMS:
        parsed = [next(csv.reader([ln], delimiter=d)) for ln in lines]
        widths = [len(r) for r in parsed if r]
        if not widths:
            continue
        mode = max(set(widths), key=widths.count)
        score = (widths.count(mode), mode)
        if score > best_score:
            best_score = score
            best = d
    return best


def detect_newline(raw_text: str) -> str:
    if "\r\n" in raw_text:
        return "\r\n"
    return "\n"


def read_table(path: Path) -> TableData:
    encoding = detect_encoding(path)
    raw = path.read_text(encoding=encoding)
    if "\x00" in raw:
        raw = raw.replace("\x00", "")
    if not raw.strip():
        raise ValueError(f"Tabla vacía: {path}")

    newline = detect_newline(raw)
    sample = "\n".join(raw.splitlines()[:10])
    delimiter = detect_delimiter(sample)

    rows = [r for r in csv.reader(raw.splitlines(), delimiter=delimiter) if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        raise ValueError(f"Tabla sin datos: {path}")

    header = rows[0]
    body = rows[1:]
    width = len(header)
    for idx, row in enumerate(body, start=2):
        if len(row) != width:
            raise ValueError(
                f"Error de formato en {path.name}: fila {idx} tiene {len(row)} columnas, esperaba {width}"
            )

    return TableData(header=header, rows=body, delimiter=delimiter, newline=newline, encoding=encoding)


def write_table(path: Path, table: TableData) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=table.encoding, newline="") as f:
        writer = csv.writer(f, delimiter=table.delimiter, lineterminator=table.newline)
        writer.writerow(table.header)
        writer.writerows(table.rows)


def find_playerid_column(header: list[str]) -> str | None:
    normalized = {h.strip().lower(): h for h in header}
    for candidate in ("playerid", "player_id", "id", "player"):
        if candidate in normalized:
            return normalized[candidate]
    return None


def index_of(header: list[str], column_name: str) -> int:
    return header.index(column_name)


def load_playerids_from_edit_table(prime_dir: Path, logger: logging.Logger) -> tuple[set[int], str]:
    for name in ("editplayernames.txt", "editedplayernames.txt"):
        path = prime_dir / name
        if path.exists():
            table = read_table(path)
            col = find_playerid_column(table.header)
            if col is None:
                raise ValueError(f"No se encontró columna playerid en {path.name}")
            idx = index_of(table.header, col)
            ids: set[int] = set()
            bad_values: list[str] = []
            for row in table.rows:
                value = row[idx].strip()
                if value.isdigit():
                    ids.add(int(value))
                else:
                    bad_values.append(value)
            if bad_values:
                raise ValueError(
                    f"Se encontraron playerid no numéricos en {path.name}: {bad_values[:10]}"
                )
            logger.info("playerids detectados en %s: %s", path.name, sorted(ids))
            return ids, name
    raise FileNotFoundError(
        "No existe tables_prime/editplayernames.txt ni tables_prime/editedplayernames.txt"
    )


def backup_target_tables(target_dir: Path, backup_root: Path) -> None:
    backup_root.mkdir(parents=True, exist_ok=True)
    for src in target_dir.glob("*.txt"):
        shutil.copy2(src, backup_root / src.name)


def merge_general_table(
    prime: TableData,
    target: TableData,
    playerids: set[int],
    duplicate_mode: str,
    logger: logging.Logger,
    table_name: str,
) -> tuple[TableData, dict]:
    if prime.header != target.header:
        raise ValueError(f"Encabezados distintos en {table_name}")

    col_name = find_playerid_column(prime.header)
    if col_name is None:
        return target, {"copied": 0, "skipped": 0, "updated": 0, "present_ids": []}

    idx = index_of(prime.header, col_name)
    source_rows = [r for r in prime.rows if r[idx].strip().isdigit() and int(r[idx]) in playerids]

    target_by_id: dict[int, list[str]] = {}
    for row in target.rows:
        val = row[idx].strip()
        if val.isdigit():
            target_by_id[int(val)] = row

    copied = skipped = updated = 0
    present_ids: set[int] = set()
    for row in source_rows:
        pid = int(row[idx])
        present_ids.add(pid)
        if pid in target_by_id:
            if duplicate_mode == "update":
                existing = target_by_id[pid]
                pos = target.rows.index(existing)
                target.rows[pos] = row
                target_by_id[pid] = row
                updated += 1
            else:
                skipped += 1
        else:
            target.rows.append(row)
            target_by_id[pid] = row
            copied += 1

    logger.info("[%s] copied=%d updated=%d skipped=%d", table_name, copied, updated, skipped)
    return target, {
        "copied": copied,
        "skipped": skipped,
        "updated": updated,
        "present_ids": sorted(present_ids),
    }


def merge_teamplayerlinks_assign(
    target: TableData,
    playerids: set[int],
    teamid_destino: int,
    duplicate_mode: str,
) -> tuple[TableData, dict]:
    header_lower = [h.lower() for h in target.header]
    pid_col = header_lower.index("playerid") if "playerid" in header_lower else -1
    team_col = header_lower.index("teamid") if "teamid" in header_lower else -1
    if pid_col < 0 or team_col < 0:
        raise ValueError("teamplayerlinks debe tener columnas playerid y teamid")

    template = None
    for row in target.rows:
        if row[team_col].strip().isdigit() and int(row[team_col]) == teamid_destino:
            template = row.copy()
            break
    if template is None:
        raise ValueError(f"No hay fila plantilla en teamplayerlinks para teamid {teamid_destino}")

    target_pids = {
        int(r[pid_col])
        for r in target.rows
        if r[pid_col].strip().isdigit()
    }

    copied = skipped = updated = 0
    for pid in sorted(playerids):
        if pid in target_pids:
            if duplicate_mode == "update":
                for i, row in enumerate(target.rows):
                    if row[pid_col].strip().isdigit() and int(row[pid_col]) == pid:
                        new_row = template.copy()
                        new_row[pid_col] = str(pid)
                        target.rows[i] = new_row
                        updated += 1
                        break
            else:
                skipped += 1
        else:
            new_row = template.copy()
            new_row[pid_col] = str(pid)
            target.rows.append(new_row)
            copied += 1

    return target, {"copied": copied, "updated": updated, "skipped": skipped, "present_ids": sorted(playerids)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge de jugadores ICONOS/HEROES entre tablas TXT exportadas de RDBM 22")
    parser.add_argument("--prime-dir", default="tables_prime")
    parser.add_argument("--target-dir", default="tables_target")
    parser.add_argument("--output-dir", default="tables_output")
    parser.add_argument("--duplicate-mode", choices=["skip", "update"], default="update")
    parser.add_argument("--teamplayerlinks-mode", choices=["original", "assign"], default="original")
    parser.add_argument("--teamid-destino", type=int)
    parser.add_argument("--limit-playerids", type=int, default=0, help="Si >0, procesa solo los primeros N playerids")
    args = parser.parse_args()

    prime_dir = Path(args.prime_dir)
    target_dir = Path(args.target_dir)
    output_dir = Path(args.output_dir)

    fail_if_squad_path([prime_dir, target_dir, output_dir])

    output_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = output_dir / "_logs"
    logs_dir.mkdir(exist_ok=True)
    log_path = logs_dir / f"merge_{dt.datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.log"

    logger = logging.getLogger("icon_merge")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(fh)
    logger.addHandler(logging.StreamHandler(sys.stdout))

    try:
        if not (prime_dir / "players.txt").exists() or not (target_dir / "players.txt").exists():
            raise FileNotFoundError("Debe existir players.txt en tables_prime y tables_target")

        playerids, source_table_name = load_playerids_from_edit_table(prime_dir, logger)
        if args.limit_playerids > 0:
            playerids = set(sorted(playerids)[: args.limit_playerids])
            logger.info("Aplicado --limit-playerids=%d => %s", args.limit_playerids, sorted(playerids))

        if args.teamplayerlinks_mode == "assign" and args.teamid_destino is None:
            raise ValueError("Con --teamplayerlinks-mode assign debes indicar --teamid-destino")

        backup_dir = output_dir / "_backup_target"
        backup_target_tables(target_dir, backup_dir)
        logger.info("Backup destino creado en %s", backup_dir)

        results: dict[str, dict] = {}
        missing_tables: list[str] = []

        for prime_file in sorted(prime_dir.glob("*.txt")):
            table_name = prime_file.stem.lower()
            target_file = target_dir / prime_file.name
            out_file = output_dir / prime_file.name

            if not target_file.exists():
                missing_tables.append(prime_file.name)
                logger.warning("Tabla inexistente en destino: %s", prime_file.name)
                continue

            prime_table = read_table(prime_file)
            target_table = read_table(target_file)

            if table_name == "teamplayerlinks" and args.teamplayerlinks_mode == "assign":
                merged, stat = merge_teamplayerlinks_assign(
                    target_table, playerids, args.teamid_destino, args.duplicate_mode
                )
            else:
                merged, stat = merge_general_table(
                    prime_table, target_table, playerids, args.duplicate_mode, logger, table_name
                )

            write_table(out_file, merged)
            results[table_name] = stat

        prime_players = read_table(prime_dir / "players.txt")
        players_pid_col = find_playerid_column(prime_players.header)
        missing_in_players = []
        if players_pid_col:
            idx = index_of(prime_players.header, players_pid_col)
            players_set = {
                int(r[idx])
                for r in prime_players.rows
                if r[idx].strip().isdigit()
            }
            missing_in_players = sorted(pid for pid in playerids if pid not in players_set)
            if missing_in_players:
                logger.warning("Playerids en %s que no están en players.txt: %s", source_table_name, missing_in_players)

        summary = {
            "playerids_total": len(playerids),
            "playerids": sorted(playerids),
            "missing_tables": missing_tables,
            "missing_in_players": missing_in_players,
            "results": results,
            "log_path": str(log_path),
        }
        (logs_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Merge completado. Resumen: %s", logs_dir / "summary.json")
        return 0

    except Exception as exc:
        logger.error("ERROR: %s", exc)
        if ".squad" in str(exc).lower():
            logger.error("Los archivos .squad son binarios. Primero exporta las tablas como TXT desde RDBM 22.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
