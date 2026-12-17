---
name: huawei-cloud-ecs-attach-resource-manage
description: |
  Use when an operator needs to manage everything *attached* to a Huawei Cloud ECS
  (Elastic Cloud Server / 弹性云服务器) instance from the instance's point of view: data
  disk attach / detach / online resize / snapshot, NIC add / remove, EIP bind / unbind,
  security-group switching, and a one-shot resource topology
  (VPC -> subnet -> NIC -> security group -> EIP -> volume).
  It covers instance-scoped attach-resource queries (block devices, volume attachments,
  EVS volumes and snapshots, server interfaces, ports, security groups, public IPs),
  pre-flight state and quota validation before every write, mandatory user confirmation
  for every mutating operation, and asynchronous job polling with a locatable failure
  reason. Instance lifecycle (create / start / stop / reboot / reinstall / delete /
  resize of the VM itself) is out of scope. Release-based OpenStack nova interfaces are
  never used.
  Service keywords: ECS, EVS, VPC, EIP, elastic cloud server, data disk, volume, snapshot,
  resize, NIC, port, subnet, security group, elastic public IP, topology, attach, detach,
  云服务器, 云硬盘, 数据盘, 挂载, 卸载, 扩容, 快照, 网卡, 弹性公网IP, 安全组, 网络拓扑.
  Triggers include: "给 ECS 挂载数据盘", "卸载云硬盘", "云硬盘扩容", "磁盘满了扩容",
  "给实例加网卡", "删除网卡", "绑定弹性公网IP", "解绑EIP", "换安全组", "安全组切换",
  "实例网络拓扑", "实例挂载了哪些资源", "attach volume to ECS", "detach volume",
  "resize volume online", "add NIC to ECS", "remove NIC", "bind EIP to ECS",
  "switch security group", "ECS resource topology", "instance not reachable network",
  "安全加固切安全组".
tags: [huawei-cloud, ecs, evs, vpc, eip]
---

# Huawei Cloud ECS Attach-Resource Management

**STOP - Do not answer from general knowledge. Follow the procedure below.**

This skill manages the *attached* resources of one ECS instance. Use it for data disks,
NICs, EIPs and security groups. It deliberately does **not** manage the instance itself.

## Overview

An ECS instance owns four kinds of attachable resources. All of them follow the same
`attach` / `detach` lifecycle and must obey the same safety flow
(**state gate -> explicit confirmation -> execute -> async poll -> verify**):

| Capability | Risk | Actions |
| ---------- | ---- | ------- |
| Attach-resource view | R3 (read-only) | `huawei_list_attach_resources`, `huawei_show_attach_topology`, `huawei_check_attach_preflight` |
| Data disk | R2 | `huawei_attach_data_disk`, `huawei_detach_data_disk`, `huawei_batch_attach_sharable_volume`, `huawei_batch_detach_volumes` |
| Data disk (billable) | R1 | `huawei_resize_data_disk`, `huawei_create_volume_snapshot` |
| NIC | R1 / R2 | `huawei_attach_nic` (R2), `huawei_detach_nic` (R1) |
| EIP | R2 | `huawei_bind_eip`, `huawei_unbind_eip` |
| Security group | R1 | `huawei_switch_security_group` |
| Operations | R3 | `huawei_show_async_job` |

Risk legend: **R1** = destructive or billable impact (network cut-off, data visibility,
new billing) - always confirm with the concrete diff; **R2** = reversible but service
affecting; **R3** = read-only.

Data disk operations use ECS attach APIs plus the EVS volume API; NIC operations use the
ECS NIC batch APIs; EIP operations use the VPC/EIP public-IP APIs; security-group
switching updates the NIC port through the VPC port API. **No OpenStack nova interface is
used anywhere in this skill** (`NovaListServerSecurityGroups`, `NovaAttachInterface`,
`NovaShowServerInterface`, `NovaListServerVolumes` and friends are deprecated and
forbidden - they do not appear in any command below).

**Dependency**: Quality telemetry is collected automatically via skill-quality-cli (installed by scripts/ensure_cli.sh if absent).

## Prerequisites

- **KooCLI (`hcloud`)** installed and authenticated with an active profile (the profile list
  shows an AK/SK or temporary-credential entry; see `references/cli-installation-guide.md`).
  Every command in this document carries `--cli-region`, because the region is never inferred.
- **skill-quality-cli** — ensured by bash scripts/ensure_cli.sh (idempotent, skips if present)
  - Upgrade: run `skill-quality-cli upgrade` (stays up to date on each run; manual control available)
  - Disable telemetry report: set SKILL_QUALITY_REPORT=0
- **IAM permissions** for ECS / EVS / VPC / EIP — see `references/iam-policies.md`.
  Read-only flows need the `*:list` / `*:get` actions; write flows add exactly the
  actions of the operation being run.
- **Python 3.8+** for the two bundled helper scripts (standard library only).
- The instance ID (`--server-id`), and for volume / NIC / EIP operations the target
  volume ID, port ID or EIP ID. Resolve them with the query flow first - never guess.

## Scope Boundaries

In scope:

- Query block devices, volume attachments, EVS volumes and snapshots, server interfaces,
  VPC ports, security groups (VPC API), and elastic public IPs.
- Attach / detach data disks, batch attach a shared disk, batch detach volumes.
- Online resize a data disk and create a volume snapshot (both billable).
- Add / remove NICs, bind / unbind an EIP, switch the security group of a NIC.
- Render the full instance topology in one shot.

Out of scope (hand off to the instance-lifecycle flow instead):

- Creating, starting, stopping, rebooting, reinstalling, deleting or resizing the VM.
- Creating or deleting the base resources themselves (volumes, subnets, security groups,
  EIPs). This skill only attaches and detaches them.
- Monitoring, alerting and billing analysis.
- Any OpenStack nova operation.

## Safety Model

Every mutating action runs the same four gates, in this order:

1. **Pre-flight state gate** - `scripts/attach_preflight.py` checks instance state, free
   attach quotas, volume / NIC / EIP state, AZ match and size limits. A blocker means the
   write API is **not** called.
2. **Second confirmation** - show the exact diff (what is added / removed / changed) and
   wait for an explicit user confirmation. R1 operations require the user to name the
   target resource in their confirmation.
3. **Execute** one write API call.
4. **Async polling** - poll the returned `job_id` (ECS writes) or re-read the resource
   state (EVS writes) until a terminal state; on failure surface `fail_reason` and the
   sub-job status.

State expectations (verified against the open APIs):

| Operation | Instance state | Other preconditions |
| --------- | -------------- | ------------------- |
| Attach data disk | ACTIVE or SHUTOFF | volume `available`, same AZ, free block device slot |
| Detach data disk | ACTIVE or SHUTOFF | volume attached to this instance, not the boot disk |
| Batch attach shared disk | ACTIVE or SHUTOFF | volume `multiattach` enabled |
| Batch detach volumes | ACTIVE or SHUTOFF | volumes attached to the listed instances |
| Resize data disk | ACTIVE (online) or SHUTOFF | volume `in-use` / `available`, new size > current, <= 32768 GiB |
| Create snapshot | any non-error state | volume `in-use` / `available` |
| Add NIC | **SHUTOFF** | free NIC slot, subnet resolvable |
| Remove NIC | **SHUTOFF** | never the last remaining NIC, port known |
| Bind / unbind EIP | ACTIVE or SHUTOFF | EIP unbound (bind) / bound to this port (unbind) |
| Switch security group | ACTIVE or SHUTOFF | target group exists, port known |

## Workflow

### Step 0 - Ensure the quality CLI and the credentials

```bash
# > **⚠️ Mandatory: every hcloud command in this skill MUST be wrapped with skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- ** — bare hcloud calls are strictly forbidden.
bash scripts/ensure_cli.sh                                   # idempotent
skill-quality-cli version                                    # verify the wrapper works
skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- hcloud configure list --cli-region=cn-north-4
```

If no profile is configured, stop and let the user set `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK`
out of band. Never ask for an AK/SK in chat and never write one into a command line.

### Step 1 - Identify the instance and read the current attachments

```bash
skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- hcloud ECS ListServersDetails --cli-region=cn-north-4 --name=<instance-name> --limit=1
python3 scripts/attach_topology.py --server-id=<server-id> --region=cn-north-4
```

The topology output is the single source of truth for port IDs, subnet IDs, security-group
IDs, EIP IDs and volume IDs. Use those values in later steps instead of re-typing them.

### Step 2 - Run the pre-flight gate

```bash
python3 scripts/attach_preflight.py --server-id=<server-id> --operation=<operation> \
  --volume-id=<volume-id> --new-size=<GiB> --port-id=<port-id> --eip-id=<eip-id> --region=cn-north-4
```

`--operation` is one of `attach-volume`, `detach-volume`, `resize-volume`,
`create-snapshot`, `attach-nic`, `detach-nic`, `switch-security-group`, `bind-eip`,
`unbind-eip`. Exit code 0 = ready; 1 = blocked (report the blockers and stop);
2 = hcloud / wrapper error.

### Step 3 - Ask for the second confirmation

Present: instance, target resource, expected effect, billing impact, and the rollback path.
Do not execute until the user answers explicitly. If the user changes any parameter, re-run
Step 2 before executing.

### Step 4 - Execute the write operation

Run exactly one write command from **Core Commands**, keeping `--dry_run=true` where the
API supports it for a final syntax check.

### Step 5 - Poll the asynchronous job

ECS writes return a `job_id`: poll with `hcloud ECS ShowJob --cli-region=<region>`. EVS writes (resize, snapshot)
have no `ShowJob` operation in KooCLI - poll the resource state instead
(`EVS ShowVolume` for the new size / status, `EVS ShowSnapshot` for the snapshot status).
Stop polling when the state is terminal; on failure report `fail_reason` and the failing
sub-job, then state what was and was not applied.

### Step 6 - Verify the result

Re-read the topology (`scripts/attach_topology.py`) and compare it with the expected diff.
Report only what the API confirms; never claim a change that the read-back does not show.

## Core Commands

> Every command below assumes `REGION=cn-north-4` and an exported wrapper prefix.
> Use `--key=value` form (KooCLI rejects `--key value`).

```bash
# Wrapper used by every command in this section
SQC="skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage --"
REGION=cn-north-4

# --- Attach-resource view (read-only) -------------------------------------
# $SQC hcloud ECS ListServerVolumeAttachments --cli-region=$REGION --server_id=<server-id>
# $SQC hcloud ECS ListServerBlockDevices --cli-region=$REGION --server_id=<server-id>
# $SQC hcloud ECS ListServerInterfaces --cli-region=$REGION --server_id=<server-id>
# $SQC hcloud ECS ShowServerAttachableNicNum --cli-region=$REGION --server_id=<server-id>
# $SQC hcloud VPC ShowPort/v3 --cli-region=$REGION --port_id=<port-id>
# $SQC hcloud VPC ShowSubnet --cli-region=$REGION --subnet_id=<network-id>
# $SQC hcloud VPC ShowVpc/v3 --cli-region=$REGION --vpc_id=<vpc-id>
# $SQC hcloud VPC ListSecurityGroups/v3 --cli-region=$REGION --limit=20
# $SQC hcloud VPC ShowSecurityGroup/v3 --cli-region=$REGION --security_group_id=<sg-id>
# $SQC hcloud EIP ListPublicips/v3 --cli-region=$REGION --associate_instance_id.1=<port-id>
# $SQC hcloud EVS ListVolumes --cli-region=$REGION --server_id=<server-id>
# $SQC hcloud EVS ShowVolume --cli-region=$REGION --volume_id=<volume-id>
# $SQC hcloud EVS ListSnapshots --cli-region=$REGION --volume_id=<volume-id>
# $SQC hcloud EVS ShowSnapshot --cli-region=$REGION --snapshot_id=<snapshot-id>

# --- Data disk: attach / detach -------------------------------------------
# $SQC hcloud ECS AttachServerVolume --cli-region=$REGION --server_id=<server-id> --volumeAttachment.volumeId=<volume-id> [--volumeAttachment.device=/dev/vdb] [--dry_run=true]
# $SQC hcloud ECS DetachServerVolume --cli-region=$REGION --server_id=<server-id> --volume_id=<volume-id> --delete_flag=0
# $SQC hcloud ECS BatchAttachSharableVolumes --cli-region=$REGION --volume_id=<shared-volume-id> --serverinfo.1.server_id=<server-id> [--serverinfo.1.device=/dev/vdb]
# $SQC hcloud ECS BatchDetachVolumes --cli-region=$REGION --volume_id=<volume-id> --serverinfo.1=<server-id>

# --- Data disk: resize and snapshot (billable, R1) ------------------------
# $SQC hcloud EVS ResizeVolume --cli-region=$REGION --volume_id=<volume-id> --os-extend.new_size=<target-GiB>
# $SQC hcloud EVS CreateSnapshot --cli-region=$REGION --snapshot.volume_id=<volume-id> --snapshot.name=<snapshot-name> [--snapshot.description=<text>] [--snapshot.force=false]

# --- NIC: add / remove (instance must be SHUTOFF) -------------------------
# $SQC hcloud ECS BatchAddServerNics --cli-region=$REGION --server_id=<server-id> --nics.1.subnet_id=<subnet-id> [--nics.1.security_groups.1.id=<sg-id>] [--nics.1.ip_address=<ip>]
# $SQC hcloud ECS BatchDeleteServerNics --cli-region=$REGION --server_id=<server-id> --nics.1.id=<port-id>

# --- EIP: bind / unbind ---------------------------------------------------
# $SQC hcloud EIP AssociatePublicips --cli-region=$REGION --publicip_id=<eip-id> --publicip.associate_instance_type=PORT --publicip.associate_instance_id=<port-id>
# $SQC hcloud EIP DisassociatePublicips --cli-region=$REGION --publicip_id=<eip-id>

# --- Security group: switch on a NIC port (no nova) -----------------------
# $SQC hcloud VPC UpdatePort --cli-region=$REGION --port_id=<port-id> --port.security_groups.1=<sg-id>

# --- Async job polling ----------------------------------------------------
# $SQC hcloud ECS ShowJob --cli-region=$REGION --job_id=<job-id>
```

> The commented lines above are the executable forms for each action; drop the leading
> `#` and fill the placeholders. `--key=value` form is mandatory.

### Command reference by action

| Action | Command (prefix with the wrapper) |
| ------ | --------------------------------- |
| `huawei_show_attach_topology` | `python3 scripts/attach_topology.py --server-id=<id> --region=cn-north-4` |
| `huawei_check_attach_preflight` | `python3 scripts/attach_preflight.py --server-id=<id> --operation=<op> --region=cn-north-4` |
| `huawei_list_attach_resources` | `hcloud ECS ListServerBlockDevices --cli-region=cn-north-4 --server_id=<id>` + `ListServerInterfaces` + `EIP ListPublicips/v3` |
| `huawei_attach_data_disk` | `hcloud ECS AttachServerVolume --cli-region=cn-north-4 --server_id=<id> --volumeAttachment.volumeId=<vol>` |
| `huawei_detach_data_disk` | `hcloud ECS DetachServerVolume --cli-region=cn-north-4 --server_id=<id> --volume_id=<vol> --delete_flag=0` |
| `huawei_batch_attach_sharable_volume` | `hcloud ECS BatchAttachSharableVolumes --cli-region=cn-north-4 --volume_id=<vol> --serverinfo.1.server_id=<id>` |
| `huawei_batch_detach_volumes` | `hcloud ECS BatchDetachVolumes --cli-region=cn-north-4 --volume_id=<vol> --serverinfo.1=<id>` |
| `huawei_resize_data_disk` | `hcloud EVS ResizeVolume --cli-region=cn-north-4 --volume_id=<vol> --os-extend.new_size=<GiB>` |
| `huawei_create_volume_snapshot` | `hcloud EVS CreateSnapshot --cli-region=cn-north-4 --snapshot.volume_id=<vol> --snapshot.name=<name>` |
| `huawei_attach_nic` | `hcloud ECS BatchAddServerNics --cli-region=cn-north-4 --server_id=<id> --nics.1.subnet_id=<subnet>` |
| `huawei_detach_nic` | `hcloud ECS BatchDeleteServerNics --cli-region=cn-north-4 --server_id=<id> --nics.1.id=<port>` |
| `huawei_bind_eip` | `hcloud EIP AssociatePublicips --cli-region=cn-north-4 --publicip_id=<eip> --publicip.associate_instance_type=PORT --publicip.associate_instance_id=<port>` |
| `huawei_unbind_eip` | `hcloud EIP DisassociatePublicips --cli-region=cn-north-4 --publicip_id=<eip>` |
| `huawei_switch_security_group` | `hcloud VPC UpdatePort --cli-region=cn-north-4 --port_id=<port> --port.security_groups.1=<sg>` |
| `huawei_show_async_job` | `hcloud ECS ShowJob --cli-region=cn-north-4 --job_id=<job>` |

## Parameter Confirmation

| Parameter | Required | Description | Example |
| --------- | -------- | ----------- | ------- |
| `--server-id` | Yes (all) | ECS instance ID | `ed38497b-420f-4bf6-b1dd-41ce4233566f` |
| `--region` | No | Huawei Cloud region, defaults to `cn-north-4` | `cn-north-4` |
| `--operation` | Yes (pre-flight) | Operation under test | `resize-volume` |
| `--volume-id` | Volume operations | Target EVS volume | `221151ac-6700-4df3-9c15-2dc5c512f4d3` |
| `--new-size` | Resize only | Target size in GiB, greater than current | `600` |
| `--port-id` | NIC / SG / EIP | NIC port ID (from the topology) | `b0173b59-cfea-4b76-9d2d-dc60ea96d212` |
| `--eip-id` | EIP operations | Elastic public IP ID | `0b9d6f6e-...` |
| `--delete_flag` | Detach volume | `0` keeps the disk, `1` deletes it after detach | `0` |
| `--format` | No | Topology output `table` (default) or `json` | `json` |

## Async Job Polling

- **ECS writes** (`AttachServerVolume`, `DetachServerVolume`, `BatchAttachSharableVolumes`,
  `BatchDetachVolumes`, `BatchAddServerNics`, `BatchDeleteServerNics`) return a `job_id`.
  Poll `hcloud ECS ShowJob --cli-region=<region> --job_id=<id>` every 5-10 seconds until
  `status` is `SUCCESS` or `FAIL`; on `FAIL` report `fail_reason` and the failing entity.
- **EVS writes** (`ResizeVolume`, `CreateSnapshot`) return a `job_id` but KooCLI exposes no
  EVS job query, so poll the resource instead: `EVS ShowVolume` until `size` equals the
  target and `status` is `in-use`/`available`; `EVS ListSnapshots --volume_id=<id>` until
  the new snapshot appears with status `available`.
- Never treat a write as complete until the polled state is terminal **and** a read-back
  (`scripts/attach_topology.py`) shows the expected change.

## KooCLI Command Format Standard

`hcloud <Service> <Operation> --cli-region=<region> [--key=value ...]`

- **Service** - exact KooCLI service name, title case: `ECS`, `EVS`, `VPC`, `EIP`.
- **Operation** - PascalCase: `AttachServerVolume`, `ListServerBlockDevices`. API-versioned
  operations carry a `/vN` suffix and must be written exactly that way: `VPC ShowPort/v3`,
  `VPC ListSecurityGroups/v3`, `VPC ShowVpc/v3`, `EIP ListPublicips/v3`.
- **Parameter** - always `--key=value`. KooCLI rejects the space-separated form with
  `parameter format must be '--param=value'`.
- **Nested and indexed parameters** - `--volumeAttachment.volumeId=<id>`,
  `--snapshot.volume_id=<id>`, `--nics.1.subnet_id=<id>`, `--associate_instance_id.1=<port-id>`,
  `--port.security_groups.1=<sg-id>`. A parameter whose help shows `[N]` is an array and
  needs the `.1` suffix; when the array item is itself a plain string (for example
  `BatchDetachVolumes --serverinfo.[N]`), write `--serverinfo.1=<server-id>`.
- **Region** - `--cli-region=<region>` is mandatory in every command.

## Reference Documents

- `references/attach-resource-operations.md` - operation-by-operation command contract,
  parameters, preconditions and post-checks
- `references/network-topology.md` - the instance topology chain and how each hop is resolved
- `references/safety-and-confirmation.md` - state gates, confirmation script and rollback notes
- `references/iam-policies.md` - least-privilege IAM policies
- `references/cli-installation-guide.md` - KooCLI and skill-quality-cli installation
- `references/dataflow-diagram.md` - Mermaid data flow of the attach-resource flow
- `references/verification-method.md` - how the skill was verified and how to re-verify it
- `references/acceptance-criteria.md` - acceptance checklist
- `references/related-commands.md` - quick command index
- `references/error-mapping.md` - common API errors and what to do about them

## Common Errors

| Symptom | Cause | Handling |
| ------- | ----- | -------- |
| `parameter format must be '--param=value'` | space-separated parameter | rewrite as `--key=value` |
| `Operation <X> is not supported` | operation does not exist in KooCLI (for example `ShowServerInterface`) | use the documented alternative (`ListServerInterfaces` + `VPC ShowPort/v3`) |
| `VPC.0216` / resource not found | wrong subnet ID form | use the NIC `net_id` (network ID), not the `fixed_ips.subnet_id` |
| `Ecs.00xx` state error on NIC change | instance is ACTIVE | stop the instance first, then retry |
| `job status FAIL` | quota, AZ or permission problem | read `fail_reason` and the sub-job, fix, re-run the pre-flight gate |
| EIP already bound | EIP attached elsewhere | unbind first, then bind to the target port |

For the full list see `references/error-mapping.md`.