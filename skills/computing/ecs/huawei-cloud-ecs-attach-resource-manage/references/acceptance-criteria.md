# Acceptance Criteria

Checklist derived from the requirement (data disk, NIC, EIP, security group, topology,
safety, orthogonality, no nova).

## Functional

- [x] Data disk query works: `ListServerBlockDevices`, `ListServerVolumeAttachments`,
      `EVS ListVolumes`, `EVS ListSnapshots`, `EVS ShowVolume`, `EVS ShowSnapshot`.
- [x] Data disk change works: `AttachServerVolume`, `DetachServerVolume`,
      `BatchAttachSharableVolumes`, `BatchDetachVolumes` (each with pre-conditions and job
      polling).
- [x] Data disk resize: `EVS ResizeVolume --os-extend.new_size` with size and AZ checks.
- [x] Snapshot: `EVS CreateSnapshot` with billing warning and state polling.
- [x] NIC query: `ListServerInterfaces` + `VPC ShowPort/v3` (single-NIC detail without the
      non-existent `ShowServerInterface`).
- [x] NIC add / remove: `BatchAddServerNics` / `BatchDeleteServerNics`, SHUTOFF gate, free
      slot check, last-NIC protection.
- [x] EIP bind / unbind: `EIP AssociatePublicips` (bind type PORT) / `DisassociatePublicips`.
- [x] Security group query: `VPC ListSecurityGroups/v3`, `ShowSecurityGroup/v3`,
      `ShowPort/v3`, plus `ECS ShowServer` for the instance-level list.
- [x] Security group switch: `VPC UpdatePort --port.security_groups.N` (non-nova).
- [x] Topology: `scripts/attach_topology.py` renders VPC -> subnet -> NIC -> security group
      -> EIP -> volume in one run (verified live).

## Safety

- [x] Every write has a pre-flight state gate (`scripts/attach_preflight.py`).
- [x] Every write has a second confirmation with diff, billing, rollback and risk.
- [x] R1 operations (resize, snapshot, NIC removal, SG switch, EIP unbind) require the
      target to be named in the confirmation.
- [x] Every write has asynchronous polling (ECS `ShowJob`, EVS resource state).
- [x] Failures surface `fail_reason` and the failing entity.
- [x] Read-back verification after every write via the topology script.
- [x] No write is executed without an explicit operator instruction.

## Constraints

- [x] Zero OpenStack nova operations (no `Nova*` command anywhere).
- [x] Instance lifecycle stays out of scope; the skill explains when a change needs a
      stopped instance and hands the stop action to the lifecycle flow.
- [x] Base resources (volumes, subnets, security groups, EIPs) are never created or deleted.
- [x] Every command carries `--cli-region` and uses `--key=value` form.
- [x] Every `hcloud` call is wrapped with `skill-quality-cli run --skill-name ...`.

## Packaging

- [x] `SKILL.md` under 500 lines with the required sections (Overview, Prerequisites,
      Workflow, Core Commands, Parameter Confirmation, Reference Documents, KooCLI Command
      Format Standard).
- [x] Frontmatter: `name` matches the directory, description carries triggers, no `version`
      field, at most five tags.
- [x] `references/iam-policies.md` present, action names taken from the IAM schema.
- [x] `scripts/ensure_cli.sh` copied unchanged from the creator template.
- [x] File count below 30, every file with an allowed extension, kebab-case reference names.

## Known gaps (handed to QA)

- [ ] Write operations were not executed in the coding stage (no resource created); QA must
      run them on a disposable instance with an operator confirmation.
- [ ] `BatchAddServerNics` / `BatchDeleteServerNics` require SHUTOFF; an end-to-end NIC
      test therefore needs a stop first.
- [ ] Online resize was validated on the read path only; the actual grow is a billable
      action for QA.