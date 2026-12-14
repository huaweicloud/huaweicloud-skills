#!/usr/bin/env bash
# Offline & no-hardware dummy-robot regression suite for huawei-cloud-cloudrobo-r2c-review-submit
# Usage: bash scripts/test-cli-commands.sh [-b bundle.zip] [-c robot_config.yaml] [-d duration] [--skip-pdf]

set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY_CMD="${PYTHON_BIN:-python3}"
BUNDLE_PATH="${BUNDLE_PATH:-}"
ROBOT_CONFIG="${ROBOT_CONFIG:-config/robot_dummy_config.yaml}"
DURATION="${DURATION:-5}"
SKIP_PDF=0

usage() {
  cat <<'EOF'
Usage: bash scripts/test-cli-commands.sh [OPTIONS]
  -b <path>     Optional credential bundle zip for live dummy cloudrobo r2c client test (TC-06)
  -c <path>     Optional robot_dummy_config.yaml path for TC-06 (default: config/robot_dummy_config.yaml)
  -d <seconds>  Duration in seconds for TC-06 (default: 5)
  --skip-pdf    Skip PDF build/verify cases (TC-07, TC-08)
  -h, --help    Show this help message
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    -b) BUNDLE_PATH="${2:-}"; shift 2 ;;
    -c) ROBOT_CONFIG="${2:-}"; shift 2 ;;
    -d) DURATION="${2:-}"; shift 2 ;;
    --skip-pdf) SKIP_PDF=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

PASS=0
FAIL=0
SKIP=0

pass_case() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail_case() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
skip_case() { echo "  SKIP: $1"; SKIP=$((SKIP + 1)); }

echo "=== huawei-cloud-cloudrobo-r2c-review-submit test suite ==="
echo "SKILL_DIR: $SKILL_DIR"
echo "PYTHON:    $PY_CMD ($("$PY_CMD" --version 2>&1))"
echo ""

# ---------------------------------------------------------------------------
# TC-01: Syntax check for all bundled scripts
# ---------------------------------------------------------------------------
echo "[TC-01] scripts-py-compile"
if PYTHONPYCACHEPREFIX="$TMP_DIR/pycache" "$PY_CMD" -m py_compile \
    "$SKILL_DIR/scripts/inspect_delivery.py" \
    "$SKILL_DIR/scripts/check_submission.py" \
    "$SKILL_DIR/scripts/build_review_pdf.py" \
    "$SKILL_DIR/scripts/verify_review_pdf.py" && \
   bash -n "$SKILL_DIR/scripts/test-cli-commands.sh"; then
  pass_case "All 4 Python scripts and test-cli-commands.sh compiled cleanly"
else
  fail_case "Syntax or compile error in scripts/"
fi

# ---------------------------------------------------------------------------
# Build synthetic no-hardware dummy_vendor delivery package inside TMP_DIR
# ---------------------------------------------------------------------------
DELIVERY_DIR="$TMP_DIR/dummy_vendor_delivery"
DELIVERY_ZIP="$TMP_DIR/dummy_vendor_delivery.zip"
mkdir -p "$DELIVERY_DIR/robots/example_vendor/dummy_vendor" \
         "$DELIVERY_DIR/config" \
         "$DELIVERY_DIR/examples" \
         "$DELIVERY_DIR/evidence"

cat > "$DELIVERY_DIR/README.md" <<'EOF'
# Dummy Vendor R2C 适配交付说明

- 厂商：example_vendor
- 型号：dummy_vendor（无真机仿真测试型号）
- 运行入口：robots/example_vendor/dummy_vendor/dummy_vendor_adapter.py
- 云侧样例：examples/dummy_vendor_cloud_adapter.py
- 配置文件：config/robot_dummy_vendor_config.yaml（默认 runtime.dry_run: true）
EOF

cat > "$DELIVERY_DIR/sdk_baseline.json" <<'EOF'
{
  "sdk_name": "hw-r2c-sdk",
  "sdk_version": "0.2.8"
}
EOF

cat > "$DELIVERY_DIR/pyproject.toml" <<'EOF'
[build-system]
requires = ["setuptools"]
build-backend = "setuptools.build_meta"

[project]
name = "dummy-vendor-r2c-adapter"
version = "0.1.0"
requires-python = ">=3.9"

[project.entry-points."r2c_sdk.adapters"]
dummy_vendor = "dummy_vendor_adapter:create_dummy_vendor_adapter"
EOF

cat > "$DELIVERY_DIR/config/robot_dummy_vendor_config.yaml" <<'EOF'
schema_version: "v2.1"
runtime:
  publish_hz: 10.0
  dry_run: true
hardware:
  type: "dummy_vendor"
  config:
    joint_names: ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6"]
translator:
  type: "configurable"
device_to_r2c:
  task: "dummy_safe_cycle"
  mappings:
    - target_key: "joint_states.position"
      source_paths: ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6"]
r2c_to_device:
  mappings:
    - target: "joint_1"
      source: "joint_states.position"
      source_index: 0
      required: true
    - target: "joint_2"
      source: "joint_states.position"
      source_index: 1
      required: true
    - target: "joint_3"
      source: "joint_states.position"
      source_index: 2
      required: true
    - target: "joint_4"
      source: "joint_states.position"
      source_index: 3
      required: true
    - target: "joint_5"
      source: "joint_states.position"
      source_index: 4
      required: true
    - target: "joint_6"
      source: "joint_states.position"
      source_index: 5
      required: true
EOF

cat > "$DELIVERY_DIR/robots/example_vendor/dummy_vendor/dummy_vendor_adapter.py" <<'EOF'
"""Self-contained no-hardware dummy adapter following R2C IRobotHardwareAdapter contract."""


class DummyVendorHardwareAdapter:
    def __init__(self, config):
        self.config = dict(config)
        self.joint_names = list(
            self.config.get(
                "joint_names",
                ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6"],
            )
        )
        self.connected = False
        self.state = [0.0] * len(self.joint_names)
        self.send_action_calls = []

    def connect(self):
        self.connected = True

    def disconnect(self):
        self.connected = False

    def get_observation(self):
        if not self.connected:
            raise RuntimeError("dummy adapter not connected")
        return dict(zip(self.joint_names, self.state))

    def send_action(self, command):
        if not self.connected:
            raise RuntimeError("dummy adapter not connected")
        self.send_action_calls.append(dict(command))
        self.state = [float(command[name]) for name in self.joint_names]


def create_dummy_vendor_adapter(config, **kwargs):
    return DummyVendorHardwareAdapter(config=config)
EOF

cat > "$DELIVERY_DIR/examples/dummy_vendor_cloud_adapter.py" <<'EOF'
"""Observation-driven cloud adapter sample cycling >=3 verified safe positions."""


class DummyVendorCloudAdapter:
    DEFAULT_SAFE_POSITIONS = (
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.1, -0.1, 0.2, 0.0, 0.1, 0.0],
        [0.2, -0.2, 0.3, 0.1, 0.2, -0.1],
    )

    def __init__(self, safe_positions=None):
        positions = list(self.DEFAULT_SAFE_POSITIONS if safe_positions is None else safe_positions)
        if len(positions) < 3:
            raise ValueError("SDK 0.2.8 R05: 至少需要 3 个经验证安全位置")
        self.safe_positions = [list(p) for p in positions]
        self._cursor = 0

    def on_observation(self, obs):
        if "joint_states.position" not in obs:
            raise KeyError("missing joint_states.position")
        target = list(self.safe_positions[self._cursor])
        self._cursor = (self._cursor + 1) % len(self.safe_positions)
        return {"joint_states.position": target}
EOF

echo "dummy dry_run log" > "$DELIVERY_DIR/evidence/dry_run_dummy.log"

"$PY_CMD" - "$DELIVERY_DIR" "$DELIVERY_ZIP" <<'PYEOF'
import hashlib
import sys
from pathlib import Path
from zipfile import ZipFile

delivery = Path(sys.argv[1])
zip_path = Path(sys.argv[2])

cfg = delivery / "config/robot_dummy_vendor_config.yaml"
bad = delivery / "evidence/dry_run_dummy.log"
cfg_sha = hashlib.sha256(cfg.read_bytes()).hexdigest()
fake_sha = "0" * 64
(delivery / "SHA256SUMS.txt").write_text(
    f"{cfg_sha}  config/robot_dummy_vendor_config.yaml\n"
    f"{fake_sha}  evidence/dry_run_dummy.log\n",
    encoding="utf-8",
)

with ZipFile(zip_path, "w") as zf:
    for item in sorted(delivery.rglob("*")):
        if item.is_file():
            zf.write(item, item.relative_to(delivery).as_posix())
PYEOF

# ---------------------------------------------------------------------------
# TC-02: inspect_delivery.py positive (dir + ZIP + checksums)
# ---------------------------------------------------------------------------
echo "[TC-02] inspect-delivery-positive"
if "$PY_CMD" "$SKILL_DIR/scripts/inspect_delivery.py" "$DELIVERY_DIR" > "$TMP_DIR/inspect_dir.json" && \
   "$PY_CMD" "$SKILL_DIR/scripts/inspect_delivery.py" "$DELIVERY_ZIP" > "$TMP_DIR/inspect_zip.json" && \
   "$PY_CMD" - "$TMP_DIR/inspect_dir.json" "$TMP_DIR/inspect_zip.json" <<'PYEOF'
import json
import sys
from pathlib import Path

dir_rep = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
zip_rep = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))

for name, rep in (("dir", dir_rep), ("zip", zip_rep)):
    cc = rep["code_candidates"]
    assert "config/robot_dummy_vendor_config.yaml" in cc["robot_config"], f"{name} missing robot_config"
    assert "examples/dummy_vendor_cloud_adapter.py" in cc["cloud_example"], f"{name} missing cloud_example"
    assert "robots/example_vendor/dummy_vendor/dummy_vendor_adapter.py" in cc["hardware_adapter"], f"{name} missing adapter"
    assert "robots/example_vendor" in rep["hardware_adapter_groups"], f"{name} missing group: {rep['hardware_adapter_groups']}"
    assert rep["sdk_baselines"][0]["sdk_version"] == "0.2.8", f"{name} bad baseline"
    cs = rep["checksum_manifests"][0]
    assert cs["checked"] == 2 and cs["matched"] == 1, f"{name} checksum mismatch count unexpected: {cs}"
    assert cs["mismatches"] == ["evidence/dry_run_dummy.log"], f"{name} mismatch list unexpected: {cs}"
    assert not rep["unsafe_entries"], f"{name} unexpected unsafe_entries"
assert "delivery_sha256" in zip_rep and len(zip_rep["delivery_sha256"]) == 64
PYEOF
then
  pass_case "inspect_delivery.py verified directory, ZIP, hardware grouping, baseline, and checksums"
else
  fail_case "inspect_delivery.py positive checks failed"
fi

# ---------------------------------------------------------------------------
# TC-03: inspect_delivery.py negative (ZIP path traversal + invalid video URL)
# ---------------------------------------------------------------------------
echo "[TC-03] inspect-delivery-guardrails"
EVIL_ZIP="$TMP_DIR/evil_traversal.zip"
"$PY_CMD" - "$EVIL_ZIP" <<'PYEOF'
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1], "w") as zf:
    zf.writestr("../outside.txt", "should not escape")
    zf.writestr("README.md", "ok")
PYEOF

if "$PY_CMD" "$SKILL_DIR/scripts/inspect_delivery.py" "$EVIL_ZIP" > "$TMP_DIR/inspect_evil.json" && \
   "$PY_CMD" - "$TMP_DIR/inspect_evil.json" "$TMP_DIR" <<'PYEOF'
import json
import sys
from pathlib import Path

rep = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
tmp_parent = Path(sys.argv[2]).parent
assert "../outside.txt" in rep["unsafe_entries"], rep["unsafe_entries"]
assert not (tmp_parent / "outside.txt").exists()
PYEOF
then
  set +e
  "$PY_CMD" "$SKILL_DIR/scripts/inspect_delivery.py" "$DELIVERY_DIR" --video-link "ftp://example.com/demo.mp4" >/dev/null 2>"$TMP_DIR/bad_link.err"
  BAD_LINK_RC=$?
  set -e
  if [ "$BAD_LINK_RC" -eq 2 ]; then
    pass_case "Path traversal trapped in unsafe_entries and invalid --video-link exited 2"
  else
    fail_case "Expected invalid --video-link exit code 2, got $BAD_LINK_RC"
  fi
else
  fail_case "ZIP traversal guardrail check failed"
fi

# ---------------------------------------------------------------------------
# TC-04 & TC-05: Offline Dummy Robot + Cloud Adapter Loopback (No Hardware)
# ---------------------------------------------------------------------------
echo "[TC-04] dummy-robot-loopback"
if "$PY_CMD" - "$DELIVERY_DIR" <<'PYEOF'
import configparser
import importlib
import re
import sys
from pathlib import Path

delivery = Path(sys.argv[1])
adapter_dir = delivery / "robots/example_vendor/dummy_vendor"
examples_dir = delivery / "examples"
sys.path.insert(0, str(adapter_dir))
sys.path.insert(0, str(examples_dir))

# 1) Resolve [project.entry-points."r2c_sdk.adapters"] from pyproject.toml
pyproject_text = (delivery / "pyproject.toml").read_text(encoding="utf-8")
ep_match = re.search(r'dummy_vendor\s*=\s*"([^":]+):([^"]+)"', pyproject_text)
assert ep_match, "entry_point dummy_vendor not found in pyproject.toml"
mod_name, fn_name = ep_match.groups()
adapter_mod = importlib.import_module(mod_name)
factory = getattr(adapter_mod, fn_name)

cloud_mod = importlib.import_module("dummy_vendor_cloud_adapter")
CloudAdapter = cloud_mod.DummyVendorCloudAdapter

# 2) Read dry_run and joint_names from YAML without requiring PyYAML
cfg_text = (delivery / "config/robot_dummy_vendor_config.yaml").read_text(encoding="utf-8")
assert re.search(r"(?m)^\s*dry_run:\s*true\s*$", cfg_text), "default config must set dry_run: true"
joint_names = ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6"]

def run_loopback(dry_run: bool, cycles: int = 4):
    adapter = factory({"joint_names": joint_names})
    cloud = CloudAdapter()
    adapter.connect()
    logged_actions = []
    try:
        for _ in range(cycles):
            raw_obs = adapter.get_observation()
            # device_to_r2c mapping
            r2c_obs = {"joint_states.position": [raw_obs[k] for k in joint_names]}
            # Cloud observation callback -> next safe position (no timer)
            r2c_action = cloud.on_observation(r2c_obs)
            # r2c_to_device mapping
            pos = r2c_action["joint_states.position"]
            dev_cmd = {name: pos[idx] for idx, name in enumerate(joint_names)}
            logged_actions.append(pos)
            if not dry_run:
                adapter.send_action(dev_cmd)
    finally:
        adapter.disconnect()
    return adapter, logged_actions

# Mode A: dry_run=True -> 4 observations & logged actions, 0 hardware send_action calls
dry_adapter, dry_logged = run_loopback(dry_run=True, cycles=4)
expected_cycle = [
    [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    [0.1, -0.1, 0.2, 0.0, 0.1, 0.0],
    [0.2, -0.2, 0.3, 0.1, 0.2, -0.1],
    [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
]
assert dry_logged == expected_cycle, f"unexpected cycle: {dry_logged}"
assert len(dry_adapter.send_action_calls) == 0, "dry_run=True must not call send_action"
assert dry_adapter.connected is False, "disconnect() was not called"

# Mode B: simulated dummy dry_run=False -> 4 send_action calls updating dummy state
live_adapter, _ = run_loopback(dry_run=False, cycles=4)
assert len(live_adapter.send_action_calls) == 4
assert live_adapter.state == expected_cycle[-1]
assert live_adapter.connected is False
PYEOF
then
  pass_case "Dummy robot loopback passed (4-step safe-position cycle, dry_run=true skipped send_action, dry_run=false executed 4 actions)"
else
  fail_case "Dummy robot loopback failed"
fi

echo "[TC-05] dummy-safe-positions-gate"
if "$PY_CMD" - "$DELIVERY_DIR/examples" <<'PYEOF'
import importlib
import sys

sys.path.insert(0, sys.argv[1])
CloudAdapter = importlib.import_module("dummy_vendor_cloud_adapter").DummyVendorCloudAdapter

try:
    CloudAdapter(safe_positions=[[0.0] * 6, [0.1] * 6])
except ValueError as exc:
    assert "3" in str(exc), str(exc)
else:
    raise AssertionError("Expected ValueError when fewer than 3 safe positions are provided")
PYEOF
then
  pass_case "Cloud adapter raised ValueError when fewer than 3 safe positions were provided"
else
  fail_case "Safe-positions < 3 gate check failed"
fi

# ---------------------------------------------------------------------------
# TC-06: Optional live cloudrobo r2c client dummy run
# ---------------------------------------------------------------------------
echo "[TC-06] cloudrobo-r2c-dummy-cli"
if command -v cloudrobo >/dev/null 2>&1 && [ -n "$BUNDLE_PATH" ] && [ -f "$BUNDLE_PATH" ] && [ -f "$ROBOT_CONFIG" ]; then
  DRY_CFG="$TMP_DIR/robot_dummy_dryrun.yaml"
  "$PY_CMD" - "$ROBOT_CONFIG" "$DRY_CFG" <<'PYEOF'
import sys
import yaml

with open(sys.argv[1], "r", encoding="utf-8") as fh:
    data = yaml.safe_load(fh) or {}
runtime = data.setdefault("runtime", {})
if not isinstance(runtime, dict):
    runtime = {}
    data["runtime"] = runtime
runtime["dry_run"] = True
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    yaml.safe_dump(data, fh, default_flow_style=False, sort_keys=False, allow_unicode=True)
PYEOF
  if cloudrobo r2c client --bundle "$BUNDLE_PATH" --robot-config "$DRY_CFG" --duration "$DURATION" --record "$TMP_DIR/dummy_obs.pkl" --log-level INFO > "$TMP_DIR/cloudrobo_cli.log" 2>&1; then
    pass_case "cloudrobo r2c client dummy dry_run completed (${DURATION}s)"
  else
    fail_case "cloudrobo r2c client dummy dry_run failed (see $TMP_DIR/cloudrobo_cli.log)"
  fi
else
  skip_case "cloudrobo CLI or -b <bundle_path> / <robot_config> not provided (offline dummy loopback verified in TC-04/TC-05)"
fi

# ---------------------------------------------------------------------------
# TC-07 & TC-08: PDF build/verify & negative/font guardrails
# ---------------------------------------------------------------------------
echo "[TC-07] pdf-build-and-verify"
if [ "$SKIP_PDF" -eq 1 ]; then
  skip_case "Skipped by --skip-pdf"
elif "$PY_CMD" -c "import reportlab, PIL, fitz" >/dev/null 2>&1; then
  EXAMPLE_JSON="$SKILL_DIR/assets/example_review.json"
  EXAMPLE_PDF="$TMP_DIR/example.pdf"
  EXAMPLE_REP="$TMP_DIR/example.verify.json"
  EXAMPLE_SHEET="$TMP_DIR/example.sheet.png"

  if "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --submission --data "$EXAMPLE_JSON" --check > "$TMP_DIR/pdf_check.log" && \
     "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --submission --data "$EXAMPLE_JSON" --out "$EXAMPLE_PDF" > "$TMP_DIR/pdf_build.log" && \
     "$PY_CMD" "$SKILL_DIR/scripts/verify_review_pdf.py" --pdf "$EXAMPLE_PDF" --data "$EXAMPLE_JSON" --report "$EXAMPLE_REP" --contact-sheet "$EXAMPLE_SHEET" > "$TMP_DIR/pdf_verify.log"; then
    # Also test a rich multi-block JSON (diagram + cards + table + fill + external https link)
    RICH_JSON="$TMP_DIR/rich_review.json"
    RICH_PDF="$TMP_DIR/rich.pdf"
    RICH_REP="$TMP_DIR/rich.verify.json"
    "$PY_CMD" - "$RICH_JSON" <<'PYEOF'
import json
import sys
from pathlib import Path

doc = {
    "schema": "r2c-review-pdf/v2",
    "meta": {
        "document_title": "R2C 复合区块与双字重回归测试",
        "footer": "example_vendor · 复合测试",
        "max_pages": 3,
    },
    "findings": [
        {"id": "R01-01", "anchor": "fix-sample", "cover": True, "summary": True}
    ],
    "pages": [
        {
            "id": "cover",
            "blocks": [
                {"type": "heading", "level": 2, "text": "提交前核对清单", "anchor": "top"},
                {"type": "paragraph", "text": "红色缺项请点击跳转。当前示例型号存在[[样例缺失|#fix-sample]]。"},
                {"type": "heading", "level": 3, "text": "厂商送审包"},
                {
                    "type": "tree",
                    "rows": [
                        {"line": "dummy_vendor_delivery/", "note": ""},
                        {"line": "├── config/robot_dummy.yaml", "note": "占位配置"},
                        {"line": "└── examples/cloud_sample.py", "note": "缺：安全位置样例 [[补法|#fix-sample]]", "status": "missing"}
                    ]
                }
            ]
        },
        {
            "id": "diagram-page",
            "blocks": [
                {"type": "heading", "level": 2, "text": "目标接入链路与补法", "anchor": "fix-sample"},
                {"type": "paragraph", "text": "参考公开文档 [[适配说明|https://example.com/r2c-guide]]，先在空运行下验证观测与动作。"},
                {
                    "type": "diagram",
                    "layers": [
                        {"nodes": [{"id": "edge", "title": "边缘端 Dummy", "lines": ["上报观测与 dry_run"], "tone": "pending", "size": "half", "align": "center"}]},
                        {"nodes": [{"id": "cloud", "title": "云侧样例", "lines": ["循环 3 个安全位置"], "tone": "missing", "size": "half", "align": "center"}]}
                    ],
                    "edges": [{"from": "edge", "to": "cloud", "label": "观测与回包", "direction": "both", "style": "solid"}],
                    "legend": [{"tone": "missing", "text": "待补入口"}, {"tone": "pending", "text": "补齐后联调"}]
                },
                {
                    "type": "cards",
                    "columns": 2,
                    "items": [
                        {"title": "动作安全条件", "text": "首次联调启用 `dry_run: true`。"},
                        {"title": "复核证据", "text": "保留一次空运行日志与样例输出。"}
                    ]
                }
            ]
        },
        {
            "id": "details",
            "blocks": [
                {"type": "heading", "level": 2, "text": "检查参数与填写示例", "anchor": "params"},
                {
                    "type": "table",
                    "widths": [120, None],
                    "rows": [
                        ["检查项", "要求"],
                        ["安全位置", "至少 3 个位置，禁止定时器循环"]
                    ]
                },
                {
                    "type": "fill",
                    "lines": ["型号：example_vendor dummy_vendor", "结论：待补充云侧样例后复测"]
                },
                {"type": "paragraph", "text": "[[回首页|#top]]"}
            ]
        }
    ]
}
Path(sys.argv[1]).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
PYEOF
    if "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --submission --data "$RICH_JSON" --out "$RICH_PDF" > "$TMP_DIR/rich_build.log" && \
       "$PY_CMD" "$SKILL_DIR/scripts/verify_review_pdf.py" --pdf "$RICH_PDF" --data "$RICH_JSON" --report "$RICH_REP" > "$TMP_DIR/rich_verify.log"; then
      pass_case "example_review.json and rich multi-block PDF (diagram+cards+table+fill+https) built and passed all verify checks"
    else
      cat "$TMP_DIR/rich_verify.log" >&2 || true
      fail_case "Rich multi-block PDF build or verification failed"
    fi
  else
    cat "$TMP_DIR/pdf_verify.log" >&2 || true
    fail_case "example_review.json PDF build or verification failed"
  fi
else
  skip_case "reportlab / Pillow / PyMuPDF not installed in $PY_CMD (install to run TC-07/TC-08)"
fi

echo "[TC-08] pdf-negative-and-fonts"
if [ "$SKIP_PDF" -eq 1 ]; then
  skip_case "Skipped by --skip-pdf"
elif "$PY_CMD" -c "import reportlab, PIL" >/dev/null 2>&1; then
  "$PY_CMD" - "$SKILL_DIR/assets/example_review.json" "$TMP_DIR" <<'PYEOF'
import copy
import json
import sys
from pathlib import Path

base = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
tmp = Path(sys.argv[2])

bad_anchor = copy.deepcopy(base)
bad_anchor["pages"][1]["blocks"].append({"type": "paragraph", "text": "[[无效|#no-such-anchor]]"})
(tmp / "bad_anchor.json").write_text(json.dumps(bad_anchor, ensure_ascii=False), encoding="utf-8")

bad_js = copy.deepcopy(base)
bad_js["pages"][1]["blocks"].append({"type": "paragraph", "text": "[[恶意|javascript:alert(1)]]"})
(tmp / "bad_js.json").write_text(json.dumps(bad_js, ensure_ascii=False), encoding="utf-8")

bad_pages = copy.deepcopy(base)
bad_pages["pages"].extend([
    {"id": "p4", "blocks": [{"type": "paragraph", "text": "第四页"}]},
    {"id": "p5", "blocks": [{"type": "paragraph", "text": "第五页"}]},
])
(tmp / "bad_pages.json").write_text(json.dumps(bad_pages, ensure_ascii=False), encoding="utf-8")
PYEOF

  PDF_NEG_OK=1
  for neg in bad_anchor bad_js bad_pages; do
    NEG_OUT="$TMP_DIR/${neg}.pdf"
    set +e
    "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --data "$TMP_DIR/${neg}.json" --out "$NEG_OUT" >/dev/null 2>"$TMP_DIR/${neg}.err"
    RC=$?
    set -e
    if [ "$RC" -ne 2 ] || [ -f "$NEG_OUT" ]; then
      echo "    unexpected result for $neg: rc=$RC exists=$(test -f "$NEG_OUT" && echo yes || echo no)" >&2
      PDF_NEG_OK=0
    fi
  done

  set +e
  R2C_REVIEW_FONT="$TMP_DIR/nonexistent_font.ttc" "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --data "$SKILL_DIR/assets/example_review.json" --check >/dev/null 2>"$TMP_DIR/missing_font.err"
  MF_RC=$?
  set -e
  if [ "$MF_RC" -ne 2 ]; then
    echo "    unexpected result for missing R2C_REVIEW_FONT: rc=$MF_RC" >&2
    PDF_NEG_OK=0
  fi

  FONT_ROOT="/usr/share/fonts"
  CFF_CAND="${FONT_ROOT}/opentype/noto/NotoSansCJK-Regular.ttc"
  if [ -f "$CFF_CAND" ]; then
    set +e
    R2C_REVIEW_FONT="$CFF_CAND" "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --data "$SKILL_DIR/assets/example_review.json" --check >/dev/null 2>"$TMP_DIR/cff_font.err"
    CFF_RC=$?
    set -e
    if [ "$CFF_RC" -ne 2 ] || ! grep -q "CFF" "$TMP_DIR/cff_font.err"; then
      echo "    unexpected result for CFF font $CFF_CAND: rc=$CFF_RC" >&2
      PDF_NEG_OK=0
    fi
  fi

  WQY_CAND="${FONT_ROOT}/truetype/wqy/wqy-microhei.ttc"
  if [ -f "$WQY_CAND" ]; then
    set +e
    R2C_REVIEW_FONT="$WQY_CAND" "$PY_CMD" "$SKILL_DIR/scripts/build_review_pdf.py" --data "$SKILL_DIR/assets/example_review.json" --check >/dev/null 2>"$TMP_DIR/wqy_font.err"
    WQY_RC=$?
    set -e
    if [ "$WQY_RC" -ne 2 ]; then
      echo "    unexpected result for single-weight font $WQY_CAND: rc=$WQY_RC" >&2
      PDF_NEG_OK=0
    fi
  fi

  if [ "$PDF_NEG_OK" -eq 1 ]; then
    pass_case "All PDF negative and font constraint checks exited 2 without writing PDF"
  else
    fail_case "One or more PDF negative/font checks did not fail as expected"
  fi
else
  skip_case "reportlab / Pillow not installed in $PY_CMD"
fi

# ---------------------------------------------------------------------------
# TC-09 & TC-10: Git merge-tree preflight positive & negative checks
# ---------------------------------------------------------------------------
echo "[TC-09] check-submission-mergeable"
GIT_VER_OK="$("$PY_CMD" - <<'PYEOF'
import re, subprocess
out = subprocess.check_output(["git", "--version"])
m = re.match(rb"git version (\d+)\.(\d+)", out)
print(1 if m and tuple(map(int, m.groups())) >= (2, 38) else 0)
PYEOF
)"

if [ "$GIT_VER_OK" -eq 1 ]; then
  GIT_REPO="$TMP_DIR/candidate_repo"
  git init -q "$GIT_REPO"
  git -C "$GIT_REPO" config user.name "R2C Test"
  git -C "$GIT_REPO" config user.email "r2c-test@example.com"
  git -C "$GIT_REPO" remote add upstream "https://github.com/huaweicloud/cloudrobo-sdk-client.git"
  echo "base" > "$GIT_REPO/README.md"
  git -C "$GIT_REPO" add README.md
  git -C "$GIT_REPO" commit -q -m "base"
  BASE_BRANCH="$(git -C "$GIT_REPO" branch --show-current)"
  git -C "$GIT_REPO" update-ref refs/remotes/upstream/main HEAD

  git -C "$GIT_REPO" checkout -q -b feature-clean
  echo "adapter" > "$GIT_REPO/adapter.py"
  git -C "$GIT_REPO" add adapter.py
  git -C "$GIT_REPO" commit -q -m "add dummy adapter"

  if "$PY_CMD" "$SKILL_DIR/scripts/check_submission.py" \
      --repo "$GIT_REPO" --upstream upstream --target-branch main --candidate refs/heads/feature-clean > "$TMP_DIR/merge_ok.json" && \
     "$PY_CMD" - "$TMP_DIR/merge_ok.json" <<'PYEOF'
import json, sys
from pathlib import Path
rep = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert rep["mergeability"] == "可合并", rep
assert rep["preflight"] == "Git 合并预检通过", rep
PYEOF
  then
    pass_case "check_submission.py confirmed mergeable candidate commit"
  else
    fail_case "check_submission.py positive check failed"
  fi

  echo "[TC-10] check-submission-conflicts-and-guard"
  git -C "$GIT_REPO" checkout -q "$BASE_BRANCH"
  git -C "$GIT_REPO" checkout -q -b upstream-adv
  echo "upstream change" > "$GIT_REPO/README.md"
  git -C "$GIT_REPO" commit -q -am "upstream change"
  git -C "$GIT_REPO" update-ref refs/remotes/upstream/main HEAD

  git -C "$GIT_REPO" checkout -q "$BASE_BRANCH"
  git -C "$GIT_REPO" checkout -q -b feature-conflict
  echo "candidate conflict" > "$GIT_REPO/README.md"
  git -C "$GIT_REPO" commit -q -am "candidate conflict"

  git -C "$GIT_REPO" remote add badremote "https://github.com/example/other.git"

  set +e
  "$PY_CMD" "$SKILL_DIR/scripts/check_submission.py" \
    --repo "$GIT_REPO" --upstream upstream --target-branch main --candidate refs/heads/feature-conflict > "$TMP_DIR/merge_conflict.json" 2>&1
  CONFLICT_RC=$?
  "$PY_CMD" "$SKILL_DIR/scripts/check_submission.py" \
    --repo "$GIT_REPO" --upstream badremote --target-branch main --candidate refs/heads/feature-clean >/dev/null 2>&1
  BAD_REMOTE_RC=$?
  set -e

  if [ "$CONFLICT_RC" -eq 1 ] && [ "$BAD_REMOTE_RC" -eq 1 ] && \
     [ -z "$(git -C "$GIT_REPO" status --porcelain)" ] && \
     "$PY_CMD" - "$TMP_DIR/merge_conflict.json" <<'PYEOF'
import json, sys
from pathlib import Path
rep = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert rep["mergeability"] == "冲突", rep
assert "README.md" in rep.get("conflict_paths", []), rep
PYEOF
  then
    pass_case "check_submission.py detected conflicts without mutating worktree and rejected invalid upstream"
  else
    fail_case "check_submission.py negative check failed"
  fi

  echo "[TC-11] simulate-pr-to-dev-branch"
  FORK_BARE="$TMP_DIR/fork_remote.git"
  PR_REPO="$TMP_DIR/pr_dev_repo"
  git init --bare -q "$FORK_BARE"
  git init -q "$PR_REPO"
  git -C "$PR_REPO" config user.name "R2C Test"
  git -C "$PR_REPO" config user.email "r2c-test@example.com"
  git -C "$PR_REPO" checkout -q -b dev
  git -C "$PR_REPO" remote add upstream "https://github.com/huaweicloud/cloudrobo-sdk-client.git"
  git -C "$PR_REPO" remote add fork "$FORK_BARE"
  echo "dev baseline" > "$PR_REPO/README.md"
  git -C "$PR_REPO" add README.md
  git -C "$PR_REPO" commit -q -m "init dev branch"
  git -C "$PR_REPO" update-ref refs/remotes/upstream/dev HEAD

  git -C "$PR_REPO" checkout -q -b feat/dummy-vendor-r2c
  mkdir -p "$PR_REPO/packages/cloudrobo-r2c/src/cloudrobo_r2c/robots/example_vendor/dummy_vendor" \
           "$PR_REPO/packages/cloudrobo-r2c/examples/example_vendor/dummy_vendor"
  cat > "$PR_REPO/packages/cloudrobo-r2c/src/cloudrobo_r2c/robots/example_vendor/dummy_vendor/adapter.py" <<'EOF'
"""Neutral dummy_vendor adapter placeholder for simulated PR submission."""
EOF
  cat > "$PR_REPO/packages/cloudrobo-r2c/examples/example_vendor/dummy_vendor/README.md" <<'EOF'
# example_vendor dummy_vendor R2C 接入说明

- 连接配置：在运行参数传入占位地址，首次联调保持 `runtime.dry_run: true`。
EOF
  git -C "$PR_REPO" add packages/cloudrobo-r2c
  git -C "$PR_REPO" commit -q -m "feat(r2c): add example_vendor dummy_vendor adapter"
  CAND_SHA="$(git -C "$PR_REPO" rev-parse HEAD)"

  if "$PY_CMD" "$SKILL_DIR/scripts/check_submission.py" \
      --repo "$PR_REPO" --upstream upstream --target-branch dev --candidate refs/heads/feat/dummy-vendor-r2c > "$TMP_DIR/dev_preflight.json" && \
     PUSH_URLS="$(git -C "$PR_REPO" remote get-url --push --all fork)" && \
     [ "$PUSH_URLS" = "$FORK_BARE" ] && \
     git -C "$PR_REPO" -c push.followTags=false push -q fork "$CAND_SHA:refs/heads/feat/dummy-vendor-r2c" && \
     REMOTE_SHA="$(git -C "$PR_REPO" ls-remote fork refs/heads/feat/dummy-vendor-r2c | awk '{print $1}')" && \
     [ "$REMOTE_SHA" = "$CAND_SHA" ] && \
     "$PY_CMD" - "$TMP_DIR/dev_preflight.json" "$CAND_SHA" "$TMP_DIR/pr_draft.md" <<'PYEOF'
import json
import sys
from pathlib import Path

preflight = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cand_sha = sys.argv[2]
draft_path = Path(sys.argv[3])

assert preflight["target_branch"] == "dev", preflight
assert preflight["mergeability"] == "可合并", preflight
assert preflight["preflight"] == "Git 合并预检通过", preflight

draft = f"""## 型号与支持范围

- 厂商、型号及需求编号：example_vendor dummy_vendor（待关联需求编号）
- 已验证能力和适用范围：离线模拟观测与默认空运行（dry_run=true）
- 目标分支、已验证的基线和候选 commit：`dev` / {cand_sha}

## 代码与复现

- 配置、云侧样例、硬件适配器和注册入口：`packages/cloudrobo-r2c/src/cloudrobo_r2c/robots/example_vendor/dummy_vendor/adapter.py`、`packages/cloudrobo-r2c/examples/example_vendor/dummy_vendor/README.md`
- 默认空运行、依赖及复现说明：保持 `runtime.dry_run: true`，使用本机回环 `127.0.0.1` 演练
- 本地检查、结果和已知限制：`check_submission.py --target-branch dev` 通过

## 验证结果

- 模拟提交至 `dev` 分支预检、常规推送与远端 SHA 核对通过（{cand_sha}）
"""
draft_path.write_text(draft, encoding="utf-8")
text = draft_path.read_text(encoding="utf-8")
for heading in ("## 型号与支持范围", "## 代码与复现", "## 验证结果"):
    assert heading in text, f"missing {heading}"
assert cand_sha in text
forbidden = (chr(47) + "Users" + chr(47), chr(47) + "home" + chr(47), "AKIA", "192.168.")
for marker in forbidden:
    assert marker not in text, f"unexpected marker: {marker}"
PYEOF
  then
    pass_case "Simulated dev-branch preflight, non-force fork push, remote SHA verification, and sanitized PR draft succeeded"
  else
    fail_case "Simulated dev-branch PR submission check failed"
  fi
else
  skip_case "Git < 2.38 on host; skipping TC-09"
  echo "[TC-10] check-submission-conflicts-and-guard"
  skip_case "Git < 2.38 on host; skipping TC-10"
  echo "[TC-11] simulate-pr-to-dev-branch"
  skip_case "Git < 2.38 on host; skipping TC-11"
fi

echo ""
echo "=== Test Summary: PASS=$PASS  SKIP=$SKIP  FAIL=$FAIL ==="
[ "$FAIL" -eq 0 ]
