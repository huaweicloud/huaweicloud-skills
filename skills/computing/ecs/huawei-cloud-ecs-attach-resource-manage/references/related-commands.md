# Related Commands - Quick Index

One line per action. Prefix everything with
`skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage --`
and use `--key=value` form.

`REGION=cn-north-4`

## Read

```bash
hcloud ECS ShowServer                     --cli-region=$REGION --server_id=<id>
hcloud ECS ListServersDetails             --cli-region=$REGION --name=<name> --limit=1
hcloud ECS ListServerBlockDevices         --cli-region=$REGION --server_id=<id>
hcloud ECS ListServerVolumeAttachments    --cli-region=$REGION --server_id=<id>
hcloud ECS ShowServerBlockDevice          --cli-region=$REGION --server_id=<id> --volume_id=<vol>
hcloud ECS ListServerInterfaces           --cli-region=$REGION --server_id=<id>
hcloud ECS ShowServerAttachableNicNum     --cli-region=$REGION --server_id=<id>
hcloud EVS ListVolumes                    --cli-region=$REGION --server_id=<id>
hcloud EVS ShowVolume                     --cli-region=$REGION --volume_id=<vol>
hcloud EVS ListSnapshots                  --cli-region=$REGION --volume_id=<vol>
hcloud EVS ShowSnapshot                   --cli-region=$REGION --snapshot_id=<snap>
hcloud VPC ShowPort/v3                    --cli-region=$REGION --port_id=<port>
hcloud VPC ShowSubnet                     --cli-region=$REGION --subnet_id=<net-id>
hcloud VPC ShowVpc/v3                     --cli-region=$REGION --vpc_id=<vpc>
hcloud VPC ListVpcs/v3                    --cli-region=$REGION --limit=20
hcloud VPC ListSecurityGroups/v3          --cli-region=$REGION --limit=20
hcloud VPC ShowSecurityGroup/v3           --cli-region=$REGION --security_group_id=<sg>
hcloud EIP ListPublicips/v3               --cli-region=$REGION --associate_instance_id.1=<port>
hcloud EIP ShowPublicip/v3                --cli-region=$REGION --publicip_id=<eip>
hcloud ECS ShowJob                        --cli-region=$REGION --job_id=<job>
```

## Write

```bash
hcloud ECS AttachServerVolume          --cli-region=$REGION --server_id=<id> --volumeAttachment.volumeId=<vol> [--volumeAttachment.device=/dev/vdb] [--dry_run=true]
hcloud ECS DetachServerVolume          --cli-region=$REGION --server_id=<id> --volume_id=<vol> --delete_flag=0
hcloud ECS BatchAttachSharableVolumes  --cli-region=$REGION --volume_id=<shared-vol> --serverinfo.1.server_id=<id>
hcloud ECS BatchDetachVolumes          --cli-region=$REGION --volume_id=<vol> --serverinfo.1=<id>
hcloud EVS ResizeVolume                --cli-region=$REGION --volume_id=<vol> --os-extend.new_size=<GiB>
hcloud EVS CreateSnapshot              --cli-region=$REGION --snapshot.volume_id=<vol> --snapshot.name=<name>
hcloud ECS BatchAddServerNics          --cli-region=$REGION --server_id=<id> --nics.1.subnet_id=<net-id>
hcloud ECS BatchDeleteServerNics       --cli-region=$REGION --server_id=<id> --nics.1.id=<port>
hcloud EIP AssociatePublicips          --cli-region=$REGION --publicip_id=<eip> --publicip.associate_instance_type=PORT --publicip.associate_instance_id=<port>
hcloud EIP DisassociatePublicips       --cli-region=$REGION --publicip_id=<eip>
hcloud VPC UpdatePort                  --cli-region=$REGION --port_id=<port> --port.security_groups.1=<sg>
```

## Bundled scripts

```bash
python3 scripts/attach_topology.py   --server-id=<id> --region=cn-north-4 [--format=json]
python3 scripts/attach_preflight.py  --server-id=<id> --operation=<op> --region=cn-north-4 [--json]
```

## Formats that are rejected

| Written | Error | Correct form |
| ------- | ----- | ------------ |
| `--server_id <id>` | `The <id> parameter format must be '--param=value'` | `--server_id=<id>` |
| `--associate_instance_id=<port>` | `Invalid parameter: associate_instance_id` | `--associate_instance_id.1=<port>` |
| `--serverinfo.1.server_id=<id>` on `BatchDetachVolumes` | wrong shape for that API | `--serverinfo.1=<id>` |
| `hcloud VPC UpdatePort/v3` | `Operation UpdatePort/v3 is not supported` | `hcloud VPC UpdatePort` |
| `hcloud ECS ShowServerInterface` | `Operation ShowServerInterface is not supported` | `hcloud ECS ListServerInterfaces` + `VPC ShowPort/v3` |