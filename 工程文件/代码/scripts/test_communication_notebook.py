"""Frozen experiment data, evidence-aware chapters and portable exports."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest

from docx import Document
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_workbench_v0412 as wb
from src.communication_analysis import analyze
from src.communication_notebook import Notebook


class NotebookTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.book=Notebook(temp.name)
        self.doc=dict(document_schema=2,name='测量',program=c.PRESETS['digital']['program'])
        self.item=dict(kind='run',title='QPSK 接收',document=self.doc,metrics=wb.run_document(self.doc)['metrics'])
        self.key=self.add(self.item)

    def add(self,item):
        return self.book.handle('rx',dict(op='add',item=item))['id']

    def test_session_restart_and_bookmark(self):
        self.book.handle('rx',dict(op='edit',id=self.key,bookmark=True,note='核对译码'))
        fresh=Notebook(self.book.base.parent)
        self.assertTrue(fresh.handle('rx',{})['items'][0]['bookmark'])
        self.assertEqual(fresh.selected('rx',[self.key])[0]['note'],'核对译码')
        with self.assertRaises(KeyError):
            fresh.selected('another',[self.key])
        with self.assertRaises(ValueError):
            fresh.selected('rx',['../outside'])
        with self.assertRaises(ValueError):
            self.add(dict(self.item,image='data:image/png;base64,QUJD'))
        fresh.handle('rx',dict(op='remove',id=self.key))
        self.assertEqual(fresh.handle('rx',{})['items'],[])

    def test_sweep_and_pair_references(self):
        points=[dict(db=x,ber=.01,theory_ber=.001,evm_percent=50-x) for x in (6,8,10)]
        key=self.add(dict(kind='sweep',title='曲线',details=dict(sweeps=[dict(name='基准',points=points)])))
        paired=analyze(dict(mode='paired',a=self.doc,b=self.doc,seed=42,trials=4))
        pair=self.add(dict(kind='analysis',title='配对',details=dict(result=paired)))
        answer=self.book.handle('rx',dict(op='draft',ids=[self.key,key,pair],question='平台和理论偏差'))['answer']
        for term in ('Hamming','Wilson','图 2','平台迹象','理论 BER','图 3','配对差 A 减 B 为 0'):
            self.assertIn(term,answer)

    def test_edit_and_export_four_formats(self):
        buf=BytesIO()
        Image.new('RGB',(150,90),'teal').save(buf,'PNG')
        png='data:image/png;base64,'+b64encode(buf.getvalue()).decode()
        self.book.handle('rx',dict(op='edit',id=self.key,note='<script>批注</script>',marked=png))
        sections=self.book.handle('rx',dict(op='draft',ids=[self.key]))['sections']
        self.assertEqual(len(sections),8)
        sections[0]['text']='改写后的实验目的'
        def export(fmt):
            return self.book.export('rx',dict(ids=[self.key],format=fmt,sections=sections,title='实验报告'))[0]
        self.assertTrue(export('pdf').startswith(b'%PDF'))
        doc=Document(BytesIO(export('docx')))
        self.assertEqual(len(doc.inline_shapes),1)
        self.assertIn('改写后的实验目的',[p.text for p in doc.paragraphs])
        for fmt in ('html','md'):
            body=export(fmt).decode()
            self.assertIn(png,body)
            self.assertIn('改写后的实验目的',body)
            self.assertNotIn('<script>',body)


if __name__=='__main__':
    unittest.main()
