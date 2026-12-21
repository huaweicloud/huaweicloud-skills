# Data Flow Diagram — OBS Bucket Config Skill

```mermaid
flowchart TD
    A[User request: set/query/delete bucket config] --> B{Operation type?}
    B -->|get-*| C[Resolve credentials<br/>env vars or --config JSON]
    B -->|set-* / delete-*| D[Show intended change<br/>to user]
    D --> E{User confirms?}
    E -->|No| F[Abort — nothing changed]
    E -->|Yes| C
    C --> G{Refused operation?<br/>set-acl / set-policy /<br/>set-versioning / lifecycle}
    G -->|Yes| H[Refuse: exit 2<br/>print alternative]
    G -->|No| I[Build ObsClient<br/>esdk-obs-python]
    I --> J[Call SDK method<br/>e.g. setBucketTagging]
    J --> K{resp.status < 300?}
    K -->|Yes| L[Print result / config]
    K -->|No| M[Print error code + message]
    L --> N[Verify with matching get-* op]
```

## Credential Resolution Order

```mermaid
flowchart LR
    A[Credentials needed] --> B{HW_ACCESS_KEY /<br/>HW_SECRET_KEY set?}
    B -->|Yes| H[use them]
    B -->|No| C{OBS_ACCESS_KEY_ID /<br/>OBS_SECRET_ACCESS_KEY set?}
    C -->|Yes| H
    C -->|No| D{ACCESS_KEY_ID /<br/>SECRET_ACCESS_KEY set?}
    D -->|Yes| H
    D -->|No| E{HUAWEICLOUD_SDK_AK /<br/>HUAWEICLOUD_SDK_SK set?}
    E -->|Yes| H
    E -->|No| F{--config JSON file?}
    F -->|Yes| G[read access_key /<br/>secret_key / endpoint]
    F -->|No| X[Error C01: missing credentials]
    G --> H
    H --> Y{--endpoint or SERVER /<br/>OBS_ENDPOINT env?}
    Y -->|Yes| Z[build ObsClient]
    Y -->|No| X2[Error C02: missing endpoint]
```