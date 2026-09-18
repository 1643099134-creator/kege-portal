# 生成预览验证测试文件（覆盖各类型）
import zipfile, struct, zlib, os, sys

OUT = r"C:\tmp-preview-test"
os.makedirs(OUT, exist_ok=True)
os.chdir(OUT)

# 1 PDF
pdf = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj
4 0 obj<</Length 60>>stream
BT /F1 24 Tf 80 700 Td (PDF Preview Test OK) Tj ET
endstream
endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
trailer<</Root 1 0 R/Size 6>>"""
open("测试-PDF文档.pdf", "wb").write(pdf)

# 2 HTML
open("测试-网页文档.html", "w", encoding="utf-8").write(
    "<html><body style='font-family:sans-serif'><h1>HTML 在线预览正常</h1><p>凯格看板预览验证页</p></body></html>")

# 3 PNG
w = h = 64
raw = b"".join(b"\x00" + bytes([30, 74, 160]) * w for _ in range(h))

def chunk(t, d):
    c = struct.pack(">I", len(d)) + t + d
    return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

png = (b"\x89PNG\r\n\x1a\n"
       + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(raw))
       + chunk(b"IEND", b""))
open("测试-图片.png", "wb").write(png)

# 4-6 文本类
open("测试-文本文档.txt", "w", encoding="utf-8").write("文本在线预览验证：这一行应该能直接显示。")
open("测试-Markdown.md", "w", encoding="utf-8").write("# MD 预览\n\nMarkdown 文件按纯文本展示。")
open("测试-表格数据.csv", "w", encoding="utf-8").write("名称,数量\nA,1\nB,2")

# 7 DOCX
ct = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
doc = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
       '<w:body><w:p><w:r><w:t>DOCX 预览验证文档</w:t></w:r></w:p></w:body></w:document>')
with zipfile.ZipFile("测试-Word文档.docx", "w") as z:
    z.writestr("[Content_Types].xml", ct)
    z.writestr("_rels/.rels", rels)
    z.writestr("word/document.xml", doc)

# 8 XLSX
ct2 = ct.replace("/word/document.xml", "/xl/workbook.xml").replace(
    "wordprocessingml.document.main", "spreadsheetml.sheet.main")
rels2 = rels.replace("word/document.xml", "xl/workbook.xml")
wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
      '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
         '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>XLSX 预览验证</t></is></c></row></sheetData></worksheet>')
with zipfile.ZipFile("测试-Excel表格.xlsx", "w") as z:
    z.writestr("[Content_Types].xml", ct2)
    z.writestr("_rels/.rels", rels2)
    z.writestr("xl/workbook.xml", wb)
    z.writestr("xl/worksheets/sheet1.xml", sheet)

# 9 PPTX
ct3 = ct.replace("/word/document.xml", "/ppt/presentation.xml").replace(
    "wordprocessingml.document.main", "presentationml.presentation.main")
rels3 = rels.replace("word/document.xml", "ppt/presentation.xml")
pres = '<?xml version="1.0"?><p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'
with zipfile.ZipFile("测试-PPT演示.pptx", "w") as z:
    z.writestr("[Content_Types].xml", ct3)
    z.writestr("_rels/.rels", rels3)
    z.writestr("ppt/presentation.xml", pres)

# 10 MP3（一段极短的静音 MPEG 帧，供 audio 预览路由验证）
# MP3 帧头 0xFFFB + 最小有效帧；浏览器能识别为 audio 即可
frame = b"\xff\xfb\x90\x64" + b"\x00" * 400
open("测试-音频.mp3", "wb").write(frame * 5)

print("生成完毕:", sorted(os.listdir(".")))
