"""Observe objects and compare local model sizes. / 观察物品并比较本地模型尺寸。"""
import os  # Configure local inference. / 配置本地推理。
import sys  # Locate the packaged library. / 定位配套库。
import gc  # Release models between experiments. / 实验之间释放模型。
import argparse  # Support photo experiments. / 支持照片实验。
import time  # Measure elapsed time. / 测量耗时。
import statistics  # Summarize repeated timings. / 汇总多次计时。
import hashlib  # Identify the comparison image. / 标识对比图片。
import html  # Escape report labels. / 转义报告标签。
from pathlib import Path  # Resolve file paths. / 处理文件路径。
from common import ROOT, DATA, settings, save_image, write, tr, shortcut_key, open_local  # Shared helpers. / 共用辅助函数。
from yolo_models import MODELS, KEY_SIZES, normalize_size, weights_path, choose_size, new_run_folder  # Choices and folders. / 选项与目录。
if platform.system() == 'Windows':  # The bundled addons contain Windows-only binaries. / 自带 addons 含 Windows 专用二进制。
    sys.path.insert(0, str(ROOT / 'yolo_addons'))  # Load the packaged library. / 加载配套库。
else:  # macOS and Linux install ultralytics in the virtual environment instead. / 其它系统改用虚拟环境里的 ultralytics。
    print(tr('使用虚拟环境中的 ultralytics；不使用 yolo_addons。', 'Using ultralytics from the virtual environment, not yolo_addons.'), flush=True)
(DATA / 'yolo_settings').mkdir(exist_ok=True)  # Create local settings directory. / 建立本地设置目录。
os.environ['YOLO_CONFIG_DIR'] = str(DATA / 'yolo_settings')  # Keep settings in the package. / 设置保存在包内。
os.environ['YOLO_AUTOINSTALL'] = 'false'  # Use installed dependencies only. / 只用已安装依赖。
import cv2  # Read and display images. / 读取和显示图像。
import numpy as np  # Decode Chinese-path images. / 读取中文路径图片。
import torch  # Run neural networks. / 运行神经网络。
from ultralytics import YOLOE  # Open-vocabulary detector. / 开放词汇检测器。
from camera import open_selected, choose  # Shared camera selection. / 共用相机选择。

PREDICT_OPTIONS = dict(device='cpu', imgsz=640, conf=0.25, max_det=30, nms=False, verbose=False)  # Use the checkpoint's end-to-end outputs for every size. / 所有尺寸使用权重的端到端输出。


def load_model(size='s'):
    """Load one local model into memory. / 将一个本地模型加载到内存。"""
    size = normalize_size(size)  # Validate the size. / 验证尺寸。
    weights = weights_path(size)  # Resolve an existing file. / 查找已有文件。
    print(tr('正在加载模型', 'Loading model'), size.upper(), flush=True)  # Explain the loading pause. / 提示加载等待。
    torch.set_num_threads(min(4, os.cpu_count() or 1))  # Keep the CPU limit identical. / 保持 CPU 线程上限一致。
    model = YOLOE(str(weights))  # Read local official weights. / 读取本地官方权重。
    print(tr('类别名称数量：', 'Vocabulary size:'), len(model.names), flush=True)  # Coverage is not accuracy. / 覆盖数量不是准确率。
    return model  # Reuse until switching. / 切换前重复使用。


def predict(model, frame):
    """Use identical prediction settings across sizes. / 各尺寸使用相同预测设置。"""
    return model.predict(frame, **PREDICT_OPTIONS)[0]  # Return one image's result. / 返回一张图片的结果。


def timed_prediction(model, frame):
    """Time prediction without drawing or saving. / 对预测计时，不含绘图或保存。"""
    started = time.perf_counter()  # Start a monotonic clock. / 使用单调时钟开始计时。
    result = predict(model, frame)  # Include preprocessing, inference and postprocessing. / 包括预处理、推理和后处理。
    elapsed_ms = (time.perf_counter() - started) * 1000  # Convert to milliseconds. / 转换为毫秒。
    return result, elapsed_ms  # Return result and duration. / 返回结果与耗时。


def save_result(frame, result, folder, metadata=None):
    """Save the input, detection and experimental conditions. / 保存输入、检测与实验条件。"""
    save_image(folder / 'frame.png', frame)  # Preserve input pixels. / 保存输入像素。
    save_image(folder / 'detection.png', result.plot(masks=False))  # Show boxes and labels. / 显示框与标签。
    records = []  # One record per box. / 每个框记录一项。
    for box in result.boxes:  # Visit every detection. / 遍历检测结果。
        label = result.names[int(box.cls.item())]  # Resolve the class name. / 查找类别名称。
        records.append({'label': label, 'confidence': float(box.conf.item()), 'box_xyxy': box.xyxy[0].tolist()})  # Store score and corners. / 保存分数与框角点。
    write(folder / 'detections.json', records)  # Keep readable structured data. / 保存可读的结构化数据。
    if metadata is not None:  # A comparison also records model and timing. / 对比还记录模型与耗时。
        write(folder / 'experiment.json', metadata)  # Store conditions with the image. / 条件与图片一起保存。
    return records  # Also used in the report. / 同时用于报告。


def experiment_info(size, elapsed_ms):
    """Describe the model and the timing definition. / 说明模型与计时定义。"""
    return {'size': size.upper(), 'weights': MODELS[size]['file'], 'settings': PREDICT_OPTIONS,
            'prediction_ms': elapsed_ms, 'timing': 'Prediction includes preprocessing and postprocessing; excludes loading, drawing and saving. / 预测含预处理与后处理，不含加载、绘图和保存。'}  # Define the measurement. / 定义测量范围。


def write_comparison_page(folder, rows):
    """Build a bilingual page from real predictions. / 根据真实预测生成双语页面。"""
    cards = []  # One panel per size. / 每种尺寸对应一个面板。
    for row in rows:  # Keep S/M/L/X order. / 保持尺寸顺序。
        labels = ', '.join(item['label'] for item in row['detections']) or 'No detections / 未检出物体'  # Explain empty results too. / 同时说明空结果。
        cards.append(f'<section><h2>{row["size"]} | {row["weight_mb"]:.1f} MB | {row["median_ms"]:.1f} ms</h2><a href="{row["size"]}/detection.png"><img src="{row["size"]}/detection.png" alt="{row["size"]} detection"></a><p>{html.escape(labels)}</p></section>')  # Link to full-resolution output. / 链接到完整结果图。
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>YOLOE comparison / 模型对比</title>
<style>body{font:18px Arial,"Microsoft YaHei",sans-serif;color:#193342;margin:28px;line-height:1.5}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}section{border:1px solid #b6cbd0;padding:14px}img{width:100%}h1,h2{color:#086e79}a{color:#086e79}@media(max-width:800px){main{grid-template-columns:1fr}}</style>
<h1>One photo, four model sizes<br>同一张照片，四种模型尺寸</h1>
<p>All four models process the same captured image on CPU with input size 640, confidence threshold 0.25 and at most 30 boxes.<br>四个模型使用 CPU 处理同一张照片，输入尺寸为640，置信度阈值为0.25，最多显示30个框。</p>
<p>One warm-up per model, followed by three timed predictions. The time shown is their median, excluding loading, drawing and saving; it is not live camera FPS.<br>每个模型先预热一次，再计时三次，显示耗时中位数。不计加载、绘图和保存，不代表实时相机帧率。</p>
<p>Compare correct labels, missed objects, false detections and box placement. More boxes or a higher score does not prove greater accuracy.<br>比较正确标签、漏检、误检及框的位置。框更多或分数更高，并不证明更准确。</p>
<p><a href="frame.png">Original / 原图</a> | <a href="comparison.json">Measurements / 测量记录</a></p><main>''' + ''.join(cards) + '</main></html>'  # Everything is local to this result folder. / 内容均保存在本地结果目录。
    path = folder / 'comparison.html'  # Name the readable report. / 设置报告名称。
    path.write_text(page, encoding='utf-8')  # Preserve bilingual text. / 保存双语文字。
    return path  # Let the caller open the page. / 交给调用方打开。


def compare_models(frame, output):
    """Compare all sizes sequentially on one frozen photo. / 在一张固定照片上依次比较全部尺寸。"""
    folder = new_run_folder(output, 'comparison')  # Isolate this experiment. / 单独保存此次实验。
    reference = frame.copy()  # Camera motion cannot change these pixels. / 相机移动不影响这些像素。
    save_image(folder / 'frame.png', reference)  # Save the shared input. / 保存共同输入。
    image_digest = hashlib.sha256(reference.tobytes()).hexdigest()  # Record exact pixel identity. / 记录精确像素标识。
    rows = []  # Store data rather than four models. / 保存数据，而非四个模型。
    for size, definition in MODELS.items():  # Load only one model at a time. / 每次只加载一个模型。
        model = load_model(size)  # Use identical CPU settings. / 使用相同 CPU 设置。
        predict(model, reference.copy())  # Warm up before measuring. / 测量前预热。
        times = []  # Collect three durations. / 收集三次耗时。
        for _ in range(3):  # Reduce single-run fluctuations. / 减少单次波动影响。
            result, elapsed = timed_prediction(model, reference.copy())  # Use unchanged pixels each time. / 每次输入像素不变。
            times.append(elapsed)  # Preserve every duration. / 保留每次耗时。
        info = experiment_info(size, statistics.median(times))  # Report the middle duration. / 报告中位数。
        info.update({'times_ms': times, 'warmups': 1, 'pixel_sha256': image_digest})  # Record conditions. / 记录条件。
        detections = save_result(reference, result, folder / size.upper(), info)  # Separate each size's images. / 各尺寸图片分别存放。
        rows.append({'size': size.upper(), 'weight_mb': definition['bytes'] / 1_000_000, 'median_ms': info['prediction_ms'], 'detections': detections, 'experiment': info})  # Collect report data. / 汇总报告数据。
        print(size.upper(), f'{info["prediction_ms"]:.1f} ms', flush=True)  # Show progress during the pause. / 暂停时显示进度。
        del result, model  # Release before loading the next size. / 加载下一尺寸前释放。
        gc.collect()  # Reclaim cyclic Python objects. / 回收循环引用对象。
    write(folder / 'comparison.json', {'image_shape': list(reference.shape), 'pixel_sha256': image_digest, 'models': rows})  # Save comparable conditions. / 保存对比条件。
    return write_comparison_page(folder, rows)  # Generate the local report. / 生成本地报告。


def open_report(path):
    """Open the local report or explain where it is. / 打开本地报告或说明其位置。"""
    print(tr('结果已保存：', 'Results saved:'), path, flush=True)  # Always show the path. / 始终显示路径。
    try:  # A default browser might be unavailable. / 默认浏览器可能不可用。
        open_local(path.resolve())  # Open only the generated local page. / 仅打开生成的本地页面。
    except OSError:  # Preserve access through the file manager. / 仍可通过文件管理器访问。
        print(tr('请在文件管理器中双击此文件。', 'Double-click this file in your file manager.'))


def camera_preview(size, output):
    """Show camera detections with model switching and comparison. / 显示相机检测，支持尺寸切换与对比。"""
    model = load_model(size)  # Load weights before requesting a camera. / 请求相机前加载权重。
    cap = open_selected(settings())  # Use the selected device. / 使用选定设备。
    print(tr('画面内：1/2/3/4 选 S/M/L/X；B 固定此帧比较全部；C 换相机；S 保存；Q 返回。', 'In the image: 1/2/3/4 select S/M/L/X; B compares all; C camera; S save; Q return.'))
    try:  # Release resources on every exit. / 每种退出方式都释放资源。
        while True:  # Process successive frames. / 连续处理画面。
            ok, frame = cap.read()  # Acquire a new image. / 获取新图像。
            if not ok:  # Reject a failed camera read. / 拒绝失败的相机读取。
                raise RuntimeError('No camera frame; ask the instructor. / 无相机画面，请找老师。')
            result, elapsed_ms = timed_prediction(model, frame)  # Time this prediction. / 对此次预测计时。
            view = result.plot(masks=False)  # Draw boxes and labels. / 绘制检测框和标签。
            status = f'YOLOE {size.upper()} | {elapsed_ms:.0f} ms | 1:S 2:M 3:L 4:X | B compare | C camera | S save | Q exit'  # Show active size and keys. / 显示当前尺寸与按键。
            canvas = np.full((view.shape[0] + 54, max(1000, view.shape[1]), 3), 245, dtype=np.uint8)  # Add a readable toolbar. / 添加清晰工具栏。
            cv2.putText(canvas, status, (10, 33), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (60, 70, 30), 1)  # Use OpenCV-supported characters. / 使用 OpenCV 支持的字符。
            canvas[54:, :view.shape[1]] = view  # Keep source aspect ratio. / 保持原图比例。
            cv2.imshow('YOLOE - surrounding objects', canvas)  # Display current detections. / 显示当前检测。
            key = shortcut_key(cv2.waitKey(1))  # Accept uppercase or lowercase. / 接受大小写。
            if key == ord('q'):  # Finish live preview. / 结束实时预览。
                break  # Return to the main menu. / 返回主菜单。
            if key == ord('s'):  # Save a separate experiment. / 单独保存实验。
                folder = new_run_folder(output, 'capture_' + size.upper())  # Include model size in name. / 名称包含模型尺寸。
                save_result(frame, result, folder, experiment_info(size, elapsed_ms))  # Save matching image and time. / 保存对应图片与耗时。
                print(tr('已保存：', 'Saved:'), folder, flush=True)  # Show the actual destination. / 显示实际位置。
            if chr(key) in KEY_SIZES and KEY_SIZES[chr(key)] != size:  # Reload only for a different size. / 尺寸改变才重新加载。
                size = KEY_SIZES[chr(key)]  # Translate the number to a size. / 将数字转换为尺寸。
                del result, model  # Free the previous model. / 释放之前的模型。
                gc.collect()  # Reduce memory pressure. / 减少内存压力。
                model = load_model(size)  # Resume with the selected size. / 使用所选尺寸继续。
            if key == ord('b'):  # Freeze the currently displayed image. / 固定当前显示的图片。
                print(tr('照片已固定，正在比较四个模型；请看终端进度。', 'Photo frozen; comparing four models. Follow terminal progress.'), flush=True)
                del result, model  # Avoid keeping a live model during comparison. / 对比时不保留实时模型。
                gc.collect()  # Release its objects. / 释放相关对象。
                report = compare_models(frame, output)  # Compare identical inputs. / 比较相同输入。
                open_report(report)  # Show the resulting report. / 展示结果报告。
                model = load_model(size)  # Return to the previous live size. / 返回之前的实时尺寸。
            if key == ord('c'):  # Change camera but keep the size. / 换相机但保持尺寸。
                cap.release()  # Release the current device. / 释放当前设备。
                cv2.destroyAllWindows()  # Close the old preview. / 关闭旧预览。
                cap = open_selected(choose(settings()))  # Select and open the next device. / 选择并打开下一设备。
    finally:  # Also release after exceptions. / 异常时同样释放。
        cap.release()  # Release the camera handle. / 释放相机句柄。
        cv2.destroyAllWindows()  # Close preview windows. / 关闭预览窗口。


def main():
    """Run camera exploration or an offline photo experiment. / 运行相机观察或离线照片实验。"""
    parser = argparse.ArgumentParser()  # Parse photo options. / 解析照片选项。
    parser.add_argument('--image', type=Path)  # Omit to use the camera. / 省略时使用相机。
    parser.add_argument('--output', type=Path, default=DATA / 'yolo')  # Root for experiment folders. / 实验目录的总路径。
    parser.add_argument('--size', type=normalize_size)  # Accept letters or numbers. / 接受字母或数字。
    parser.add_argument('--compare', action='store_true')  # Compare all sizes on one photo. / 在一张照片上比较全部尺寸。
    args = parser.parse_args()  # Read command-line arguments. / 读取命令行参数。
    if args.compare and args.image is None:  # Require an image for CLI comparisons. / 命令行对比必须指定图片。
        parser.error('--compare requires --image. / --compare 需要 --image。')
    if args.image is not None:  # Photo mode does not request devices. / 照片模式不请求设备。
        frame = cv2.imdecode(np.fromfile(str(args.image), dtype=np.uint8), 1)  # Decode a local image. / 解码本地图片。
        if frame is None:  # Report invalid image data. / 提示无效图片。
            raise ValueError('Cannot read image / 无法读取图片')
        if args.compare:  # Reuse the same comparison as B. / 复用 B 键的对比流程。
            print(compare_models(frame, args.output))  # Print without opening the browser. / 打印位置，不打开浏览器。
        else:  # Run a single selected size. / 运行单一所选尺寸。
            size = args.size or 's'  # S is the photo default. / 照片模式默认 S。
            model = load_model(size)  # Load local weights. / 加载本地权重。
            result, elapsed = timed_prediction(model, frame)  # Time the photo prediction. / 对照片预测计时。
            folder = new_run_folder(args.output, 'capture_' + size.upper())  # Avoid overwriting earlier output. / 避免覆盖早先结果。
            save_result(frame, result, folder, experiment_info(size, elapsed))  # Save result and settings. / 保存结果与设置。
            print(folder)  # Show the saved location. / 显示保存位置。
        return  # Finish without camera access. / 不访问相机，直接结束。
    size = args.size or choose_size()  # Ask within menu 15. / 在15号入口内询问。
    if size is not None:  # Q cancels before loading or opening devices. / Q 在加载或打开设备前取消。
        camera_preview(size, args.output)  # Start camera exploration. / 开始相机观察。


if __name__ == '__main__':  # Run only when launched directly. / 仅在直接启动时运行。
    main()  # Start the experiment. / 开始实验。
