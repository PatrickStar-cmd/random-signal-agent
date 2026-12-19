"""Arduino targets for the online C++ experiment and its two independent serial links."""
import os
from pathlib import Path
import re
import shutil
import tempfile


TEMPLATES = Path(__file__).with_name('board_templates')
NUCLEO = 'nucleo_f446re'
NANO = 'arduino_nano_esp32'
BOARDS = {NUCLEO: 'ststm32@20.1.0', NANO: 'espressif32@9.0.0'}
PINS = {NUCLEO: 'D8 TX (PA9) / D2 RX (PA10)', NANO: 'D8 TX (GPIO17) / D9 RX (GPIO18)'}
CONSOLE_BAUD = {NUCLEO: 921600, NANO: 115200}


def adapt(files, entry, board, role, baudrate):
    """Keep all DSP and protocol code in the shared online firmware."""
    flags = ('-DSERIAL_RX_BUFFER_SIZE=4096 -DSERIAL_TX_BUFFER_SIZE=1024' if board == NUCLEO else '')
    uploader = 'tool-openocd@~3.1200.7' if board == NUCLEO else 'tool-dfuutil-arduino@~1.11.0'
    ini = f"""[env:{board}]
platform = {BOARDS[board]}
board = {board}
framework = arduino
platform_packages = platformio/{uploader}
monitor_speed = {CONSOLE_BAUD[board]}
build_flags = {flags}
"""
    source = files[entry]
    start = source.index('#include "pico/stdlib.h"')
    end = source.index('using Bytes', start)
    source = source[:start] + '#include "arduino_port.hpp"\n\n' + source[end:]
    start = source.index('static uint32_t clock_us()')
    end = source.index('struct RandomStream', start)
    source = source[:start] + source[end:]
    for old, new in (
            ('int main() {\n    stdio_init_all();', 'int experiment() {'),
            ('std::fgets(line, sizeof(line), stdin)', 'console_read(line, sizeof(line))'),
            ('std::printf(', 'console_printf('), ('std::putchar(', 'console_write('),
            ('std::fflush(stdout)', 'console_flush()')):
        source = source.replace(old, new)
    port = (TEMPLATES / 'arduino_port.cpp.in').read_text('utf8')
    header = (TEMPLATES / 'arduino_port.hpp.in').read_text('utf8')
    port = port.replace('@CONSOLE_BAUD@', str(CONSOLE_BAUD[board]))
    return {'platformio.ini': ini, 'src/main.cpp': source, 'src/arduino_port.hpp': header,
            'src/arduino_port.cpp': port}, 'src/main.cpp'


def platformio():
    env = Path.home() / '.platformio' / 'penv' / ('Scripts' if os.name == 'nt' else 'bin')
    return shutil.which('platformio') or shutil.which('pio') or shutil.which('platformio', path=str(env))


def build(project, command):
    tool = platformio()
    if not tool:
        raise ValueError('请安装 PlatformIO Core 并将 platformio 添加到 PATH。')
    board = project['board']
    with tempfile.TemporaryDirectory(prefix='rs-pio-') as tmp:
        root = Path(tmp)
        for name, source in project['files'].items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding='utf-8')
        command([tool, 'run', '-d', tmp, '-e', board, '-j', '4'], 1800, {**os.environ, 'PYTHONUTF8': '1'})
        binary = (root / '.pio' / 'build' / board / 'firmware.bin').read_bytes()
    validate(board, binary, project['artifact_id'])
    return binary


def validate(board, binary, artifact):
    """Check the board image format, flash capacity and compiled project identity."""
    if board == NUCLEO:
        stack = int.from_bytes(binary[:4], 'little')
        reset = int.from_bytes(binary[4:8], 'little')
        valid = (len(binary) <= 512 * 1024 and 0x20000000 < stack <= 0x20020000 and
                 reset & 1 and 0x08000000 <= reset < 0x08000000 + len(binary))
    else:
        # DFU takes only the S3 application for one of the Nano's 3 MiB OTA slots.
        valid = (len(binary) <= 3 * 1024 * 1024 and binary[:1] == b'\xe9' and
                 binary[12:14] == b'\x09\x00')
    if not valid or artifact.encode('ascii') not in binary:
        raise ValueError('固件与板型或当前工程不匹配，请重新构建。')


def usb_family(vid, pid):
    if (vid, pid) == (0x2341, 0x0070):
        return NANO
    if vid == 0x0483 and pid in (0x374B, 0x374E, 0x374F, 0x3752):
        return NUCLEO


def upload(board, device, binary, command):
    serial = device['id'].split(':', 2)[-1]
    if not re.fullmatch(r'[0-9a-fA-F]+([:-][0-9a-fA-F]+)*', serial):
        raise ValueError('请检查所选开发板的 USB 序列号。')
    home = Path(os.environ.get('PLATFORMIO_CORE_DIR', Path.home() / '.platformio'))
    packages = Path(os.environ.get('PLATFORMIO_PACKAGES_DIR', home / 'packages'))
    suffix = '.exe' if os.name == 'nt' else ''
    if board == NUCLEO:
        root = packages / 'tool-openocd'
        tool = root / 'bin' / ('openocd' + suffix)
        # ST-LINK bridges are shared by several boards. Verify the MCU before erasing.
        args = ['-s', str(root / 'openocd' / 'scripts'), '-f', 'board/st_nucleo_f4.cfg',
                '-c', 'adapter serial ' + serial, '-c', 'init',
                '-c', 'if {([mrw 0xE0042000] & 0xfff) != 0x421 || [mrh 0x1FFF7A22] != 512} '
                      '{error "Expected STM32F446RE"}',
                '-c', f'program {binary.name} verify reset exit 0x08000000']
    else:
        tool = packages / 'tool-dfuutil-arduino' / ('dfu-util' + suffix)
        args = ['-d', '0x2341:0x0070', '-S', serial, '-Q', '-D', binary.name]
    if not tool.is_file():
        raise ValueError('请通过 PlatformIO 重新构建，安装 ' + tool.name + '。')
    command([str(tool.resolve()), *args], 180, cwd=binary.parent)
