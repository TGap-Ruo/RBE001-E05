"""Deliberately no serial import or connection: a teaching dialogue, not firmware emulation."""
import json
from pathlib import Path
import sys

def dialogue():
    return [
        {'kind':'query','send':'M114','reply':'SIMULATED position: X=0 Y=0 Z=0','motion':False},
        {'kind':'proposed_step','send':'G1 X1 F60','reply':'SIMULATED step queued; not sent to a device','motion':False},
        {'kind':'query','send':'M114','reply':'SIMULATED position: X=1 Y=0 Z=0','motion':False},
    ]

if __name__=='__main__':
    zh=len(sys.argv)>1 and sys.argv[1]=='zh'
    print('纯模拟；没有打开串口，也不会移动机器人。示例坐标和返回字符串不是实机标定或固件协议保证。' if zh else 'SIMULATION ONLY. No serial port is opened and no robot moves. Example positions/replies are not physical calibration or a firmware protocol guarantee.')
    rows=dialogue()
    for row in rows: print('SEND:',row['send'],'\nREPLY:',row['reply'])
    dest=Path(__file__).resolve().parent/'data/serial_simulation.json'
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({'simulation':True,'device_opened':False,'events':rows},indent=2),encoding='utf-8')
    print(dest)
