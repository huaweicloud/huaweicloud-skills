# Data Flow Diagram

```mermaid
flowchart TD
    A[User Input: bucket_name, region, sample_size] --> B[Initialize OBS Client]
    A --> C[Initialize CES Client]

    B --> D[Sample Objects via listObjects]
    D --> E[Extract Object Keys]
    E --> F[Naming Pattern Analysis]

    F --> F1{Sequential Prefix Detected?}
    F1 -->|Yes| F2[Generate Hash Prefix Recommendation]
    F1 -->|No| F3[Mark: No Optimization Needed]

    E --> G[Storage Class Distribution]
    G --> G1[Aggregate by storage_class field]

    C --> H[Query CES Metrics]
    H --> H1[showMetricData: request counts]
    H1 --> H2[QPS Distribution Analysis]

    F2 --> I[Hot Partition Detection]
    H2 --> I
    I --> I1{High QPS + Low Entropy?}
    I1 -->|Yes| I2[Report Hot Partition]
    I1 -->|No| I3[Mark: No Hot Partition]

    G1 --> J[Storage Class Optimization]
    J --> J1[Analyze last_modified + access frequency]
    J1 --> J2[Generate Transition Recommendations]

    F2 --> K[Generate Report]
    F3 --> K
    G1 --> K
    H2 --> K
    I2 --> K
    I3 --> K
    J2 --> K

    K --> L[Output: Terminal Report]
    L --> M[Recommendation: Object Migration Plan]
    M --> N[User Manual Execution - Not Auto-Performed]

    style A fill:#e1f5fe
    style K fill:#c8e6c9
    style M fill:#fff3e0
    style N fill:#ffcdd2
```

## Data Flow Description

1. **Input** — User provides bucket name, region, and optional parameters (sample size, time range).
2. **OBS Sampling** — Objects are sampled via paginated `listObjects` calls (max 1000 per page).
3. **Pattern Analysis** — Object keys are analyzed for sequential prefix patterns using entropy calculation.
4. **Prefix Recommendation** — If sequential prefixes are detected, 3-digit hex hash prefixes are generated.
5. **Storage Distribution** — Objects are aggregated by `storage_class` field (STANDARD/WARM/COLD/DEEP_ARCHIVE).
6. **CES Metrics** — Request count metrics are queried from CES over the specified time range.
7. **Hot Partition Detection** — CES QPS data is cross-analyzed with prefix distribution to detect hotspots.
8. **Storage Optimization** — Access frequency and last-modified timestamps drive transition recommendations.
9. **Report Generation** — All analyses are consolidated into a terminal output report.
10. **Migration Plan** — Object renaming/migration is recommended but NOT auto-executed.