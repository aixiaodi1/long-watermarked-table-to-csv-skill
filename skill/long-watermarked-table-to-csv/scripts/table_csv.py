#!/usr/bin/env python3
"""Deterministic helpers and CLI for long table images.

The script detects a table grid, runs OCR in complete-row batches, maps OCR
boxes back to cells, expands vertical merges, validates values, and writes
traceable outputs. It never guesses missing text.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np


class GridDetectionError(RuntimeError):
    pass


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
    merged_cells: list[dict] = field(default_factory=list)


@dataclass
class CellEvidence:
    row: int
    col: int
    bbox: tuple[int, int, int, int]
    raw_text: str
    confidence: float
    final_value: str = ""
    status: str = "raw"
    engine: str = "rapidocr"
    preprocessing: list[str] = field(default_factory=lambda: ["original"])
    retry_count: int = 0
    merged_from: str | None = None

    def to_dict(self) -> dict:
        value = asdict(self)
        value["bbox"] = list(self.bbox)
        return value


@dataclass(frozen=True)
class ColumnRule:
    kind: str = "text"
    allow_slash: bool = False
    confidence_threshold: float = 0.85


def unresolved_value(candidate: str | None) -> str:
    candidate = (candidate or "").strip()
    return "⚠待人工确认" if not candidate else f"⚠待人工确认⟦原OCR:{candidate}⟧"


def normalize_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _run_midpoints(mask: np.ndarray) -> list[int]:
    result: list[int] = []
    start: int | None = None
    for index, hit in enumerate(mask.tolist()):
        if hit and start is None:
            start = index
        elif not hit and start is not None:
            result.append(round((start + index - 1) / 2))
            start = None
    if start is not None:
        result.append(round((start + len(mask) - 1) / 2))
    return result


def prune_dense_boundaries(boundaries: list[int], ratio: float = 0.4) -> list[int]:
    """Remove repeated interior strokes while retaining each dense run's edges."""
    if len(boundaries) < 4:
        return boundaries[:]
    gaps = np.diff(boundaries)
    threshold = max(5.0, float(np.median(gaps)) * ratio)
    result = [boundaries[0]]
    index = 0
    while index < len(gaps):
        if gaps[index] < threshold:
            while index < len(gaps) and gaps[index] < threshold:
                index += 1
            result.append(boundaries[index])
        else:
            result.append(boundaries[index + 1])
            index += 1
    return list(dict.fromkeys(result))


def detect_grid(image: np.ndarray, coverage: float = 0.5) -> Grid:
    if image is None or image.size == 0:
        raise GridDetectionError("empty image")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    height, width = gray.shape
    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(12, width // 8), 1))
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(12, height // 8)))
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel)
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel)
    # A valid row boundary may be absent inside one or more vertically merged
    # columns, so candidate detection must be looser than full-line detection.
    rows = _run_midpoints((horizontal > 0).sum(axis=1) >= width * coverage * 0.5)
    # Column borders should span almost the entire table. A stricter threshold
    # rejects vertically aligned digits and parentheses that mimic short lines.
    cols = prune_dense_boundaries(
        _run_midpoints((vertical > 0).sum(axis=0) >= height * max(0.8, coverage))
    )
    if len(rows) < 2 or len(cols) < 2:
        raise GridDetectionError(f"stable grid not found: {len(rows)} row lines, {len(cols)} column lines")

    merged: list[dict] = []
    for boundary_index, y in enumerate(rows[1:-1], start=1):
        y0, y1 = max(0, y - 2), min(height, y + 3)
        segment_coverage = []
        for col_index in range(len(cols) - 1):
            x0, x1 = cols[col_index], cols[col_index + 1]
            band = horizontal[y0:y1, x0 + 2 : max(x0 + 3, x1 - 2)]
            ratio = float((band > 0).mean(axis=1).max()) if band.size else 0.0
            segment_coverage.append(ratio)
        strong_elsewhere = any(ratio >= 0.55 for ratio in segment_coverage)
        if not strong_elsewhere:
            continue
        for col_index, ratio in enumerate(segment_coverage):
            if ratio < 0.25:
                merged.append(
                    {"r1": boundary_index - 1, "r2": boundary_index, "c1": col_index, "c2": col_index}
                )
    return Grid(rows=rows, cols=cols, merged_cells=merged)


def row_batches(boundaries: list[int], max_rows: int = 20, max_height: int = 1800):
    start = 0
    final_row = len(boundaries) - 1
    while start < final_row:
        end = start + 1
        while (
            end < final_row
            and end - start < max_rows
            and boundaries[end + 1] - boundaries[start] <= max_height
        ):
            end += 1
        yield start, end, boundaries[start], boundaries[end]
        start = end


def slice_grid(grid: Grid, row_start: int = 0, row_end: int | None = None) -> Grid:
    """Select data intervals by boundary index; row_end is an exclusive row index."""
    final = len(grid.rows) - 1 if row_end is None else row_end
    if not (0 <= row_start < final <= len(grid.rows) - 1):
        raise ValueError("invalid row slice")
    merged = []
    for item in grid.merged_cells:
        if item["r1"] >= row_start and item["r2"] < final:
            merged.append(
                {
                    "r1": item["r1"] - row_start,
                    "r2": item["r2"] - row_start,
                    "c1": item["c1"],
                    "c2": item["c2"],
                }
            )
    return Grid(rows=grid.rows[row_start : final + 1], cols=grid.cols[:], merged_cells=merged)


def _locate(value: float, boundaries: list[int]) -> int | None:
    for index, (lower, upper) in enumerate(zip(boundaries, boundaries[1:])):
        if lower < value < upper:
            return index
    return None


def map_boxes_to_cells(grid: Grid, boxes: Iterable[tuple[BBox, str, float]]):
    fragments: dict[tuple[int, int], list[tuple[int, int, str, float, BBox]]] = {}
    issues: list[dict] = []
    for bbox, text, confidence in boxes:
        cx, cy = bbox.center
        row, col = _locate(cy, grid.rows), _locate(cx, grid.cols)
        if row is None or col is None:
            issues.append({"code": "box_outside_grid", "bbox": asdict(bbox), "text": text})
            continue
        fragments.setdefault((row, col), []).append((bbox.y0, bbox.x0, text, confidence, bbox))

    cells: dict[tuple[int, int], CellEvidence] = {}
    for (row, col), items in fragments.items():
        items.sort(key=lambda item: (item[0], item[1]))
        raw = normalize_cell(" ".join(item[2] for item in items))
        confidence = min(item[3] for item in items)
        cell_bbox = (grid.cols[col], grid.rows[row], grid.cols[col + 1], grid.rows[row + 1])
        cells[(row, col)] = CellEvidence(row, col, cell_bbox, raw, confidence, final_value=raw)
    return cells, issues


def expand_merged_cells(table: list[list[str]], merged_cells: list[dict]):
    result = [row[:] for row in table]
    provenance: dict[tuple[int, int], str] = {}
    for merge in merged_cells:
        coords = [
            (row, col)
            for row in range(merge["r1"], merge["r2"] + 1)
            for col in range(merge["c1"], merge["c2"] + 1)
        ]
        values = [
            (row, col, result[row][col])
            for row, col in coords
            if result[row][col].strip() and not result[row][col].startswith("⚠待人工确认")
        ]
        unique = {value for _, _, value in values}
        if len(unique) == 1:
            source_row, source_col, value = values[0]
        else:
            source_row, source_col, value = coords[0][0], coords[0][1], unresolved_value(next(iter(unique), ""))
        for row, col in coords:
            result[row][col] = value
            provenance[(row, col)] = f"r{source_row}c{source_col}"
    return result, provenance


def validate_value(value: str, rule: ColumnRule) -> list[str]:
    if value.startswith("⚠待人工确认"):
        return ["needs_human_review"]
    if value == "/":
        return [] if rule.allow_slash else ["slash_not_allowed"]
    patterns = {
        "text": r"^.+$",
        "integer": r"^-?\d+$",
        "amount": r"^-?(?:\d{1,3}(?:,\d{3})*|\d+)(?:\.\d+)?$",
        "percentage": r"^-?\d+(?:\.\d+)?%$",
        "year": r"^(?:\d+|第\d+年|\d+年)$",
        "rating": r"^[A-Z]+(?:\s*[（(].+[）)])?$|^尚未披露$",
    }
    pattern = patterns.get(rule.kind)
    if pattern is None:
        raise ValueError(f"unknown column rule kind: {rule.kind}")
    return [] if re.fullmatch(pattern, value) else [f"invalid_{rule.kind}"]


def collect_unresolved(table: list[list[str]]) -> list[dict]:
    return [
        {"row": row_index, "col": col_index}
        for row_index, row in enumerate(table)
        for col_index, value in enumerate(row)
        if value.startswith("⚠待人工确认")
    ]


def write_csv(path: Path, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows(rows)


def write_report(
    path: Path,
    *,
    rows: int,
    cols: int,
    unresolved: list[dict],
    issues: list[dict],
    elapsed: float,
) -> None:
    status = "完成但存在未决项" if unresolved else "完全验证通过"
    lines = [
        "# Validation Report",
        "",
        f"- Status: {status}",
        f"- Data rows: {rows}",
        f"- Columns: {cols}",
        f"- Unresolved cells: {len(unresolved)}",
        f"- Issues: {len(issues)}",
        f"- Elapsed seconds: {elapsed:.1f}",
    ]
    if unresolved:
        lines.extend(["", "## Human review required", ""])
        lines.extend(f"- Row {item['row'] + 1}, column {item['col'] + 1}" for item in unresolved)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cleanup_workdir(task_dir: Path, work_root: Path) -> None:
    task_dir, work_root = task_dir.resolve(), work_root.resolve()
    if task_dir == work_root or not task_dir.is_relative_to(work_root):
        raise ValueError("outside task work root")
    if not (task_dir / ".table-csv-task").is_file():
        raise ValueError("task marker missing")
    shutil.rmtree(task_dir)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_image(path: Path) -> np.ndarray:
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"cannot read image: {path}")
    return image


def _ocr_boxes(image: np.ndarray, y_offset: int = 0):
    from rapidocr_onnxruntime import RapidOCR

    result, _ = RapidOCR()(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    boxes = []
    for points, text, confidence in result or []:
        xs, ys = [point[0] for point in points], [point[1] + y_offset for point in points]
        boxes.append((BBox(round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))), text, float(confidence)))
    return boxes


def inspect_table(input_path: Path, output_dir: Path) -> Grid:
    grid = detect_grid(_read_image(input_path))
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "grid.json").write_text(
        json.dumps(asdict(grid), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return grid


def extract_table(
    input_path: Path,
    output_dir: Path,
    confidence_threshold: float = 0.85,
    row_start: int = 0,
    row_end: int | None = None,
) -> dict:
    started = time.monotonic()
    image = _read_image(input_path)
    full_grid = detect_grid(image)
    grid = slice_grid(full_grid, row_start=row_start, row_end=row_end)
    all_boxes = []
    for _, _, y0, y1 in row_batches(grid.rows):
        all_boxes.extend(_ocr_boxes(image[y0:y1], y_offset=y0))
    cells, issues = map_boxes_to_cells(grid, all_boxes)
    table = []
    evidence = []
    unresolved = []
    for row in range(len(grid.rows) - 1):
        values = []
        for col in range(len(grid.cols) - 1):
            cell = cells.get((row, col))
            if cell is None:
                cell = CellEvidence(
                    row,
                    col,
                    (grid.cols[col], grid.rows[row], grid.cols[col + 1], grid.rows[row + 1]),
                    "",
                    0.0,
                    final_value=unresolved_value(""),
                    status="needs_human_review",
                )
            elif cell.confidence < confidence_threshold:
                cell.final_value = unresolved_value(cell.raw_text)
                cell.status = "needs_human_review"
            else:
                cell.status = "verified"
            if cell.status == "needs_human_review":
                unresolved.append({"row": row, "col": col})
            values.append(cell.final_value)
            evidence.append(cell)
        table.append(values)
    table, provenance = expand_merged_cells(table, grid.merged_cells)
    for cell in evidence:
        source = provenance.get((cell.row, cell.col))
        if source:
            cell.merged_from = source
            cell.final_value = table[cell.row][cell.col]
            cell.status = "merged"
    unresolved = collect_unresolved(table)

    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "result.csv"
    write_csv(csv_path, table)
    evidence_path = output_dir / "evidence.jsonl"
    with evidence_path.open("w", encoding="utf-8") as file:
        for cell in evidence:
            file.write(json.dumps(cell.to_dict(), ensure_ascii=False) + "\n")
    report_path = output_dir / "validation_report.md"
    write_report(
        report_path,
        rows=len(table),
        cols=len(table[0]) if table else 0,
        unresolved=unresolved,
        issues=issues,
        elapsed=time.monotonic() - started,
    )
    (output_dir / "grid.json").write_text(
        json.dumps(asdict(grid), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"csv": csv_path, "evidence": evidence_path, "report": report_path, "grid": grid}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--confidence-threshold", type=float, default=0.85)
    parser.add_argument("--row-start", type=int, default=0, help="First data-row interval index")
    parser.add_argument("--row-end", type=int, help="Exclusive data-row interval index")
    parser.add_argument("--inspect-only", action="store_true", help="Write grid.json without OCR")
    args = parser.parse_args()
    if args.inspect_only:
        grid = inspect_table(args.input, args.output_dir)
        print(f"rows={len(grid.rows) - 1} cols={len(grid.cols) - 1} grid={args.output_dir / 'grid.json'}")
        return 0
    outputs = extract_table(
        args.input,
        args.output_dir,
        args.confidence_threshold,
        args.row_start,
        args.row_end,
    )
    print(outputs["csv"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
