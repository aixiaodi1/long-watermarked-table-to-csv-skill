---
name: long-watermarked-table-to-csv
description: Convert long or watermarked table images into faithful CSV files using deterministic grid detection, complete-row batch OCR, merged-cell expansion, explicit review markers, and self-validation. Use for tall screenshots, scanned tables, merged company cells, multi-line headers, or tables where negative signs, decimals, watermarks, and OCR hallucination are material risks.
---

# Long Watermarked Table to CSV

Treat the source image as the only authority. Preserve masked names, abbreviations, punctuation, Roman numerals, signs, decimals, percent symbols, slash values, and notes exactly.

## Setup

Install the packages listed in the repository `requirements.txt`. Locate `scripts/table_csv.py` relative to this file.

## Workflow

1. Inspect input dimensions and hash. Never resize the full source image.
2. Run the deterministic extractor into a dedicated output directory:

```powershell
python scripts/table_csv.py INPUT_IMAGE --output-dir OUTPUT_DIR
```

3. Read `grid.json` first. Confirm row and column boundaries match the visible table before trusting OCR.
4. Read `validation_report.md` and `evidence.jsonl`.
5. Expand merged cells from detected geometry. Never leave covered rows blank.
6. Validate every column by type. Read [column-rules.md](references/column-rules.md) before configuring slash, percentage, amount, year, or rating columns.
7. Review only cells marked `⚠待人工确认`. Crop from the original bbox; do not re-run full-image Vision.
8. Perform blind review: inspect the local crop before reading its first OCR candidate. Record the independent reading, then compare.
9. Keep the marker when the crop remains ambiguous:
   - no candidate: `⚠待人工确认`
   - candidate exists: `⚠待人工确认⟦原OCR:候选值⟧`
10. Deliver `result.csv`, `evidence.jsonl`, and `validation_report.md` together.

## Hard Rules

- Do not use fixed row-height slicing.
- Do not repeatedly call Vision on the full image or a montage.
- Do not infer or reverse masked company names.
- Do not rewrite headers semantically.
- Do not use dictionaries to replace source text; use them only to flag risk.
- Do not use `/`, blank strings, or `N/A` as generic OCR-failure values.
- Do not let structural checks substitute for content checks.
- Do not reveal the initial OCR candidate during blind review.
- Do not retry a cell more than twice.
- Stop at 20 minutes and mark remaining ambiguous cells for human review.
- Keep temporary files inside `.table-csv-work`; never scatter screenshots into a source repository.

## Performance Budget

- Grid detection: 30 seconds.
- Primary batch OCR: 2–5 minutes.
- Deterministic validation: 30 seconds.
- Local retry and blind review: up to 5 minutes.
- Normal target: 10 minutes. Hard limit: 20 minutes.

If grid detection fails, stop and report `grid_detection_failed`. Do not guess boundaries.

## Output Status

Claim `完全验证通过` only when no unresolved markers remain. Otherwise report `完成但存在未决项` and list every unresolved row, column, bbox, and candidate.

See [failure-policy.md](references/failure-policy.md) and [evidence-schema.md](references/evidence-schema.md) for exact behavior.
