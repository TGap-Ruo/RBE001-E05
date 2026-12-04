# RBE001-E05 — Vision-Guided Waste Sorting Robot Arm

**Module:** RBE001 · **Group:** E05 · **Platform:** macOS / Windows

A small robot arm that finds three printed A4 zone markers on a table, then picks up
objects from the *unclassified* zone and drops each one into the *recyclable* or
*non-recyclable* zone, using an eye-in-hand camera and a gripper or suction cup.

一个会自己找区域、自己分类的小机械臂：先用末端相机找到桌面上三张 A4 标记纸，
再把「未分类」区里的物体逐件搬到「可回收」或「不可回收」区。

---

## 1. What the robot does

```
G28 home
  → scan a grid with the eye-in-hand camera
  → recognise three A4 markers by colour (red / green / blue)
  → record the robot coordinates of each zone
  → ask for confirmation
  → pick one object from the unclassified zone
  → classify it (external classifier command)
  → place it in the matching zone
  → repeat until the item limit is reached
```

The live preview draws the detected zones and the classification result, so the
operator can see what the robot thinks before it moves.

---

## 2. Hardware

| Part | Detail |
|---|---|
| Controller | MKS Gen V1.0 (ATmega2560, CH340 USB-serial) |
| Arm | 3-axis (X / Y / Z) with the kit's stepper drivers |
| End effector | Suction cup (M13 / M14) **or** gripper (M3 / M5) |
| Camera | USB UVC camera, mounted beside the end effector |
| Firmware | Vendor `robotArm_v3.0.0` — separate `xipan` (suction) and `jiazhua` (gripper) builds |

**The firmware and the end effector must match.** `M13/M14` are only implemented in the
suction build, `M3/M5` only in the gripper build; the wrong pair returns
`ERROR: COMMAND NOT RECOGNIZED`.

---

## 3. Repository layout

```
START.command                 one-click launcher (macOS)
launch.py                     menu: lessons / camera / GUI / hardware
setup_macos.command           create the two virtual environments
flash_firmware_macos.command  flash the controller (replaces XLoader on macOS)

code/                         teaching lessons, vision, motion, YOLO helpers
  motion.py                   G-code motion + tool commands + pick planner
  vision.py / red_shapes.py   geometric target detection
  robot_lesson.py             interactive lesson menu
  yoloe_sort.py               single-image classifier used by the GUI

ready_source/                 the Qt GUI (PySide6)
  app.py                      entry point
  xiaoy_robot/
    main_window.py            UI, automation state machine, sorting flow
    serial_controller.py      serial protocol, M114 barriers, line throttling
    markers.py                colour detection of the three A4 zone markers
    autosort.py               scan grid, candidate filtering
    garbage.py                label table, two-bin decision, external classifier
    automation.py             pick / sort command sequences
    calibration.py            three-point pixel-to-millimetre calibration
  tests/                      76 offline tests
  build/XiaoYRobot_macos.spec  PyInstaller configuration

environment/                  pinned requirements for both environments
data/reference/               reference image used by the tests
docs/                         design notes and operating guides
```

---

## 4. Running it

### macOS

```bash
./setup_macos.command     # once: creates .venv and .venv_yolo
./START.command           # menu: 6 = GUI in simulation, 10 = GUI with hardware
```

### Windows

Use `START.cmd`, or run `ready_app/XiaoYRobot_Portable.exe` directly.

### Rebuilding the macOS app

```bash
cd ready_source
../.venv/bin/python -m PyInstaller --noconfirm --clean \
  --distpath ../ready_app/macos --workpath build/macos-work \
  build/XiaoYRobot_macos.spec
```

Editing the source does **not** update an already-built `.app`.

---

## 5. What our group changed

The teaching kit already provided the arm, the firmware, the G-code motion layer and a
suction-only GUI. Our work was to turn that into a working two-bin sorting system.

| Area | Change |
|---|---|
| **End effector** | Added gripper support (`M3/M5`) alongside suction, with a four-button manual panel and a firmware/calibration invalidation guard |
| **Zone finding** | New colour-based detection of three printed A4 markers (red / green / blue), robust to coloured tables and the red arm itself |
| **Automatic run** | Home → grid scan → zone confirmation dialog → repeated pick-and-place, with a stop button |
| **Sorting decision** | Pluggable external classifier, editable label table, and a refuse-by-default policy (low confidence, unknown label, or a class that disagrees with the chosen zone all stop the robot) |
| **Eye-in-hand offset** | `pixel_to_robot_at()` generalises calibration to any arm pose, plus a millimetre-level assembly offset for the camera-to-gripper error |
| **Camera preview** | Zones and classification results drawn live on the video feed |
| **macOS support** | Ported launch path, camera backend, packaging spec and flashing toolchain; no changes to the safety thresholds in the original motion code |

Safety behaviour inherited from the kit is unchanged: every motion command is followed by
an `M114` barrier, the arm refuses to move without an explicit permission checkbox, and
`G28` is limited to one successful homing per power cycle by the firmware.

---

## 6. Tests

```bash
cd ready_source && ../.venv/bin/python -m pytest tests -q      # 76 passed
cd ..           && .venv/bin/python code/lesson.py tests       # 49 passed
```

All tests are offline: no camera, no serial port, no physical motion.
