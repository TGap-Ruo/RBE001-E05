"""Choose a model size and isolate saved experiments. / 选择模型尺寸并分别保存实验结果。"""
from datetime import datetime  # Name each saved experiment. / 为每次实验命名。
from common import ROOT, tr  # Package path and interface language. / 包路径与界面语言。

MODELS = {  # All sizes share the prompt-free vocabulary. / 所有尺寸使用相同免提示词表。
    's': {'file': 'yoloe-26s-seg-pf.pt', 'mb': 33, 'bytes': 32696887, 'sha256': '9f0cefea64c48103a917dbc8ea4baf581aaf6ffa286675861dafd6fd04826f50'},
    'm': {'file': 'yoloe-26m-seg-pf.pt', 'mb': 73, 'bytes': 72857475, 'sha256': '4a03f83695314f2dfb5fd6ebc3866100af525645b6490907bde31e4c0e4ffbd5'},
    'l': {'file': 'yoloe-26l-seg-pf.pt', 'mb': 82, 'bytes': 81718007, 'sha256': '5a1a31ff0fca7348236ccbbb432d4027379ac5b7c93b651a4d0e7585f391fcea'},
    'x': {'file': 'yoloe-26x-seg-pf.pt', 'mb': 173, 'bytes': 173103863, 'sha256': 'a361bcbd0b110daf0132d7939262577486d021961cda34428055494fc221c4c7'},
}
KEY_SIZES = dict(zip('1234', MODELS))  # Avoid conflict with S for saving. / 避免与保存键 S 冲突。


def normalize_size(value):
    """Accept S/M/L/X or 1/2/3/4. / 接受尺寸字母或数字编号。"""
    value = str(value).strip().lower()  # Accept whitespace and capitals. / 接受空格与大写。
    size = KEY_SIZES.get(value, value)  # Convert numbered input. / 转换数字输入。
    if size not in MODELS:  # Validate before locating weights. / 查找权重前验证。
        raise ValueError('Choose S/M/L/X or 1/2/3/4. / 请选择 S/M/L/X 或 1/2/3/4。')
    return size  # Return the canonical identifier. / 返回统一标识。


def weights_path(size):
    """Find a bundled model without downloading. / 查找配套模型，不下载。"""
    path = ROOT / 'models' / MODELS[normalize_size(size)]['file']  # Resolve inside this package. / 在本包内查找。
    if not path.is_file():  # Report missing files. / 提示缺少文件。
        raise FileNotFoundError(f'{path.name}: model missing; ask the instructor. / 缺少模型，请找老师。')
    return path  # Return the existing file. / 返回存在的文件。


def choose_size():
    """Ask for a size before opening the camera. / 打开相机前询问尺寸。"""
    print('\nYOLOE | 1 S (33 MB) | 2 M (73 MB) | 3 L (82 MB) | 4 X (173 MB)')  # Show sizes. / 显示尺寸。
    print(tr('四种尺寸使用相同词表，比较识别结果和处理时间。', 'All sizes share a vocabulary. Compare detections and processing time.'))
    while True:  # Retry invalid input. / 无效输入可重试。
        value = input(tr('选择 1-4 或 S/M/L/X；回车选 S，Q 返回：', 'Choose 1-4 or S/M/L/X; Enter for S, Q to return: ')).strip()
        if value.lower() == 'q':  # Cancel before loading. / 加载前取消。
            return None  # Return to the main menu. / 返回主菜单。
        try:  # Explain errors rather than exit. / 解释错误而非退出。
            return normalize_size(value or 's')  # Start with the lowest-cost option. / 初始选择开销最低的尺寸。
        except ValueError as error:  # Allow another choice. / 允许重新选择。
            print(error)  # Display guidance. / 显示说明。


def new_run_folder(root, prefix):
    """Save experiments separately without overwriting. / 分别保存实验，避免覆盖。"""
    root.mkdir(parents=True, exist_ok=True)  # Create the results root. / 建立结果总目录。
    stem = prefix + '_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f')  # Name using time. / 用时间命名。
    for suffix in range(1000):  # Handle coincident timestamps too. / 同时处理时间重名。
        folder = root / (stem if suffix == 0 else f'{stem}_{suffix}')  # Append a suffix on collision. / 重名时增加后缀。
        try:  # Exclusive creation protects old evidence. / 独占创建保护旧结果。
            folder.mkdir()  # Existing names fail instead of replacing. / 已有名称不覆盖。
            return folder  # Use the fresh folder. / 使用新目录。
        except FileExistsError:  # Retry a numbered name. / 重试带编号名称。
            continue  # Try another suffix. / 尝试下一后缀。
    raise RuntimeError('Cannot create result folder; ask the instructor. / 无法建立结果目录，请找老师。')
