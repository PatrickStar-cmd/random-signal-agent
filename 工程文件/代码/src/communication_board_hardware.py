"""Hardware blocks, physical link options and endpoint guidance."""
from pathlib import Path

PLATFORM_BOARDS = ('nucleo_f446re','arduino_nano_esp32')
WAVE_KINDS = {'wave_link','board_sync','board_carrier','board_equalizer'}
RADIO_PARAMS = ('medium','radio_port','radio_id')
MEDIA = ('uart','wifi','ble','module')
LABELS = ('板间 UART','Wi-Fi UDP','蓝牙低功耗 BLE','外置无线串口模块')
TEMPLATES = Path(__file__).with_name('board_templates')


def register(block,number,field,blocks):
    blocks['uart_link']['params'].update(
        medium=field('传输介质',0,'select',choices=[0,1,2,3],choice_labels=dict(enumerate(LABELS))),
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
    block('board_sync','板端符号同步','rx_converter','用已知训练序列的相关峰定位符号定时，提取有效符号。',
          threshold=number('锁定阈值 / %',55,20,95,True))
    block('board_carrier','板端载波恢复','rx_converter','用两段重复训练序列估计频率偏移，再恢复载波相位与增益。')
    block('board_equalizer','板端自适应均衡','rx_converter','用训练序列拟合复数归一化 LMS 均衡器，补偿符号间干扰。',
          taps=field('滤波器抽头数',5,'select',choices=[3,5,7]),
          mu=number('学习步长',.55,.05,1))


def presets(preset):
    def target(board='pico',language='cpp'):
        return {'board':board,'language':language}

    def waveform(label,scheme='qpsk',carrier=False,equalizer=False,coded=False,**config):
        enc = ['crc_append','hamming_encode'] if coded else []
        dec = ['hamming_decode','crc_check'] if coded else []
        rx = ['board_sync']+['board_carrier']*carrier+['board_equalizer']*equalizer
        kinds = ['pn_bits',*enc,'mod_'+scheme,'wave_link',*rx,'demod_'+scheme,*dec,'sink']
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
    return {'board_hw_'+key:value for key,value in {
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
        guide = ['两端连接同一局域网，按工程中的 RADIO.md 分别准备 rs_wifi.json。',
                 '使用下载工程内的 python upload_wifi.py COM5 rs_wifi.json 配置对应端口，再部署 main.py。']
    elif medium=='ble':
        guide = ['接收板广播，发送板按实验组号连接。两端使用同一组号，分片发送数据和确认帧。']
    elif medium=='module':
        guide = ['每块板分别接一个无线串口透传模块，TX 交叉接 RX 并共地。',
                 '两模块设为相同无线信道、空中速率和透明传输模式，串口波特率与积木一致。']
    else:
        guide = ['发送端 TX 与接收端 RX 交叉连接，反向连接用于确认，两端共地。'] if 'rx' in endpoints else ['通过 USB 串口控制板内实验。']
    return {'medium':medium,'label':'PWM 与 ADC 基带波形' if wave else LABELS[cfg['medium']],
            'pins':pins,'guide':guide}
