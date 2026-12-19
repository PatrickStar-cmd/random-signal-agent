"""Natural-language engineering previews use the real document checks and execution."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_graph_v0411 as graph
from src import communication_workbench_v0412 as bench
from src.communication_copilot import plan
from src.llm_client import OpenAICompatibleClient


REQUEST = '帮我搭建一个采用 Hamming 编码和 QPSK 调制的通信系统，经过高斯白噪声信道，信噪比设置为 8 dB。'


def blocks(response):
    return response['document']['program']['blocks']


def names(response):
    return [b['kind'] for b in blocks(response)]


def call(request):
    return {'choices':[{'message':{'tool_calls':[{'type':'function','function':{
        'name':'plan_communication','arguments':json.dumps(request)}}]}}]}


class CopilotTests(unittest.TestCase):
    def test_multiturn_preview_and_execute(self):
        original = deepcopy(c.PRESETS['digital']['program'])
        first = plan(original,REQUEST)
        self.assertEqual(original,c.PRESETS['digital']['program'])
        self.assertEqual(names(first),['random_bits','hamming_encode','mod_qpsk','awgn','demod_qpsk','hamming_decode','sink'])
        self.assertEqual(blocks(first)[3]['params']['esn0_db'],8)
        self.assertEqual(first['token'],bench.build_document(first['document'])['token'])
        self.assertEqual(bench.run_document(first['document'])['result']['metrics']['bit_count'],512)
        second = plan(first['document'],'把信噪比改成 2 dB。')
        self.assertEqual(blocks(first)[3]['params']['esn0_db'],8)
        self.assertEqual(blocks(second)[3]['params']['esn0_db'],2)
        self.assertEqual(second['selected_id'],blocks(second)[3]['id'])
        explanation = plan(second['document'],'解释选中的积木。',second['selected_id'])
        self.assertIn('高斯白噪声',explanation['reply'])
        self.assertIn('2.0',explanation['reply'])
        third = plan(second['document'],'再提高 3 dB',second['selected_id'])
        self.assertEqual(blocks(third)[3]['params']['esn0_db'],5)
        fourth = plan(third['document'],'将当前的 QPSK 替换成 BPSK。')
        self.assertEqual(names(fourth)[2:5],['mod_bpsk','awgn','demod_bpsk'])
        self.assertEqual(blocks(fourth)[3]['params']['esn0_db'],5)
        self.assertEqual(plan(fourth['document'],'运行')['token'],fourth['token'])

    def test_study_diagnosis_and_optimization_keep_project(self):
        doc=plan(None,REQUEST)['document']
        for text,intent in [
            ('为什么误码率这么高？','diagnose'),
            ('比较 BPSK、QPSK 和 16QAM 在不同信噪比下的性能。','study'),
            ('在误码率低于 0.001 的情况下，尽可能提高有效传输速率。','optimize'),
        ]:
            response=plan(doc,text)
            self.assertEqual(response['intent'],intent)
            self.assertEqual(response['goal'],text)
            self.assertEqual(response['document'],doc)
            self.assertFalse(response['changes'])

    def test_insertion_removal_and_pairing(self):
        source=c.preset(['random_bits','mod_bpsk','awgn','sink'])
        partial=plan(source,'补全接收端')
        self.assertIn('demod_bpsk',names(partial))
        coded=plan(partial['document'],'加一个重复码编码')
        changed=plan(coded['document'],'把重复次数调为 5')
        self.assertEqual([b['params']['factor'] for b in blocks(changed) if 'factor' in b['params']],[5,5])
        shifted=plan(changed['document'],'在信道前插入相位偏移 15 度')
        self.assertEqual(names(shifted)[3:5],['phase_shift','awgn'])
        self.assertEqual(blocks(shifted)[3]['params']['degrees'],15)
        plain=plan(shifted['document'],'移除重复码')
        self.assertEqual(names(plain),['random_bits','mod_bpsk','phase_shift','awgn','demod_bpsk','sink'])
        base=plan(None,REQUEST)['document']
        self.assertEqual(names(plan(base,'删除汉明译码')),['random_bits','mod_qpsk','awgn','demod_qpsk','sink'])
        self.assertIn('demod_bpsk',names(plan(base,'用 BPSK 替换 QPSK')))
        wave=plan(base,'加入 OFDM')
        self.assertEqual(names(wave)[3:6],['tx_ofdm','complex_awgn','rx_ofdm'])
        self.assertEqual(blocks(wave)[4]['params']['snr_db'],8)

    def test_templates_and_channels(self):
        for preset in c.PRESETS.values():
            loaded=plan(None,'载入示例'+preset['label'])
            self.assertEqual(loaded['document']['name'],preset['label'])
            self.assertEqual(loaded['token'],bench.build_document(loaded['document'])['token'])
        for request,kind in [('创建 FM 模拟调制系统','analog_awgn'),('搭建 QPSK OFDM 链路','tx_ofdm'),
                             ('搭建 QPSK RRC 链路','rx_matched'),('创建 Wi-Fi 收发','uart_link'),
                             ('创建 LDPC 与 16-QAM 链路','soft_qam16')]:
            self.assertIn(kind,names(plan(None,request)))
        text=plan(None,'新建文本信源发送“Hello Ocean” 经过 QPSK 调制')
        self.assertEqual(blocks(text)[0]['params']['text'],'Hello Ocean')

    def test_edit_graph_preserves_other_branch(self):
        doc={'document_schema':2,'graph':graph.demo(),'graphActiveBranch':'rx2'}
        before=deepcopy(doc)
        selected=doc['graph']['branches'][1]['blocks'][1]['id']
        update=plan(doc,'把步长设置为 0.07',selected)
        result=update['document']['graph']
        self.assertEqual(doc,before)
        self.assertEqual(result['branches'][0],doc['graph']['branches'][0])
        self.assertEqual(result['branches'][1]['blocks'][1]['params']['step_size'],.07)

    def test_model_uses_registered_tool_without_private_data(self):
        client=OpenAICompatibleClient('https://models.example/v1','unit-test-private-key','planner')
        request={'intent':'edit','chain':['random_bits','mod_qpsk','awgn'],
                 'actions':[{'op':'set','target':'awgn','param':'esn0_db','value':7}]}
        doc=c.preset(['text','mod_bpsk','ideal','demod_bpsk','sink'],{0:{'text':'Private user data'}})
        with patch.object(client,'_request_json',return_value=call(request)) as sent:
            response=plan(doc,'生成七分贝的 QPSK 系统',client=client)
            body=sent.call_args.args[1]
            self.assertEqual(body['tools'][0]['function']['name'],'plan_communication')
            self.assertNotIn('Private user data',json.dumps(body))
            self.assertNotIn(client.api_key,json.dumps(response))
            self.assertEqual(response['engine'],'model')
            self.assertEqual(blocks(response)[2]['params']['esn0_db'],7)

    def test_invalid_plans_and_ranges(self):
        client=OpenAICompatibleClient('https://models.example/v1','unit-test-private-key','planner')
        doc=c.PRESETS['digital']['program']
        for edit in [
            {'intent':'edit','chain':['user_code']},
            {'intent':'edit','actions':[{'op':'deploy'}]},
            {'intent':'edit','actions':[{'op':'set','target':'awgn','param':'esn0_db','value':500}]},
            {'intent':'edit','actions':[{'op':'replace','target':'sink','kind':'text'}]},
            {'intent':'run','actions':[{'op':'remove','target':'random_bits'}]},
        ]:
            with patch.object(client,'_request_json',return_value=call(edit)),self.assertRaises(ValueError):
                plan(doc,'运行',client=client)
        for text in ('把信噪比设置为 999 dB','请创建 32QAM 系统','调整未知参数','删除信宿'):
            with self.assertRaises(ValueError,msg=text):
                plan(doc,text)
        with self.assertRaises(ValueError):
            plan(doc,'删除未知积木',doc['blocks'][1]['id'])


if __name__=='__main__':
    unittest.main()
