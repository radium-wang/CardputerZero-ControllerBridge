# 在 CardputerZero 模拟器中试用手柄界面

在 Apple Silicon Mac 上，用 Finder 打开本目录并双击 `Run.command`。需要 Xcode Command Line Tools、Homebrew 的 `sdl2`、Node.js 18 或以上版本和 Google Chrome。在终端中也可从项目目录启动。

```sh
./simulator/emulator/Run.command
```

首次运行会从 CardputerZero 仓库下载 macOS 模拟器、校验 SHA-256，并将应用缓存到 `~/Library/Caches/cardputerzero-ds5-ui/`。后续运行复用该缓存。已有相同版本的模拟器时可通过 `DS5_EMULATOR_APP` 指定 `.app` 路径，Chrome 安装位置可通过 `DS5_CHROME` 指定到可执行文件。[模拟器发行包](https://github.com/CardputerZero/Emulator/releases/tag/dev-20260604-143818-b3b5b12)

## 按键

可使用电脑键盘，或点击模拟器外壳上对应的键帽。

| 操作 | 键盘 |
| --- | --- |
| 主页面展开或收起标签栏 | 短按机身左上角的 ESC / HOME 黑键，电脑键盘可用 Esc 或 Home |
| 在标签栏切换页面 | ↑ / ↓，高亮移到哪一项就显示哪一页 |
| 收起标签栏并停在当前页 | Home、Enter 或 Esc |
| 自检页切换型号（DualSense → Edge → Joy-Con → Switch Pro，循环） | ← / →，或机身 Z / C |
| 在 Edge 自检页翻面 | Enter |
| 在输入自检与反馈测试之间切换 | Tab 或机身 NEXT |
| 在输入自检中打开陀螺仪 | M |
| 陀螺仪演示中偏航、俯仰和滚转 | ← / →、↑ / ↓、Q / E |
| 将当前姿态设为正面、返回 | Enter / Esc |
| 模拟 ×、○、□、△ | A、S、D、E |
| 模拟十字键上、下、左、右 | 1、2、3、4 |
| 模拟 L1、L2、R1、R2 | Q、L、O、P |
| 推动左摇杆，上 / 下 / 左 / 右 | T / G / R / Y |
| 推动右摇杆，上 / 下 / 左 / 右 | U / N / H / J |
| 按下摇杆 L3、R3 | V、B |
| 模拟 Create、Options、PS、触摸板点击、静音 | 5、6、7、8、9 |

黑键短按产生 Esc。CardputerZero 系统将长按这颗键用作退出应用并返回系统首页。键盘上的 Home 键值也可以用 fn + K 输入。在本应用的陀螺仪页，Esc 直接退出自检视图。[官方按键说明](https://docs.m5stack.com/en/compute/cardputerzero/usage)

在电脑键盘同时按 T + R 和 N + J，左杆会指向左上，右杆会指向右下。松开一根摇杆的方向键，这根杆会独立回中；同一根杆的相反方向互相抵消。键盘能同时模拟摇杆与手柄按键。上述手柄键名按 DualSense 列出，其他型号的自检页用对应位置的按钮名称。

## 陀螺仪

从接收器首页打开右侧标签，进入输入自检，按 M 打开姿态预览。有实体手柄时，Mac 通过 GameController 查询该手柄是否能输出姿态四元数。仅在进入该页时开启所需的传感器，每秒最多传入 30 个新样本。退出页面、断开手柄或关闭模拟器会停止采样。系统只提供角速度时，页面会说明缺少稳定姿态。

分体 Joy-Con 优先选能提供姿态的左手柄，左侧不可用时再选右侧，页面显示实际来源。组合设备可使用 macOS 报告的组合姿态。模型采用右手坐标系，X 向右，Y 指向肩键，Z 从背面朝按键面。需要从当前握姿重新对齐时按 Enter。没有实体手柄时，方向键和 Q / E 可演示三个方向的转动。[Apple GCMotion](https://developer.apple.com/documentation/gamecontroller/gcmotion) · [Apple 姿态四元数](https://developer.apple.com/documentation/gamecontroller/gcmotion/attitude)

## 反馈测试

接入手柄后，先在手柄上按一个键，让 Chrome 的 Gamepad API 识别它。在自检页按 Tab 进入反馈测试，左右键选择位置，上下键切换握把、扳机与可用的停止按钮，按 Enter 执行。再次按 Tab 回到按键自检。页面可用的输出来自 macOS 为该手柄报告的能力。没有实体手柄时，页面显示演示状态。

- 左、右握把各用系统提供的独立位置播放 0.28 秒轻振。若系统把两个 Joy-Con 报告为两台可唯一识别的设备，也能分别使用每个单体的执行器。
- DualSense 与 Edge 在 macOS 提供自适应扳机接口时，可分别试 L2 和 R2。从 35% 行程开始施加 18% 阻力，约 1.8 秒后自动解除。停止、切换设备和关闭窗口也会解除当前输出。
- 同型号设备存在歧义时，macOS 适配器跳过输出。网页可另用实际设备公开的标准基础振动能力。左右握把的定点测试使用 Core Haptics，Switch HD Rumble 波形和游戏音频驱动的 DualSense 触觉需要另外验证。[Apple 手柄振动](https://developer.apple.com/documentation/gamecontroller/gcdevicehaptics) · [Apple DualSense 扳机](https://developer.apple.com/documentation/gamecontroller/gcdualsenseadaptivetrigger)

需要直接以 Switch Pro 演示启动时可从终端运行 `DS5_START_MODEL=pro ./simulator/emulator/Run.command`。可选型号为 `ds5`、`edge`、`joycon` 和 `pro`。默认进入接收器首页；另设 `DS5_START_PAGE=gyro` 可直接打开选中型号的陀螺仪。

## 整机窗口截图

```sh
./simulator/emulator/Run.command --capture /tmp/cardputerzero-ui-captures
```

`home.png` 是模拟器刚启动时的接收器首页。随后它通过 SDL 按机身方向键进入自检，再同时按住 ○、十字键上和两个摇杆的斜方向，然后松手、打开抽屉并切换型号。`selftest.png` 保留双杆偏转画面，`pages.png` 显示抽屉，`edge.png`、`joycon.png` 和 `pro.png` 分别显示另外三个型号。`models.png` 将四个型号的实际 LCD 裁切到一张图里。`feedback.png` 显示 Switch Pro 左握把演示，`gyro.png` 显示由模拟器键盘旋转的手柄。自动截图使用模拟设备，连接在 Mac 上的实体手柄不会收到此次截图操作。导出后模拟器会自动关闭。日常交互请使用不带参数的第一条命令。

## 型号与角度图集

```sh
./simulator/emulator/Run.command --gallery /tmp/cardputerzero-ui-gallery
```

图集通过官方 SDL 窗口操作和截图。每款手柄保留按键自检、正面、斜前方（偏航 40°、俯仰 20°）、侧面 90° 和背面 180° 五张 320 × 170 LCD 原图。

`overview.png` 为 1376 × 768 像素，按三排展示模拟器画面。

1. 接收器的首页、手柄管理、振动与扳机、连接诊断。
2. DualSense、DualSense Edge、Joy-Con 和 Switch Pro Controller 的二维按键自检。
3. 初代灰配色的 DualSense 30 周年纪念版的正面、斜前方、侧面、背面。

`emulator.png` 保留整机窗口，`menu.png` 按窗口实际帧时间回放黑键和方向键的操作。

### 右侧 NEXT 黑键回归检查

```sh
./simulator/emulator/Run.command --check-keys /tmp/cardputerzero-key-check
```

此检查实际点击官方机身外壳上的 NEXT 和 ESC/HOME。在首页连续按 NEXT 5 次和 12 次后仍可打开页签，在自检页按 10 次应停留原页，第 11 次进入反馈页。另检查按住 NEXT、展开页签时连按、陀螺仪页连按，以及 LCD 的滚动位置和焦点。程序将每一步的窗口 LCD 裁图写入输出目录。

## 预览如何运行

官方模拟器加载本机编译的 `display.cpp` 动态应用。SDL 将窗口按键传给应用，`renderer.cjs` 驱动无头 Chrome 运行同目录上一级的 `dualsense-receiver.html`。每次输入后，应用把变动的 320 × 170 RGB565 画面写回模拟器的 LVGL 画布，由官方窗口绘制 LCD 与机身。模拟输入和 Mac 已识别的实体手柄共用这套界面。CardputerZero 板上的蓝牙、USB 转发以及反馈手感仍需实机验证。[模拟器源代码](https://github.com/CardputerZero/Emulator)
