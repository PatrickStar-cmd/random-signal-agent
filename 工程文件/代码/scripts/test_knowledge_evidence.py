"""Cross-record evidence statistics and round-trip research packages."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

from scipy.stats import ttest_rel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.knowledge_evidence import analyze, export, unpack


def series(key, counts):
    return dict(id=key, title='实验 '+key, kind='research', created='2026-07-17T12:00:00Z',
                document={'program':{'seed':3}}, conditions={'ebn0_db':4},
                points=[dict(group=key, seed=i, input_hash='data'+str(i),
                             metrics=dict(bit_count=100,bit_errors=n,resources=300+i))
                        for i,n in enumerate(counts)])


SOURCE=dict(id='doc',kind='material',title='课件 <说明>',file_b64='YWJj',
            details={'filename':'test.pdf','locations':[dict(label='第 3 页',text='原文',note='备注')]})
PROJECT=dict(title='知识库备份',library_projects=[dict(id='p1', title='专题')])
FAST={'charts':False}


class EvidenceTest(unittest.TestCase):
    def test_paired_statistics(self):
        a,b=series('A',[4,6,8,9]),series('B',[2,2,5,6])
        b['points'].reverse()
        r=analyze([a,b],FAST)
        pair=r['pairs'][0]
        self.assertEqual(pair['seeds'],[0,1,2,3])
        self.assertAlmostEqual(pair['delta'],-.03)
        expected=ttest_rel([2,2,5,6],[4,6,8,9])
        self.assertAlmostEqual(pair['p'],expected.pvalue)
        self.assertAlmostEqual(pair['dz'],expected.statistic/2)
        self.assertLess(pair['ci'][1],0)
        self.assertEqual(pair['ci'],analyze([a,b],FAST)['pairs'][0]['ci'])
        self.assertEqual(analyze([series('A',[2])],FAST)['rows'][0]['method'],'Wilson')
        json.dumps(r,allow_nan=False)

    def test_exclude_incompatible_observations(self):
        a,b=series('A',[4,6,8]),series('B',[3,5,7])
        b['conditions']['ebn0_db']=7
        r=analyze([a,b],FAST)
        self.assertFalse(r['pairs'])
        self.assertIn('Eb/N',r['checks'][0])
        b['conditions']['ebn0_db']=4
        b['points'][0]['input_hash']='mismatch'
        self.assertEqual(analyze([a,b],FAST)['pairs'][0]['n'],2)
        b['points'].append(b['points'][1])
        self.assertFalse(analyze([a,b],FAST)['pairs'])

    def test_notebook_pairs_and_holdout(self):
        frames=[dict(a=n,b=n+1,seed=n,input_hashes=['same']*2,same_input=True) for n in range(3)]
        note=dict(id='a',kind='note',subtype='analysis',title='AB',
                  details=dict(result=dict(mode='paired',metric='resources',frames=frames)))
        r=analyze([note],FAST)
        self.assertEqual(r['pairs'][0]['delta'],1)
        self.assertIsNone(r['pairs'][0]['dz'])
        a,b=series('A',[2,4]),series('B',[1,2])
        data=a['points']+b['points']
        a['points']=[dict(p,axis='增益',level=i,stage=stage,seed=p['seed']+offset,
                          metrics=dict(p['metrics'],bit_errors=(10-p['metrics']['bit_errors']
                                       if i else p['metrics']['bit_errors'])))
                     for i,stage,offset in [(0,'initial',0),(1,'initial',2),(1,'verify',4)] for p in data]
        r=analyze([a])
        self.assertEqual(len(r['pairs']),3)
        self.assertTrue(r['conflicts'])
        self.assertEqual(len([c for c in r['charts'] if c['image'].startswith('data:image/png;base64,')]),8)

    def test_compare_each_scheme_across_research_runs(self):
        a=series('control',[5,4])
        b=series('control',[6,3])
        a['points']+=series('receiver',[3,2])['points']
        b['points']+=series('receiver',[8,4])['points']
        r=analyze([dict(a,id='first'),dict(b,id='second')],FAST)
        self.assertEqual([(p['a'],p['b']) for p in r['pairs']],[(0,1),(2,3),(0,2),(1,3)])
        self.assertIn('工程参数',r['conflicts'][0])

    def test_archive_and_reports(self):
        records=[SOURCE]+[series(str(i),[i,i+1]) for i in range(13)]
        records[1].update(project='p1',refs=['doc'])
        data,mime=export(records,PROJECT,{},'zip')
        self.assertEqual(mime,'application/zip')
        self.assertEqual(unpack(data),dict(records=records,project=PROJECT))
        altered=BytesIO()
        with ZipFile(BytesIO(data)) as z, ZipFile(altered,'w') as t:
            self.assertTrue(z.read('report.pdf').startswith(b'%PDF'))
            self.assertTrue(z.read('report.docx').startswith(b'PK'))
            self.assertIn('projects/002.json',z.namelist())
            self.assertIn('figures/forest.png',z.namelist())
            self.assertIn('input_hash',z.read('data/measurements.csv').decode())
            t.writestr('reproduction/manifest.json',z.read('reproduction/manifest.json'))
            t.writestr('data/records.json',b'{}')
        with self.assertRaises(ValueError):
            unpack(altered.getvalue())
        for fmt in ('html','md'):
            text=export([SOURCE],PROJECT,{},fmt)[0].decode()
            self.assertIn('第 3 页',text)
            self.assertIn('备注',text)
            self.assertIn('&lt;说明',text)

    def test_empty_and_material_only(self):
        for records in ([],[SOURCE],[series('a',[1])]):
            data,_=export(records,PROJECT,{},'zip')
            self.assertEqual(unpack(data),dict(records=records,project=PROJECT))


if __name__=='__main__':
    unittest.main()
