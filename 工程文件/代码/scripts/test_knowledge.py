"""Session-scoped experiment archives and source-linked local retrieval."""
import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from unittest.mock import patch

from docx import Document
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import knowledge as kb, knowledge_documents, communication_copilot
from src.acquisition import simulate_signal
from src.communication_notebook import Notebook
from src.communication_studio import ProjectStore
from src.communication_jobs import Jobs
from src.dialogue_agent import ConversationState
from src.workbench import ExperimentStore


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        jobs = Jobs(root, BoundedSemaphore(1))
        self.addCleanup(jobs.close)
        self.k = kb.Library(ExperimentStore(root), ProjectStore(root), Notebook(root), jobs)

    def call(self, op, **data):
        return self.k.handle('alice', op, data)

    def test_conditions_on_same_point_and_topic(self):
        args = dict(kind='research', title='Hamming 编码 QPSK', tags=['通信/纠错'], points=[
            dict(level=3, axis='Eb/N₀ (dB)', metrics=dict(ber=.025)),
            dict(level=7, axis='Eb/N₀ (dB)', metrics=dict(ber=.003))])
        r = self.call('save', record=args)
        results = self.call('search', query='QPSK BER低于1% Eb/N0至少6dB', tag='通信')
        self.assertEqual((r['id'], 1), (results['items'][0]['id'], results['items'][0]['point']))
        self.assertFalse(self.call('search', query='BPSK BER<1%')['items'])
        self.assertFalse(self.call('search', query='QPSK BER<1% Eb/N0=3dB')['items'])
        answer = self.call('ask', query='Hamming 编码增益')
        self.assertEqual(answer['topic'], '04')
        self.assertIn('hamming', answer['nodes'])
        self.assertEqual(answer['refs'][0]['id'], r['id'])
        self.assertTrue(answer['gaps'])
        self.assertEqual(self.k.handle('bob', 'sync', {})['items'], [])

    def test_trial_groups_and_independent_seeds(self):
        samples=[dict(seed=42+i%2,metrics=dict(bit_count=100,bit_errors=errors),input_hash=str(i%2))
                 for i,errors in enumerate((0,0,10,11))]
        rows=[dict(label=label,params=dict(ebn0_db=5),trials=2,metrics={}) for label in ('BPSK','QPSK')]
        points=kb.measurements(dict(samples=samples,rows=rows))
        self.assertEqual([pt['seed'] for pt in points],[42,43,42,43])
        self.call('save',record=dict(kind='study',title='调制对照',points=points))
        self.assertFalse(self.call('search',query='QPSK BER<1%')['items'])
        self.assertEqual(self.call('search',query='QPSK BER>1%')['items'][0]['point'],2)

    def test_rebuild_restore_and_versions(self):
        state = ConversationState('alice', bundle=simulate_signal(), messages=[{'text':'private'}])
        self.k.store.save(state, '采集 01')
        state.diagnostic_lab = {'blind':True}
        self.k.store.save(state, '实训未揭晓')
        doc = communication_copilot.plan(None,'搭建 Hamming 和 QPSK 通信链路')['document']
        project = self.k.projects.save('alice', doc)
        doc['name'] = '参数复核'
        self.k.projects.save('alice', doc, project['id'], 1)
        index = self.call('sync')['items']
        self.assertEqual(len(index), 3)
        self.assertEqual({h['revision'] for h in index if h['kind']=='project'}, {1,2})
        snap = next(h for h in index if h['kind']=='experiment')
        self.call('save',record=dict(id=snap['id'], note='信源对照', star=True))
        self.call('rebuild')
        self.assertEqual(self.call('search', star=True, query='信源对照')['items'][0]['id'], snap['id'])
        data, _ = self.call('export', ids=[snap['id']])
        self.k.import_bundle('bob', data)
        other = self.k.handle('bob','sync',{})['items'][0]
        restored = self.k.handle('bob','open_signal',{'id':other['id']})
        copied = self.k.store.load(restored['id'],'bob')
        self.assertEqual(copied.messages, [])
        self.assertTrue((state.bundle.observed == copied.bundle.observed).all())

    def test_document_locations_and_annotations(self):
        raw = io.BytesIO()
        pdf = Canvas(raw)
        for title in ['Introduction', 'QPSK constellation']:
            pdf.drawString(60, 640, title)
            pdf.showPage()
        pdf.save()
        record = self.call('material', file='lecture.pdf', data=raw.getvalue())
        result = self.call('ask',query='QPSK')
        self.assertEqual(result['refs'][0]['locator'],'第 2 页')
        self.assertEqual(self.call('original', id=record['id'])[0], raw.getvalue())
        word = Document()
        word.add_heading('接收机',level=1)
        word.add_table(1,1).cell(0,0).text='相干接收'
        doc = io.BytesIO()
        word.save(doc)
        self.call('material',file='chapter.docx',data=doc.getvalue())
        self.assertIn('表格', self.call('search',query='相干接收')['items'][0]['locator'])
        for ext in ('md','txt'):
            r = self.call('material',file='教材.'+ext,data='# 接收机\n\n星座变换'.encode())
            leaf = self.call('get',id=r['id'])
            leaf['details']['locations'][1]['note']='基带课堂批注'
            self.call('save',record=leaf)
        self.assertEqual(sum(h.get('location')==1 for h in self.call('search',query='基带课堂批注')['items']),2)
        scan = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(scan)
        with patch.object(knowledge_documents,'scan',return_value='QPSK') as reader:
            self.call('material',file='scan.pdf',data=scan.getvalue(),ocr=True)
            reader.assert_called_once_with(scan.getvalue(),1)

    def test_hierarchy_links_and_timeline(self):
        root = self.call('folder',title='数字通信')['id']
        kid = self.call('folder',title='纠错',parent=root)['id']
        with self.assertRaises(ValueError):
            self.call('folder',id=root,title='循环引用',parent=kid)
        a = self.call('save',record=dict(kind='journal',title='原始依据'))
        b = self.call('save',record=dict(kind='conclusion',title='阶段检验',refs=[a['id']],project=kid,status='验证中'))
        self.call('ask',query='阶段检验',project=kid,folder_ids=[kid])
        self.assertIn('阶段记录 2 份', self.call('digest',folder_ids=[kid])['text'])
        self.assertIn('阶段记录 0 份', self.call('digest',project=kid,since='2110-01-01')['text'])
        data, _ = self.call('export',whole=True)
        self.k.import_bundle('bob',data)
        out = self.k.handle('bob','sync',{})
        projects = {p['title']:p for p in out['projects']}
        self.assertEqual(projects['纠错']['parent'],projects['数字通信']['id'])
        entries = {r['title']:r for r in out['items'] if r['source']!='研究问答'}
        self.assertEqual(entries[a['title']]['project'],'')
        self.assertEqual(entries[b['title']]['refs'],[entries[a['title']]['id']])
        self.assertTrue(any(e['item']==entries[b['title']]['id'] for e in out['events']))


if __name__ == '__main__':
    unittest.main()
