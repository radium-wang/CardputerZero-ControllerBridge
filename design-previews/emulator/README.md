# 在 CardputerZero 模拟器中试用手柄界面

在 Apple Silicon Mac 上，用 Finder 打开本目录并双击 `Run.command`。需要 Xcode Command Line Tools、Homebrew 的 `sdl2`、Node.js 18 或以上版本和 Google Chrome。在终端中也可从项目目录启动。

```sh
./design-previews/emulator/Run.command
```

首次运行会从 CardputerZero 仓库下载 macOS 模拟器、校验 SHA-256，并将应用缓存到 `~/Library/Caches/cardputerzero-ds5-ui/`。后续运行复用该缓存。已有相同版本的模拟器时可通过 `DS5_EMULATOR_APP` 指定 `.app` 路径，Chrome 安装位置可通过 `DS5_CHROME` 指定到可执行文件。[模拟器发行包](https://github.com/CardputerZero/Emulator/releases/tag/dev-20260604-143818-b3b5b12)

## 按键

可使用电脑键盘，或点击模拟器外壳上对应的键帽。

| 操作 | 键盘 |
| --- | --- |
| 打开标签栏、移动选择 | ↑ / ↓，或机身 F / X |
| 自检页切换型号（DualSense → Edge → Joy-Con → Switch Pro，循环） | ← / →，或机身 Z / C |
| 确认（Edge 自检页翻面）、返回 | Enter / Esc |
| 在输入自检与反馈测试之间切换 | Tab 或机身 NEXT |
| 模拟 ×、○、□、△ | A、S、D、E |
| 模拟十字键上、下、左、右 | 1、2、3、4 |
| 模拟 L1、L2、R1、R2 | Q、L、O、P |
| 推动左摇杆，上 / 下 / 左 / 右 | T / G / R / Y |
| 推动右摇杆，上 / 下 / 左 / 右 | U / N / H / J |
| 按下摇杆 L3、R3 | V、B |
| 模拟 Create、Options、PS、触摸板点击、静音 | 5、6、7、8、9 |

在电脑键盘同时按 T + R 和 N + J，左杆会指向左上，右杆会指向右下。松开一根摇杆的方向键，这根杆会独立回中；同一根杆的相反方向互相抵消。键盘能同时模拟摇杆与手柄按键。上述手柄键名按 DualSense 列出，其他型号的自检页用对应位置的按钮名称。

## 反馈测试

接入手柄后，先在手柄上按一个键，让 Chrome 的 Gamepad API 识别它。按 Tab 进入反馈页，用左右选择位置，按 Enter 执行。页面可用的输出来自 macOS 为该手柄报告的能力。没有实体手柄时，页面显示演示状态。

- 左、右握把各用系统提供的独立位置播放 0.28 秒轻振。若系统把两个 Joy-Con 报告为两台可唯一识别的设备，也能分别使用每个单体的执行器。
- DualSense 与 Edge 在 macOS 提供自适应扳机接口时，可分别试 L2 和 R2。从 35% 行程开始施加 18% 阻力，约 1.8 秒后自动解除。停止、切换设备和关闭窗口也会解除当前输出。
- 同型号设备存在歧义时，macOS 适配器跳过输出。网页可另用实际设备公开的标准基础振动能力。左右握把的定点测试使用 Core Haptics，Switch HD Rumble 波形和游戏音频驱动的 DualSense 触觉需要另外验证。[Apple 手柄振动](https://developer.apple.com/documentation/gamecontroller/gcdevicehaptics) · [Apple DualSense 扳机](https://developer.apple.com/documentation/gamecontroller/gcdualsenseadaptivetrigger)

需要直接以 Switch Pro 演示启动时可从终端运行 `DS5_START_MODEL=pro ./design-previews/emulator/Run.command`。可选型号为 `ds5`、`edge`、`joycon` 和 `pro`。

## 整机窗口截图

```sh
./design-previews/emulator/Run.command --capture /tmp/cardputerzero-ui-captures
```

此命令通过 SDL 同时按住 ○、十字键上和两个摇杆的斜方向，然后松手、打开抽屉并切换型号。`selftest.png` 保留双杆偏转画面，`pages.png` 显示抽屉，`edge.png`、`joycon.png` 和 `pro.png` 分别显示另外三个型号。`models.png` 将四个型号的实际 LCD 裁切到一张图里。`feedback.png` 显示 Switch Pro 左握把演示。自动截图使用模拟设备，连接在 Mac 上的实体手柄不会收到此次截图操作。导出后模拟器会自动关闭。日常交互请使用不带参数的第一条命令。

## 预览如何运行

官方模拟器加载本机编译的 `display.cpp` 动态应用。SDL 将窗口按键传给应用，`renderer.cjs` 驱动无头 Chrome 运行同目录上一级的 `dualsense-receiver.html`。每次输入后，应用把变动的 320 × 170 RGB565 画面写回模拟器的 LVGL 画布，由官方窗口绘制 LCD 与机身。模拟输入和 Mac 已识别的实体手柄共用这套界面。CardputerZero 板上的蓝牙、USB 转发以及反馈手感仍需实机验证。[模拟器源代码](https://github.com/CardputerZero/Emulator)
