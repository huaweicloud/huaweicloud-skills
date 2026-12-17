# Error Mapping

How to read the errors this skill can produce and what to do about them. Never retry a
failing write blindly - fix the cause, re-run the pre-flight gate, then execute once.

## KooCLI / syntax level

| Message | Cause | Fix |
| ------- | ----- | --- |
| `The <value> parameter format must be '--param=value'` | space-separated parameter | rewrite as `--key=value` |
| `Operation <Op> is not supported. You may want to select one of the following operations` | the operation does not exist in this KooCLI version | use the replacement from `attach-resource-operations.md`; never switch to the suggested `Nova*` variant |
| `Invalid parameter: associate_instance_id` | array parameter written without an index | `--associate_instance_id.1=<port-id>` |
| `Exec format error` / `cannot execute binary file` | KooCLI binary built for another platform/arch | reinstall the matching package (see `cli-installation-guide.md`) |
| `Missing credentials` / `authenticate failed` | no active profile, or expired temporary credentials | fix credentials out of band, then `hcloud configure list` |

## VPC / EIP API level

| Code | Message | Cause | Fix |
| ---- | ------- | ----- | --- |
| `VPC.0216` | `The resource could not be found` | wrong ID form - typically a neutron subnet ID passed as a VPC subnet ID | use the NIC `net_id` / `port.virsubnet_id` |
| `VPC.0211` / `VPC.0202` | address or CIDR conflict | NIC IP or subnet mismatch | omit `--nics.1.ip_address` and let the service allocate |
| `EIP.0302` | public IP already bound | EIP attached elsewhere | unbind from the current instance/port first |
| `EIP.0401` | public IP not found | wrong EIP ID or wrong region | re-read `ListPublicips/v3` in the same region |
| `VPC.0702` | port in use / cannot update | port is not owned by the instance, or status is DOWN | confirm `port.device_id` equals the instance before updating |

## ECS API level

| Symptom | Cause | Fix |
| ------- | ----- | --- |
| attach volume rejected with a state error | volume not `available`, or already attached | `EVS ShowVolume` and fix the state |
| attach volume rejected with an AZ error | volume AZ differs from the instance AZ | use a volume in the instance AZ |
| NIC add/remove rejected | instance is ACTIVE | stop the instance first (lifecycle flow), then retry |
| `free_nic` / `free_blk` exhausted | instance hit its attach ceiling | detach something or use a larger flavor |
| detach volume rejected | volume is the boot disk, or not attached to this instance | check `bootIndex` and `server_id` |
| job `FAIL` with `fail_reason` | quota, permission or transient service error | read the reason, fix, re-run the gate |

Reading a failed job:

```bash
skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- \
  hcloud ECS ShowJob --cli-region=cn-north-4 --job_id=<job-id>
```

Report `status`, `fail_reason` and the failing sub-job (`entities.sub_jobs_status`). Do not
translate the raw reason into a different meaning.

## EVS API level

| Symptom | Cause | Fix |
| ------- | ----- | --- |
| resize rejected: target <= current | shrink attempt | shrinking is unsupported - state that to the user |
| resize rejected above the ceiling | data disk limit 32768 GiB, system disk 1024 GiB | choose a valid target |
| snapshot create rejected while `attaching` | `force=false` default | wait, or confirm and use `--snapshot.force=true` |
| EVS write returns `job_id` but no job query exists | KooCLI has no EVS `ShowJob` | poll `EVS ShowVolume` / `EVS ListSnapshots` instead |

## Permission level

| Symptom | Cause | Fix |
| ------- | ----- | --- |
| `403` / `not authorized` on a read | missing `*:list` / `*:get` action | add the action from `iam-policies.md` |
| `403` on a write | missing the operation action | add exactly the action for that operation |
| read fails only for VPC/EIP | the instance, volume or EIP belongs to another project | align the project or the credentials |

## Rule of thumb

`state error` -> fix the resource state; `not found` -> fix the ID form; `already
attached/bound` -> unbind/detach first; `403` -> IAM; `job FAIL` -> read the reason and
report it, do not retry with guessed parameters.