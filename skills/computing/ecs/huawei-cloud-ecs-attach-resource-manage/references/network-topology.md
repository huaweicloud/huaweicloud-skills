# Instance Network Topology

`scripts/attach_topology.py` walks the attach chain from the instance outward and prints
it as a tree (or as JSON with `--format=json`). Every hop was verified live against
KooCLI 7.3.12; the IDs printed by the script are the IDs to feed into the write commands.

## The chain

```
ECS instance (ShowServer)
├── NIC / port (ListServerInterfaces.interfaceAttachments[].port_id)
│   ├── VPC        (VPC ShowPort/v3 -> port.vpc_id -> VPC ShowVpc/v3)
│   ├── Subnet     (VPC ShowPort/v3 -> port.virsubnet_id -> VPC ShowSubnet)
│   ├── Security   (VPC ShowPort/v3 -> port.security_groups[] -> VPC ShowSecurityGroup/v3)
│   └── EIP        (EIP ListPublicips/v3 --associate_instance_id.1=<port-id>)
└── Data disk (ListServerBlockDevices.volumeAttachments[])
    ├── Volume detail (EVS ShowVolume -> status / size / volume_type)
    └── Snapshots     (EVS ListSnapshots --volume_id=<volume-id>)
```

## Hop-by-hop resolution

| Hop | Command | Field used next |
| --- | ------- | --------------- |
| Instance | `hcloud ECS ShowServer --cli-region=cn-north-4 --server_id=<id>` | `server.name`, `server.status`, `OS-EXT-AZ:availability_zone` |
| NIC list | `hcloud ECS ListServerInterfaces --cli-region=cn-north-4 --server_id=<id>` | `interfaceAttachments[].port_id`, `mac_addr`, `net_id`, `fixed_ips[]` |
| Port | `hcloud VPC ShowPort/v3 --cli-region=cn-north-4 --port_id=<port-id>` | `port.vpc_id`, `port.virsubnet_id`, `port.security_groups[]` |
| VPC | `hcloud VPC ShowVpc/v3 --cli-region=cn-north-4 --vpc_id=<vpc-id>` | `vpc.name`, `vpc.cidr` |
| Subnet | `hcloud VPC ShowSubnet --cli-region=cn-north-4 --subnet_id=<net-id>` | `subnet.name`, `subnet.cidr` |
| Security group | `hcloud VPC ShowSecurityGroup/v3 --cli-region=cn-north-4 --security_group_id=<sg-id>` | `security_group.name` |
| EIP | `hcloud EIP ListPublicips/v3 --cli-region=cn-north-4 --associate_instance_id.1=<port-id>` | `publicips[].public_ip_address`, `status`, `bandwidth.size` |
| Block devices | `hcloud ECS ListServerBlockDevices --cli-region=cn-north-4 --server_id=<id>` | `volumeAttachments[].volumeId`, `device`, `bootIndex`, `size` |
| Volume | `hcloud EVS ShowVolume --cli-region=cn-north-4 --volume_id=<id>` | `volume.status`, `volume.size`, `volume.volume_type` |
| Snapshots | `hcloud EVS ListSnapshots --cli-region=cn-north-4 --volume_id=<id> --limit=100` | snapshot count |

## ID pitfall: `net_id` vs `fixed_ips[].subnet_id`

`ListServerInterfaces` reports two identifiers per NIC:

- `net_id` - the VPC subnet (network) ID. This is what `VPC ShowSubnet --subnet_id=`
  expects.
- `fixed_ips[].subnet_id` - the neutron subnet object ID, which is **not** the ID that
  `VPC ShowSubnet` accepts (it returns `VPC.0216 resource could not be found`).

Use `net_id` (equivalently `port.virsubnet_id`) whenever a subnet ID is needed, including
`--nics.1.subnet_id` when adding a NIC.

## Port fields worth reading

`VPC ShowPort/v3` returns, among others:

- `security_groups` - array of security-group IDs (strings).
- `virsubnet_id` and `vpc_id` - direct links to the subnet and VPC; no extra lookups needed.
- `device_id` - the instance ID that owns the port (`device_owner` starts with `compute:`).
- `mac_address`, `private_ips[]`, `status`, `vpc_tenant_id`.

## Example output

```
instance ecs-skill-winodws-wangjie (ed38497b-...)  state=ACTIVE  az=cn-north-4a
NICs (free_nic=3)
  - port b0173b59-...  mac=fa:16:3e:79:d1:72  ip=192.168.0.161
      vpc    : vpc-skills-test (b0da0157-...) 192.168.0.0/24
      subnet : subnet-skill-test (962025de-...) 192.168.0.0/24
      sg     : skill-test-sg(44ffabd8-...)
      eip    : 120.46.139.219 ACTIVE 5M ecs-skill-winodws-wangjie-bandwidth-f86a
Data disks (free_disk=23)
  - 95b168a1-...  /dev/vda  120GiB  GPSSD  status=in-use  snapshots=0  (system disk)
```

## Using the topology for changes

- **Which port to bind an EIP to** - the topology lists one entry per NIC; pick the NIC
  whose subnet carries the traffic, then use its `port_id`.
- **Which subnet to add a NIC into** - reuse the `subnet.id` of an existing NIC (same VPC)
  unless the user names another subnet.
- **Which disk is safe to detach** - anything with `boot_index != 0`. The line marked
  `(system disk)` is the boot disk and must never be detached.
- **What the security group switch will change** - compare `sg` in the topology (before)
  with the target group (after) and present both lists to the user.

## Degradation

If any hop cannot be read (permission denied, deleted resource), the script keeps the hop
with empty fields instead of failing the whole tree; `ok` stays true and the missing values
are printed as `-`. A failed `ShowServer` returns `{"ok": false, "error": ...}` with exit
code 2.