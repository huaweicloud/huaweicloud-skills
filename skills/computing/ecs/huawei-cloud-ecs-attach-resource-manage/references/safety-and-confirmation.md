# Safety, Confirmation and Rollback

Attach-resource changes sit directly on the data path and the network path of a running
business instance. This document fixes the gates every write must pass, the exact wording
of the confirmation, and what to do when a change goes wrong.

## Gate 1 - pre-flight state check

```bash
python3 scripts/attach_preflight.py --server-id=<id> --operation=<op> \
  --volume-id=<vol> --new-size=<GiB> --port-id=<port> --eip-id=<eip> --region=cn-north-4
```

Exit `0` = ready, `1` = blocked, `2` = hcloud/wrapper error. The script checks:

| Check | Blocking | Note |
| ----- | -------- | ---- |
| `server_state` | ERROR / DELETED states | ACTIVE and SHUTOFF both allow most operations |
| `volume_state` | status not `available` for attach; not `in-use`/`available` for resize | AZ mismatch blocks attach |
| `volume_quota` | `free_blk <= 0` | from `ListServerBlockDevices.attachableQuantity` |
| `nic_quota` | `free_nic <= 0` | from `ListServerInterfaces.attachableQuantity` |
| `port_state` | port unreadable | also blocks detaching the last NIC |
| `eip_state` | already bound to another instance (bind), unbound (unbind) | |
| size rules | target <= current, or > 32768 GiB | resize only |

Do not continue when a blocker exists. Report the blockers verbatim.

## Gate 2 - explicit confirmation

Present exactly these six lines and wait for an answer:

```
instance   : <name> (<id>)  state=<status>
action     : <operation>  <target resource id>
effect     : <what changes after the call>
billing    : <none | new capacity GiB | snapshot storage>
rollback   : <the inverse command, or "not reversible">
risk       : <R1 | R2>
```

Rules:

- R1 operations (`resize-volume`, `create-snapshot`, `detach-nic`,
  `switch-security-group`, `unbind-eip`, any `--delete_flag=1`) need the user to confirm
  *with the target named*. A bare "ok" after an R1 diff is not enough - ask again.
- If the user changes any parameter, re-run Gate 1 before executing.
- Never chain two writes into one confirmation. One confirmation = one API call.

## Gate 3 - execute and poll

Execute one command, capture the `job_id`, then poll:

```bash
hcloud ECS ShowJob --cli-region=cn-north-4 --job_id=<job-id>
```

| Result | Meaning | Next |
| ------ | ------- | ---- |
| `SUCCESS` | applied | Go to Gate 4 |
| `FAIL` | not applied (or partially) | Report `fail_reason` + failing entity, do not retry blindly |
| still `RUNNING` | in progress | Poll again after 5-10 s, up to a bounded timeout |

EVS operations have no `ShowJob` in KooCLI; poll `EVS ShowVolume` (size/status) or
`EVS ListSnapshots` (snapshot present with status `available`) instead.

## Gate 4 - read-back verification

Re-run `python3 scripts/attach_topology.py --server-id=<id>` and diff against the expected
result. Only the read-back decides whether the change landed. If the read-back disagrees
with a `SUCCESS` job, say so plainly and keep polling until the read-back settles.

## Rollback matrix

| Operation | Inverse | Reversible? |
| --------- | ------- | ----------- |
| Attach data disk | `DetachServerVolume --delete_flag=0` | Yes |
| Detach data disk | `AttachServerVolume` (same volume, same device) | Yes (device name may shift) |
| Batch attach shared disk | `BatchDetachVolumes` | Yes |
| Batch detach volumes | `BatchAttachSharableVolumes` | Yes (device names may shift) |
| Resize data disk | none - shrinking is not supported | **No** |
| Create snapshot | `EVS DeleteSnapshot --snapshot_id=<id>` | Yes (billing stops after delete) |
| Add NIC | `BatchDeleteServerNics` | Yes (instance must still be SHUTOFF) |
| Remove NIC | `BatchAddServerNics` into the same subnet | Partly - the port and its private IP are new |
| Bind EIP | `DisassociatePublicips` | Yes |
| Unbind EIP | `AssociatePublicips` | Yes |
| Switch security group | `UpdatePort --port.security_groups.N=<old-sg>` | Yes, if the old group still exists |

## Network-cut-off warning

Any of these can cut the operator's own access to the instance:

- Unbinding an EIP that carries SSH/RDP.
- Switching to a security group that does not allow the management port.
- Removing the NIC that carries the management traffic.

Before confirming such a change, state the loss of access and the fallback (VNC console or
another instance in the same VPC). If the user cannot name a fallback, do not execute.

## What this skill never does

- Never creates or deletes a volume, subnet, security group or EIP.
- Never passes `--delete_flag=1` without a dedicated R1 confirmation for the disk deletion.
- Never starts/stops/reboots the instance. If a change needs SHUTOFF, the skill explains the
  requirement and hands the stop action to the instance-lifecycle flow.
- Never calls a nova operation.