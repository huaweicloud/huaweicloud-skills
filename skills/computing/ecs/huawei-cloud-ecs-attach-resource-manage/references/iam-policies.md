# IAM Policies

Least-privilege permissions for ECS attach-resource management. Every action name below
was read from the IAM authorization schema (`IAM GetAuthorizationSchemaV5 --service_code=ecs|evs|vpc|eip`)
and copied verbatim - do not re-case or normalise them.

## Built-in roles (simplest)

| Flow | Built-in role |
| ---- | ------------- |
| Query attach resources only | `ECS ReadOnlyAccess` + `EVS ReadOnlyAccess` + `VPC ReadOnlyAccess` + `EIP ReadOnlyAccess` |
| Data disk attach / detach | `ECS FullAccess` + `EVS ReadOnlyAccess` + `VPC ReadOnlyAccess` |
| Data disk resize / snapshot | `ECS ReadOnlyAccess` + `EVS FullAccess` + `VPC ReadOnlyAccess` |
| NIC add / remove | `ECS FullAccess` + `VPC ReadOnlyAccess` |
| EIP bind / unbind | `EIP FullAccess` + `VPC ReadOnlyAccess` + `ECS ReadOnlyAccess` |
| Security group switch | `VPC FullAccess` + `ECS ReadOnlyAccess` |

## Fine-grained policy - read-only view

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:servers:get",
        "ecs:servers:list",
        "ecs:cloudServers:listServerBlockDevices",
        "ecs:cloudServers:listServerVolumeAttachments",
        "ecs:cloudServers:listServerInterfaces"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "evs:volumes:list",
        "evs:volumes:get",
        "evs:snapshots:list",
        "evs:snapshots:get"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "vpc:vpcs:list",
        "vpc:vpcs:get",
        "vpc:subnets:list",
        "vpc:subnets:get",
        "vpc:ports:list",
        "vpc:ports:get",
        "vpc:securityGroups:list",
        "vpc:securityGroups:get"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "eip:publicIps:list",
        "eip:publicIps:get"
      ],
      "Resource": "*"
    }
  ]
}
```

## Fine-grained policy - change operations

Add only the block of the operation you intend to run.

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:serverVolumeAttachments:create",
        "ecs:serverVolumeAttachments:delete"
      ],
      "Resource": "*"
    }
  ]
}
```

| Operation | Additional actions |
| --------- | ------------------ |
| Attach data disk | `ecs:serverVolumeAttachments:create` |
| Detach data disk | `ecs:serverVolumeAttachments:delete` |
| Batch attach shared volume | `ecs:serverVolumeAttachments:create` |
| Batch detach volumes | `ecs:serverVolumeAttachments:delete` |
| Resize data disk | `evs:volumes:resize` |
| Create snapshot | `evs:snapshots:create` |
| Add NIC | `ecs:cloudServers:addNics` |
| Remove NIC | `ecs:cloudServerNics:delete` |
| Bind EIP | `eip:publicIps:associateInstance` |
| Unbind EIP | `eip:publicIps:disassociateInstance` |
| Switch security group | `vpc:ports:update` |

## Notes

- `ECS ShowJob` (asynchronous task polling) has **no dedicated IAM action**: the IAM
  authorization schema for the ECS service exposes no `*job*` action. Polling a job is
  covered by the permission of the operation that produced it, so no extra grant is needed.
- `ecs:serverInterfaces:attach` / `ecs:serverInterfaces:detach` exist in the schema as the
  generic NIC grant; the batch NIC calls used here are covered by
  `ecs:cloudServers:addNics` and `ecs:cloudServerNics:delete`.
- Security-group switching goes through the port API, so it needs `vpc:ports:update` - not
  a security-group write action.
- Never grant `ECS FullAccess` to a role that only needs the read-only view.
- Cross-project access: the instance, its volumes, its subnets and its EIP must all belong
  to the same project; a policy is evaluated per project.