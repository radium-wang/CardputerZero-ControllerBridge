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
| 模拟 ×、○、□、△ | A、S、D、E |
| 模拟十字键上、下、左、右 | 1、2、3、4 |
| 模拟 L1、L2、R1、R2 | Q、L、O、P |
| 模拟 L3、R3 | V、B |
| 模拟 Create、Options、PS、触摸板点击、静音 | 5、6、7、8、9 |

手柄键支持按下和松开，电脑键盘也可同时按多个键。上述手柄键名按 DualSense 列出，其他型号的自检页用对应位置的按钮名称。

## 整机窗口截图

```sh
./design-previews/emulator/Run.command --capture /tmp/cardputerzero-ui-captures
```

此命令通过模拟器键帽依次模拟 ×、打开抽屉、返回和切换型号。它会从 SDL 窗口导出 `selftest.png`（DualSense 自检）、`pages.png`（抽屉菜单）、`edge.png`、`joycon.png` 和 `pro.png`，然后关闭模拟器。日常交互请使用不带参数的第一条命令。

## 预览如何运行

官方模拟器加载本机编译的 `display.cpp` 动态应用。SDL 将窗口按键传给应用，`renderer.cjs` 驱动无头 Chrome 运行同目录上一级的 `dualsense-receiver.html`。每次输入后，应用把变动的 320 × 170 RGB565 画面写回模拟器的 LVGL 画布，由官方窗口绘制 LCD 与机身。预览使用模拟输入，蓝牙配对、USB 转发、震动和自适应扳机需要在实际设备验证。[模拟器源代码](https://github.com/CardputerZero/Emulator)
