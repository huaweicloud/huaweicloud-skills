# Acceptance Criteria

## Functional Criteria

| ID | Criterion | Verification |
|----|-----------|-------------|
| AC-01 | Naming pattern analysis detects sequential prefixes | Run `analyze_naming_pattern.py` on a bucket with sequential prefixes; verify detection |
| AC-02 | Random prefix recommendation generates 3-digit hex prefixes | Verify output contains hex prefixes like `6ac`, `b42`, `17f` |
| AC-03 | Object count and storage distribution are reported | Run `analyze_storage_class.py`; verify counts and storage class breakdown |
| AC-04 | CES QPS metrics are queried and displayed | Run `analyze_qps_distribution.py`; verify metric data points are returned |
| AC-05 | Hot partition detection identifies high-QPS + low-entropy prefixes | Run with `--detect-hotspot`; verify hotspot report |
| AC-06 | Storage class transition recommendations are generated | Run with `--recommend-transition`; verify transition suggestions |
| AC-07 | Comprehensive report includes all analysis sections | Run `generate_report.py`; verify all 7 report sections present |
| AC-08 | No write operations are performed (analysis-only) | Verify no Create/Update/Delete API calls in any script |

## Non-Functional Criteria

| ID | Criterion | Verification |
|----|-----------|-------------|
| AC-09 | Scripts handle missing credentials gracefully | Run without env vars; verify clear error message |
| AC-10 | Scripts handle empty buckets gracefully | Run on empty bucket; verify no crash |
| AC-11 | Sample size parameter is respected | Run with `--sample-size 100`; verify only 100 objects analyzed |
| AC-12 | All scripts have `--help` output | Run `--help` on each script; verify usage information |
| AC-13 | No hardcoded credentials in any file | `grep -r 'AK\|SK\|access_key\|secret_key' scripts/` returns no literal values |

## Compliance Criteria

| ID | Criterion | Verification |
|----|-----------|-------------|
| AC-14 | SKILL.md frontmatter is valid YAML | `python3 -c "import yaml; yaml.safe_load(open('SKILL.md').read().split('---')[1])"` |
| AC-15 | All required sections present in SKILL.md | Validate via `validate-skill.sh` |
| AC-16 | File count ≤ 30 | `find . -type f \| wc -l` |
| AC-17 | Total size ≤ 40 MB | `du -sh .` |
| AC-18 | SKILL.md ≤ 500 lines | `wc -l SKILL.md` |
| AC-19 | All file extensions in allowlist | Check all files against 46-extension allowlist |