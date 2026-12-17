# Verification Method

## Specification Compliance Verification

```bash
bash scripts/validate-skill.sh -s skills/devtools/common/huawei-cloud-obs-performance-optimizer
```

This checks the skill against the Huawei Cloud Skill Specification, including:
- SKILL.md existence and frontmatter validity
- Required sections presence
- File extension allowlist
- Package size and file count limits
- Credential hardcoding detection

## Functional Testing

### SDK Import Verification

```bash
python3 -c "import huaweicloudsdkobs; print('OBS SDK OK')"
python3 -c "import huaweicloudsdkces; print('CES SDK OK')"
```

### Script Syntax Verification

```bash
python3 -m py_compile scripts/analyze_naming_pattern.py
python3 -m py_compile scripts/analyze_qps_distribution.py
python3 -m py_compile scripts/analyze_storage_class.py
python3 -m py_compile scripts/generate_report.py
```

### Script Help Verification

```bash
python3 scripts/analyze_naming_pattern.py --help
python3 scripts/analyze_qps_distribution.py --help
python3 scripts/analyze_storage_class.py --help
python3 scripts/generate_report.py --help
```

### CLI Script Verification

```bash
bash scripts/ensure_cli.sh --help
bash scripts/install_cli.sh --help
```

### End-to-End Verification

```bash
# Full analysis on a test bucket
python3 scripts/generate_report.py --bucket-name {test_bucket} --region cn-north-4 --sample-size 100
```

## Test Cases

See `templates/test-vars.json` for the complete test case list.

## Quality CLI Verification

```bash
# If skill-quality-cli is installed
skill-quality-cli run --skill-name huawei-cloud-obs-performance-optimizer -- hcloud configure list
```