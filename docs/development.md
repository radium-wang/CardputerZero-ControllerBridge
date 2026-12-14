# 构建与验证接收器

下列命令从仓库根目录运行。接收器使用 C++20、ALSA、Opus、Linux Bluetooth HID 和 USB gadget。设备安装及 APPLaunch 用法见[接收器说明](../README.md)。

## 构建 ARM64 安装包

在 Debian 13（Trixie）ARM64 环境编译和运行 CTest。得到 ARM64 Linux 可执行文件后，打包脚本也可以在 macOS 运行，需要同目录的 ARM64 render.so 和 Python 的 fonttools、brotli。

```sh
sudo apt install build-essential cmake pkg-config libasound2-dev libopus-dev python3 python3-dbus python3-fonttools python3-brotli
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure
python3 packaging/build-deb.py build/controllerbridge
python3 tests/package.py dist/ds5b_0.1.0-10_arm64.deb
dpkg-deb -I dist/ds5b_0.1.0-10_arm64.deb
dpkg-deb -c dist/ds5b_0.1.0-10_arm64.deb
```

CTest 检查音频帧处理。包信息的 `Architecture` 应为 `arm64`，文件清单应包含设备命令 `/usr/bin/ds5b`、桥接程序 `/usr/lib/ds5b/controllerbridge`、APPLaunch 菜单与图标，以及随包安装的 README 和许可证。[CMake 构建配置](../CMakeLists.txt) · [AppBuilder 元数据](../app-builder.json) · [Debian 打包脚本](../packaging/build-deb.py)

包检查覆盖 APPLaunch 路径、ARM64 架构、权限、udev 文件名以及商店图片。打包后可在解包目录运行 `tests/device_ui.py` 和 `tests/lcd_smoke.py`，参见[设备验证](screenshots/zero/)。正式投稿前，另用[官方检查器](https://github.com/CardputerZero/packages/tree/main/.github/scripts)复核路径和元数据。

接收器使用临时 systemd 单元。用户确认后，启动钩子创建 USB gadget 并仅向当前用户分配它的 HID 节点。转发进程使用调用者 UID，启用 NoNewPrivileges。它通过 pidfd 监测启动它的 APPLaunch 界面或前台终端命令。正常关闭或进程意外退出都会结束转发。停止钩子在正常退出和失败时核验所有权，再清理本应用创建的 gadget。管理员权限仅用于设备配置及启停，安装阶段不会启动接收器。

在 Zero 上执行 `python3 tests/session.py --live-usb` 可验证打开应用自动接收、手动停止后不自动重启、正常退出和 UI 被强制结束后的 USB 清理。测试会使用实际的蓝牙手柄和 USB-C2，需先退出应用、确认接口空闲且当前会话能以 sudo 运行 ds5b。键盘和 LCD 使用内存中的测试设备。

## 在 Linux 虚拟机验证双向桥接

使用一次性 Linux 虚拟机。安装 `alsa-utils`，确认内核提供下列 USB、蓝牙 HID 与音频回环测试所需的模块。测试以 root 身份创建虚拟手柄和 USB 设备控制器。

```sh
sudo apt install alsa-utils
sudo modprobe -a uhid libcomposite usbip-vudc vhci-hcd snd-aloop
c++ -std=c++20 -pthread -Isrc tests/gadget_lifecycle.cpp src/USBGadget.cpp src/USBHID.cpp -o build/test_gadget
sudo build/test_gadget usbip-vudc.0
sudo python3 tests/virtual_bridge.py build/controllerbridge
```

测试检查虚拟 USB 主机能枚举手柄、读取按键与触摸报告、向手柄回传扳机指令，并在进程退出后释放接口。Linux 6.12 的 USB/IP 虚拟设备控制器不传送等时音频。测试通过 ALSA 回环注入四声道 PCM，校验编码后的 Opus 音频和左右触觉数据。[USB gadget 生命周期测试](../tests/gadget_lifecycle.cpp) · [双向报告测试](../tests/virtual_bridge.py) · [Linux USB/IP 虚拟控制器实现](https://github.com/torvalds/linux/blob/v6.12/drivers/usb/usbip/vudc_transfer.c)

## 实机验证范围

在 Zero 上临时运行 0.1.0-5 的 ARM64 程序，Edge 通过蓝牙连接 Zero，Mac 仅匹配 USB 设备 `054c:0ce6`。两次重新枚举后，向输出报告 `0x02` 依次写入右扳机阻力、左扳机阻力、复位，输入报告 `0x01` 的第 48 字节（从零计数）依次返回 `01 / 10 / 00`。

0.1.0-6 的《小星星》握把自检采用 [DS5Dongle 的纯触觉双帧格式](https://github.com/awalol/DS5Dongle/blob/HEAD/src/audio.cpp)。每包 142 字节，报告编号为 `0x32`，包含两个 32 采样点的双声道帧。每拍 896 个采样点，全曲 48 拍，共 672 包。Edge 左握把实测时用加速度计观察到 48 拍的振动。模拟的按键输入和网页普通振动均不能替代触觉音频测试。

旧版只缓存了四种特征报告。macOS 还请求了 `0x0B`，Linux 的 `f_hid` 在缓存未命中时最多等待 2500 ms。新版为 `0x0B` 和 `0x0C` 预置空数据，蓝牙配对由 Zero 管理。主循环处理 `POLLPRI`，为其他未缓存请求立即回复带报告编号的空数据，避免阻塞 USB 控制端点。参见 [Linux f_hid](https://github.com/torvalds/linux/blob/v6.18/drivers/usb/gadget/function/f_hid.c) 和 [Pico 2 W 版 DS5Dongle 的应答逻辑](https://github.com/awalol/DS5Dongle/blob/main/src/main.cpp)。

需在 Cardputer Zero CM0、标准 DualSense 和目标电脑之间验证板载蓝牙配对、APPLaunch 启停、USB-C2 等时音频，以及实际游戏的扳机阻力与触觉。桌面模拟器可独立验证像素界面、按键导航、模型与反馈测试面板。[模拟器运行与验证](../simulator/emulator/README.md)
