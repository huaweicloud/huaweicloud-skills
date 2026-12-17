```mermaid
flowchart TD
    A["Operator request<br/>(disk / NIC / EIP / security group)"] --> B["Step 0<br/>ensure_cli.sh + hcloud configure list"]
    B --> C{"profile valid?"}
    C -- no --> C1["Stop: ask user to set AK/SK out of band<br/>(never in chat)"]
    C -- yes --> D["Step 1<br/>attach_topology.py<br/>instance -> NIC -> VPC/subnet/SG/EIP -> volume"]
    D --> E["Step 2<br/>attach_preflight.py --operation=<op><br/>state + quota + AZ + size checks"]
    E --> F{"blockers?"}
    F -- yes --> F1["Report blockers<br/>do not call the write API"]
    F -- no --> G["Step 3<br/>second confirmation<br/>show diff, billing, rollback, risk"]
    G --> H{"explicit confirm?"}
    H -- no --> H1["Stop, keep everything unchanged"]
    H -- yes --> I["Step 4<br/>one write API call<br/>(ECS / EVS / VPC / EIP)"]
    I --> J{"job_id returned?"}
    J -- "ECS write" --> K["poll ECS ShowJob<br/>until SUCCESS / FAIL"]
    J -- "EVS write" --> L["poll resource state<br/>EVS ShowVolume / ListSnapshots"]
    K --> M["Step 6<br/>attach_topology.py read-back"]
    L --> M
    M --> N["Report: applied / not applied / partial<br/>+ fail_reason when failed"]
```

Data touched along the path:

| Layer | Read | Write |
| ----- | ---- | ----- |
| ECS | `ShowServer`, `ListServersDetails`, `ListServerBlockDevices`, `ListServerVolumeAttachments`, `ListServerInterfaces`, `ShowServerAttachableNicNum`, `ShowJob` | `AttachServerVolume`, `DetachServerVolume`, `BatchAttachSharableVolumes`, `BatchDetachVolumes`, `BatchAddServerNics`, `BatchDeleteServerNics` |
| EVS | `ListVolumes`, `ShowVolume`, `ListSnapshots`, `ShowSnapshot` | `ResizeVolume`, `CreateSnapshot` |
| VPC | `ShowPort/v3`, `ShowSubnet`, `ShowVpc/v3`, `ListVpcs/v3`, `ListSecurityGroups/v3`, `ShowSecurityGroup/v3` | `UpdatePort` (security groups) |
| EIP | `ListPublicips/v3`, `ShowPublicip/v3` | `AssociatePublicips`, `DisassociatePublicips` |

No nova operation appears in the diagram, by design.