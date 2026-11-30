# DeH (Dedicated Host) Query Guide

All DeH queries go through one entry: `.venv/bin/python3 scripts/huawei_deh.py <subcommand> [options]`.
Every subcommand supports `--region` (default `HW_REGION_NAME` or `cn-north-4`), `--project_id`
(auto-resolved through IAM when omitted) and `--json`.

DeH is read-only here: this skill lists and shows dedicated hosts. Allocating, updating or releasing a
dedicated host is a write path and is not part of this skill.

## Subcommands

| Subcommand | Purpose |
|------------|---------|
| `list_dedicated_hosts` | Dedicated host list with total count; filter by name / ID / status / tag / AZ / flavor |
| `show_dedicated_host` | One dedicated host: flavor, total and available vCPUs / memory, AZ, attached server IDs |

## Common options

| Option | Applies to | Meaning |
|--------|------------|---------|
| `--region <region>` | all | Region; falls back to `HW_REGION_NAME` |
| `--project_id <id>` | all | Project ID; resolved through IAM when omitted |
| `--limit <n>` | list | Rows displayed, default 20 |
| `--all` | list | Walk every page and display all rows (pages by host ID) |
| `--fields a,b.c` | list/show | Display only these comma-separated fields; dotted paths are accepted (`host_properties.vcpus`) |
| `--json` | all | Raw JSON output (`{"total": ..., "items": [...]}` for lists) |

## list_dedicated_hosts

| Option | Meaning |
|--------|---------|
| `--name <name>` | Dedicated host name |
| `--id <host_id>` | Dedicated host ID (exact match) |
| `--status <state>` | `available` / `fault` / `released` |
| `--tag key=value` | Tag filter; repeat the flag for several tags |
| `--availability_zone <az>` | AZ of the host, e.g. `cn-north-4a` |
| `--flavor <flavor_id>` | Dedicated host flavor, e.g. `deh.physical.s3.large` |
| `--host_type <type>` | Host type, e.g. `s3` |
| `--instance_uuid <uuid>` | Hosts carrying the given ECS instance |
| `--tenant <tenant>` | Tenant ID; administrators may pass `all` |

Default columns are `id`, `name`, `status`, mapped from the API fields `dedicated_host_id`, `name`,
`state`. The list reply carries `dedicated_hosts` and `total` and has **no** `next_marker`, so `--all`
pages by the `dedicated_host_id` of the last row already returned and stops when `total` is reached.

## show_dedicated_host

| Option | Required | Meaning |
|--------|----------|---------|
| `--dedicated_host_id <host_id>` | yes | Dedicated host ID; obtain it from `list_dedicated_hosts` |

The detail prints the host properties (`host_type`, `host_type_name`, `vcpus`, `cores`, `sockets`,
`memory`), the remaining capacity (`available_vcpus`, `available_memory`), the AZ, the `state`, and
`instance_uuids`. `--fields` keeps the answer compact, e.g. `--fields host_properties,available_vcpus,available_memory,instance_uuids`.

## Example

```bash
.venv/bin/python3 scripts/huawei_deh.py list_dedicated_hosts --region cn-north-4 --limit 5
```

```bash
.venv/bin/python3 scripts/huawei_deh.py list_dedicated_hosts --region cn-north-4 --status available --all
```

```bash
.venv/bin/python3 scripts/huawei_deh.py show_dedicated_host --region cn-north-4 --dedicated_host_id "<host_id>"
```

```bash
.venv/bin/python3 scripts/huawei_deh.py list_dedicated_hosts --region cn-north-4 --fields id,name,status,host_properties.vcpus
```

## Output

- List output prints `id`, `name` and `status`, at most 20 rows by default, plus `共 N 条，当前返回 M 条`.
- Show output prints one `field: value` per line; use `--fields` to limit the lines.
- Empty results include the region and a short diagnostic hint.
- `--json` prints `{"total": N, "items": [...]}` for lists and the raw object for a single host.

## Migrating from old script paths

| Old path | New command |
|----------|-------------|
| `scripts/deh/list_dedicated_hosts.py` | `scripts/huawei_deh.py list_dedicated_hosts` |
| `scripts/deh/show_dedicated_host.py` | `scripts/huawei_deh.py show_dedicated_host` |

The subcommand name always equals the old script file name without the `.py` suffix.