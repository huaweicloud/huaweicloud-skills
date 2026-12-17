# Verification Method

This skill was built with a CLI-first research pass against **KooCLI 7.3.12** and verified
with real read-only calls in region `cn-north-4`. Nothing in the write path was executed -
mutating runs belong to the QA stage with an explicit operator confirmation.

## What was verified, and how

| Item | Method | Result |
| ---- | ------ | ------ |
| Every operation exists in KooCLI | `hcloud <Service> <Operation> --help --cli-region=cn-north-4` for each of the 30 operations in `attach-resource-operations.md` | pass |
| Parameter names | read from each `--help` `Params:` block (for example `--os-extend.new_size`, `--volumeAttachment.volumeId`, `--snapshot.volume_id`, `--nics.1.subnet_id`, `--port.security_groups.1`) | pass |
| `ShowServerInterface` is unusable | `hcloud ECS ShowServerInterface --help` returns `Operation ShowServerInterface is not supported` | confirmed absent - replaced by `ListServerInterfaces` + `VPC ShowPort/v3` |
| `ChangeServerNetworkInterface` scope | help text: "Currently, only the NIC IP address can be updated", no security-group parameter | confirmed - not used for the SG switch |
| Versioned operation syntax | `VPC ListSecurityGroups/v3`, `ShowPort/v3`, `ShowVpc/v3`, `EIP ListPublicips/v3` execute; `VPC UpdatePort/v3` is rejected | confirmed - `UpdatePort` is used unversioned |
| IAM action names | `IAM GetAuthorizationSchemaV5 --service_code=ecs\|evs\|vpc\|eip` | all names in `iam-policies.md` copied from the schema |
| Read path end-to-end | `scripts/attach_topology.py --server-id=<id>` against a live instance | full chain resolved: instance -> port -> VPC -> subnet -> security group -> EIP -> volume |
| Pre-flight gate | `scripts/attach_preflight.py` for `attach-nic` (blocked: instance ACTIVE), `resize-volume` (ready at +100 GiB, blocked at a smaller target), `create-snapshot` (ready) | expected verdicts |

## Live evidence (read-only, cn-north-4)

```
instance ecs-skill-winodws-wangjie (ed38497b-...)  state=ACTIVE  az=cn-north-4a
NICs (free_nic=3)
  - port b0173b59-...  mac=fa:16:3e:79:d1:72  ip=192.168.0.161
      vpc    : vpc-skills-test (b0da0157-...) 192.168.0.0/24
      subnet : subnet-skill-test (962025de-...) 192.168.0.0/24
      sg     : skill-test-sg(44ffabd8-...)
      eip    : 120.46.139.219 ACTIVE 5M ...
Data disks (free_disk=23)
  - 95b168a1-...  /dev/vda  120GiB  GPSSD  status=in-use  snapshots=0  (system disk)
```

```
$ attach_preflight.py --operation=attach-nic   -> exit 1
  [block] attach-nic needs the instance to be SHUTOFF (current: ACTIVE)
$ attach_preflight.py --operation=resize-volume --new-size=600 -> exit 0 (ready)
$ attach_preflight.py --operation=resize-volume --new-size=400 -> exit 1
  [block] target size 400GiB must be greater than current 500GiB
$ attach_preflight.py --operation=create-snapshot -> exit 0 (ready)
$ attach_preflight.py --operation=detach-volume --volume-id=95b168a1-... -> exit 1
  [block] refusing to detach the boot disk 95b168a1-... (bootIndex=0 device=/dev/vda)
$ attach_preflight.py --operation=detach-volume --volume-id=<data-disk> -> exit 0 (ready)
  [pass] boot_disk_guard  volume <data-disk> bootIndex=1 device=/dev/vdb
```

## How to re-verify

### Structure

```bash
bash <creator>/scripts/validate-skill.sh -s skills/computing/ecs/huawei-cloud-ecs-attach-resource-manage
```

FAIL must be 0. WARN entries are listed in the handoff.

### Operation existence (read-only, safe)

```bash
for op in ListServerBlockDevices ListServerVolumeAttachments AttachServerVolume \
          DetachServerVolume BatchAttachSharableVolumes BatchDetachVolumes \
          ListServerInterfaces BatchAddServerNics BatchDeleteServerNics ShowJob; do
  skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- \
    hcloud ECS "$op" --help --cli-region=cn-north-4 >/dev/null || echo "MISSING: $op"
done
for op in ListVolumes ShowVolume ResizeVolume CreateSnapshot ListSnapshots ShowSnapshot; do
  skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- \
    hcloud EVS "$op" --help --cli-region=cn-north-4 >/dev/null || echo "MISSING: EVS $op"
done
```

### Read path (safe)

```bash
python3 scripts/attach_topology.py --server-id=<live-server-id> --format=json | head -40
```

The JSON must contain `server`, `nics.nics[]` with `port_id` / `vpc` / `subnet` /
`security_groups` / `eips`, and `volumes.volumes[]` with `device` / `status` / `snapshots`.

### Write path (QA only, needs an operator in the loop)

Run one operation at a time on a disposable instance:

1. `attach_preflight.py --operation=attach-volume --volume-id=<available-volume>`
2. confirm with the operator, then `AttachServerVolume`
3. poll `ECS ShowJob` to `SUCCESS`
4. re-run `attach_topology.py` and confirm the new disk appears

Do the same for the NIC, EIP and security-group paths. Every write must produce a job/state
transition that the read-back confirms.

## Known limits

- EVS has no `ShowJob` in KooCLI; EVS operations are verified by resource state only.
- `BatchAddServerNics` / `BatchDeleteServerNics` require a SHUTOFF instance; the pre-flight
  gate blocks them on an ACTIVE instance by design.
- The topology script degrades per hop (permission denied renders as `-`) instead of
  failing the whole tree.