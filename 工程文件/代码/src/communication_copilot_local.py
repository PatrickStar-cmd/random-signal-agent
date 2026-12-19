"""Local vocabulary for the same typed editing operations used by the model."""
import re
from unicodedata import normalize

from src import communications as c


GLOBALS = {'sample_rate':'采样率','sample_count':'样本数','symbol_rate':'符号率','seed':'种子'}
MODES = {k[4:]:k for k in c.BLOCKS if k.startswith('mod_')}
MODES.update({'16qam':'mod_qam16','64qam':'mod_qam64','256qam':'mod_qam256','8psk':'mod_psk8',
              '2ask':'mod_ook','2fsk':'mod_fsk2','fsk':'mod_fsk2','dsbsc':'mod_dsb',
              '调频':'mod_fm','调幅':'mod_am','调相':'mod_pm','二相移键控':'mod_bpsk','四相移键控':'mod_qpsk'})
ALIASES = {
    '汉明':'hamming_encode','海明':'hamming_encode','hamming':'hamming_encode','卷积':'conv_encode',
    'viterbi':'conv_decode','重复码':'repeat_encode','重复编码':'repeat_encode','块交织':'interleave',
    '交织':'interleave','crc':'crc_append','扰码':'scramble','ldpc':'ldpc_encode','turbo':'turbo_encode',
    'polar':'polar_encode','bch':'bch_encode','pcm':'pcm_encode','dpcm':'dpcm_encode','adpcm':'adpcm_encode',
    '理想信道':'ideal','awgn':'awgn','白噪声':'awgn','高斯噪声':'awgn','高斯信道':'awgn',
    '衰减':'attenuation','相移':'phase_shift','相偏':'phase_shift','相位偏移':'phase_shift',
    '频偏':'frequency_offset','相位噪声':'phase_noise','瑞利':'rayleigh','rayleigh':'rayleigh',
    '莱斯':'rician','rician':'rician','多径':'complex_multipath','脉冲成形':'tx_rrc','根升余弦':'tx_rrc',
    'rrc':'tx_rrc','ofdm':'tx_ofdm','随机比特':'random_bits','pn':'pn_bits','m序列':'pn_bits',
    '文本':'text','正弦':'sine','方波':'square','前导':'tx_frame','导频':'tx_pilots','agc':'rx_agc',
    '均衡器':'rx_equalizer','自适应均衡':'rx_equalizer','载波恢复':'rx_carrier','匹配滤波':'rx_matched',
    '符号同步':'rx_timing','帧同步':'rx_frame','直流偏置':'dc_offset','直流消除':'rx_dc','信宿':'sink',
}
PRESETS = {
    'mimoofdm':'mimo_ofdm_mmse','mimo':'mimo_mmse','ofdma':'ofdma_fair','alamouti':'diversity_alamouti',
    'dsss':'dsss_rake','fhss':'fhss_acquisition','扩频':'dsss_rake','跳频':'fhss_acquisition',
    '通感':'ofdm_isac','music':'music_mvdr','曼彻斯特':'line_manchester','hdb3':'line_hdb3',
    '眼图':'baseband_isi','判决反馈':'recovery_dfe_nlms','nlms':'complex_nlms','cma':'blind_cma',
    'wifi':'board_wifi_live','蓝牙':'board_ble_live','ble':'board_ble_live','uart':'board_link_text',
    '双板':'board_hw_receiver','板端':'board_scope_receiver','pwm':'board_hw_wave','音频':'business_audio',
    '图像':'business_image','文件传输':'business_file','ofdm':'ofdm',
}
PARAMS = {
    '信噪比(?:snr)?|snr|es/?n0|awgn|白噪声(?:信道)?': ('esn0_db','snr_db','snr'),
    '比特数|比特长度|信源长度|数据长度|码长|序列长度': ('count',),
    '频偏': ('frequency_hz','hz'), '频率': ('frequency','hz'), '相移|相偏|相位偏移': ('degrees','phase'),
    '衰减': ('db',), '幅度|振幅': ('amplitude',), '码元速率|符号速率|波特率': ('rate','baudrate'),
    '每符号采样点数|每码元采样点数|sps': ('sps',), '滚降系数': ('rolloff',), '重复次数': ('factor',),
    '步长|学习率': ('step_size','mu','step'), '抽头数': ('taps','half_taps'), '回波系数': ('echo',),
    '子载波数|fft点数': ('nfft',), '循环前缀长度|循环前缀|cp': ('cp',), '帧数': ('frames',),
    '衰落系数|多普勒频移': ('doppler','doppler_hz'), '迭代次数': ('iterations',),
}
NUM = r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?'
CHANGE = r'的?(?:值|大小)?(?:再)?(提高|增大|增加|上调|降低|调低|减小|减少|下调|改成|改为|修改为|改到|调到|调为|设为|设置为|调整为|等于|变成|设置|为|[:=])?'


def _mentions(text, mapping):
    # Preserve compound names such as DQPSK, ADPCM and 16QAM.
    pattern = '|'.join((r'(?<![a-z])'+re.escape(k)+r'(?![a-z])') if k.isascii() else re.escape(k)
                       for k in sorted(mapping,key=len,reverse=True))
    return list(dict.fromkeys(mapping[m[0]] for m in re.finditer(pattern,text)))


def _normalize(text):
    text = re.sub(r'(?<=[a-z])\s+(?=[a-z]|\d+(?:qam|psk|ask|fsk))','+',normalize('NFKC',text).lower())
    return re.sub(r'\s+|(?<=[a-z0-9])-(?=[a-z])','',text)


def _resolve(text,blocks,selected):
    if re.search(r'选中|这个|这块|这一块|该积木|这一项|当前积木|它',text):
        return 'selected'
    order = re.search(r'第(\d+)块',text)
    if order:
        i = int(order[1])-1
        if not 0<=i<len(blocks):
            raise ValueError('请选择链路内的积木序号。')
        return blocks[i]['id']
    for b in sorted(blocks,key=lambda b:-len(b['id'])):
        if b['id'].lower() in text:
            return b['id']
    kinds = _mentions(text,MODES)
    if kinds:
        if '解调' in text:
            return next((b['kind'] for b in blocks if b['kind']=='soft_'+kinds[0][4:]),'demod_'+kinds[0][4:])
        return kinds[0]
    labels = {_normalize(meta['label']):k for k,meta in c.BLOCKS.items()}
    for kind in _mentions(text,labels) or _mentions(text,ALIASES):
        if kind in c.ENCODERS and '译码' in text:
            return next((b['kind'] for b in blocks if c.PAIRS.get(b['kind'])==kind),kind)
        if kind=='awgn':
            return next((b['kind'] for b in blocks if b['kind'] in ('awgn','analog_awgn','complex_awgn','sample_awgn')),kind)
        return kind
    for name,prefix in (('调制','mod_'),('解调','demod_'),('信道','channel'),('编码','encoder'),('信源','source')):
        if name in text:
            return next((b['id'] for b in blocks if b['kind'].startswith(prefix) or
                         c.BLOCKS[b['kind']]['category']==prefix or prefix=='encoder' and b['kind'] in c.ENCODERS),None)
    return 'selected' if selected and not text.strip('。!') else None


def _numeric(text,blocks,selected):
    fields = dict(PARAMS)
    if '长度' in text and any(b['kind']=='pn_bits' for b in blocks):
        fields['长度']=('count',)
    for block in blocks:
        for name,spec in c.BLOCKS[block['kind']]['params'].items():
            if spec['type'] in ('number','integer','select'):
                label = _normalize(spec['label'].split('/')[0])
                if len(label)>1 and not any(re.fullmatch(k,label) for k in fields):
                    fields.setdefault(re.escape(label),(name,))
    occupied = []
    def value_for(pattern):
        match = re.search('(?:'+pattern+')'+CHANGE+'('+NUM+r')(k?hz|k?baud|%)?',text)
        if not match or any(a<match.end() and match.start()<b for a,b in occupied):
            return None
        occupied.append(match.span())
        verb,number,unit = match.groups()
        value = float(number) * (1000 if unit in ('khz','kbaud') else 1) / (100 if unit=='%' else 1)
        if verb in ('降低','调低','减小','减少','下调'):
            value = -value
        op = 'increase' if verb in ('提高','增大','增加','上调','降低','调低','减小','减少','下调') else 'set'
        return op, int(value) if value.is_integer() else value
    for key,name in GLOBALS.items():
        pattern = name
        if key=='symbol_rate' and not any(b['kind']=='wave_link' for b in blocks):
            pattern+='|符号速率|码元速率'
        result = value_for(pattern)
        if result:
            yield dict(op=result[0],target='globals',param=key,value=result[1])
    for pattern,keys in fields.items():
        result = value_for(pattern)
        if not result:
            continue
        candidates = [(b,k) for b in blocks for k in keys if k in c.BLOCKS[b['kind']]['params']]
        if not candidates:
            raise ValueError('请先加入可调节'+pattern.split('|')[0]+'的积木。')
        b,key = next((item for item in candidates if item[0]['id']==selected),candidates[0])
        value = result[1]
        if b['kind']=='board_rrc' and key=='rolloff' and 0<value<=1:
            value = round(value*100)
        yield dict(op=result[0],target=b['id'],param=key,value=value)
    size = re.search(r'(\d+)(?:个)?(?:随机)?比特(?!数)',text)
    if size and not any(a<=size.start()<b for a,b in occupied):
        block = next((b for b in blocks if b['kind'] in ('random_bits','pn_bits')),None)
        if block:
            yield dict(op='set',target=block['id'],param='count',value=int(size[1]))
    relative = re.fullmatch(r'(?:再|把|它|请|当前|选中|设置|积木|的)*(提高|增加|降低|减少|调低|改成|改为|设为|调到|为)('+NUM+')(db|分贝|hz)?[。!]*',text)
    if relative and not occupied:
        block = next((b for b in blocks if b['id']==selected),None)
        if block:
            specs = c.BLOCKS[block['kind']]['params']
            numeric = [key for key,s in specs.items() if s['type'] in ('number','integer')]
            if len(numeric)==1:
                v = float(relative[2])
                op = 'set' if relative[1] in ('改成','改为','设为','调到','为') else 'increase'
                if relative[1] in ('降低','减少','调低'):
                    v = -v
                yield dict(op=op,target=selected,param=numeric[0],value=int(v) if v.is_integer() else v)


def _new(text,modes,kinds):
    preset = next((k for k,v in c.PRESETS.items() if _normalize(v['label'])==text or
                   _normalize(v['label']) in text and re.search('加载|载入|示例|预设',text)),None)
    if not preset:
        preset = next((k for k in _mentions(text,PRESETS) if k!='ofdm' or not modes and kinds==['tx_ofdm']),None)
    if preset:
        p = c.PRESETS[preset]['program']
        request = {'preset':preset,'actions':[]}
        if modes:
            mod = next((b for b in p['blocks'] if b['kind'].startswith('mod_')),None)
            if mod and mod['kind']!=modes[0]:
                request['actions'].append(dict(op='replace',target=mod['id'],kind=modes[0]))
        return request
    if not modes and not kinds and not re.search('通信|传输|信道|数字链路|收发',text):
        raise ValueError('请给出通信制式或实验示例名，例如 QPSK 加高斯白噪声。')
    if len(modes)>1:
        raise ValueError('一条链路请选择一种调制方式，多方案可用比较实验。')
    mode = modes[0] if modes else 'mod_qpsk'
    analog = mode in ('mod_am','mod_dsb','mod_ssb','mod_vsb','mod_fm','mod_pm')
    source = next((k for k in kinds if k in c.SOURCES),'sine' if analog else 'random_bits')
    encoders = [k for k in kinds if k in c.ENCODERS]
    tx = [k for k in kinds if k.startswith('tx_')]
    rx = [k for k in kinds if k.startswith('rx_')]
    channels = [k for k in kinds if k in c.CHANNELS]
    if ('rayleigh' in channels or 'rician' in channels) and 'tx_pilots' not in tx and 'tx_ofdm' not in tx:
        tx.insert(0,'tx_pilots')
    if 'rx_equalizer' in rx and 'tx_frame' not in tx:
        tx.insert(0,'tx_frame')
    if 'ideal' not in channels and (not channels or re.search('信噪比|snr|es/?n0', text)) and 'awgn' not in channels:
        channels.append('awgn')
    if 'awgn' in channels:
        noise = ('analog_awgn' if analog else 'sample_awgn' if mode=='mod_pam' else
                 'complex_awgn' if mode in ('mod_msk','mod_gmsk','mod_fsk2') or 'tx_rrc' in tx or 'tx_ofdm' in tx else 'awgn')
        channels[channels.index('awgn')] = noise
    if 'conv_encode' in encoders and '软判决' in text:
        rx.append('soft_'+mode[4:])
    return {'chain':[source,*encoders,mode,*tx,*channels,*rx]}


def parse(program,original,selected):
    text = _normalize(original)
    blocks = program['blocks']
    explicit = re.match(r'(?:请|帮我)*(?:加载|载入|打开|新建|搭建)(?:实验|示例|预设|模板)*(.+?)[。!]*$',text)
    if explicit:
        preset = next((k for k,v in c.PRESETS.items() if explicit[1] in (k,_normalize(v['label']))),None)
        if preset:
            return {'intent':'edit','preset':preset}
    for intent,pattern in (
        ('optimize',r'优化|最优|选参|最大化|最小化|尽可能|遗传算法|粒子群|贝叶斯|pareto'),
        ('study',r'比较|对比|扫描|消融|蒙特卡洛|多因素|单因素|设计实验|理论曲线|eb/?n0'),
        ('diagnose',r'诊断|排查|查错|故障|为什么|为何|怎么回事|误码率.*高|自动修复'),
    ):
        if re.search(pattern,text):
            return {'intent':intent}
    if re.search('解释|讲解|说明|介绍|作用|原理|什么意思|做什么|干什么',text):
        focus = 'all' if re.search('每[个块]|所有|逐[个块]|整[个条]|全部',text) else _resolve(text,blocks,selected)
        return {'intent':'explain','focus':focus or 'all'}
    modes,kinds = _mentions(text,MODES),_mentions(text,ALIASES)
    if re.search(r'\d+qam|qam\d+|\d+psk|psk\d+',text) and not modes:
        raise ValueError('请选择 BPSK、QPSK、8PSK、16QAM、64QAM 或 256QAM。')
    request = {'intent':'edit','actions':[]}
    actions = request['actions']
    text = re.sub(r'^(?:请|帮我)*(?:使用|用)(.+?)(?:替换|代替)(.+)$',r'\2换成\1',text)
    text = re.sub(r'^(?:请|帮我)*替换(.+?)为(.+)$',r'\1换成\2',text)
    replace = re.search(r'替换成|替换为|换成|换为|改成|改为|切换到|改用|切换为|调制方式为|设置为',text)
    remove = re.search('删除|去掉|移除|取消|删掉',text)
    add = re.search('添加|加入|增加|插入|加上|加个|加一个',text)
    new = re.search('新建|搭建|创建|生成|构建|建一个|搭一个|设计|加载|载入|给我一|做一个|搭个|建立',text)
    if new or not (replace or remove or add) and (modes or _mentions(text,PRESETS)) and not re.search('当前|修改|调整|选中|补全|补齐|配对',text):
        request.update(_new(text,modes,kinds))
        actions = request['actions']
        blocks = c.preset(request['chain'])['blocks'] if 'chain' in request else c.PRESETS[request['preset']]['program']['blocks']
        selected = None
    elif remove:
        target = _resolve(text[remove.end():] or text[:remove.start()],blocks,selected)
        actions.append(dict(op='remove',target=target))
    elif replace:
        old,new_text = text[:replace.start()],text[replace.end():]
        new_kinds = _mentions(new_text,MODES) or _mentions(new_text,ALIASES)
        if new_kinds and (not re.match(NUM,new_text) or new_kinds[0].startswith('mod_')):
            kind = new_kinds[0]
            original_kind = _resolve(old,blocks,None)
            if not original_kind:
                original_kind = _resolve('调制' if kind.startswith('mod_') else '信源' if kind in c.SOURCES else
                                         '编码' if kind in c.ENCODERS else '信道',blocks,selected)
            actions.append(dict(op='replace',target=original_kind,kind=kind))
    elif add:
        addition = text[add.end():]
        target = _resolve(addition,blocks,None)
        known = _mentions(addition,ALIASES)
        if target in c.BLOCKS or known:
            kind = target if target in c.BLOCKS else known[0]
            place = re.search(r'在(.+?)(之?前|之?后)',text[:add.start()])
            if place:
                anchor = _resolve(place[1],blocks,selected)
                actions.append(dict(op='before' if place[2].endswith('前') else 'after',target=anchor,kind=kind))
            else:
                actions.append(dict(op='add',kind=kind))
            blocks = blocks + [dict(kind=kind,id=kind)]
    if re.search('补全|补齐|自动配对|完善接收|完成接收',text):
        actions.append(dict(op='complete'))
    elif '配对' in text:
        actions.append(dict(op='pair'))
    actions.extend(_numeric(text,blocks,selected))
    message = re.search(r'(?:文本|发送|传输)(?:信源)?(?:设为|改为|改成|为|内容)?\s*[“「"‘](.+?)[”」"’]',original)
    if message:
        actions.append(dict(op='set',target='text',param='text',value=message[1]))
    if not actions and not ('preset' in request or 'chain' in request):
        if re.search('运行|仿真|执行|run|build|复跑',text):
            return {'intent':'run'}
        raise ValueError('请说明要搭建的链路、要调整的参数，或选中积木后输入“解释这个积木”。')
    return request
