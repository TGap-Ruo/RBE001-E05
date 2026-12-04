"""One bilingual entry for the shared classroom programs; no devices opened by the menu."""
from pathlib import Path
import argparse,os,platform,subprocess,sys
ROOT=Path(__file__).resolve().parent
# Each ID identifies one classroom function referenced in the handouts.
# 每个编号对应实验手册中的一个课堂功能。
MODES={
1:('doctor','Environment check','环境检查'),
2:('camera-select','Choose / switch camera','选择或切换摄像头'),
3:('camera','Camera preview','相机预览'),
4:('tune','Tune red thresholds','调整红色阈值'),
5:('color','Red circles and squares','红色圆形与正方形识别'),
6:('ready-sim','Ready application - simulation','成熟程序：模拟'),
7:('serial-sim','Serial simulation','串口模拟'),
8:('demo','Pixels to robot coordinates - illustrated simulation','像素到机器人坐标：图解模拟'),
10:('ready-live','Ready application - hardware','成熟程序：实机'),
11:('ports','List serial ports','列出串口'),
12:('tool','Select suction / gripper','选择吸盘或夹爪'),
13:('robot','Teaching serial / vision control','教学串口与视觉联调'),
14:('template','Template matching comparison','模板匹配比较'),
15:('yolo','YOLOE - choose S/M/L/X and compare','YOLOE：选择 S/M/L/X 并比较'),
16:('tests','Offline code tests','离线代码测试')}

def interpreter(kind='base'):
    """Return this platform's Python for the requested environment.
    返回当前系统所需环境的 Python 可执行文件。
    Windows 自带 runtime 与 runtime_yolo；macOS 与 Linux 使用虚拟环境。
    """
    if platform.system()=='Windows':
        return str(ROOT/('runtime_yolo' if kind=='yolo' else 'runtime')/'python.exe')
    venv=ROOT/('.venv_yolo' if kind=='yolo' else '.venv')
    exe=venv/'bin'/'python'
    if not exe.exists():
        raise RuntimeError(
            'Missing virtual environment / 缺少虚拟环境: run ./setup_macos.command first / 请先运行 ./setup_macos.command')
    return str(exe)

def execute(mode,lang):
    if mode not in {m[0] for m in MODES.values()}:raise ValueError(mode)
    (ROOT/'language.txt').write_text(lang+'\n',encoding='utf-8')
    env=os.environ.copy()
    # Use UTF-8 in child Python programs, including redirected teaching logs.
    # 子 Python 程序统一用 UTF-8，重定向教学日志时也能保留中文。
    env['PYTHONUTF8']='1'
    if mode in ('ready-live','robot'):
        print('Real hardware controls. Keep the motion area clear. / 即将打开实机控制，请清空运动区域。')
        if input('Type LIVE to continue, Enter to return / 输入 LIVE 继续，回车返回：').strip()!='LIVE':return 3
    if mode.startswith('ready-'):
        env['XIAOY_DATA_DIR']=str(ROOT/'data'/('ready_sim' if mode=='ready-sim' else 'ready_live'))
        # Windows runs the built EXE; macOS prefers the built .app and falls back to source.
        # Windows 运行已构建的 EXE；macOS 优先用已构建的 .app，没有则运行源码。
        if platform.system()=='Windows':
            args=[str(ROOT/'ready_app/XiaoYRobot_Portable.exe'),'--language',lang]
        elif (ROOT/'ready_app/macos/XiaoYRobot.app/Contents/MacOS/XiaoYRobot').exists():
            args=[str(ROOT/'ready_app/macos/XiaoYRobot.app/Contents/MacOS/XiaoYRobot'),'--language',lang]
        else:
            args=[interpreter(),str(ROOT/'ready_source/app.py'),'--language',lang]
        if mode=='ready-sim':args+=['--simulation']
    elif mode=='serial-sim':args=[interpreter(),str(ROOT/'serial_simulation.py'),lang]
    elif mode=='yolo':args=[interpreter('yolo'),str(ROOT/'code/yolo_camera.py')]
    else:args=[interpreter(),str(ROOT/'code/lesson.py'),mode]
    return subprocess.run(args,cwd=ROOT,env=env).returncode
def main():
    p=argparse.ArgumentParser();p.add_argument('--mode');p.add_argument('--lang',choices=['en','zh']);a=p.parse_args()
    lang=a.lang
    if lang is None:
        print('Interface language / 程序界面语言: 1 English | 2 中文')
        lang='en' if input('1 / 2 [2]: ').strip()=='1' else 'zh'
    if a.mode:return execute(a.mode,lang)
    while True:
        print('\nRBE001 | Follow the current manual / 按本阶段手册选择功能')
        for n,(_,en,zh) in MODES.items():print(f'{n:2d}  {en} / {zh}')
        print(' 0  Exit / 退出')
        v=input('> ').strip()
        if v=='0':return 0
        if not v.isdigit() or int(v) not in MODES:continue
        try:
            rc=execute(MODES[int(v)][0],lang)
            if rc:print('Not completed / 本次未完成:',rc)
        except KeyboardInterrupt:print('PC interrupted, not an emergency stop / 电脑端已中断，这不是物理急停。')
        except Exception as e:print('Launch failed / 启动失败:',e)
        input('Enter to return / 回车返回菜单：')
if __name__=='__main__':raise SystemExit(main())
