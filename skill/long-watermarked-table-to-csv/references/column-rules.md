# Column Rules

Rules validate values; they never repair or replace source text.

| Kind | Accepted examples | Notes |
|---|---|---|
| `text` | `R保寿险`, `安享汇盈C（III）` | Preserve masking and punctuation. |
| `integer` | `75`, `-2` | No percent symbol. |
| `amount` | `75,138`, `-69.54` | Preserve commas, decimal point, and sign. |
| `percentage` | `3.50%`, `-0.01%` | Percent symbol required. |
| `year` | `8`, `第8年`, `/` | `/` is valid only when explicitly allowed. |
| `rating` | `AAA`, `B（2025第二季度）`, `尚未披露` | Preserve notes. |

Flag rather than correct:

- a value outside the column pattern;
- a missing sign or decimal suspected from distribution;
- a dictionary mismatch;
- a Roman numeral or version marker with low OCR confidence;
- watermark text inside a cell.
