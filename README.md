# Upkeep / Manutenção

A maintenance list and asset inventory in the SPRAWL design system, published as two claude.ai artifacts built from one template.

| Version | Artifact | Slug |
|---|---|---|
| English | Upkeep | `cac530bd-9e75-4dbf-a64a-231aab54ca1e` |
| Português (pt-BR) | Manutenção | `229f2e53-4833-430e-978e-8c7795d2e37d` |

## Files

- `src/index.html`: the page template. Static text is written as `{{key}}`; script text goes through `t('key')`.
- `build.py`: the strings table (English and Portuguese side by side) and the build. It stops if a key is missing in either language or a placeholder is left unfilled.
- `sprawl.css`: SPRAWL tokens, components and page shell, copied unchanged from `thatbashprojectwithOllama/web/sprawl/sprawl.css`.
- `dist/` (ignored): build output, one folder per language, each with `index.html` and `sprawl.css`.

## Build

```sh
python3 build.py
```

## Publish

Each artifact is published from its `dist/<lang>/` folder as two files, `index.html` and `sprawl.css`, with the Claude artifacts tools (`publish_files`, with the slug and the current version).

Each page declares these capabilities. When adding one, declare first, then publish the code that uses it:

```json
{"db": {}, "user": {}, "downloads": true,
 "mcp": {"servers": [{"server": "Google Calendar",
   "tools": ["list_calendars", "list_events", "create_event", "update_event", "delete_event"]}]}}
```

## Raspberry Pi

`server.py` serves both languages (`/en/`, `/pt/`) and keeps all data in `upkeep.json`. Both languages share one dataset. It uses only the Python standard library (3.7 or newer).

- Each table has a revision number. A save based on an older revision is refused (409) and that tab reloads the table, so two devices never silently overwrite each other.
- Writes are atomic (temp file, then rename). The first write each day copies the file to `backups/upkeep-YYYY-MM-DD.json`; the last 30 are kept.
- There is no login. Keep it on loopback and your VPN address; never forward the port to the internet.
- Google Calendar sync only works inside claude.ai, so its panel says so on the Pi.

Install or update, on the Pi, from this folder:

```sh
sudo sh deploy/install.sh
```

The script builds the pages, creates a `upkeep` system user and copies the files to `/opt/upkeep`. It installs `upkeep.service` (sandboxed, data in `/var/lib/upkeep`) listening on 127.0.0.1 and the first VPN address it finds (`zt*`, `tailscale*`, `wg*` or `tun*`), port 8090. Override with `PORT`, `HOSTS` or `LANG_DEFAULT`, e.g. `sudo PORT=8095 LANG_DEFAULT=pt sh deploy/install.sh`.

Logs: `journalctl -u upkeep -e`. Run locally for testing: `python3 build.py && python3 server.py --port 8090`.

## Tabs

Board · Web · Tasks (sub-tabs: Tasks, Ways to do it) · Items · People · Health · Environments · Loose tracks. `#methods` redirects to `#ways`.

Items are grouped into racks by environment, kind, owner or health. Dragging a cell onto another rack sets that field. When the environment changes, open tasks that pointed at the old place move with the item. Each move is logged on the item (`moves`, last 20). The item panel's Move to does the same without dragging.

## Data

Each table is one document at `data/users/<viewer id>/<table>` in the artifact's store, shaped `{rows: [...], v: 1}`. That path is private to each viewer. Outside claude.ai the page falls back to `localStorage` and says so.

| Table | Holds |
|---|---|
| `items` | Assets: kind, tag, quantity, condition, environment, slot, owner, acquired |
| `tasks` | Actions: item, status, priority, due, repeat days, person, place, way to do it, health flag, completion log, calendar event link |
| `people` | People; one may be marked as the viewer (`self`) for the Health tab |
| `places` | Environments |
| `tracks` | Loose tracks |
| `methods` | Ways to do it: steps, needs, minutes |
| `links` | Web links between any two records: `next` (directed, forms paths) or `rel` |
| `meds` | Medications: dose, units per dose, doses per day, stock, pack, warning threshold, taken log |
| `vitals` | Measurements: metric, value, unit, date |
| `prefs` | Calendar choice, last sync, event deletions waiting for the next sync |

The two artifacts have separate stores. Move data between them with Copy/Download JSON and Import JSON.

## Google Calendar sync

The Board panel calls the viewer's Google Calendar connector through the `mcp` capability, only when Sync is pressed. Each open task with a due date becomes one all-day, non-blocking event, with no notifications. An event is updated when its task changes and deleted when the task is done, loses its date or is deleted. Each event description ends with a marker `upk<task id>`, used to find an event when a create response carries no id.
