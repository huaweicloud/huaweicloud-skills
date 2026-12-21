# Data Flow Diagram

```mermaid
flowchart TD
    U[User / Agent request<br/>bucket name + intent] --> R{Feature Router}

    R -->|F1 metrics| S1[scripts/obs_ces_metrics.py metrics]
    R -->|F2 log config query| S2[scripts/obs_bucket_logging.py get]
    R -->|F3 log config set<br/>MUTATING + confirm| S3[scripts/obs_bucket_logging.py set --confirm]
    R -->|F4 CTS audit| S4[scripts/obs_cts_lts_query.py traces]
    R -->|F5 alarm rules| S5[scripts/obs_ces_metrics.py alarms]
    R -->|F6 Remote-IP analysis| S6[scripts/obs_bucket_log_analyzer.py analyze]
    R -->|F7 LTS provisioning| S7[LTS SDK: group/stream/template<br/>+ MANUAL: EG + FunctionGraph + agencies]
    R -->|F8 LTS search| S8[scripts/obs_cts_lts_query.py lts-search]

    S1 --> CES[CES service<br/>namespace SYS.OBS]
    S2 --> OBS1[OBS service<br/>GET ?logging]
    S3 --> OBS2[OBS service<br/>PUT ?logging]
    S4 --> CTS[CTS service<br/>service_type=OBS]
    S5 --> CES
    S6 --> OBS3[OBS service<br/>listObjects + getObject]
    S6 --> P[Local parsing<br/>Remote-IP distribution]
    S7 --> LTS[LTS service]
    S7 -.manual.-> EG[EventGrid + FunctionGraph<br/>console steps]
    S8 --> LTS

    OBS2 -.delivers access logs.-> LOG[Log objects in target bucket]
    LOG --> S6

    P --> REP[Monitoring report<br/>templates/monitoring-report-template.md]
    S1 --> REP
    S4 --> REP
    S5 --> REP
```

Credential flow (all scripts):

```mermaid
flowchart LR
    E[Env vars<br/>HW_ACCESS_KEY / HW_SECRET_KEY<br/>or HUAWEICLOUD_SDK_AK / SK] --> C[SDK clients<br/>esdk-obs-python / huaweicloudsdk*]
    C --> H[OBS / CES / CTS / LTS endpoints]
```

No credentials are stored on disk, logged, or passed as command-line literals.
