# 工具与环境注意事项

## PDF 处理：中文/空格路径 exit 4（必看）

PDF CLI 直接读中文或含空格的路径会报 `exit 4 (cannot read input PDF)`。**必须先复制成纯英文短名再处理**。这也是 `scripts/extract_text.py` 的核心动作（复制成 `pNNN.pdf` 并生成 `map.json` 映射回原始路径）。

## workbuddy-pdf CLI（本环境实测可用）

路径：
```
C:/Users/<用户>/.workbuddy/external-packages/pdf-cli/workbuddy-pdf.exe
```

常用命令：
```bash
# 转文本
workbuddy-pdf.exe input.pdf -f text          # 产物 input.txt
# 转图片(扫描件/登机牌/验车单)
workbuddy-pdf.exe input.pdf outdir/ -f png --dpi 140   # 逐页 page-0001.png
```

可用环境变量 `WORKBUDDY_PDF` 或脚本 `--pdfcli` 参数覆盖路径。

## 扫描件处理

- 图片型 PDF 文本为空 → 转 PNG 后用看图工具逐张识别。
- 纯图片（.jpg/.png，如手机订单截图）直接看图。
- 放大看不清时，用 PIL 裁剪局部再放大（如只看表头日期区、签字区）：
  ```python
  from PIL import Image
  im = Image.open(img)
  w, h = im.size
  im.crop((0, 0, w, int(h*0.28))).resize((w*3, int(h*0.28)*3)).save('top.png')
  ```

## 字体/依赖

- PyMuPDF、pdfplumber 在部分环境未安装且 pip 安装很慢，优先用内置 `workbuddy-pdf`。
- PIL（Pillow）通常用于图片裁剪放大，若缺失再考虑安装。

## 输出编码

- 整理清单 CSV 用 `utf-8-sig`，Excel 直接打开不乱码。
- JSON 用 `ensure_ascii=False` 保留中文。

## 文件安全

- 归档全部用 `shutil.copy2`，**原件一律不动**。
- 删除原始个人文件属于高风险操作，需用户明确指定路径并二次确认；本 skill 默认不删任何原始文件。
- 重建归档目录前可整体删除"输出目录"（那是脚本产物），但绝不碰原始发票目录。
