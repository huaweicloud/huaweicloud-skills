# Data Flow Diagram

## Overall flow

```mermaid
flowchart TD
    A[User request] --> B[Classify intent]
    B -->|Query / Diagnose R3| C[Run read-only hcloud IAM command]
    C --> C2[JSON result]
    C2 --> D[Format / report]
    D --> E[Quality report via skill-quality-cli run]

    B -->|Manage R2 create| F[Pre-check: list to avoid duplicate]
    F --> G[Show command + resource preview]
    G --> G1{User confirms?}
    G1 -- No --> H[Cancel]
    G1 -- Yes --> I[Run write command]
    I --> J[Verify via read-back query]
    J --> D

    B -->|Manage R1 delete| K[Enumerate impacted resources]
    K --> L[Show impact list + irreversible warning]
    L --> L1{User confirms?}
    L1 -- No --> H
    L1 -- Yes --> I
```

## SK handling for create AK/SK

```mermaid
flowchart LR
    A[CreatePermanentAccessKey] --> B[Response contains SK]
    B --> C[Show SK once]
    C --> D[Never log / persist / echo again]
```

## Pre-check → verify pattern for all write actions

```mermaid
flowchart LR
    A[list_users / list_groups / list_policies / list_agencies] --> B[Confirm target & uniqueness]
    B --> C[Run write command]
    C --> D[show_user / get_policy / list to confirm]
```

## Provision path (Python SDK — `huawei_add_iam_user_to_group`, `huawei_provision_iam_user`)

```mermaid
flowchart TD
    A[Provision request: user name + group name] --> B[Build plan: which resources to create or reuse]
    B --> C[Validate input locally: name format, --confirm gate, --dry-run]
    C -->|--dry-run| C1[Print planned actions, exit 0 — no client, zero API calls]
    C -->|write without --confirm| C2[Exit 2 — no client, zero API calls]
    C -->|confirmed| D[Build SDK client: AK/SK or temporary AK/SK + HTTP config]
    D --> E[ListUsersV5 / ListGroupsV5 — resolve name to ID]
    E -->|found| F[Reuse existing user / group: reused=true]
    E -->|not found| G[CreateUserV5 / CreateGroupV5]
    G -->|409 already exists| G1[Re-query by name, reuse: reused=true]
    G -->|created| H[AddUserToGroupV5]
    F --> H
    G1 --> H
    H -->|409 already member| H1[Report membership=already_member, exit 0]
    H -->|added| I[Read back: ListUsersV5 / ListGroupsV5 context]
    H1 --> I
    I --> J[Structured JSON summary: user_id / group_id / membership — credentials redacted]
    J --> K[Quality report via skill-quality-cli run]
```