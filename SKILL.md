---
name: scientific-pdf-parser
description: Parse scientific PDFs into source-linked text, sections, tables, captions, figures, formulas, algorithms, footnotes and references. Use for PDF extraction, evidence-grounded research questions and document verification, including English two-column papers and Chinese theses. Preserves source locators and flags unsupported OCR or uncertain math; does not generate slides.
---

# 科研 PDF 结构化解析与证据核验

读取真实文件，先确认问题和输出契约。主结果由解析器生成，定向问答由调用方 Agent 阅读**当前引擎**的原文后补充。不要从材料名、领域标签、记忆或其他引擎的答案猜补数据。

## 输入与输出

评测默认输入 `/input/case.json`、`/input/task.md` 及 case 声明的 PDF；工作目录 `/app/work`，最终结果与预览 `/app/output`。Skill 安装位置由调用方显式指定为 `SKILL_DIR`，不假设当前工作目录。

本地模拟时设置 `INPUT_DIR`、`WORK_DIR`、`OUTPUT_DIR` 并在所有步骤一致使用。输入 JSON 中的容器绝对路径不会自动变成本机文件；只通过明确的 `--path-map OLD=NEW` 或 `--pdf` 解析，不改输入文件、不按同名文件静默替换。多个 PDF 不明确时停止并说明需要选择材料。

下列命令使用 Bash 变量示例；Windows 用 PowerShell 的 `$env:` / `$变量` 语法并调用实际 Python 可执行文件，参数本身相同。Python 源码、JSON 都按 UTF-8 读写。

## 第 0 步 读取任务并确认材料

```bash
SKILL_DIR=/skills/weekly-skill
INPUT_DIR=/input
WORK_DIR=/app/work
OUTPUT_DIR=/app/output
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --input "$INPUT_DIR" --work "$WORK_DIR" --output "$OUTPUT_DIR"
```

完整阅读命令输出中的 `task` 与 `output_contract`。`$WORK_DIR/case_context.json` 记录实际输入路径、解析路径、依赖与任务。用该文件的 `pdf_path` 作为 `PDF_PATH`；后续 `--case` 始终传真实 `case.json` 路径。

```bash
PDF_PATH=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1],encoding="utf-8"))["pdf_path"])' "$WORK_DIR/case_context.json")
```

本地绝对路径映射示例（示意）：给 prepare 命令增加 `--path-map /input=/local/case/input`，或 `--path-map /tmp/example=/local/example`。路径包含空格或中文时必须整体加引号。解析失败会早期保存带原因的 failed JSON。

## 第 1 步 探测依赖

`prepare_case.py` 已记录 Python、PyMuPDF 和 Poppler 的实际可用性。首选 `pymupdf`，回退需要 `pdftotext` 和 `pdfinfo`，预览需要 `pdftoppm`。不要声称未探测的软件已存在。

如 PyMuPDF 缺失且安装允许：`python3 -m pip install -r "$SKILL_DIR/requirements.txt"`。离线或无权限时不反复安装，使用可用的回退引擎。可用模块存在时不要无故升级评测环境的版本。无任一可用引擎则交付 failed 原因。

## 第 2 步 解析 PDF

```bash
python3 "$SKILL_DIR/scripts/parse_pdf.py" "$PDF_PATH" \
  "$WORK_DIR/structured_auto.json" --engine auto
```

显式回退测试使用 `--engine pdftotext`、`structured_poppler.json`。两引擎独立运行；pdftotext 模式不会调用 PyMuPDF 提取文字或表格。显式 `--engine pymupdf` 不可用时失败，不能悄悄换引擎。

主要输出：

- `reading_order_text` 与逐行 `evidence[]`；原始 evidence 不做猜测纠错，包含 `page`、`bbox`、`block_id` 和 `source`。
- `sections` 是带 `children` 的章节树；编号、标题与各组成行证据保留。统计数量时区分根节点与树中总节点。
- `tables` 包含 `rows`、`cells`、`columns`、`header_rows`、`markdown`、表号、题注及来源。Markdown 表头可展平，原始行与单元格几何仍保留。数据不可靠时不得只依据表题取数。
- `captions` 为中英文图表题注，不包含目录行；`figures` 仅在可恢复图边界时输出。
- `formulas` 保留 raw_text、片段坐标、PyMuPDF 字体/上下标 token、编号及源图预览。**不是可靠 LaTeX 转换器**；均标明 `needs_review`，不得把线性化文本当成已还原的二维公式。
- `algorithms` 保留伪代码逐行、横向缩进、证据与预览；箭头、索引、上下标仍须看图核对。
- `references`、`footnotes` 分别还原引用条目和逻辑脚注。未提取到不意味着原文没有。
- `metadata` 含标题、作者、摘要，以及各字段证据和状态。中文摘要可跨页；乱码仅做可解释的 Unicode 规范化，原始字形保留在 evidence，仍有不确定性则提示复核。

原始预览写入 `structured_*_previews/`。第 3 步将实际预览复制到最终输出目录。`pdftotext` 不恢复图边界，不使用另一引擎补造；Poppler 字形缺损、扫描文字、复杂合并和跨页表格需明确标注。

## 第 2.5 步 按当前任务补充业务字段

标准字段之外的问答/参数/冲突核验字段由调用方完成：

1. 完整阅读 task 与 output_contract，逐项理解指标、数据集、划分、单位和比较对象。
2. 搜索并阅读**当前** `structured_auto.json` 或 `structured_poppler.json` 的原文、表格及 `evidence`，为每个结论引用当前文件存在的 `block_id`。
3. 表号错配、折行或疑似漏格时回到当前引擎的逐行 evidence 与坐标读取；不得把另一引擎的内容当作本引擎输出。
4. 比较表格与正文时同时保留双方原文、证据、PDF物理页；区分百分点、相对变化、百分数、毫秒/秒和运算量/速率。推导数值明确标注是算术核验，不改原文。
5. 全文未报告：`{"value": null, "status": "unknown", "evidence_ids": [], "note": "检索范围和未报告原因"}`。确不适用才用 `not_applicable`。上下文引用不能证明全文不存在该信息，不伪造缺失证据。
6. 将结果写入 `$WORK_DIR/extra_fields_auto.json` 或 `extra_fields_poppler.json`；下方示例字段/值仅说明格式，不是正式案例答案。

```json
{
  "requested_parameter": {
    "value": "示意值，须由当前原文替换",
    "status": "extracted",
    "evidence_ids": ["p2-b7"],
    "source_pages": [2]
  }
}
```

这一步不由通用解析脚本推断科研结论。不要将正式测试问题、数值、论文标题或预先生成答案放进 Skill 资源。

## 第 3 步 组装结果

```bash
python3 "$SKILL_DIR/scripts/make_result.py" \
  --parser "$WORK_DIR/structured_auto.json" \
  --case "$INPUT_DIR/case.json" \
  --extra-fields "$WORK_DIR/extra_fields_auto.json" \
  --out "$OUTPUT_DIR/result_auto.json"
```

仅标准字段的任务可不传 `--extra-fields`。正式单模式任务把 `--out` 改为 `$OUTPUT_DIR/result.json`；双引擎模拟分别保留 `result_auto.json` 和 `result_poppler.json`。如果题面指定 `extra_fields.json`，使用对应引擎内容写该文件，并另留各引擎快照。

组装器保留全部原契约字段、状态、来源和变更记录，校验字段类型和引用闭合；extra_fields 不能覆盖 case_id、status、evidence、sources 等基础事实。契约要求字符串但原文未恢复时，用空字符串维持类型，同时在 `field_status`、`uncertainty` 写 unknown，不能用空字符串冒充完成。格式、引用或输入加载失败必须如实暴露。

## 第 4 步 异常与诚实的状态

- `failed`：输入不存在/损坏、密码未解、必需工具缺失、JSON加载失败。退出码非零，并尽量保存可检查的失败结果。
- `partial`：识别到未还原对象、无文字层、乱码、预览失败、未知必需字段，或公式/算法仍需视觉核验。不得为使状态好看而删除 warnings。
- `success`：无已知未完成项；不等于官方评分或全文无误。
- OCR 当前未实现；扫描件写 `needs_ocr`，不能用空文本冒充文字识别结果。
- `[]` 只表示本次提取结果为空；结合能力和诊断判断是无对象、未识别还是不支持。`unsupported`、`unparsed`、`unknown`、`not_applicable` 不混用。
- Windows 工具输出按字节读取后解码，避免本地日期编码触发崩溃；不要求调用方改变系统或时区。

## 第 5 步 自检与抽查

```bash
python3 "$SKILL_DIR/scripts/validate_result.py" \
  --result "$OUTPUT_DIR/result_auto.json" --case "$INPUT_DIR/case.json" \
  --out "$WORK_DIR/validation_auto.json"
```

验证字段类型、必需字段、证据唯一性、页码、bbox、对象引用和预览存在。再按任务抽查：

- 首个双栏页是否先左后右；含宽图的中文正文是否误分栏；页眉页码与可提取水印是否混入正文。
- 表题是否对应实际数据，列标题与模型行是否完整，加粗数值有无漏格；不能只看JSON能否打开。
- 抽查公式/算法预览与编号；无法确认的字符保持 needs_review。源水印本来不在文字层时，只能说未混入文本，不宣称主动剔除成功。
- 参考文献是否覆盖连续编号，脚注URL是否从正文分离，章节树是否夹入目录或图内文字。
- 定向字段逐ID核对实际存在、页码与坐标吻合；未知字段说明全文检查范围。

提交资源只含本Skill文本文件，不夹带本地依赖、测试输入、结果、预览、缓存、凭据或日志。运行结果与真实原生轨迹由运行环境分别保存。
