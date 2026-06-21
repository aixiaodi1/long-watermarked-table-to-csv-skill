# Long Watermarked Table to CSV Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a self-validating Codex Skill that converts long, watermarked table images into faithful CSV files within a 10-minute target and 20-minute hard limit, preserving unresolved cells as `⚠待人工确认`.

**Architecture:** A deterministic Python pipeline detects the grid, batches OCR over complete rows, maps OCR boxes into cells, expands merged cells, validates column-specific formats, and retries only flagged cells. The Agent performs blind local review through an evidence queue; it never reprocesses the full image or sees the first candidate before committing a review reading.

**Tech Stack:** Python 3.11+, OpenCV, NumPy, Pillow, RapidOCR/ONNX Runtime, pytest, CSV/JSONL, Codex Skill metadata.

---

## Development and Installation Paths

- Skill root: `$CODEX_HOME/skills/long-watermarked-table-to-csv`
- Skill initializer and validator: use the scripts bundled with Codex's `skill-creator` skill.
- Benchmark inputs: private, anonymized table images supplied through environment variables; they are not bundled with this repository.
- Approved benchmark CSV files must be created under the skill's `tests/expected/` directory during Task 9; do not treat any current Agent CSV as ground truth without the corrections documented in the design.

## Planned File Map

```text
$CODEX_HOME/skills/long-watermarked-table-to-csv/
├── SKILL.md                         # Agent workflow, tool boundaries, stop rules
├── agents/openai.yaml              # UI metadata and default prompt
├── scripts/
│   ├── table_csv.py                # CLI orchestration and phase budgets
│   └── table_csv_lib/
│       ├── models.py               # Grid, evidence, validation data models
│       ├── image_info.py           # Image hash, dimensions, safe workdir
│       ├── grid.py                 # Line detection and merged-cell geometry
│       ├── ocr.py                  # Complete-row batching and OCR adapter
│       ├── mapping.py              # OCR-box-to-cell assignment
│       ├── normalize.py            # Lossless whitespace-only normalization
│       ├── merged.py               # Merged-cell expansion
│       ├── rules.py                # Deterministic validation and anomaly queue
│       ├── retry.py                # Local retry variants and cache
│       ├── outputs.py              # CSV, evidence, report generation
│       └── cleanup.py              # Guarded temporary-file cleanup
├── references/
│   ├── evidence-schema.md          # JSONL fields and statuses
│   ├── column-rules.md             # Column rule syntax and examples
│   └── failure-policy.md           # Time budget, unresolved values, stop behavior
└── tests/
    ├── fixtures/                   # Synthetic and benchmark inputs
    ├── expected/                   # Human-approved expected CSV files
    ├── test_models.py
    ├── test_grid.py
    ├── test_mapping.py
    ├── test_normalize_merged.py
    ├── test_rules.py
    ├── test_retry.py
    ├── test_outputs_cleanup.py
    └── test_end_to_end.py
```

### Task 1: Initialize the Skill and Test Harness

**Files:**
- Create: `E:\codex\.codex\skills\long-watermarked-table-to-csv\SKILL.md`
- Create: `E:\codex\.codex\skills\long-watermarked-table-to-csv\agents\openai.yaml`
- Create: `E:\codex\.codex\skills\long-watermarked-table-to-csv\tests\test_models.py`
- Create: `E:\codex\.codex\skills\long-watermarked-table-to-csv\pytest.ini`

- [ ] **Step 1: Run the official initializer**

```powershell
python "E:\codex\.codex\skills\.system\skill-creator\scripts\init_skill.py" long-watermarked-table-to-csv `
  --path "E:\codex\.codex\skills" `
  --resources scripts,references `
  --interface "display_name=Long Watermarked Table to CSV" `
  --interface "short_description=Convert long watermarked table images into validated CSV files" `
  --interface 'default_prompt=Use $long-watermarked-table-to-csv to convert this table image into a faithful, self-validated CSV.'
```

Expected: the skill folder, `SKILL.md`, and `agents/openai.yaml` are created without errors.

- [ ] **Step 2: Initialize isolated version control**

```powershell
git -C "E:\codex\.codex\skills\long-watermarked-table-to-csv" init
git -C "E:\codex\.codex\skills\long-watermarked-table-to-csv" config user.name "Codex Skill Development"
git -C "E:\codex\.codex\skills\long-watermarked-table-to-csv" config user.email "codex-skill@local"
```

Expected: an empty local Git repository exists only inside the new skill directory.

- [ ] **Step 3: Write the failing model-serialization test**

```python
# tests/test_models.py
from table_csv_lib.models import CellEvidence


def test_cell_evidence_serializes_unresolved_candidate():
    cell = CellEvidence(
        row=2,
        col=4,
        bbox=(10, 20, 30, 40),
        raw_text="3.50%",
        confidence=0.61,
        final_value="⚠待人工确认⟦原OCR:3.50%⟧",
        status="needs_human_review",
    )
    assert cell.to_dict()["status"] == "needs_human_review"
    assert cell.to_dict()["bbox"] == [10, 20, 30, 40]
```

- [ ] **Step 4: Run the test and verify RED**

```powershell
cd "E:\codex\.codex\skills\long-watermarked-table-to-csv"
python -m pytest tests/test_models.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'table_csv_lib'`.

- [ ] **Step 5: Create package directories and pytest configuration**

```ini
# pytest.ini
[pytest]
pythonpath = scripts
testpaths = tests
```

Create empty `scripts/table_csv_lib/__init__.py`, then continue with Task 2 before making the test pass.

- [ ] **Step 6: Commit the scaffold**

```powershell
git add .
git commit -m "chore: scaffold table image csv skill"
```

Expected: one root commit containing only the generated scaffold and test harness.

### Task 2: Define Stable Data Models and Evidence Schema

**Files:**
- Create: `scripts/table_csv_lib/models.py`
- Create: `references/evidence-schema.md`
- Modify: `tests/test_models.py`

- [ ] **Step 1: Add failing tests for grids, cells, and anomaly formatting**

```python
from table_csv_lib.models import BBox, CellEvidence, Grid, unresolved_value


def test_grid_rejects_non_increasing_boundaries():
    try:
        Grid(rows=[0, 20, 19], cols=[0, 50])
    except ValueError as exc:
        assert "strictly increasing" in str(exc)
    else:
        raise AssertionError("Grid accepted invalid row boundaries")


def test_unresolved_value_preserves_candidate():
    assert unresolved_value("") == "⚠待人工确认"
    assert unresolved_value("3.50%") == "⚠待人工确认⟦原OCR:3.50%⟧"


def test_bbox_center_is_stable():
    assert BBox(10, 20, 30, 40).center == (20.0, 30.0)
```

- [ ] **Step 2: Run the tests and verify RED**

Run: `python -m pytest tests/test_models.py -v`

Expected: FAIL because `BBox`, `Grid`, and `unresolved_value` do not exist.

- [ ] **Step 3: Implement the minimal models**

```python
# scripts/table_csv_lib/models.py
from dataclasses import asdict, dataclass, field
from typing import Literal


Status = Literal["raw", "verified", "retry", "merged", "needs_human_review"]


@dataclass(frozen=True)
class BBox:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


@dataclass
class Grid:
    rows: list[int]
    cols: list[int]
    header_bottom: int | None = None
    merged_cells: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name, values in (("rows", self.rows), ("cols", self.cols)):
            if len(values) < 2 or any(a >= b for a, b in zip(values, values[1:])):
                raise ValueError(f"{name} must be strictly increasing")


def unresolved_value(candidate: str | None) -> str:
    candidate = (candidate or "").strip()
    return "⚠待人工确认" if not candidate else f"⚠待人工确认⟦原OCR:{candidate}⟧"


@dataclass
class CellEvidence:
    row: int
    col: int
    bbox: tuple[int, int, int, int]
    raw_text: str
    confidence: float
    final_value: str = ""
    status: Status = "raw"
    engine: str = ""
    preprocessing: list[str] = field(default_factory=list)
    retry_count: int = 0
    merged_from: str | None = None

    def to_dict(self) -> dict:
        value = asdict(self)
        value["bbox"] = list(self.bbox)
        return value
```

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_models.py -v`

Expected: all model tests PASS.

- [ ] **Step 5: Document every evidence field and allowed status**

Write `references/evidence-schema.md` with one JSONL example for `verified`, `merged`, and `needs_human_review`, and explicitly state that row/column numbers are zero-based while the Markdown report displays one-based positions.

- [ ] **Step 6: Commit**

```powershell
git add scripts/table_csv_lib/models.py references/evidence-schema.md tests/test_models.py pytest.ini
git commit -m "feat: define grid and evidence models"
```

### Task 3: Inspect Images and Detect Stable Grids

**Files:**
- Create: `scripts/table_csv_lib/image_info.py`
- Create: `scripts/table_csv_lib/grid.py`
- Create: `tests/test_grid.py`

- [ ] **Step 1: Generate deterministic synthetic fixtures**

Use a small test helper inside `tests/test_grid.py` so binary fixtures do not need manual editing:

```python
import cv2
import numpy as np


def make_grid(rows, cols, missing_segments=()):
    image = np.full((rows[-1] + 1, cols[-1] + 1, 3), 255, np.uint8)
    for y in rows:
        cv2.line(image, (cols[0], y), (cols[-1], y), (0, 0, 0), 1)
    for x in cols:
        cv2.line(image, (x, rows[0]), (x, rows[-1]), (0, 0, 0), 1)
    for x0, x1, y in missing_segments:
        cv2.line(image, (x0 + 1, y), (x1 - 1, y), (255, 255, 255), 3)
    return image
```

- [ ] **Step 2: Write failing tests for exact boundaries and merged cells**

```python
from table_csv_lib.grid import detect_grid


def test_detect_grid_returns_exact_boundaries():
    image = make_grid([5, 25, 45], [3, 53, 103])
    grid = detect_grid(image)
    assert grid.rows == [5, 25, 45]
    assert grid.cols == [3, 53, 103]


def test_detect_grid_finds_vertical_merge_from_missing_segment():
    image = make_grid([5, 25, 45], [3, 53, 103], [(3, 53, 25)])
    grid = detect_grid(image)
    assert {"r1": 0, "r2": 1, "c1": 0, "c2": 0} in grid.merged_cells
```

- [ ] **Step 3: Run tests and verify RED**

Run: `python -m pytest tests/test_grid.py -v`

Expected: FAIL because `detect_grid` does not exist.

- [ ] **Step 4: Implement image hashing and safe workdir creation**

```python
# scripts/table_csv_lib/image_info.py
import hashlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def workdir_for(output_dir: Path, image_hash: str) -> Path:
    root = (output_dir / ".table-csv-work" / image_hash[:16]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root
```

- [ ] **Step 5: Implement morphology-based line detection**

Implement `detect_grid(image, line_threshold=0.55)` in `grid.py` using grayscale thresholding, horizontal and vertical morphology kernels, contiguous-run midpoint aggregation, and per-column horizontal-line coverage. Raise `GridDetectionError` when fewer than two stable row or column boundaries exist.

The merge detector must compare line coverage by column segment; it must not infer merges from row height.

- [ ] **Step 6: Run tests and verify GREEN**

Run: `python -m pytest tests/test_grid.py -v`

Expected: both grid tests PASS.

- [ ] **Step 7: Add failure and noise tests**

Add tests proving a blank image raises `GridDetectionError` and a diagonal watermark does not create additional row or column boundaries.

- [ ] **Step 8: Commit**

```powershell
git add scripts/table_csv_lib/image_info.py scripts/table_csv_lib/grid.py tests/test_grid.py
git commit -m "feat: detect table grids and merged geometry"
```

### Task 4: Batch OCR Complete Rows and Map Boxes to Cells

**Files:**
- Create: `scripts/table_csv_lib/ocr.py`
- Create: `scripts/table_csv_lib/mapping.py`
- Create: `tests/test_mapping.py`

- [ ] **Step 1: Write failing mapping tests using OCR boxes, not an OCR mock**

```python
from table_csv_lib.mapping import map_boxes_to_cells
from table_csv_lib.models import BBox, Grid


def test_box_center_maps_to_expected_cell():
    grid = Grid(rows=[0, 20, 40], cols=[0, 50, 100])
    boxes = [(BBox(55, 4, 90, 16), "3.50%", 0.94)]
    cells = map_boxes_to_cells(grid, boxes)
    assert cells[(0, 1)].raw_text == "3.50%"


def test_two_lines_in_one_cell_keep_visual_order():
    grid = Grid(rows=[0, 40], cols=[0, 100])
    boxes = [
        (BBox(10, 22, 80, 34), "第二行", 0.91),
        (BBox(10, 4, 80, 16), "第一行", 0.93),
    ]
    cells = map_boxes_to_cells(grid, boxes)
    assert cells[(0, 0)].raw_text == "第一行 第二行"
```

- [ ] **Step 2: Run mapping tests and verify RED**

Run: `python -m pytest tests/test_mapping.py -v`

Expected: FAIL because `map_boxes_to_cells` does not exist.

- [ ] **Step 3: Implement deterministic box mapping**

Map by box center when the center lies inside exactly one cell. If a box overlaps more than 35% of two cells or its center lies on a boundary, emit a `cross_cell_box` issue instead of guessing. Sort fragments by `(y0, x0)` and join with one space.

- [ ] **Step 4: Implement the OCR adapter and row batching**

```python
# scripts/table_csv_lib/ocr.py
from dataclasses import dataclass


@dataclass
class OCRBox:
    points: list[list[float]]
    text: str
    confidence: float


def row_batches(rows: list[int], max_rows: int = 20, max_height: int = 1800):
    start = 0
    while start < len(rows) - 1:
        end = start + 1
        while end < len(rows) - 1 and end - start < max_rows and rows[end + 1] - rows[start] <= max_height:
            end += 1
        yield start, end, rows[start], rows[end]
        start = end
```

Add `RapidOCRAdapter.recognize(image)` that returns `OCRBox` objects and performs no semantic correction.

- [ ] **Step 5: Add batching tests**

Assert every data row appears in exactly one batch, no batch boundary cuts a row, and no batch exceeds `max_rows` or `max_height`.

- [ ] **Step 6: Run tests and verify GREEN**

Run: `python -m pytest tests/test_mapping.py -v`

Expected: mapping and batch tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add scripts/table_csv_lib/ocr.py scripts/table_csv_lib/mapping.py tests/test_mapping.py
git commit -m "feat: batch row ocr and map boxes into cells"
```

### Task 5: Normalize Faithfully and Expand Merged Cells

**Files:**
- Create: `scripts/table_csv_lib/normalize.py`
- Create: `scripts/table_csv_lib/merged.py`
- Create: `tests/test_normalize_merged.py`

- [ ] **Step 1: Write failing normalization tests**

```python
from table_csv_lib.normalize import normalize_cell


def test_normalization_changes_whitespace_only():
    assert normalize_cell("  安享汇盈C\n（III）  ") == "安享汇盈C （III）"
    assert normalize_cell("R保寿险") == "R保寿险"
    assert normalize_cell("-69.54") == "-69.54"
    assert normalize_cell("/") == "/"
```

- [ ] **Step 2: Write failing merge-expansion test**

```python
from table_csv_lib.merged import expand_merged_cells


def test_merged_company_value_fills_every_covered_row():
    table = [["Z意人寿", "产品A"], ["", "产品B"], ["", "产品C"]]
    merged = [{"r1": 0, "r2": 2, "c1": 0, "c2": 0}]
    result, evidence = expand_merged_cells(table, merged)
    assert [row[0] for row in result] == ["Z意人寿"] * 3
    assert evidence[(2, 0)]["merged_from"] == "r0c0"
```

- [ ] **Step 3: Run tests and verify RED**

Run: `python -m pytest tests/test_normalize_merged.py -v`

Expected: FAIL because the functions do not exist.

- [ ] **Step 4: Implement whitespace-only normalization**

```python
# scripts/table_csv_lib/normalize.py
import re


def normalize_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
```

- [ ] **Step 5: Implement merge expansion with provenance**

For each merge region, find exactly one non-empty source value. Fill all covered rows and record `merged_from`. If there is no source or conflicting sources, fill every covered cell with the same `⚠待人工确认` marker and emit a merge conflict.

- [ ] **Step 6: Run tests and verify GREEN**

Run: `python -m pytest tests/test_normalize_merged.py -v`

Expected: all tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add scripts/table_csv_lib/normalize.py scripts/table_csv_lib/merged.py tests/test_normalize_merged.py
git commit -m "feat: normalize faithfully and expand merged cells"
```

### Task 6: Validate Structure, Column Content, and Uncertainty

**Files:**
- Create: `scripts/table_csv_lib/rules.py`
- Create: `references/column-rules.md`
- Create: `references/failure-policy.md`
- Create: `tests/test_rules.py`

- [ ] **Step 1: Write failing tests for negative numbers, slash policy, and anomaly values**

```python
from table_csv_lib.rules import ColumnRule, validate_value


def test_percentage_rule_preserves_negative_sign():
    rule = ColumnRule(kind="percentage", allow_slash=False)
    assert validate_value("-20.01%", rule) == []
    assert validate_value("20.01", rule) == ["invalid_percentage"]


def test_slash_is_valid_only_when_column_allows_it():
    assert validate_value("/", ColumnRule(kind="year", allow_slash=True)) == []
    assert validate_value("/", ColumnRule(kind="percentage", allow_slash=False)) == ["slash_not_allowed"]


def test_unresolved_marker_is_never_reported_as_verified():
    issues = validate_value("⚠待人工确认⟦原OCR:3.50%⟧", ColumnRule(kind="percentage"))
    assert "needs_human_review" in issues
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_rules.py -v`

Expected: FAIL because validation types and functions do not exist.

- [ ] **Step 3: Implement typed column rules**

Implement `ColumnRule(kind, allow_slash=False, confidence_threshold=0.85, min_value=None, max_value=None)` and validators for `text`, `integer`, `amount`, `percentage`, `year`, and `rating`. Validators return issue codes only; they never alter values.

- [ ] **Step 4: Implement table-level validation**

Add checks for expected row/column count, contiguous sequence numbers, empty cells, duplicate complete rows, unresolved markers, merge completion, and same-column format outliers. Return a structured `ValidationReport` with issue coordinates and severity.

- [ ] **Step 5: Document rule configuration and failure policy**

`column-rules.md` must show exact YAML examples for a legitimate slash-enabled year column and a signed cash-flow column. `failure-policy.md` must define `grid_detection_failed`, `header_unresolved`, `row_count_mismatch`, `ocr_timeout`, `budget_exceeded`, and `cleanup_guard_failed`.

- [ ] **Step 6: Run tests and verify GREEN**

Run: `python -m pytest tests/test_rules.py -v`

Expected: all rules tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add scripts/table_csv_lib/rules.py references/column-rules.md references/failure-policy.md tests/test_rules.py
git commit -m "feat: validate table structure and column content"
```

### Task 7: Retry Only Flagged Cells and Enforce Blind Review

**Files:**
- Create: `scripts/table_csv_lib/retry.py`
- Create: `tests/test_retry.py`

- [ ] **Step 1: Write failing retry-budget tests**

```python
from table_csv_lib.retry import RetryManager


def test_retry_manager_never_retries_verified_cells():
    manager = RetryManager(max_retries=2)
    assert manager.should_retry(status="verified", retry_count=0) is False


def test_retry_manager_stops_after_two_attempts():
    manager = RetryManager(max_retries=2)
    assert manager.should_retry(status="retry", retry_count=1) is True
    assert manager.should_retry(status="retry", retry_count=2) is False


def test_blind_review_payload_excludes_candidate_text():
    manager = RetryManager(max_retries=2)
    payload = manager.blind_review_payload(row=7, col=3, crop_path="evidence/r7c3.png")
    assert "candidate" not in payload
    assert "raw_text" not in payload
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_retry.py -v`

Expected: FAIL because `RetryManager` does not exist.

- [ ] **Step 3: Implement retry variants and cache keys**

Implement variants `original`, `gray_contrast`, and `upscale2x`. Cache key must contain image SHA-256, bbox, variant, OCR engine, and engine version. Do not include default inpainting or watermark removal.

- [ ] **Step 4: Implement blind-review exchange files**

The pipeline writes `blind_review_queue.jsonl` containing only row, column, crop path, column type, and allowed syntax. The Agent writes `blind_review_results.jsonl` containing row, column, reading, and confidence. Candidate OCR text must not appear in the queue.

- [ ] **Step 5: Resolve retries without guessing**

If retry and blind review agree and pass rules, mark `verified`. If they disagree or remain below threshold, set `final_value = unresolved_value(raw_text)` and `status = needs_human_review`.

- [ ] **Step 6: Run tests and verify GREEN**

Run: `python -m pytest tests/test_retry.py -v`

Expected: all retry tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add scripts/table_csv_lib/retry.py tests/test_retry.py
git commit -m "feat: add bounded local retry and blind review"
```

### Task 8: Build Outputs, Enforce Budgets, and Clean Safely

**Files:**
- Create: `scripts/table_csv_lib/outputs.py`
- Create: `scripts/table_csv_lib/cleanup.py`
- Create: `scripts/table_csv.py`
- Create: `tests/test_outputs_cleanup.py`

- [ ] **Step 1: Write failing UTF-8 BOM and report tests**

```python
from table_csv_lib.outputs import write_csv, write_validation_report


def test_csv_uses_utf8_bom(tmp_path):
    path = tmp_path / "result.csv"
    write_csv(path, [["公司", "值"], ["Z意人寿", "⚠待人工确认"]])
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_report_never_claims_full_success_with_unresolved_cells(tmp_path):
    path = tmp_path / "validation_report.md"
    write_validation_report(path, unresolved_count=1, elapsed_seconds=12.4, issues=[])
    text = path.read_text(encoding="utf-8")
    assert "完成但存在未决项" in text
    assert "完全验证通过" not in text
```

- [ ] **Step 2: Write failing cleanup-guard test**

```python
from table_csv_lib.cleanup import cleanup_workdir


def test_cleanup_refuses_directory_outside_task_root(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    task_root = tmp_path / ".table-csv-work" / "abc"
    task_root.mkdir(parents=True)
    try:
        cleanup_workdir(outside, tmp_path / ".table-csv-work")
    except ValueError as exc:
        assert "outside task work root" in str(exc)
    else:
        raise AssertionError("cleanup deleted or accepted an unsafe path")
```

- [ ] **Step 3: Run tests and verify RED**

Run: `python -m pytest tests/test_outputs_cleanup.py -v`

Expected: FAIL because output and cleanup functions do not exist.

- [ ] **Step 4: Implement output writers**

Write CSV using `encoding="utf-8-sig"` and `newline=""`. Stream one JSON object per line to `evidence.jsonl`. The report must include row/column counts, unresolved coordinates, issue counts by code, phase timings, cache hits, and final status.

- [ ] **Step 5: Implement guarded cleanup**

Resolve both the workdir and allowed work root to absolute paths. Refuse deletion unless workdir is a strict descendant of `.table-csv-work`, contains a marker file named `.table-csv-task`, and does not equal the work root itself. Delete only reproducible batch images and cache files; preserve formal outputs and unresolved evidence crops.

- [ ] **Step 6: Implement CLI phase budgets**

`table_csv.py` accepts:

```text
--input PATH
--output-dir PATH
--column-rules PATH
--target-seconds 600
--hard-limit-seconds 1200
--max-retries 2
```

Use `time.monotonic()` around each phase. At the hard limit, stop retrying, convert remaining anomalies to `⚠待人工确认`, write outputs, and report `budget_exceeded`.

- [ ] **Step 7: Run tests and verify GREEN**

Run: `python -m pytest tests/test_outputs_cleanup.py -v`

Expected: all output and cleanup tests PASS.

- [ ] **Step 8: Commit**

```powershell
git add scripts/table_csv.py scripts/table_csv_lib/outputs.py scripts/table_csv_lib/cleanup.py tests/test_outputs_cleanup.py
git commit -m "feat: write outputs and enforce safe performance budgets"
```

### Task 9: Add Corrected End-to-End Benchmarks

**Files:**
- Create: `tests/test_end_to_end.py`
- Create: `tests/expected/investment.csv`
- Create: `tests/expected/products.csv`
- Create: `tests/fixtures/benchmark_manifest.json`

- [ ] **Step 1: Create human-approved expected CSV files**

Use the source images, not any single Agent CSV. A private benchmark should verify the approved row and column counts, exact source headers, expanded merged cells, complete values, corrected roman-numeral variants, signs, decimals, ratings, slash values, and period annotations. Keep identifying source text out of the public repository.

- [ ] **Step 2: Record immutable fixture hashes**

Keep fixture hashes in a private benchmark manifest. Do not commit source names,
business data, or hashes that could identify private inputs to the public repository.

- [ ] **Step 3: Write a failing end-to-end structural test**

```python
import csv
from pathlib import Path

from table_csv import run_pipeline


def test_private_benchmark_structure(tmp_path, benchmark_image):
    result = run_pipeline(
        input_path=benchmark_image,
        output_dir=tmp_path,
        target_seconds=600,
        hard_limit_seconds=1200,
    )
    with result.csv_path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))
    assert len(rows) == 76
    assert {len(row) for row in rows} == {10}
```

- [ ] **Step 4: Run the test and verify RED**

Run: `python -m pytest tests/test_end_to_end.py::test_investment_benchmark_structure -v`

Expected: FAIL until pipeline orchestration connects all implemented phases.

- [ ] **Step 5: Wire the orchestration minimally**

Implement `run_pipeline()` in `table_csv.py` to call image inspection, grid detection, row batching, OCR, mapping, normalization, merge expansion, validation, retry processing, and output writing in the documented order.

- [ ] **Step 6: Add exact benchmark assertions**

Compare produced CSV to the human-approved expected CSV cell by cell. On mismatch, report row, column, expected value, actual value, and source bbox from evidence. Permit `⚠待人工确认` only when the expected fixture explicitly marks that cell unresolved.

- [ ] **Step 7: Run full end-to-end verification**

```powershell
python -m pytest tests/test_end_to_end.py -v
```

Expected: both benchmarks PASS; each run remains under 1200 seconds; no files appear outside the test output directory and the skill directory.

- [ ] **Step 8: Commit**

```powershell
git add tests/test_end_to_end.py tests/expected tests/fixtures/benchmark_manifest.json scripts/table_csv.py
git commit -m "test: add corrected long-table benchmark suite"
```

### Task 10: Write the Skill Workflow and Validate Installation

**Files:**
- Modify: `SKILL.md`
- Modify: `agents/openai.yaml`

- [ ] **Step 1: Write concise triggering metadata**

Use exactly two frontmatter fields:

```yaml
---
name: long-watermarked-table-to-csv
description: Convert long or watermarked table images into faithful CSV files using deterministic grid detection, complete-row batch OCR, merged-cell expansion, bounded local retries, explicit human-review markers, and self-validation. Use when Codex must extract structured tables from tall screenshots or scanned images where row loss, watermarks, merged cells, negative numbers, or OCR hallucination are material risks.
---
```

- [ ] **Step 2: Write the required Skill workflow**

`SKILL.md` must require these gates in order:

1. Hash and inspect input.
2. Detect and validate grid.
3. Ask for column rules only when they cannot be inferred safely from exact headers.
4. Run complete-row batch OCR.
5. Map and expand merges.
6. Validate deterministically.
7. Build a blind local-review queue for anomalies.
8. Resolve or mark `⚠待人工确认`.
9. Write three formal outputs.
10. Verify performance and clean only the guarded workdir.

Include explicit prohibitions against fixed-row slicing, whole-image Vision retries, semantic header rewriting, reverse anonymization, unrestricted retries, and using `/` as a generic OCR failure marker.

- [ ] **Step 3: Regenerate UI metadata from the final Skill**

```powershell
python "E:\codex\.codex\skills\.system\skill-creator\scripts\generate_openai_yaml.py" `
  "E:\codex\.codex\skills\long-watermarked-table-to-csv" `
  --interface "display_name=Long Watermarked Table to CSV" `
  --interface "short_description=Convert long watermarked tables into validated CSV" `
  --interface 'default_prompt=Use $long-watermarked-table-to-csv to convert this table image into a faithful CSV with evidence and explicit unresolved-cell markers.'
```

- [ ] **Step 4: Run all tests**

```powershell
cd "E:\codex\.codex\skills\long-watermarked-table-to-csv"
python -m pytest -v
```

Expected: all unit and end-to-end tests PASS with no warnings that indicate missing dependencies or leaked temporary files.

- [ ] **Step 5: Run official Skill validation**

```powershell
python "E:\codex\.codex\skills\.system\skill-creator\scripts\quick_validate.py" `
  "E:\codex\.codex\skills\long-watermarked-table-to-csv"
```

Expected: validation succeeds with valid frontmatter, naming, and metadata.

- [ ] **Step 6: Perform a clean-workspace smoke test**

Copy one benchmark image to a new empty directory, invoke the Skill using its default prompt, and assert the directory contains only the copied input and the three formal outputs after cleanup. Confirm unresolved cells, if any, use the exact abnormal marker.

- [ ] **Step 7: Commit the final Skill**

```powershell
git add SKILL.md agents/openai.yaml
git commit -m "docs: finalize long watermarked table csv skill"
git status --short
```

Expected: clean working tree.

## Final Verification Checklist

- [ ] Official Skill validator passes.
- [ ] Unit tests cover every deterministic module.
- [ ] End-to-end benchmarks contain 110 and 75 data rows respectively.
- [ ] Exact source headers are preserved.
- [ ] Merged company cells contain no blanks.
- [ ] Negative signs, decimal points, ratings, quarter notes, Roman numerals, and legitimate slash values match the approved fixtures.
- [ ] No dictionary performs automatic correction or reverse anonymization.
- [ ] Unresolved values use `⚠待人工确认` syntax.
- [ ] Blind-review payloads contain no initial candidate values.
- [ ] No full-image Vision retry exists.
- [ ] No fixed-row-height slicing exists.
- [ ] Normal target is 600 seconds and hard limit is 1200 seconds.
- [ ] Temporary files remain inside the marked task workdir and cleanup is path-guarded.
- [ ] Formal outputs are `result.csv`, `evidence.jsonl`, and `validation_report.md`.
