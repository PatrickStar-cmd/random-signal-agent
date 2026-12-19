"""Translate local or model tool plans into isolated, validated Scratch previews."""
from copy import deepcopy
import json
from uuid import uuid4

from src import communications as c, communication_studio as studio
from src import communication_workbench_v0412 as bench
from src import communication_copilot_local as local
from src.llm_client import LLMClientError


INTENTS = {
    'edit': '工程预览已通过 Build，确认后可应用到画布。',
    'run': '按当前工程执行桌面仿真。',
    'diagnose': '沿信号路径检查各级输入、输出与误差。',
    'study': '使用同一批输入设计对照实验。',
    'optimize': '按目标约束寻找参数，再用独立输入复验。',
    'explain': '积木讲解',
}
ACTIONS = {
    'set': ('target', 'param', 'value'),
    'increase': ('target', 'param', 'value'),
    'add': ('kind',),
    'before': ('target', 'kind'),
    'after': ('target', 'kind'),
    'remove': ('target',),
    'replace': ('target', 'kind'),
    'complete': (),
    'pair': (),
}
TOOL = {
    'type': 'function',
    'function': {
        'name': 'plan_communication',
        'description': '提出一份 Scratch 工程修改或实验意图。只允许预览，并由本机检查。',
        'parameters': {
            'type': 'object', 'required': ['intent'], 'additionalProperties': False,
            'properties': {
                'intent': {'type': 'string', 'enum': list(INTENTS)},
                'preset': {'type': 'string', 'description': '新建工程时选用的示例 ID'},
                'chain': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': c.CONFIG['max_blocks'],
                          'description': '新建工程的积木种类序列，可只提供信源、发送与信道部分'},
                'focus': {'type': 'string', 'description': '讲解的积木 ID 或 all'},
                'actions': {
                    'type': 'array', 'maxItems': c.CONFIG['max_blocks'],
                    'items': {'type': 'object', 'required': ['op'], 'additionalProperties': False,
                              'properties': {
                                  'op': {'type': 'string', 'enum': list(ACTIONS)},
                                  'target': {'type': 'string', 'description': '积木 ID、种类、selected 或 globals'},
                                  'kind': {'type': 'string'},
                                  'param': {'type': 'string'},
                                  'value': {'type': ['number','string','boolean']},
                              }},
                },
            },
        },
    },
}


def _model_plan(client, text, program, selected_id):
    if not client.configured:
        raise ValueError('请在模型设置中启用服务并选择模型，或切换到本地模式。')
    # Send only the active structure. Files, recorded samples and free-text fields stay local.
    context = {
        'instruction': text, 'selected': selected_id,
        'globals': {key:program[key] for key in c.CONFIG['defaults']},
        'blocks': [[b['id'], b['kind'], {k:v for k,v in b['params'].items() if type(v) in (int,float,bool)}]
                   for b in program['blocks']],
        'catalog': {k:[v['label'], [p for p in v['params'] if p not in ('data','filename','name')]]
                    for k,v in c.BLOCKS.items()},
        'presets': {k:v['label'] for k,v in c.PRESETS.items()},
    }
    prompt = ('通过唯一一次工具调用规划通信实验。解释用 explain，诊断用 diagnose，扫描比较用 study，'
              '选参用 optimize，按原工程执行用 run。新建和修改均用 edit，仅在新建时提供 chain 或 preset 之一。'
              '新链可省略接收端，由系统补齐。改动指向当前积木 ID，新链可用积木种类。'
              '操作格式为 op 和以下所需字段，严格按目录选种类与参数名。'
              '修改调制器时接收端自动配对。全局参数为 seed、sample_rate、sample_count、symbol_rate。'
              '使用结构化参数，每次数值修改一项，increase 的值为带符号增量。'
              + json.dumps(ACTIONS))
    try:
        response = client.complete(
            [{'role':'system','content':prompt}, {'role':'user','content':json.dumps(context,ensure_ascii=False)}],
            tools=[TOOL],tool_choice={'type':'function','function':{'name':'plan_communication'}})
    except LLMClientError:
        raise ValueError('模型调用失败，请检查模型配置和工具调用支持。') from None
    try:
        call, = response.message['tool_calls']
        function = call['function']
        if function['name']!='plan_communication':
            raise ValueError
        raw = function['arguments']
        if not isinstance(raw,str) or (client.api_key and client.api_key in raw):
            raise ValueError
        return json.loads(raw)
    except (TypeError,KeyError,ValueError):
        raise ValueError('模型需要返回一次有效的工程规划工具调用。') from None


def _check(request):
    if (not isinstance(request,dict) or set(request)-{'intent','preset','chain','focus','actions'}
            or not isinstance(request.get('intent'),str) or request['intent'] not in INTENTS):
        raise ValueError('请选择有效的通信实验意图。')
    if 'focus' in request and not isinstance(request['focus'],str):
        raise ValueError('请选择要说明的积木。')
    if request['intent']!='edit':
        if set(request)-{'intent','focus'}:
            raise ValueError('请将工程修改作为单独的预览操作。')
        return
    if 'preset' in request and ('chain' in request or not isinstance(request['preset'],str) or request['preset'] not in c.PRESETS):
        raise ValueError('请从通信实验室选择一个示例。')
    limit = c.CONFIG['max_blocks']
    if 'chain' in request:
        kinds = request['chain']
        if not isinstance(kinds,list) or not 1<=len(kinds)<=limit or any(type(k)!=str or k not in c.BLOCKS for k in kinds):
            raise ValueError('新链路需要有效的积木种类序列。')
    actions = request.get('actions',[])
    if not isinstance(actions,list) or len(actions)>limit:
        raise ValueError('请分批预览积木改动。')
    if not actions and 'preset' not in request and 'chain' not in request:
        raise ValueError('请指定要创建的链路或要修改的参数。')
    for action in actions:
        op = action.get('op') if isinstance(action,dict) else None
        if (type(op)!=str or op not in ACTIONS or set(action)!={'op',*ACTIONS[op]}
                or any(type(action[k])!=str or not action[k] for k in ACTIONS[op] if k!='value')
                or 'kind' in action and action['kind'] not in c.BLOCKS):
            raise ValueError('请选择有效的积木、参数与编辑操作。')


def _find(blocks, target, selected_id):
    if target=='selected':
        target = selected_id
    matches = [b for b in blocks if b['id']==target]
    if not matches:
        matches = [b for b in blocks if b['kind']==target]
    if len(matches)==1:
        return matches[0]
    if len(matches)>1:
        for block in matches:
            if block['id']==selected_id:
                return block
        raise ValueError('链路中有多个同类积木，请先选中其中一个。')
    raise ValueError('请在当前链路中选中要操作的积木。')


def _change(program, action, selected_id):
    op, key, value = action['op'],action['param'],action['value']
    if action['target']=='globals':
        if key not in c.CONFIG['defaults']:
            raise ValueError('请使用采样率、样本数、符号率或种子。')
        params,default = program,c.CONFIG['defaults'][key]
    else:
        block = _find(program['blocks'],action['target'],selected_id)
        spec = c.BLOCKS[block['kind']]['params'].get(key)
        if spec is None or key in ('data','filename','name'):
            raise ValueError('请从该积木的可调参数中选择。')
        params,default,selected_id = block['params'],spec['default'],block['id']
    if op=='increase':
        current = params.get(key, default)
        if type(current) not in (int,float) or type(value) not in (int,float):
            raise ValueError('相对调节需要数值参数。')
        value += current
    if type(value) not in (int,float,bool,str) or type(value) is int and value.bit_length()>63:
        raise ValueError('请使用有效的参数值。')
    params[key] = value
    return selected_id


def _convert(block,kind):
    if kind not in c.BLOCKS:
        raise ValueError('请选择具有配对解调器的调制方式。')
    params = {k:v for k,v in block['params'].items() if k in c.BLOCKS[kind]['params']}
    block.update(kind=kind,params=params)


def _structure(program, action, selected_id):
    blocks = program['blocks']
    op, kind = action['op'],action.get('kind')
    target = _find(blocks,action['target'],selected_id) if 'target' in action else None
    if op in ('remove','replace'):
        prior = target['kind']
        if prior=='sink':
            raise ValueError('固定信宿保留在链路末端。')
        if op=='remove':
            if prior in c.PAIRS:
                # A decoder is paired in reverse order, including nested copies of the same code.
                encoder = c.PAIRS[prior]
                position = [b for b in blocks if c.PAIRS.get(b['kind'])==encoder].index(target)
                matches = [b for b in reversed(blocks) if b['kind']==encoder]
                if position<len(matches):
                    blocks.remove(matches[position])
            if prior in c.CHANNELS and not any(b is not target and b['kind'] in c.CHANNELS for b in blocks):
                _convert(target,'ideal')
            else:
                blocks.remove(target)
            return None
        if prior.startswith('mod_') and kind.startswith('mod_'):
            for b in blocks:
                if b['kind'] in ('demod_'+prior[4:],'soft_'+prior[4:]):
                    _convert(b,b['kind'].split('_')[0]+'_'+kind[4:])
        _convert(target,kind)
        return target['id']
    if target:
        index = blocks.index(target)+int(op=='after')
    elif kind in c.online.hw.SAMPLE_KINDS:
        index = next((i for i,b in enumerate(blocks) if b['kind']=='board_sync'),len(blocks))
    elif kind in c.SOURCES:
        index = 0
    elif kind in c.ENCODERS:
        index = next((i for i,b in enumerate(blocks) if b['kind'].startswith('mod_') or b['kind'] in c.CHANNELS),len(blocks))
    elif kind in c.CHANNELS:
        ideal = next((b for b in blocks if b['kind']=='ideal'),None)
        if ideal:
            _convert(ideal,kind)
            return ideal['id']
        index = max((i for i,b in enumerate(blocks) if b['kind'] in c.CHANNELS or b['kind'].startswith(('mod_','tx_'))),default=-1)+1
    elif kind.startswith('tx_'):
        index = next((i for i,b in enumerate(blocks) if b['kind'] in c.CHANNELS),len(blocks))
    else:
        index = next((i for i,b in enumerate(blocks) if b['kind'].startswith(('demod_','soft_')) or b['kind']=='sink'),len(blocks))
    key = 'auto-'+uuid4().hex[:12]
    blocks.insert(index,{'id':key,'kind':kind,'params':{}})
    return key


def _edit(base, request, selected_id):
    if 'preset' in request:
        item = c.PRESETS[request['preset']]
        doc = {'document_schema':2,'name':item['label'],'program':deepcopy(item['program'])}
    elif 'chain' in request:
        doc = {'document_schema':2,'name':'通信实验','program':c.preset(request['chain'])}
    else:
        doc = deepcopy(base)
    program = doc['program']
    rebuild = 'chain' in request and program['blocks'][-1]['kind']!='sink'
    pair = rebuild
    for action in request.get('actions',[]):
        op = action['op']
        if op in ('set','increase'):
            selected_id = _change(program,action,selected_id)
            if action['target']!='globals':
                target = _find(program['blocks'],selected_id,None)
                pair |= target['kind'] in c.ENCODERS or target['kind']=='awgn'
        elif doc.get('graph'):
            raise ValueError('分支工程支持按当前接收分支调整参数，请在线性画布上修改结构。')
        elif op=='pair':
            pair = True
        else:
            if op!='complete':
                selected_id = _structure(program,action,selected_id)
            rebuild = pair = True
    if rebuild and any(b['kind'] in ('tx_rrc','tx_ofdm') for b in program['blocks']):
        for b in program['blocks']:
            if b['kind']=='awgn':
                level = b['params'].get('esn0_db',c.BLOCKS['awgn']['params']['esn0_db']['default'])
                b.update(kind='complex_awgn',params={'snr_db':level})
    program = c.normalize(program)
    if rebuild:
        try:
            program = studio.complete_receiver(program)
        except KeyError:
            raise ValueError('请选用带有配对接收器的编码和调制组合。') from None
    if pair:
        program = studio.pair_parameters(program)
    if doc.get('graph'):
        g = doc['graph']
        g['globals'].update({k:program[k] for k in c.CONFIG['defaults']})
        branch = next(b for b in g['branches'] if b['id']==doc['graphActiveBranch'])
        active = g['prefix']+branch['blocks']+g['tail']
        for old,new in zip(active,program['blocks'],strict=True):
            old['params'] = new['params']
    doc['program'] = program
    doc.pop('graphResult',None)
    try:
        built = bench.build_document(studio.validate_document(doc))
    except KeyError:
        raise ValueError('请核对调制方式、编码器和配对接收器。') from None
    return built['document'],built['token'],selected_id


def _changes(old, new):
    before = {b['id']:b for b in old['blocks']}
    after = {b['id']:b for b in new['blocks']}
    for k,name in local.GLOBALS.items():
        if new[k]!=old.get(k):
            yield f"{name}  {old.get(k,'默认')} → {new[k]}"
    for key,b in before.items():
        if key not in after:
            yield '移除 '+c.BLOCKS[b['kind']]['label']
    for key,b in after.items():
        spec = c.BLOCKS[b['kind']]
        prior = before.get(key)
        if prior is None:
            yield '添加 '+spec['label']
        elif prior['kind']!=b['kind']:
            yield c.BLOCKS[prior['kind']]['label']+' → '+spec['label']
        else:
            for name,field in spec['params'].items():
                a = prior['params'].get(name,field['default'])
                z = b['params'].get(name,field['default'])
                if a!=z:
                    if field['type']=='text':
                        a,z = str(len(a))+' 个字符',str(len(z))+' 个字符'
                    yield f"{spec['label']}  {field['label']}  {a} → {z}"


def _explain(program, focus, selected_id):
    rows = program['blocks']
    if focus=='all':
        return '\n'.join(f"{i}  {c.BLOCKS[b['kind']]['label']}  {c.BLOCKS[b['kind']]['description']}"
                        for i,b in enumerate(rows,1)),selected_id
    if focus in c.BLOCKS and all(focus not in (b['kind'],b['id']) for b in rows):
        meta = c.BLOCKS[focus]
        inputs,output = studio.contract(focus)
        return meta['label']+'  '+meta['description']+'\n'+' / '.join(inputs)+' → '+output,None
    block = _find(rows,focus,selected_id)
    meta = c.BLOCKS[block['kind']]
    port = studio.describe(program)['ports'][rows.index(block)]
    lines = [meta['label']+'  '+meta['description'],port['input']+' → '+port['output']]
    for key,spec in meta['params'].items():
        value = block['params'].get(key,spec['default'])
        if spec['type']=='text':
            value = str(len(value))+' 个字符'
        else:
            value = spec.get('choice_labels',{}).get(value,value)
        lines.append(f"{spec['label']}  {value}")
    return '\n'.join(lines),block['id']


def plan(document, text, selected_id=None, client=None):
    """Return a candidate built with the same compiler as the canvas. Never apply or deploy."""
    if not isinstance(text,str) or not text.strip() or len(text)>4000:
        raise ValueError('请输入 1 到 4000 个字符的实验要求。')
    if selected_id is not None and (not isinstance(selected_id,str) or len(selected_id)>100):
        raise ValueError('请选择有效的积木。')
    if document is None:
        document = {'document_schema':2,'program':c.preset(['sink'])}
    base = studio.validate_document(document)
    program = base['program']
    text = text.strip()
    request = (_model_plan(client,text,program,selected_id) if client is not None
               else local.parse(program,text,selected_id))
    _check(request)
    intent = request['intent']
    result, token, changes = base,None,[]
    reply = INTENTS[intent]
    if intent=='explain':
        reply,selected_id = _explain(program,request.get('focus','selected'),selected_id)
    elif intent=='edit':
        result,token,selected_id = _edit(base,request,selected_id)
        changes = list(_changes(program,result['program']))
        if 'chain' in request or 'preset' in request:
            changes.insert(0,'新建工程  '+result['name'])
        rows = result['program']['blocks']
        if selected_id not in {b['id'] for b in rows}:
            selected_id = next((b['id'] for b in rows if b['kind'].startswith('mod_')),rows[0]['id'])
        reply += '\n'+' → '.join(c.BLOCKS[b['kind']]['label'] for b in rows)
        for b in rows:
            for key in ('esn0_db','snr_db','snr'):
                if key in b['params']:
                    reply += '\n'+c.BLOCKS[b['kind']]['label']+'  '+('Es/N₀' if key=='esn0_db' else 'SNR')+f"  {b['params'][key]:g} dB"
    elif intent=='run':
        token = bench.build_document(base)['token']
    return dict(intent=intent, document=result, token=token, changes=changes, selected_id=selected_id,
                new_project='preset' in request or 'chain' in request,
                reply=reply, engine='model' if client is not None else 'local', goal=text)
