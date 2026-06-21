# Evidence JSONL Schema

Each line represents one grid cell.

```json
{"row":2,"col":4,"bbox":[100,200,180,240],"raw_text":"3.50%","confidence":0.61,"final_value":"⚠待人工确认⟦原OCR:3.50%⟧","status":"needs_human_review","engine":"rapidocr","preprocessing":["original"],"retry_count":0,"merged_from":null}
```

- `row`, `col`: zero-based positions.
- `bbox`: source-image coordinates `[x0,y0,x1,y1]`.
- `raw_text`: first OCR reading without semantic correction.
- `confidence`: OCR confidence from 0 to 1.
- `final_value`: delivered value or explicit review marker.
- `status`: `raw`, `verified`, `merged`, or `needs_human_review`.
- `merged_from`: source cell such as `r0c0` when expanded from a merge.

Reports display positions as one-based row and column numbers.
