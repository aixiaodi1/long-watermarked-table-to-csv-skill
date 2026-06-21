import csv
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

SCRIPT_DIR = Path(__file__).parents[1] / "skill" / "long-watermarked-table-to-csv" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from table_csv import (  # noqa: E402
    BBox,
    ColumnRule,
    GridDetectionError,
    cleanup_workdir,
    collect_unresolved,
    detect_grid,
    expand_merged_cells,
    map_boxes_to_cells,
    normalize_cell,
    prune_dense_boundaries,
    row_batches,
    slice_grid,
    unresolved_value,
    validate_value,
    write_csv,
    write_report,
)


def synthetic_grid(rows, cols, missing_segments=(), watermark=False):
    image = np.full((rows[-1] + 2, cols[-1] + 2, 3), 255, np.uint8)
    for y in rows:
        cv2.line(image, (cols[0], y), (cols[-1], y), (0, 0, 0), 2)
    for x in cols:
        cv2.line(image, (x, rows[0]), (x, rows[-1]), (0, 0, 0), 2)
    for x0, x1, y in missing_segments:
        cv2.line(image, (x0 + 2, y), (x1 - 2, y), (255, 255, 255), 5)
    if watermark:
        cv2.line(image, (5, rows[-1] - 4), (cols[-1] - 4, 5), (180, 180, 180), 2)
    return image


def test_detect_grid_uses_real_lines_despite_diagonal_watermark():
    image = synthetic_grid([5, 35, 65], [3, 53, 103], watermark=True)
    grid = detect_grid(image)
    assert grid.rows == [5, 35, 65]
    assert grid.cols == [3, 53, 103]


def test_detect_grid_marks_vertical_merge_from_missing_horizontal_segment():
    image = synthetic_grid([5, 35, 65], [3, 53, 103], [(3, 53, 35)])
    grid = detect_grid(image)
    assert {"r1": 0, "r2": 1, "c1": 0, "c2": 0} in grid.merged_cells


def test_detect_grid_rejects_blank_image():
    with pytest.raises(GridDetectionError):
        detect_grid(np.full((100, 100, 3), 255, np.uint8))


def test_prune_dense_boundaries_keeps_cell_edges_not_aligned_text_strokes():
    candidates = [0, 167, 404, 535, 693, 824, 1005, 1046, 1054, 1068, 1084, 1132, 1304]
    assert prune_dense_boundaries(candidates) == [0, 167, 404, 535, 693, 824, 1005, 1132, 1304]


LOCAL_BENCHMARKS = [
    Path(value)
    for value in os.environ.get("TABLE_CSV_BENCHMARK_IMAGES", "").split(os.pathsep)
    if value
]


@pytest.mark.parametrize("source", LOCAL_BENCHMARKS or [None])
def test_local_benchmark_detects_ten_columns(source):
    if source is None or not source.exists():
        pytest.skip("set TABLE_CSV_BENCHMARK_IMAGES to run private image checks")
    image = cv2.imdecode(np.fromfile(source, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert len(detect_grid(image).cols) - 1 == 10


def test_local_product_benchmark_detects_company_merges():
    value = os.environ.get("TABLE_CSV_MERGE_BENCHMARK_IMAGE")
    if not value or not Path(value).exists():
        pytest.skip("set TABLE_CSV_MERGE_BENCHMARK_IMAGE to run the private merge check")
    source = Path(value)
    image = cv2.imdecode(np.fromfile(source, dtype=np.uint8), cv2.IMREAD_COLOR)
    company_merges = [item for item in detect_grid(image).merged_cells if item["c1"] == 0]
    assert len(company_merges) >= 20


def test_map_boxes_keeps_multiline_visual_order():
    grid = type("Grid", (), {"rows": [0, 40], "cols": [0, 100]})()
    boxes = [
        (BBox(10, 22, 80, 34), "第二行", 0.91),
        (BBox(10, 4, 80, 16), "第一行", 0.93),
    ]
    cells, issues = map_boxes_to_cells(grid, boxes)
    assert issues == []
    assert cells[(0, 0)].raw_text == "第一行 第二行"


def test_normalize_cell_changes_whitespace_only():
    assert normalize_cell("  安享汇盈C\n（III）  ") == "安享汇盈C （III）"
    assert normalize_cell("R保寿险") == "R保寿险"
    assert normalize_cell("-69.54") == "-69.54"
    assert normalize_cell("/") == "/"


def test_expand_merged_cells_fills_all_rows_and_records_source():
    table = [["Z意人寿", "产品A"], ["", "产品B"], ["", "产品C"]]
    merged = [{"r1": 0, "r2": 2, "c1": 0, "c2": 0}]
    result, provenance = expand_merged_cells(table, merged)
    assert [row[0] for row in result] == ["Z意人寿"] * 3
    assert provenance[(2, 0)] == "r0c0"


def test_merge_expansion_ignores_unresolved_placeholders_when_real_value_exists():
    table = [["⚠待人工确认"], ["Z意人寿"], ["⚠待人工确认"]]
    merges = [
        {"r1": 0, "r2": 1, "c1": 0, "c2": 0},
        {"r1": 1, "r2": 2, "c1": 0, "c2": 0},
    ]
    result, _ = expand_merged_cells(table, merges)
    assert [row[0] for row in result] == ["Z意人寿"] * 3


def test_collect_unresolved_uses_final_values_after_merge_expansion():
    table = [["Z意人寿"], ["Z意人寿"], ["⚠待人工确认"]]
    assert collect_unresolved(table) == [{"row": 2, "col": 0}]


def test_unresolved_marker_preserves_candidate():
    assert unresolved_value("") == "⚠待人工确认"
    assert unresolved_value("3.50%") == "⚠待人工确认⟦原OCR:3.50%⟧"


def test_slash_is_valid_only_when_column_allows_it():
    assert validate_value("/", ColumnRule("year", allow_slash=True)) == []
    assert validate_value("/", ColumnRule("percentage", allow_slash=False)) == ["slash_not_allowed"]


def test_percentage_requires_sign_safe_decimal_and_percent_symbol():
    rule = ColumnRule("percentage")
    assert validate_value("-20.01%", rule) == []
    assert validate_value("20.01", rule) == ["invalid_percentage"]
    assert validate_value("-6954", rule) == ["invalid_percentage"]


def test_row_batches_cover_each_row_once_without_cutting():
    boundaries = [0, 100, 205, 305, 410, 510]
    batches = list(row_batches(boundaries, max_rows=2, max_height=250))
    covered = []
    for start, end, y0, y1 in batches:
        covered.extend(range(start, end))
        assert y0 == boundaries[start]
        assert y1 == boundaries[end]
        assert end - start <= 2
        assert y1 - y0 <= 250
    assert covered == list(range(len(boundaries) - 1))


def test_slice_grid_selects_data_rows_and_rebases_merges():
    grid = type(
        "Grid",
        (),
        {
            "rows": [10, 20, 30, 40, 50],
            "cols": [0, 100],
            "merged_cells": [{"r1": 1, "r2": 2, "c1": 0, "c2": 0}],
        },
    )()
    sliced = slice_grid(grid, row_start=1, row_end=4)
    assert sliced.rows == [20, 30, 40, 50]
    assert sliced.merged_cells == [{"r1": 0, "r2": 1, "c1": 0, "c2": 0}]


def test_write_csv_uses_utf8_bom(tmp_path):
    path = tmp_path / "result.csv"
    write_csv(path, [["公司", "值"], ["Z意人寿", "⚠待人工确认"]])
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as file:
        assert list(csv.reader(file))[1][1] == "⚠待人工确认"


def test_report_does_not_claim_full_success_with_unresolved_cells(tmp_path):
    path = tmp_path / "validation_report.md"
    write_report(path, rows=75, cols=10, unresolved=[{"row": 2, "col": 4}], issues=[], elapsed=12.4)
    text = path.read_text(encoding="utf-8")
    assert "完成但存在未决项" in text
    assert "完全验证通过" not in text


def test_cleanup_refuses_path_outside_marked_task_root(tmp_path):
    work_root = tmp_path / ".table-csv-work"
    task = work_root / "abc"
    outside = tmp_path / "outside"
    task.mkdir(parents=True)
    outside.mkdir()
    (task / ".table-csv-task").write_text("abc", encoding="ascii")
    with pytest.raises(ValueError, match="outside task work root"):
        cleanup_workdir(outside, work_root)


def test_cleanup_deletes_only_marked_task_directory(tmp_path):
    work_root = tmp_path / ".table-csv-work"
    task = work_root / "abc"
    task.mkdir(parents=True)
    (task / ".table-csv-task").write_text("abc", encoding="ascii")
    (task / "cache.png").write_bytes(b"temporary")
    cleanup_workdir(task, work_root)
    assert not task.exists()
    assert work_root.exists()
