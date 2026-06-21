# Long Watermarked Table to CSV Skill

把超长、带水印、含合并单元格的表格图片转换为**可追溯、可验证的 CSV**。

![Pipeline](docs/assets/pipeline.svg)

## 它解决什么问题？

普通 OCR 处理长表格时经常出现：漏行、错列、合并单元格空白、负号或小数点丢失、表头被模型改写，以及无法确认时偷偷猜值。

这个 Skill 采用：

> 网格检测 → 完整行批量 OCR → 单元格映射 → 合并展开 → 规则校验 → 局部复核 → 明确标记异常

无法确认的内容不会被猜测，而是保留：

```text
⚠待人工确认
⚠待人工确认⟦原OCR:3.50%⟧
```

## 当前状态

首个可运行版本。确定性组件已有自动测试；复杂图片仍可能产生人工确认项。它的目标是“忠实且可追溯”，不是假装百分之百自动正确。

## 最简单的安装方式

### 方式一：让 Codex 安装

把下面这句话发给 Codex：

```text
请从 https://github.com/aixiaodi1/long-watermarked-table-to-csv-skill 安装 long-watermarked-table-to-csv Skill。
```

### 方式二：手动安装

```powershell
git clone https://github.com/aixiaodi1/long-watermarked-table-to-csv-skill.git
cd long-watermarked-table-to-csv-skill
python -m pip install -r requirements.txt
Copy-Item -Recurse -Force `
  .\skill\long-watermarked-table-to-csv `
  "$env:CODEX_HOME\skills\long-watermarked-table-to-csv"
```

macOS/Linux：

```bash
git clone https://github.com/aixiaodi1/long-watermarked-table-to-csv-skill.git
cd long-watermarked-table-to-csv-skill
python -m pip install -r requirements.txt
cp -R skill/long-watermarked-table-to-csv "${CODEX_HOME:-$HOME/.codex}/skills/"
```

安装后重新打开 Codex 会话。

## 怎么使用？

### 推荐：直接调用 Skill

```text
使用 $long-watermarked-table-to-csv，把 C:\path\to\table.png 转成 CSV。
请忠实保留脱敏名称；无法确认的单元格标记为 ⚠待人工确认。
```

Codex 会生成：

- `result.csv`：最终表格；
- `evidence.jsonl`：每个单元格的原图坐标、OCR读数和置信度；
- `validation_report.md`：验证状态与待确认清单；
- `grid.json`：检测到的网格坐标，便于排查。

### 高级：直接运行确定性脚本

先检查网格（不运行 OCR）：

```powershell
python .\skill\long-watermarked-table-to-csv\scripts\table_csv.py `
  "C:\path\to\table.png" `
  --output-dir "C:\path\to\table-output" `
  --inspect-only
```

确认 `grid.json` 后再提取。`--row-start` 和 `--row-end` 使用网格边界序号，可以排除标题和脚注；通过 Skill 使用时由 Codex 完成这一步。下面的 `2` 和 `112` 只是语法示例，请按当前图片的检测结果填写，不要照搬。

```powershell
python .\skill\long-watermarked-table-to-csv\scripts\table_csv.py `
  "C:\path\to\table.png" `
  --output-dir "C:\path\to\table-output" `
  --row-start 2 `
  --row-end 112
```

注意：脚本负责确定性网格和 OCR 初稿；复杂表头和低置信单元格仍应由 Skill 按证据进行局部盲验。

## 怎样判断任务是否完成？

- `完全验证通过`：没有待确认标记。
- `完成但存在未决项`：CSV可交付，但必须人工查看报告列出的单元格。
- `grid_detection_failed`：无法稳定检测网格，流程会停止而不是猜测。

## 为什么它更快？

- 不反复分析整张长图；
- 不按固定行高裁剪；
- 不给每个单元格永久保存截图；
- 一次批量 OCR，高置信单元格不重复处理；
- 只重试异常单元格，最多两次；
- 正常目标10分钟，硬上限20分钟。

## 隐私与脱敏

- 原始图片是唯一事实来源；
- 不恢复 `Z国人寿`、`R保寿险` 等脱敏名称；
- 不上传原始业务截图作为仓库示例；
- README 图片全部使用合成数据；
- 临时截图只能写入任务专属目录。

![Redacted evidence example](docs/assets/redacted-evidence.svg)

## 开发与测试

```powershell
python -m pip install -r requirements.txt
python -m pytest -v
python "$env:CODEX_HOME\skills\.system\skill-creator\scripts\quick_validate.py" `
  ".\skill\long-watermarked-table-to-csv"
```

## 设计文档

- [设计方案](docs/design.md)
- [实施计划](docs/implementation-plan.md)

## 许可证

MIT
