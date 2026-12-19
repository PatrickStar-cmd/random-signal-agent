"""PlatformIO generation, bidirectional serial protocol and scoped USB upload commands."""
import os
from pathlib import Path
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.test_communication_board_online_matrix import connected
from src import communication_board_codegen as gen, communication_board_device as device
from src import communication_board_platforms as hw, communications
from src.communication_online_ports import run_ports


def generate(name, tx=hw.NANO, rx=hw.NUCLEO):
    targets = {role: dict(board=b, language='cpp') for role, b in [('tx', tx), ('rx', rx)]}
    return gen.generate(communications.PRESETS[name]['program'], 'cpp', tx, targets)


# Feed the generated Arduino I/O layer with independent host-console and UART byte streams.
ARDUINO = r'''
#include <chrono>
#include <thread>
constexpr int PA10=2, PA9=8, D9=9, D8=8, SERIAL_8N1=0;
static uint32_t micros() {
    return std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
static uint32_t millis() { return micros()/1000; }
static void delay(unsigned ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
struct HardwareSerial {
    FILE *in=nullptr, *out=nullptr;
    HardwareSerial(int=0, int=0) {}
    void begin(unsigned) { in=stdin; out=stdout; }
    void begin(unsigned, int, int=0, int=0) {
        in=std::fopen(std::getenv("UART_IN"),"rb");
        out=std::fopen(std::getenv("UART_OUT"),"ab");
    }
    int available() { return 0; }
    void setRxBufferSize(int) {}
    int read() {
        std::clearerr(in);
        int c=std::fgetc(in);
        if (in==stdin && c==EOF) std::exit(0);
        return c;
    }
    void write(char ch) { std::fputc(ch,out); }
    void write(const uint8_t *p, size_t n) { std::fwrite(p,1,n,out); }
    void vprintf(const char *s, va_list ap) { std::vfprintf(out,s,ap); }
    void flush() { std::fflush(out); }
} Serial, Serial1;
using Uart=HardwareSerial;
'''


class PlatformTests(unittest.TestCase):
    def test_arduino_source_maps_and_language(self):
        for board in hw.BOARDS:
            program = communications.PRESETS['board_qpsk']['program']
            project = gen.generate(program, 'cpp', board)
            self.assertEqual(project['entry_file'], 'src/main.cpp')
            self.assertIn('board = ' + board, project['files']['platformio.ini'])
            self.assertIn(str(hw.CONSOLE_BAUD[board]), project['files']['src/arduino_port.cpp'])
            for key, span in project['source_map'].items():
                line = project['files'][span['file']].splitlines()[span['start']-1]
                self.assertIn(f'"{key}"', line)
            with self.assertRaisesRegex(gen.BoardCodeError, 'C\\+\\+'):
                gen.generate(program, 'micropython', board)

    @unittest.skipUnless(shutil.which('g++'), 'g++ required for native UART simulation')
    def test_probe_and_run_current_and_legacy_uart(self):
        for project in (generate('board_hw_arduino'), generate('board_link_hamming', hw.NUCLEO, hw.NANO)):
            with TemporaryDirectory() as tmp:
                for ep in project['endpoints'].values():
                    folder = Path(tmp) / ep['artifact_id']
                    folder.mkdir()
                    stm = '#define ARDUINO_ARCH_STM32\n' if ep['board'] == hw.NUCLEO else ''
                    (folder / 'Arduino.h').write_text('#include <cstdarg>\n' + stm + ARDUINO)
                    for file in ('arduino_port.cpp', 'arduino_port.hpp'):
                        (folder / file).write_text(ep['files']['src/' + file])
                    ep['files']['src/main.cpp'] += '\n#include "arduino_port.cpp"\nint main(){setup();loop();}\n'
                with connected(project, Path(tmp)) as ports:
                    self.assertTrue(run_ports(project, ports, '001122334455', probe=True)['ok'])
                    self.assertTrue(run_ports(project, ports, '001122334456')['matches_reference'])

    def test_device_selection_build_validation_and_upload(self):
        pairs = [(hw.NANO, 0x2341, 0x0070, 'AA:BB:CC:DD:EE:FF'),
                 (hw.NUCLEO, 0x0483, 0x374B, '066EFF1234567890ABCDEF01')]
        ports = [SimpleNamespace(device='COM'+str(i), serial_number=s, description=b, vid=v, pid=p)
                 for i,(b,v,p,s) in enumerate(pairs, 1)]
        project = generate('board_hw_arduino')
        with TemporaryDirectory() as tmp, patch.object(device, 'CACHE', Path(tmp)/'builds'), \
                patch.object(device, '_bootsel_drives', return_value=[]), \
                patch('serial.tools.list_ports.comports', return_value=ports), \
                patch.dict(os.environ, PLATFORMIO_PACKAGES_DIR=tmp), patch.object(hw, 'platformio', return_value='pio'):
            listing = device.devices()
            self.assertTrue(listing['tools']['platformio'])
            for i, ep in enumerate(project['endpoints'].values()):
                b, _, _, serial = pairs[i]
                selected = listing['devices'][i]
                self.assertEqual(selected['family'], b)
                stub = 'tool-openocd/bin/openocd' if b == hw.NUCLEO else 'tool-dfuutil-arduino/dfu-util'
                tool = Path(tmp) / (stub + ('.exe' if os.name == 'nt' else ''))
                tool.parent.mkdir(parents=True)
                tool.touch()
                header = (struct.pack('<II', 0x20020000, 0x08000009) if b == hw.NUCLEO else
                          b'\xe9'+bytes(11)+b'\x09\x00')
                binary = header + ep['artifact_id'].encode('ascii')

                def compile_image(args, timeout, env):
                    self.assertEqual(args[:3], ['pio', 'run', '-d'])
                    root = Path(args[3])
                    self.assertTrue((root / ep['entry_file']).is_file())
                    result = root / '.pio' / 'build' / b / 'firmware.bin'
                    result.parent.mkdir(parents=True)
                    result.write_bytes(binary)

                with patch.object(device, '_command', compile_image):
                    build = device.build_firmware(ep)
                with patch.object(device, '_command') as command:
                    with self.assertRaisesRegex(ValueError, '串口'):
                        device.deploy(ep, listing['devices'][1-i]['id'], build['build_id'])
                    device.deploy(ep, selected['id'], build['build_id'])
                    command.assert_called_once()
                    args = ' '.join(command.call_args.args[0])
                    self.assertIn(serial, args)
                    self.assertIn('verify reset exit 0x08000000' if b == hw.NUCLEO else '-Q -D', args)
                    path = device.firmware_path(build['build_id'])
                    self.assertEqual(path.parent, command.call_args.kwargs['cwd'])
                    path.write_bytes(binary+b'changed')
                    with self.assertRaisesRegex(ValueError, '不匹配'):
                        device.deploy(ep, selected['id'], build['build_id'])
                    with self.assertRaisesRegex(ValueError, '不匹配'):
                        hw.validate(b, binary, '0'*64)


if __name__ == '__main__':
    unittest.main()
