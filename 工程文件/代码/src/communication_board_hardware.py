"""Hardware blocks, physical link options and endpoint guidance."""
from pathlib import Path

PLATFORM_BOARDS = ('nucleo_f446re','arduino_nano_esp32')
SAMPLE_KINDS = {'board_dc','board_agc','board_iq','board_fir','board_match','board_frame','board_clock'}
WAVE_KINDS = SAMPLE_KINDS | {'wave_link','board_sync','board_carrier','board_equalizer','board_rrc'}
RADIO_PARAMS = ('medium','radio_port','radio_id','radio_live')
MEDIA = ('uart','wifi','ble','module')
LABELS = ('板间 UART','Wi-Fi UDP','蓝牙低功耗 BLE','外置无线串口模块')
TEMPLATES = Path(__file__).with_name('board_templates')


def register(block,number,field,blocks):
    blocks['uart_link']['params'].update(
        medium=field('传输介质',0,'select',choices=[0,1,2,3],choice_labels=dict(enumerate(LABELS))),
        radio_live=field('无线发现与状态回读',False,'boolean'),
        radio_port=number('UDP 端口',49550,1,65535,True),
        radio_id=number('无线实验组号',1,1,255,True))
    block('wave_link','PWM 输出与 ADC 采集','channel','两路 PWM 经低通滤波传送 I/Q，接收端从两路 ADC 获取波形。',
          dual=field('双板传输',False,'boolean'),
          rate=number('符号速率 / Baud',50,20,100,True),
          sps=field('每符号采样点数',4,'select',choices=[4,6,8]),
          amplitude=number('PWM 摆幅 / %',60,20,75,True),
          phase=number('采集后模拟相偏 / °',0,-180,180),
          frequency_hz=number('采集后模拟频偏 / Hz',0,-2,2),
          echo=number('延迟一个符号的回波系数',0,0,.8),
          snr=number('采集后信噪比 / dB（60 关闭加噪）',60,-5,60))
    block('board_rrc','根升余弦成形','tx_converter','插入训练序列，将符号上采样后用六符号跨度的根升余弦脉冲成形。',
          rolloff=field('滚降系数 / %',35,'select',choices=[20,35,50]))
    block('board_frame','板端自动帧同步','rx_converter','搜索训练序列的差分相关峰，截取包含完整载荷的采样窗口。')
    block('board_clock','采样时钟校正','rx_converter','用线性插值按指定的收发时钟偏差重新采样。',
          ppm=number('采样时钟偏差 / ppm',1200,-5000,5000,True),
          emulate=field('采集后先模拟同等时钟偏差',True,'boolean'))
    block('board_dc','直流偏置消除','rx_converter','测量零均值训练段的两路直流偏置，逐点扣除。')
    block('board_agc','板端自动增益','rx_converter','按训练段的均方根幅度归一化接收信号。')
    block('board_iq','I/Q 失衡补偿','rx_converter','用训练段协方差消除两路串扰并校准增益差。')
    block('board_fir','FIR 低通滤波','rx_converter','用汉明窗截断的低通冲激响应抑制高频噪声。',
          taps=field('抽头数',5,'select',choices=[3,5,7]))
    block('board_match','接收匹配滤波','rx_converter','自动匹配发送端的矩形或根升余弦脉冲。')
    block('board_sync','板端符号同步','rx_converter','用已知训练序列的相关峰定位符号定时，提取有效符号。',
          threshold=number('锁定阈值 / %',55,20,95,True))
    block('board_carrier','板端载波恢复','rx_converter','用两段重复训练序列估计频率偏移，再恢复载波相位与增益。')
    block('board_equalizer','板端自适应均衡','rx_converter','用训练序列拟合复数归一化 LMS 均衡器，补偿符号间干扰。',
          taps=field('滤波器抽头数',5,'select',choices=[3,5,7]),
          mu=number('学习步长',.55,.05,1))


def presets(preset):
    def target(board='pico',language='cpp'):
        return {'board':board,'language':language}

    def waveform(label,scheme='qpsk',carrier=False,equalizer=False,coded=False,front=(),rrc=False,**config):
        enc = ['crc_append','hamming_encode'] if coded else []
        dec = ['hamming_decode','crc_check'] if coded else []
        rx = ['board_sync']+['board_carrier']*carrier+['board_equalizer']*equalizer
        kinds = ['pn_bits',*enc,'mod_'+scheme,*(['board_rrc']*rrc),'wave_link',*front,*rx,'demod_'+scheme,*dec,'sink']
        params = {0:{'count':32,'degree':9},kinds.index('wave_link'):config}
        choice = {'targets':{'tx':target(),'rx':target('pico_w','micropython')}} if config.get('dual') else {'target':target()}
        return {'label':label,'program':preset(kinds,params),**choice}

    def pair(label,medium,tx,rx,timeout,interval):
        config = dict(online=True,medium=medium,frames=3,timeout_ms=timeout,interval_ms=interval,arq=1)
        return {'label':label,'program':preset(['pn_bits','crc_append','uart_link','crc_check','sink'],
                {0:{'count':48,'degree':9},2:config}),'targets':{'tx':tx,'rx':rx}}

    pico_w = target('pico_w','micropython')
    esp = target('esp32s3','micropython')
    stm, nano = target('nucleo_f446re'),target('arduino_nano_esp32')
    examples = {'board_hw_'+key:value for key,value in {
        'wave':waveform('单板 PWM 与 ADC 回环','bpsk'),
        'sync':waveform('双板 QPSK 符号同步',dual=True,sps=6),
        'carrier':waveform('板端频偏与载波恢复',carrier=True,phase=66,frequency_hz=.75),
        'equalize':waveform('回波与自适应均衡',carrier=True,equalizer=True,echo=.35),
        'receiver':waveform('双板完整基带接收机',dual=True,carrier=True,equalizer=True,coded=True,
                            phase=42,frequency_hz=.4,echo=.35,snr=28),
        'wifi':pair('Wi-Fi UDP 无线收发',1,pico_w,esp,400,20),
        'ble':pair('蓝牙 BLE 分片与确认',2,esp,pico_w,800,30),
        'module':pair('外置无线模块透传',3,target(),target('esp32s3'),800,50),
        'stm32':pair('STM32 与 Pico 交叉收发',0,stm,pico_w,400,20),
        'arduino':pair('Arduino 与 STM32 双板传输',0,nano,stm,400,20),
    }.items()}
    examples.update({
        'board_scope_calibrate':waveform('I/Q 零点与增益校准',carrier=True,front=['board_dc','board_iq','board_agc']),
        'board_scope_filter':waveform('FIR 与矩形匹配滤波',front=['board_fir','board_match'],snr=18),
        'board_scope_rrc':waveform('双板根升余弦收发',dual=True,rrc=True,carrier=True,front=['board_match']),
        'board_scope_clock':waveform('帧捕获与采样时钟校正',dual=True,carrier=True,front=['board_frame','board_clock']),
        'board_scope_receiver':waveform('完整波形接收与分析',rrc=True,carrier=True,equalizer=True,snr=30,echo=.15,
            front=['board_frame','board_clock','board_dc','board_iq','board_agc','board_fir','board_match']),
    })
    for name,label,medium,tx,rx in [
            ('wifi','Wi-Fi 自动发现与配对',1,target('pico_w'),esp),
            ('ble','BLE 信号监测与重连',2,target('esp32s3'),pico_w)]:
        item = pair(label,medium,tx,rx,800,30)
        item['program']['blocks'][2]['params']['radio_live'] = True
        examples['board_'+name+'_live'] = item
    return examples


def describe(endpoints,cfg):
    wave = 'wave' in cfg
    medium = 'wave' if wave else MEDIA[cfg['medium']]
    pins = {}
    for role,ep in endpoints.items():
        board = ep['board']
        if wave:
            out,adc = ('GPIO4 / GPIO5','GPIO1 / GPIO2') if board=='esp32s3' else ('GP14 / GP15','GP26 / GP27')
            pins[role] = {'tx':'PWM '+out,'rx':'ADC '+adc,'single':f'PWM {out} → ADC {adc}'}[role]
        elif medium=='wifi':
            pins[role] = 'UDP '+str(cfg['radio_port'])
        elif medium=='ble':
            pins[role] = ('中心设备' if role=='tx' else '外设')+'  组号 '+str(cfg['radio_id'])
        elif board in PLATFORM_BOARDS:
            from src import communication_board_platforms as platforms
            pins[role] = platforms.PINS[board]
        else:
            pins[role] = 'GPIO17 TX / GPIO18 RX' if board=='esp32s3' else 'GP0 TX / GP1 RX'
    if wave:
        guide = ['I、Q 各用一路 PWM，经独立 RC 低通后接对应 ADC。两板共地。',
                 '每路可从串联 1 kΩ、采样端对地 100 nF 起步。两路空闲占空比均为 50%。',
                 '先接好两路再运行。双板先让接收端就绪，再由发送端输出训练序列与数据。']
    elif medium=='wifi':
        guide = ['两端连接同一局域网，按各端 RADIO.md 准备 rs_wifi.json，用实际端口执行 python upload_wifi.py COM5 rs_wifi.json。']
        if cfg.get('radio_live'):
            guide.append('peer 填 auto 可按组号发现对端，也可直接填写对端 IPv4 地址。')
        if any(ep['language']=='cpp' for ep in endpoints.values()):
            guide.append('C++ 先部署固件再配置网络，参数保存在内存中，复位后重新配置。')
        if any(ep['language']=='micropython' for ep in endpoints.values()):
            guide.append('MicroPython 先配置网络再部署 main.py。')
    elif medium=='ble':
        guide = ['接收板广播，发送板按实验组号连接。两端使用同一组号，分片发送数据和确认帧。']
    elif medium=='module':
        guide = ['每块板分别接一个无线串口透传模块，TX 交叉接 RX 并共地。',
                 '两模块设为相同无线信道、空中速率和透明传输模式，串口波特率与积木一致。']
    else:
        guide = ['发送端 TX 与接收端 RX 交叉连接，反向连接用于确认，两端共地。'] if 'rx' in endpoints else ['通过 USB 串口控制板内实验。']
    return {'medium':medium,'label':'PWM 与 ADC 基带波形' if wave else LABELS[cfg['medium']],
            'pins':pins,'guide':guide}
