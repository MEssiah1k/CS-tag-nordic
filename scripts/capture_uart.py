import argparse
import pathlib
import subprocess
import time
import serial

p = argparse.ArgumentParser()
p.add_argument('--label', required=True)
p.add_argument('--seconds', type=float, default=30)
p.add_argument('--reset', action='store_true')
a = p.parse_args()
ports = []
try:
    for name in ['COM12', 'COM10']:
        s = serial.Serial(name, 115200, timeout=0)
        f = pathlib.Path('D:/cs-test-mode/logs', f'{a.label}-{name}.log').open('wb')
        ports.append((s, f))
    if a.reset:
        subprocess.run(['C:/nrfutil/nrfutil.exe', 'device', 'reset', '--serial-number', '001057777779,001057733221'], check=True)
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        for s, f in ports:
            data = s.read(s.in_waiting)
            if data:
                f.write(data)
                f.flush()
                print(f'[{s.port}] {data.decode(errors="replace")}', end='', flush=True)
        time.sleep(0.025)
finally:
    for s, f in ports:
        s.close()
        f.close()

