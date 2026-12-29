"""Real coursework files, private replay, grading and revision comparisons."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import capstone_classroom as classroom
from src import capstone_missions as missions


def call(action, **payload):
    return json.loads(json.dumps(classroom.run(dict(action=action,**payload)),allow_nan=False))


def measure(doc, scene='normal'):
    result=missions.run(dict(action='measure',mission='02',document=doc,scenario=scene))
    return dict(kind='measure',document=doc,scenario=scene,seed=result['seed'],metrics=result['metrics'])


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        issue=call('publish',config=dict(mission='02',title='浮标课堂',hints=1))
        self.task=issue['task']
        self.key=issue['key']
        self.key['seeds']=[1042,2042,4042]
        self.base=self.task['document']
        self.doc=missions.run(dict(action='start',mission='02',design='alternative'))['document']
        self.work=dict(task=self.task['id'],student='学生甲',document=self.doc,
                       notes=['固定能量','改用 BPSK','同输入对照','复验稳定性','吞吐率与误码率权衡'],
                       evidence=[measure(self.base),measure(self.doc),dict(kind='verify',document=self.doc)])

    def submit(self):
        return call('submit',task=self.task,work=self.work)

    def test_publish_requirements_and_private_conditions(self):
        self.assertEqual(self.task,call('check',task=self.task)['task'])
        self.assertEqual(self.task['hints'],1)
        self.assertEqual(self.task['mode'],'exam')
        self.assertNotIn('seeds',self.task)
        self.assertNotIn('result',self.base)
        for extra in (dict(hints=5),dict(weights=[1]*6),dict(allowed=['mod_bpsk']),dict(steps=['实验'])):
            with self.assertRaises(ValueError):
                call('publish',config=dict(mission='02',**extra))
        self.work['notes'][1]=''
        with self.assertRaisesRegex(ValueError,'系统搭建'):
            self.submit()
        self.task['requirements'][1]=False
        self.submit()

    def test_private_grading_and_second_submission(self):
        first=self.submit()
        other=self.submit()
        other['submission']['student']='学生乙'
        rows=call('grade',key=self.key,submissions=[first['submission'],other['submission']])['reviews']
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['scores'],[None,15,20,None,20,None])
        self.assertTrue(all(rows[0]['stages']))
        self.assertEqual(rows[0]['metrics']['bit_count'],1536)
        fields=dict(key=self.key,submission=first['submission'],comments=['','','','对照另一工况',''],decision='修改后重交')
        feedback=call('feedback',manual=[15,10,15],**fields)['feedback']
        self.assertEqual(feedback['score'],95)
        self.assertEqual(feedback['id'],first['snapshot']['id'])
        self.assertNotIn('seeds',feedback)
        with self.assertRaises(ValueError):
            call('feedback',manual=[15,16,15],**fields)
        self.work.update(previous=first['snapshot'],changes='新增正常工况和挑战工况对照',document=self.base)
        self.work['notes'][3]='检查参数变化'
        self.work['evidence']=[measure(self.base),measure(self.base,'stress'),dict(kind='verify',document=self.base)]
        second=self.submit()
        self.assertEqual(second['submission']['revision'],2)
        self.assertTrue(second['diff']['parameters'])
        self.assertEqual(second['diff']['notes'][0]['stage'],'优化复验')
        updated=call('grade',key=self.key,submissions=[second['submission']])['reviews'][0]
        self.assertFalse(updated['passed'])
        ber=next(x for x in updated['diff']['metrics'] if x['metric']=='ber')
        self.assertEqual(ber['before'],rows[0]['metrics']['ber'])
        self.assertGreater(ber['difference'],0)

    def test_six_missions_with_private_trials(self):
        for mission in missions.catalog():
            with self.subTest(mission=mission['title']):
                issued=call('publish',config=dict(mission=mission['id'],design='alternative',minimum=1))
                task=issued['task']
                doc=task['document']
                result=missions.run(dict(action='measure',mission=task['mission'],document=doc))
                evidence=[dict(kind='measure',document=doc,seed=result['seed'],metrics=result['metrics']),
                          dict(kind='verify',document=doc)]
                work=dict(self.work,task=task['id'],document=doc,evidence=evidence)
                student=call('submit',task=task,work=work)['submission']
                review=call('grade',key=issued['key'],submissions=[student])['reviews'][0]
                self.assertEqual(review['scores'][2],20)
                self.assertTrue(review['checks'])
                self.assertEqual(task['objective'],mission['objective'])

    def test_teacher_recomputes_scores_and_block_permissions(self):
        data=self.submit()['submission']
        data['evidence'][1]['metrics']['ber']=1
        data['scores']=[100]*6
        data['weights']=[0]*6
        row=call('grade',key=self.key,submissions=[data])['reviews'][0]
        self.assertEqual(row['scores'][2],0)
        self.assertFalse(row['replay'][1]['matches'])
        self.key['task']['allowed']=[b['kind'] for b in self.base['program']['blocks']]
        with self.assertRaisesRegex(ValueError,'开放范围'):
            call('grade',key=self.key,submissions=[data])

    def test_duplicate_trials_and_stale_evidence(self):
        self.work['evidence'][0]=deepcopy(self.work['evidence'][1])
        data=self.submit()['submission']
        row=call('grade',key=self.key,submissions=[data])['reviews'][0]
        self.assertEqual(row['distinct'],1)
        self.assertEqual(row['scores'][2],10)
        with self.assertRaises(ValueError):
            call('grade',key=self.key,submissions=[data,data])
        self.work['evidence'][2]['scenario']='stress'
        with self.assertRaisesRegex(ValueError,'复验'):
            self.submit()
        self.work['scenario']='recovery'
        with self.assertRaisesRegex(ValueError,'实测'):
            self.submit()


if __name__=='__main__':
    unittest.main()
