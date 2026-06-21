# Failure Policy

| Code | Required behavior |
|---|---|
| `grid_detection_failed` | Stop before OCR. Report the image path and detected line counts. |
| `header_unresolved` | Preserve `⚠待人工确认`; never infer a semantic header. |
| `row_count_mismatch` | Do not claim complete validation. Identify missing or extra grid intervals. |
| `ocr_timeout` | Retry locally with one alternate preprocessing method or OCR engine. |
| `budget_exceeded` | Stop retries at 20 minutes and mark remaining cells for review. |
| `cleanup_guard_failed` | Leave files in place and report the guarded work directory. |

An unresolved result is a valid delivery state. A guessed result is not.
