"""Page- and paragraph-addressable local reading material."""
import base64
from io import BytesIO
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from docx import Document
from pypdf import PdfReader


def scan(raw, page):
    if not all(shutil.which(name) for name in ('tesseract','pdftoppm')):
        raise ValueError('扫描页识别需要安装 Tesseract 与 Poppler，并配置识别语言。')
    with tempfile.TemporaryDirectory() as tmp:
        pdf=Path(tmp)/'source.pdf'
        pdf.write_bytes(raw)
        render=subprocess.run(['pdftoppm','-singlefile','-f',str(page),'-l',str(page),
                               '-scale-to','2000','-png',str(pdf),str(pdf.with_suffix(''))],
                              capture_output=True,timeout=45)
        if render.returncode:
            raise ValueError(f'第 {page} 页渲染失败。')
        ocr=subprocess.run(['tesseract',str(pdf.with_suffix('.png')),'stdout','-l',
                            os.getenv('RS_AGENT_OCR_LANG','chi_sim+eng')],capture_output=True,timeout=90)
        if ocr.returncode:
            raise ValueError('请检查 Tesseract 语言包与 RS_AGENT_OCR_LANG。')
        return ocr.stdout.decode('utf8')


def extract(filename,raw,ocr=False):
    name=Path(filename.replace('\\','/')).name
    ext=Path(name).suffix.lower()
    locations=[]
    def add(label,text,method='正文'):
        clean=text.replace(chr(183),' ').strip()
        locations.append(dict(label=label,text=clean,method=method))
    if ext=='.pdf':
        reader=PdfReader(BytesIO(raw))
        for i,page in enumerate(reader.pages,1):
            text=page.extract_text() or ''
            if ocr and not text.strip():
                add(f'第 {i} 页',scan(raw,i),'OCR')
            else:
                add(f'第 {i} 页',text)
    elif ext=='.docx':
        with ZipFile(BytesIO(raw)) as z:
            if sum(e.file_size for e in z.infolist())>64*1024**2:
                raise ValueError('请将 Word 文档拆为章节导入。')
        title=''
        for i,obj in enumerate(Document(BytesIO(raw)).iter_inner_content(),1):
            if hasattr(obj,'rows'):
                add(f'{title} 表格 {i}','\n'.join('  '.join(c.text for c in row.cells) for row in obj.rows))
            elif obj.text.strip():
                if obj.style.name.startswith('Heading'):
                    title=obj.text
                add(f'第 {i} 段  {title}',obj.text)
    elif ext in ('.txt','.md','.markdown'):
        title=''
        for i,part in enumerate(re.split(r'\n\s*\n|(?=^#{1,6} )',raw.decode('utf-8-sig').replace('\r',''),flags=re.M),1):
            if not part.strip():
                continue
            if part.startswith('#'):
                title=part.splitlines()[0].lstrip('# ')
            add(f'第 {len(locations)+1} 段  {title}',part)
    else:
        raise ValueError('请选择 PDF、DOCX、Markdown 或 UTF-8 文本。')
    if not locations:
        raise ValueError('请导入含正文的资料。')
    summary=next((p['text'][:280] for p in locations if p['text']),'扫描资料，可阅读原件或开启文字识别后重新导入。')
    return dict(kind='material',title=Path(name).stem,source=name,summary=summary,
                file_b64=base64.b64encode(raw).decode(),details=dict(filename=name,locations=locations))
