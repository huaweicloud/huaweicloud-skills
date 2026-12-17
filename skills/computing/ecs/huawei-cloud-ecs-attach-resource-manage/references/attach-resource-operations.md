# Attach-Resource Operations - Command Contract

Every command targets KooCLI 7.3.12 and uses `--key=value` form with a mandatory
`--cli-region`. Prefix each line with the quality wrapper:

```bash
SQC="skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage --"
REGION=cn-north-4
```

No operation in this document is an OpenStack nova operation. The deprecated nova set
(`NovaListServerSecurityGroups`, `NovaShowServerInterface`, `NovaAttachInterface`,
`NovaDetachInterface`, `NovaListServerVolumes`, `NovaAssociateSecurityGroup`,
`NovaDisassociateSecurityGroup`) must never be used, even though the KooCLI service list
still shows some of them.

## Verified against KooCLI 7.3.12

The following operations were confirmed present with `hcloud <Service> <Operation> --help`:

| Service | Operations used by this skill |
| ------- | ----------------------------- |
| ECS | `ListServerBlockDevices`, `ShowServerBlockDevice`, `ListServerVolumeAttachments`, `AttachServerVolume`, `DetachServerVolume`, `BatchAttachSharableVolumes`, `BatchDetachVolumes`, `ListServerInterfaces`, `BatchAddServerNics`, `BatchDeleteServerNics`, `ChangeServerNetworkInterface`, `UpdateServerInterface`, `ListServersDetails`, `ShowServer`, `ShowServerAttachableNicNum`, `ShowJob` |
| EVS | `ListVolumes`, `ShowVolume`, `ResizeVolume`, `CreateSnapshot`, `ListSnapshots`, `ShowSnapshot` |
| VPC | `ListSecurityGroups/v3`, `ShowSecurityGroup/v3`, `ListSubnets`, `ShowSubnet`, `ListVpcs/v3`, `ShowVpc/v3`, `ShowPort/v3`, `UpdatePort` |
| EIP | `ListPublicips/v3`, `ShowPublicip/v3`, `AssociatePublicips`, `DisassociatePublicips` |

Operations named in the original requirement that **do not exist** in KooCLI 7.3.12 and
therefore must not be written into a command:

| Requested | Reality | Replacement used here |
| --------- | ------- | --------------------- |
| `ECS AttachServerNic` | not present in ECS | `ECS BatchAddServerNics` |
| `ECS DetachServerNic` | not present in ECS | `ECS BatchDeleteServerNics` |
| `ECS ShowServerInterface` | listed but rejected: `Operation ShowServerInterface is not supported` | `ECS ListServerInterfaces` + `VPC ShowPort/v3` |
| `ECS AssociateServerVirtualIp` | not present in ECS | `EIP AssociatePublicips` (bind type `PORT`) |
| `ECS ChangeSecurityGroups` | not present on ECS | `VPC UpdatePort --port.security_groups.N` |
| `ECS ChangeServerNetworkInterface` | exists, but **only updates the NIC IP address**, not security groups | used only for IP changes, not for the SG switch |

`ChangeServerNetworkInterface` was verified with its help text: *"update the attributes of a
specified NIC for an ECS. Currently, only the NIC IP address can be updated."* It takes
`--port_id`, `--server_id`, `--ip_address`, `--subnet_id`, `--ipv6_address` - there is no
security-group parameter. `UpdateServerInterface` only toggles
`--interface_attachment.delete_on_termination`.

## Data disk

### Query

```bash
$SQC hcloud ECS ListServerVolumeAttachments --cli-region=$REGION --server_id=<server-id>
$SQC hcloud ECS ListServerBlockDevices    --cli-region=$REGION --server_id=<server-id>
$SQC hcloud ECS ShowServerBlockDevice     --cli-region=$REGION --server_id=<server-id> --volume_id=<volume-id>
$SQC hcloud EVS ListVolumes               --cli-region=$REGION --server_id=<server-id>
$SQC hcloud EVS ShowVolume                --cli-region=$REGION --volume_id=<volume-id>
$SQC hcloud EVS ListSnapshots             --cli-region=$REGION --volume_id=<volume-id>
$SQC hcloud EVS ShowSnapshot              --cli-region=$REGION --snapshot_id=<snapshot-id>
```

`ListServerBlockDevices` also returns `attachableQuantity.free_blk` / `free_disk` /
`free_scsi` - the remaining attach slots. `ListServerVolumeAttachments` is the legacy
view; prefer `ListServerBlockDevices` for the device name, boot index and bus type.

### Attach one disk

```bash
$SQC hcloud ECS AttachServerVolume --cli-region=$REGION \
  --server_id=<server-id> \
  --volumeAttachment.volumeId=<volume-id> \
  [--volumeAttachment.device=/dev/vdb] \
  [--dry_run=true]
```

- Volume must be `available`, in the same AZ as the instance, and `free_blk > 0`.
- `--dry_run=true` is a server-side pre-check; it does not attach anything.
- Returns `job_id` - poll with `ECS ShowJob`.

### Detach one disk

```bash
$SQC hcloud ECS DetachServerVolume --cli-region=$REGION \
  --server_id=<server-id> --volume_id=<volume-id> --delete_flag=0
```

- `--delete_flag=0` keeps the volume, `1` deletes it after detaching. Always default to 0;
  deleting the disk is an R1 action and needs its own confirmation.
- Refuse to detach the boot disk (`bootIndex == 0` in `ListServerBlockDevices`).
- Returns `job_id`.

### Shared disk to many instances

```bash
$SQC hcloud ECS BatchAttachSharableVolumes --cli-region=$REGION \
  --volume_id=<shared-volume-id> \
  --serverinfo.1.server_id=<server-id-a> [--serverinfo.1.device=/dev/vdb] \
  --serverinfo.2.server_id=<server-id-b>
```

The volume must have `multiattach` enabled. `--serverinfo.N.device` is required for Xen
instances; for KVM it is optional but must not collide with an existing device name.

### Batch detach volumes

```bash
$SQC hcloud ECS BatchDetachVolumes --cli-region=$REGION \
  --volume_id=<volume-id> --serverinfo.1=<server-id-a> --serverinfo.2=<server-id-b>
```

`--serverinfo.[N]` here is an array of plain strings (server IDs) - write
`--serverinfo.1=<server-id>`, not `--serverinfo.1.server_id=<server-id>`.

### Resize (billable, R1)

```bash
$SQC hcloud EVS ResizeVolume --cli-region=$REGION \
  --volume_id=<volume-id> --os-extend.new_size=<target-GiB>
```

- `--os-extend.new_size` is the real parameter name (help shows it as `--os-extend.new_size`).
- Target must exceed the current size and stay below the data disk ceiling (32768 GiB;
  system disk ceiling is 1024 GiB).
- Online resize requires the volume to be `in-use` and the instance `ACTIVE`.
- Shrinking is not supported - state this before confirming.

### Snapshot (billable, R1)

```bash
$SQC hcloud EVS CreateSnapshot --cli-region=$REGION \
  --snapshot.volume_id=<volume-id> --snapshot.name=<name> \
  [--snapshot.description=<text>] [--snapshot.force=false]
```

`--snapshot.force=true` allows a snapshot while the volume is `attaching`; default is
`false`. Snapshot names must not start with `autobk_snapshot_` (reserved for backups).

## NIC

### Query

```bash
$SQC hcloud ECS ListServerInterfaces       --cli-region=$REGION --server_id=<server-id>
$SQC hcloud ECS ShowServerAttachableNicNum --cli-region=$REGION --server_id=<server-id>
$SQC hcloud VPC ShowPort/v3                --cli-region=$REGION --port_id=<port-id>
```

`ListServerInterfaces` returns `interfaceAttachments[].port_id`, `mac_addr`, `net_id`
(the VPC subnet / network ID), `fixed_ips[]` and `delete_on_termination`, plus
`attachableQuantity.free_nic`.

### Add

```bash
$SQC hcloud ECS BatchAddServerNics --cli-region=$REGION \
  --server_id=<server-id> \
  --nics.1.subnet_id=<net-id> \
  [--nics.1.security_groups.1.id=<sg-id>] \
  [--nics.1.ip_address=<ip>] \
  [--nics.1.ipv6_enable=true] \
  [--nics.1.port_id=<pre-created-port>]
```

- The instance must be **SHUTOFF**.
- `--nics.1.subnet_id` is the `net_id` reported by `ListServerInterfaces`, which equals the
  VPC subnet ID returned by `VPC ShowSubnet --subnet_id=<net-id>`.
- `free_nic` must be greater than zero.

### Remove

```bash
$SQC hcloud ECS BatchDeleteServerNics --cli-region=$REGION \
  --server_id=<server-id> --nics.1.id=<port-id>
```

- The instance must be **SHUTOFF**.
- Refuse to remove the last remaining NIC.
- Removing a NIC destroys the port and its private IP. `--interface_attachment
  .delete_on_termination` only decides whether the port goes with the instance; it does not
  protect the NIC from this call.

## EIP

```bash
$SQC hcloud EIP ListPublicips/v3      --cli-region=$REGION --associate_instance_id.1=<port-id>
$SQC hcloud EIP ShowPublicip/v3       --cli-region=$REGION --publicip_id=<eip-id>
$SQC hcloud EIP AssociatePublicips    --cli-region=$REGION \
  --publicip_id=<eip-id> \
  --publicip.associate_instance_type=PORT \
  --publicip.associate_instance_id=<port-id>
$SQC hcloud EIP DisassociatePublicips --cli-region=$REGION --publicip_id=<eip-id>
```

- Bind always targets a **port**, not a bare server: the EIP must be attached to the NIC
  that carries the traffic. Resolve the port from the topology.
- The filter parameter is an array - `--associate_instance_id.1=<port-id>`; passing
  `--associate_instance_id=<port-id>` is rejected with `Invalid parameter`.
- Unbinding drops all inbound access through that IP - treat as R1, confirm explicitly.

## Security group

### Query current groups

```bash
$SQC hcloud VPC ListSecurityGroups/v3 --cli-region=$REGION --limit=20 [--name.1=<name>]
$SQC hcloud VPC ShowSecurityGroup/v3  --cli-region=$REGION --security_group_id=<sg-id>
$SQC hcloud VPC ShowPort/v3           --cli-region=$REGION --port_id=<port-id>
```

`ShowPort` returns `port.security_groups` as an **array of IDs** (strings, not objects);
`ShowSecurityGroup/v3` resolves each ID to a name and rule list. The instance-level view
also comes from `ECS ShowServer`, which reports `server.security_groups[].id/.name`.

### Switch

```bash
$SQC hcloud VPC UpdatePort --cli-region=$REGION \
  --port_id=<port-id> \
  --port.security_groups.1=<target-sg-id> \
  [--port.security_groups.2=<second-sg-id>]
```

- This is the non-nova way to change the security groups of a NIC.
- `--port.security_groups` replaces the whole list: any group not listed is removed. Show
  the before/after list to the user before executing.
- A wrong group cuts the instance off the network - R1, explicit confirmation, and warn
  that the operator may lose SSH/RDP access and need the console.
- `VPC UpdatePort/v3` is **not** a valid operation name; the versioned form only exists for
  read operations such as `ShowPort/v3`. Use plain `UpdatePort`.

## Async job

```bash
$SQC hcloud ECS ShowJob --cli-region=$REGION --job_id=<job-id>
```

ECS attach/detach/NIC writes return `job_id`. EVS writes return a `job_id` too, but KooCLI
has no EVS job operation, so verify EVS operations by reading the resource state.