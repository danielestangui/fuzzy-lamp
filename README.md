# fuzzy-lamp

Script para mergear jugadores ICONOS/HEROES de FIFA 22 usando **solo TXT exportados por RDBM 22**.

## Qué hace

- Lee playerids desde `editplayernames.txt` del mod/iconos (source).
- Recorre todas las tablas `.txt` del source y busca columnas relacionadas con `playerid`.
- Copia filas al squad base (dest) en tablas equivalentes.
- Mantiene formato de cada TXT destino: delimitador, columnas, orden, newline y encoding detectado.
- Hace backup `*.txt.bak` antes de escribir cada archivo.
- Genera log JSON con copiados, existentes, faltantes y tablas ausentes.

## Requisitos cumplidos

- No usa DB binaria ni SQLite.
- Solo trabaja sobre `.txt`.
- Detecta delimitador `\t`, `,` o `;` automáticamente por archivo.
- No renombra columnas ni altera orden.
- Soporta política de duplicados por `playerid`: `skip` o `update`.

## Uso

### 1) Prueba segura con 1 jugador

```bash
python3 merge_classic_players.py \
  --source-dir /ruta/tables_prime \
  --dest-dir /ruta/tables_26 \
  --mode skip \
  --limit-playerids 1 \
  --dry-run \
  --log-file prueba_1_jugador.json
```

### 2) Ejecución real con todos

```bash
python3 merge_classic_players.py \
  --source-dir /ruta/tables_prime \
  --dest-dir /ruta/tables_26 \
  --mode update \
  --teamplayerlinks-mode copy \
  --log-file merge_todos.json
```

## Opción especial para `teamplayerlinks`

- `--teamplayerlinks-mode copy`: copia fila original.
- `--teamplayerlinks-mode clone-destination`: clona una fila ya existente del `teamid` destino y solo cambia `playerid`.
  - Requiere `--teamid-destino 123`.

Ejemplo:

```bash
python3 merge_classic_players.py \
  --source-dir /ruta/tables_prime \
  --dest-dir /ruta/tables_26 \
  --teamplayerlinks-mode clone-destination \
  --teamid-destino 241 \
  --log-file merge_team_destino.json
```

## Log

El JSON incluye:

- `playerids_requested`
- `copied_by_table`
- `updated_by_table`
- `playerids_present_any_table`
- `playerids_existing_in_dest`
- `playerids_not_found_in_source_tables`
- `tables_missing_in_dest`
- `backups`

