"""The assistant must run real Scratch documents, including the selected design."""
import json
import math
from pathlib import Path
from copy import deepcopy
import sys
import threading
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_study as study, communication_workbench_v0412 as wb
from src.communication_jobs import Jobs


class CommunicationStudyTests(unittest.TestCase):
    def setUp(self):
        self.raw=deepcopy(c.PRESETS['digital']['program'])

    def test_blank_canvas_theory_common_inputs_and_replay(self):
        spec=study.plan({'document_schema':2,'program':c.preset(['sink'])},
                        '比较 BPSK、QPSK 和 16QAM 在 Eb/N0 从 0 到 4 dB 每 2 dB 的表现',{'trials':2})
        self.assertEqual(spec['estimated_runs'],18)
        result=study.run(spec['document'],spec['settings'])
        rows=result['rows']
        self.assertEqual(len(rows),9)
        self.assertEqual(len({r['input_hash'] for r in rows}),1)
        for i in (0,3):
            m=rows[i]['metrics']
            self.assertAlmostEqual(m['theory_ber'],.5*math.erfc(1))
            self.assertLess(abs(m['ber']-m['theory_ber']),.02)
            self.assertEqual(m['bit_count'],4096)
            self.assertEqual(m['ber'],m['bit_errors']/m['bit_count'])
        self.assertEqual(rows[6]['metrics']['esn0_db'],10*math.log10(4))
        self.assertEqual(result['best']['token'],wb.build_document(result['document'])['token'])
        json.dumps(result,allow_nan=False)

    def test_factorial_single_ablation_and_monte_carlo(self):
        factor=study.plan(self.raw,'用两个参数做多因素实验',{'trials':1})['settings']
        for a in factor['axes']:
            a['values']=a['values'][:2]
        grid=study.run(self.raw,factor)
        self.assertEqual(len(grid['rows']),4)
        self.assertEqual(len({r['input_hash'] for r in grid['rows']}),1)
        control=study.run(self.raw,{'mode':'ablation','trials':2})
        self.assertEqual([r['params']['ablation'] for r in control['rows']],[0,1])
        self.assertIn('Hamming',control['rows'][1]['label'])
        self.assertNotEqual(control['rows'][0]['token'],control['rows'][1]['token'])
        single=study.run(self.raw,{'mode':'single','trials':1,'axes':[factor['axes'][0]]})
        self.assertEqual(len(single['rows']),2)
        repeated=study.run(self.raw,{'mode':'monte_carlo','trials':4})
        self.assertEqual(repeated['best']['seeds'],[42,43,44,45])
        self.assertEqual(repeated['best']['metrics']['bit_count'],2048)
        self.assertEqual(self.raw,c.PRESETS['digital']['program'])

    def test_optimization_is_sequential_reproducible_and_verified(self):
        for method in study.METHODS:
            with self.subTest(method=method):
                prompt='BER 低于 0.001 时尽可能提高有效吞吐率'
                spec=study.plan(self.raw,prompt,dict(method=method,budget=7,patience=0,trials=2))
                settings=spec['settings']
                self.assertEqual((settings['objective'],settings['limit_ber']),('throughput',.001))
                progress=[]
                r=study.run(self.raw,settings,progress.append)
                self.assertTrue(progress[-1]['complete'])
                self.assertEqual(r['completed'],16)
                self.assertEqual(len({tuple(row['params'].values()) for row in r['rows']}),7)
                self.assertTrue(any(row['pareto'] for row in r['rows']))
                self.assertEqual(r['best']['score'],max(row['score'] for row in r['rows']))
                self.assertTrue(set(r['best']['seeds']).isdisjoint(r['verification']['seeds']))
                self.assertEqual(r['best']['token'],wb.build_document(r['document'])['token'])
                self.assertEqual(r,study.run(self.raw,settings))
                json.dumps(r,allow_nan=False)

    def test_board_resource_measurement_and_ablation(self):
        wave=study.run(c.PRESETS['board_scope_receiver']['program'],
                       dict(mode='optimize',method='pareto',objective='resources',
                            secondary='evm_percent',budget=2,trials=1))
        self.assertGreater(wave['best']['metrics']['resources'],0)
        self.assertAlmostEqual(wave['best']['metrics']['latency_ms'],1180)
        for name in ('board_link_hamming','board_auto_button'):
            result=study.run(c.PRESETS[name]['program'],dict(mode='ablation',trials=1))
            self.assertEqual(len(result['rows']),2)
            self.assertGreater(result['rows'][0]['metrics']['throughput'],0)
        legacy=study.run(c.PRESETS['board_link_batch']['program'],dict(mode='monte_carlo',trials=1))
        self.assertAlmostEqual(legacy['best']['metrics']['fer'],.1)
        with self.assertRaisesRegex(ValueError,'可移除'):
            study.plan(c.PRESETS['board_link_text']['program'],'消融实验')

    def test_limits_early_stop_and_cancel(self):
        r=study.run(self.raw,{'mode':'optimize','trials':1,'budget':10,'patience':1})
        self.assertEqual(r['stop_reason'],'early_stop')
        self.assertLess(r['completed'],r['planned'])
        cancel=threading.Event()
        r=study.run(self.raw,{'mode':'single'},lambda result:cancel.set(),cancel)
        self.assertEqual(r['stop_reason'],'cancelled')
        self.assertFalse(r['complete'])
        self.assertEqual(r['completed'],1)
        for options in ({'mode':'optimize','trials':100},{'limit_ber':float('nan')},
                        {'axes':[{'path':'globals/seed','values':[5]}]},
                        {'axes':[{'path':'linear/block-4/esn0_db','values':[999]}]}):
            with self.assertRaises(ValueError):
                study.run(self.raw,options)

    def test_resume_replays_decisions_and_only_measures_remaining_trials(self):
        for mode,method in [('single','bayes'),('monte_carlo','bayes'),('compare','bayes'),
                            *(('optimize',name) for name in study.METHODS)]:
            with self.subTest(mode=mode,method=method):
                cfg=dict(mode=mode,method=method,trials=3,budget=6,patience=0)
                updates=[]
                full=study.run(self.raw,cfg,updates.append)
                self.assertEqual([step['completed'] for step in updates],list(range(1,full['completed']+1)))
                self.assertTrue(updates[-1]['complete'])
                checkpoints=[updates[1],updates[-2]]
                if mode=='optimize': checkpoints.append(updates[12])
                for checkpoint in checkpoints:
                    saved=json.loads(json.dumps(checkpoint))
                    with patch.object(study,'_trial',wraps=study._trial) as measure:
                        resumed=study.run(self.raw,cfg,resume=saved)
                    self.assertEqual(full,resumed)
                    self.assertEqual(measure.call_count,full['completed']-checkpoint['completed'])
        with self.assertRaisesRegex(ValueError,'检查点'):
            study.run(self.raw,dict(cfg,budget=7),resume=saved)

    def test_archive_restart_favorites_and_candidate_recheck(self):
        def finish(jobs,task):
            job=jobs.get('lab',task['id'])
            with job.condition:
                job.condition.wait_for(lambda:job.status in ('completed','cancelled','failed'),timeout=20)
            self.assertEqual(job.status,'completed',job.error)
            return jobs.study_history('lab',job.id)

        cfg=dict(mode='optimize',method='pareto',trials=3,budget=6,patience=0)
        partial=[]
        full=study.run(self.raw,cfg,partial.append)
        with TemporaryDirectory() as root:
            slots=threading.BoundedSemaphore(1)
            jobs=Jobs(root,slots)
            try:
                with patch.object(study,'_trial',wraps=study._trial) as measure:
                    saved=jobs.study_import('lab',dict(source=self.raw,result=partial[9]))
                self.assertEqual(measure.call_count,10)
                key=saved['id']
                self.assertFalse(saved['result']['complete'])
                self.assertEqual(jobs.study_history('other')['items'],[])
                with self.assertRaises(KeyError):
                    jobs.study_history('other',key)
            finally:
                jobs.close()
            jobs=Jobs(root,slots)
            try:
                self.assertEqual(jobs.status('lab',key)['status'],'interrupted')
                persist=jobs.persist
                def cancel_after_last_measurement(job,value):
                    persist(job,value)
                    if value['complete']:
                        jobs.control('lab',job.id,'cancel')
                with patch.object(jobs,'persist',cancel_after_last_measurement), \
                     patch.object(study,'_trial',wraps=study._trial) as measure:
                    current=finish(jobs,jobs.control('lab',key,'resume'))
                self.assertEqual(measure.call_count,full['completed']-10)
                self.assertEqual(current['result'],full)
                index=(full['best']['index']+1)%len(full['rows'])
                jobs.study_favorites('lab',current['id'],[index])
                with patch.object(study,'_trial',wraps=study._trial) as measure:
                    job=jobs.start('lab','workbench-study',dict(verify_id=current['id'],candidate=index))
                    record=finish(jobs,job)
                self.assertEqual(measure.call_count,cfg['trials'])
                self.assertEqual(record['favorites'],[index])
                result=record['result']
                self.assertEqual(result['rows'],full['rows'])
                self.assertEqual(result['verification']['index'],index)
                self.assertTrue(set(result['verification']['seeds']).isdisjoint(result['rows'][index]['seeds']))
                self.assertEqual(wb.build_document(result['document'])['token'],result['rows'][index]['token'])
                with patch.object(study,'_trial',wraps=study._trial) as measure:
                    restored=jobs.study_import('lab',record)
                self.assertEqual(measure.call_count,result['completed'])
                self.assertEqual(restored['result'],result)
                self.assertEqual(restored['favorites'],[index])
                before=jobs.study_history('lab')['items']
                sample=result['samples'][1]
                for change in [dict(seed=sample['seed']+1),dict(input_hash='changed'),dict(checks=not sample['checks']),
                               dict(metrics=dict(sample['metrics'],bit_errors=sample['metrics']['bit_errors']+1))]:
                    forged=deepcopy(record)
                    forged['result']['samples'][1].update(change)
                    with self.assertRaisesRegex(ValueError,'第 2 次测量记录'):
                        jobs.study_import('lab',forged)
                self.assertEqual(jobs.study_history('lab')['items'],before)
            finally:
                jobs.close()


if __name__=='__main__':
    unittest.main()
