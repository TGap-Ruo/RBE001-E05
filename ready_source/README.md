# XiaoYRobot | Application and source guide
XiaoYRobot｜程序与源码说明

## Open the classroom application
打开课堂程序

From this ready_source folder, go up one level to Programs and double-click START.cmd. Choose the interface language, then use menu 6 for the simulator. The camera and motion shown in simulation do not operate a physical robot.
从当前 ready_source 文件夹返回上一级 Programs，双击 START.cmd，选择界面语言，再选菜单6使用模拟器。模拟画面与运动不操作真实机器人。

After assembly and wiring have passed inspection, follow Lab_Week_08/Robot_Integration_Guide.pdf in the package root. It explains menu 10, connection checks, endstops, homing, small jogs, end-effector camera sampling and a raised-height dry run before suction. Follow that order for physical testing.
组装和接线检查通过后，按资料包总目录下 Lab_Week_08/Robot_Integration_Guide.pdf 操作。该教程依次讲菜单10、连接检查、限位、回零、小步点动、末端摄像头采样和吸取前的悬空试运行，实机测试按此顺序进行。

## Identify the files
辨认文件

Programs/ready_app/XiaoYRobot_Portable.exe is the classroom application. Programs/ready_source contains its source. Programs/code contains the separate teaching programs used by the other START.cmd entries, including red-shape detection and YOLOE.
Programs/ready_app/XiaoYRobot_Portable.exe 是课堂程序；Programs/ready_source 是其源码。Programs/code 是其他 START.cmd 入口使用的独立教学程序，包括红色形状识别与 YOLOE。

XiaoYRobot provides manual control, red-circle/square detection, three-point camera mapping and suction stacking. It uses M13/M14 for suction; gripper and pen experiments follow the separate lab guide. Camera choice, tool settings and mapping belong to the program in which they were measured.
XiaoYRobot 提供手动控制、红色圆形/正方形识别、相机三点映射和吸取堆叠，吸盘指令为 M13/M14；夹爪与夹笔实验按实验教程操作。相机选择、工具设置及映射使用各自程序内的实测记录。

With START.cmd, simulator settings are in Programs/data/ready_sim and hardware settings in Programs/data/ready_live. Keep the whole Programs folder together when copying the course package.
通过 START.cmd 启动时，模拟设置在 Programs/data/ready_sim，实机设置在 Programs/data/ready_live。复制课程资料时保留完整 Programs 文件夹。

In Detection & Stacking, select Red circle or Red square before detection or auto-tuning. Both shapes can be used for three-point calibration: keep only one marker in view and use the same stationary block for all three samples, without switching shape. Keep camera height and orientation fixed during sampling.
在“识别与堆叠”中先选择红色圆块或红色正方形，再识别或自动调参。两种形状都能做三点标定：画面中只保留一个标记，三次使用同一个固定物块，不中途切换形状；采样时保持相机高度和姿态不变。

The default block height is 15 mm (1.5 cm). Previously saved measurements are preserved; confirm the displayed height for your actual blocks before motion.
默认块高为15 mm（1.5 cm）。已有实测设置保持不变，运动前请核对界面中的高度是否适合实际物块。

<!-- pagebreak -->

# Read the source by function
按功能阅读源码

Open the xiaoy_robot folder inside ready_source. Right-click a .py file and select Open with > Notepad or your editor. Use Ctrl+F to find a function or interface label.
进入 ready_source 下的 xiaoy_robot 文件夹，右键 .py 文件，选择“打开方式 > 记事本”或编辑器。用 Ctrl+F 查找函数或界面标签。

main_window.py: connects interface buttons to actions. serial_controller.py: sends commands, processes replies and implements the simulator. vision.py: detects the selected circles or squares. calibration.py: converts between image measurements and robot coordinates. automation.py: organizes suction and placement actions.
main_window.py：连接界面按钮与操作；serial_controller.py：发送指令、处理回复并实现模拟器；vision.py：检测所选圆形或正方形物块；calibration.py：联系图像测量与机器人坐标；automation.py：组织吸取与放置动作。

Choose one visible action, such as querying position. Find its button handler, follow the call to serial_controller.py and locate the code that processes the reply. Compare the source with a simulator screenshot showing the request and response.
选一个能观察到的操作，例如查询位置。找到按钮处理函数，沿调用关系追到 serial_controller.py，再找处理回复的代码，与模拟器中请求和回复的截图对照。

When developing a change, back up the source and agree on the run/test method with the instructor. Editing a .py file does not alter the already-built Portable.exe. For changes in Programs/code, keep a backup, edit the corresponding .py file, save it, then use the same START.cmd menu entry to test.
开发修改前先备份源码，并与老师确认运行与测试方式。修改 .py 文件不会改变已经构建好的 Portable.exe。修改 Programs/code 时，先备份，再编辑对应的 .py 文件并保存，最后从 START.cmd 原菜单入口测试。

## Physical safety
实机安全

Clear the motion area and keep a physical power cutoff accessible. Software buttons, Ctrl+C and closing a window are not physical emergency stops. Disconnect main power and controller USB before changing wiring. Measure pickup/placement heights and verify the mapping before an automatic movement.
清空运动区域，确保能及时物理断电。软件按钮、Ctrl+C 和关闭窗口都不是物理急停。改接线前断开主电源与控制板 USB；自动运动前实测吸取和放置高度，并验证坐标映射。

If the observed behavior differs from the guide, stop and show the message and current setup to the TA or instructor.
现象与教程不符时，停止操作，把提示与当前装配情况给 TA 或老师看。
