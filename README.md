# 科研 PDF 解析 Skill

入口为 `SKILL.md`。安装目录独立于输入、工作和输出目录。

## 资源

- `scripts/prepare_case.py`：读取case/task、显式路径映射、依赖探测。
- `scripts/parse_pdf.py`、`scripts/layout.py`：独立双引擎解析、版面结构、证据和预览。
- `scripts/make_result.py`：合并任务字段、检查契约与引用、保留最终预览。
- `scripts/validate_result.py`：独立结果自检。

## 快速调用

遵循 SKILL.md 第0–5步，尤其第2.5步：自定义科研问答必须由 Agent 阅读当前引擎原文完成，脚本不内置论文答案。

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --input /input --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/parse_pdf.py" "实际PDF绝对路径" /app/work/structured.json --engine auto
# Agent阅读task和当前structured，按需生成extra_fields.json
python3 "$SKILL_DIR/scripts/make_result.py" --parser /app/work/structured.json --case /input/case.json --extra-fields /app/work/extra_fields.json --out /app/output/result.json
python3 "$SKILL_DIR/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

路径是示意；原JSON中有容器路径时使用 `prepare_case.py --path-map OLD=NEW`，多个材料则显式 `--pdf`，不按文件名静默猜测。无业务字段时省略 `--extra-fields`。

## 依赖与兼容性

Python 3.8+；PyMuPDF >=1.24,<3，保留已有兼容版本。此次开发验证环境为 Python3.12.14 / PyMuPDF2.2（MuPDF1.28.6）、Poppler26.09.0。旧版PyMuPDF不支持find_tables时会有诊断，并尽力用文本网格处理；不能宣称所有版本效果一致。

Poppler是系统依赖：回退需要pdftotext/pdfinfo，图像预览需要pdftoppm，均通过PATH探测。Linux可由镜像预装poppler-utils；Windows使用实际安装工具目录。Skill不携带平台专用二进制或个人机器绝对路径。

## 能力边界

支持英文单/双栏与中文章节、基于原生坐标的表格网格、中英文题注、参考文献与脚注。多级表头可展平显示，原单元格几何保留。复杂合并、跨页续表、数学字形损坏仍可能需要人工或Agent视觉复核。算法独立保存逐行和缩进；公式保留tokens和原图，不承诺LaTeX或二维数学无损恢复。未实现OCR；三栏以上不保证。pdftotext模式不借用PyMuPDF补提取。

所有结论应能回溯原PDF页码和bbox；未知信息不猜补。扫描件、未恢复对象、契约缺失及需要复核的公式会导致partial。JSON有效与状态success均不能替代版面抽查或官方评测。
