# 科研 PDF 解析 Skill

入口为 `SKILL.md`。安装目录独立于输入、工作和输出目录。

## 资源

- `scripts/prepare_case.py`：读取case/task（缺 `task.md` 时从 `case.json` 常见键回退；多 PDF 时选主材料并记录全部路径）、显式路径映射、依赖探测。
- `scripts/parse_pdf.py`、`scripts/layout.py`：独立双引擎解析、1/2/3+ 栏阅读顺序、跨页续表合并、分组行 rowspan、章节/页眉过滤、小型大写归一、公式/算法预览、可选 tesseract OCR、证据映射与紧凑 JSON（pages 精简 + evidence 逐行定位），并自动生成可通读的 `document_view.md`。
- `scripts/query_doc.py`：对 `structured.json` / `result.json` 的轻量检索（`--summary` / `--section` / `--table` / `--search` / `--page` / `--block`），供 Agent 在 64 请求预算内精准回查原文与 `block_id`。
- `scripts/make_result.py`：合并任务字段、契约类型校验（含联合类型 `["string","null"]` 与 extra_fields 包装对象解包、`field_evidence`/`field_status` 记录）、引用闭合检查、保留最终预览。
- `scripts/validate_result.py`：独立结果自检（含 `field_evidence` 的 evidence_ids 与 source_pages）。

## 快速调用

遵循 SKILL.md 第0–5步，尤其第2.5步：自定义科研问答必须由 Agent 阅读当前引擎原文完成，脚本不内置论文答案。

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --input /input --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/parse_pdf.py" "实际PDF绝对路径" /app/work/structured.json --engine auto
python3 "$SKILL_DIR/scripts/query_doc.py" /app/work/structured.json --summary   # 或 --table all / --search "关键词"
# Agent阅读task、document_view.md 与当前 structured，按需生成extra_fields.json
python3 "$SKILL_DIR/scripts/make_result.py" --parser /app/work/structured.json --case /input/case.json --extra-fields /app/work/extra_fields.json --out /app/output/result.json
python3 "$SKILL_DIR/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

路径是示意；原JSON中有容器路径时使用 `prepare_case.py --path-map OLD=NEW`，多个材料则核对 `pdf_paths` 并显式 `--pdf`，不按文件名静默猜测。无业务字段时省略 `--extra-fields`。

## 依赖与兼容性

Python 3.8+；PyMuPDF >=1.24,<3，保留已有兼容版本。此次开发验证环境为 Python3.13 / PyMuPDF2.2（MuPDF1.28.6）、Poppler26。旧版PyMuPDF不支持find_tables时会有诊断，并尽力用文本网格处理；不能宣称所有版本效果一致。

Poppler是系统依赖：回退需要pdftotext/pdfinfo，图像预览需要pdftoppm，均通过PATH探测。Linux可由镜像预装poppler-utils；Windows使用实际安装工具目录。`tesseract` 为可选依赖：存在且该页无文字层时自动执行 300 DPI OCR（`chi_sim+eng` 或 `eng`），行级文本与 bbox 回映射到 PDF 点坐标并标 `source="ocr", confidence="low"`；缺失时如实标 `needs_ocr` + `partial`。Skill不携带平台专用二进制或个人机器绝对路径。

## 能力边界

- 阅读顺序：英文单/双/三+栏与中文单栏，按全宽横带分段、带内逐栏自左而右；页眉/页脚/水印与正文分离。
- 表格：基于原生坐标的网格重建、多级表头展平、分组标签列 rowspan、跨页续表合并（`continued: true`，保留每页 bbox 与全量 evidence_ids）。
- 章节：阿拉伯/罗马/字母三级编号、中文章节，短节页眉（如两页 `摘要`/`ABSTRACT`）不再产生伪一级节点；`pdftotext` 下 `R EFERENCES` 等小型大写可归一。
- 参考文献：数字编号 `[N]` 制为主；作者-年份制回退（悬挂缩进/段落空隙切分 + 四位年份校验，标 `style: author_year`）。
- 公式/算法：保留 tokens、上下标、编号与原图预览，均标 `needs_review`（顶层 `review_notes`，不冒充 LaTeX）。
- OCR：仅 tesseract 可选回退；无 OCR 引擎时保持 `needs_ocr`，可将渲染页面图交由多模态视觉能力核验，不猜测文字。
- 未覆盖：加密 PDF 会以 `password_required` 明确失败；复杂合并单元格的视觉保真、数学二维结构仍需人工或 Agent 视觉复核。

所有结论应能回溯原PDF页码和bbox；未知信息不猜补。扫描件、未恢复对象与契约缺失会导致partial；需要视觉复核的公式/算法仅在对象内标 `needs_review` 并进入顶层 `review_notes`，不单独触发partial。JSON有效与状态success均不能替代版面抽查或官方评测。
