# 构建与验证接收器

下列命令从仓库根目录运行。接收器使用 C++20、ALSA、Opus、Linux Bluetooth HID 和 USB gadget。设备安装及 APPLaunch 用法见[接收器说明](../README.md)。

## 构建 ARM64 安装包

在 Debian 13（Trixie）ARM64 环境编译和运行 CTest。得到 ARM64 Linux 可执行文件后，打包脚本也可以在 macOS 运行。

```sh
sudo apt install build-essential cmake pkg-config libasound2-dev libopus-dev python3
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure
python3 packaging/build-deb.py build/controllerbridge
dpkg-deb -I dist/cardputerzero-controllerbridge_0.1.0-2_arm64.deb
dpkg-deb -c dist/cardputerzero-controllerbridge_0.1.0-2_arm64.deb
```

CTest 检查音频帧处理。包信息的 `Architecture` 应为 `arm64`，文件清单应包含设备命令 `/usr/bin/cardputerzero-controllerbridge`、桥接程序 `/usr/lib/cardputerzero-controllerbridge/controllerbridge`、APPLaunch 菜单与图标，以及随包安装的 README 和许可证。[CMake 构建配置](../CMakeLists.txt) · [AppBuilder 元数据](../app-builder.json) · [Debian 打包脚本](../packaging/build-deb.py)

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

需在 Cardputer Zero CM0、标准 DualSense 和目标电脑之间验证板载蓝牙配对、APPLaunch 启停、USB-C2 等时音频，以及实际游戏的扳机阻力与触觉。桌面模拟器可独立验证像素界面、按键导航、模型与反馈测试面板。[模拟器运行与验证](../simulator/emulator/README.md)
