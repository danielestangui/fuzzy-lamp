# FIFA 22 ICON/HERO TXT merger

Script para fusionar jugadores ICONOS/HEROES entre tablas **TXT exportadas desde RDBM 22**.

> ⚠️ No abre ni modifica archivos `.squad` binarios.

## Requisitos

- Python 3.10+
- Carpetas:
  - `tables_prime/` (origen)
  - `tables_target/` (destino)
  - `tables_output/` (salida)

## Uso

```bash
python3 merge_icon_players.py \
  --prime-dir tables_prime \
  --target-dir tables_target \
  --output-dir tables_output
```

### Opciones principales

- `--duplicate-mode {skip,update}`
  - `update` (default): reemplaza fila destino si ya existe `playerid`.
  - `skip`: no toca la fila existente.
- `--teamplayerlinks-mode {original,assign}`
  - `original` (default): copia `teamplayerlinks` desde `tables_prime` por `playerid`.
  - `assign`: genera/actualiza filas de `teamplayerlinks` usando plantilla del `teamid` destino.
- `--teamid-destino N`
  - obligatorio cuando `--teamplayerlinks-mode assign`.
- `--limit-playerids N`
  - útil para pruebas rápidas con pocos jugadores.

## Ejemplos

### 1) Prueba con 1 jugador

```bash
python3 merge_icon_players.py --limit-playerids 1
```

### 2) Merge completo

```bash
python3 merge_icon_players.py
```

### 3) Merge asignando todos al equipo destino

```bash
python3 merge_icon_players.py \
  --teamplayerlinks-mode assign \
  --teamid-destino 241
```

## Flujo correcto con RDBM 22

1. Abre cada `.squad` en RDBM 22.
2. Exporta las tablas necesarias como `.txt`.
3. Ejecuta este script **solo** sobre esos `.txt`.
4. Reimporta los `.txt` modificados en RDBM 22.
5. Guarda el `.squad` final desde RDBM 22.

## Validaciones incluidas

- Exige `editplayernames.txt` o `editedplayernames.txt` en `tables_prime`.
- Exige `players.txt` en `tables_prime` y `tables_target`.
- Valida que los `playerid` detectados sean numéricos.
- Detecta delimitador por archivo (`tab`, `,`, `;`).
- Conserva columnas, orden y delimitador por tabla.
- Crea backup de `tables_target` en `tables_output/_backup_target/`.
- Genera logs en `tables_output/_logs/`.

## Mensaje de error para `.squad`

Si se intenta pasar/usar `.squad`, debe mostrarse:

`Los archivos .squad son binarios. Primero exporta las tablas como TXT desde RDBM 22.`
