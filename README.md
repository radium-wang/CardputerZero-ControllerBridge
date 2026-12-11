# CardputerZero DS5Bridge

把一支标准 Sony DualSense 通过蓝牙接到 Cardputer Zero，再从 Cardputer Zero 的 USB-C2 接到电脑。桥接器向电脑呈现有线 DualSense，并把兼容游戏发出的扳机指令和触觉音频传回手柄。

**目前是预览版。** 安装包针对 Raspberry Pi CM0 版 Cardputer Zero 的 Debian 13（Trixie）ARM64 系统。已在 ARM64 Linux 虚拟环境验证双向手柄报告，尚未在 Cardputer Zero、真实 DualSense 或目标电脑上联调。此版本面向标准 DualSense（`054c:0ce6`），暂不支持 DualSense Edge、手柄麦克风回传或 ESP32 版 Cardputer / Cardputer-Adv。

## 在 Mac 上试用像素界面

Apple Silicon Mac 可以在带机身外壳的 CardputerZero 模拟器里试用界面。首页显示接收控制。短按左上角标有 ESC / HOME 的黑键展开页签，上下移动高亮就会换页，再短按收起。电脑键盘上的 Esc 或 Home 同样可用。在自检页，M 打开陀螺仪，Tab 进入振动与扳机测试，左右键切换预览型号，Edge 按 Enter 翻面。连接兼容手柄后，界面按识别到的型号切换。[运行说明](design-previews/emulator/README.md) · [四款自检画面](design-previews/cardputerzero-simulator-models.png)

### 模拟器实截

[![四款手柄的二维自检、DualSense 陀螺仪四视角和接收器四个页面](design-previews/simulator-captures/overview.png)](design-previews/simulator-captures/overview.png)

总览使用官方模拟器的 320 × 170 LCD 实截。陀螺仪一排用初代灰 DualSense 展示同一支手柄转动后的四个视角。[查看各型号原图](design-previews/simulator-captures/) · [页签切换动图](design-previews/cardputerzero-simulator-menu.png) · [三维模型与来源](design-previews/gyro-mesh/ASSETS.md)

在自检页按 M 放大手柄三维模型。支持姿态传感器的手柄以进入后的首次读数为正面，Enter 可重新校准，Esc 返回。四款模型均在本地绘制。未接手柄时可用方向键、Q 和 E 试转模型。

按 Tab 打开反馈测试。界面根据系统报告的能力提供握把振动或 DualSense 的 L2、R2 阻力测试。未连接手柄时可演示操作流程。确认实际振感需要接入实体手柄。ARM64 预览安装包使用终端菜单。

## 安装和连接

1. 登录有访问权限的 GitHub 账号，从私有仓库的预览发行页下载 `cardputerzero-ds5bridge_0.1.0-1_arm64.deb`。核对设备上的 `dpkg --print-architecture` 返回 `arm64`。把 `.deb` 复制到设备，在文件所在目录执行安装命令。 [v0.1.0-preview.1](https://github.com/radium-wang/CardputerZero-DS5Bridge/releases/tag/v0.1.0-preview.1)

   ```sh
   sudo apt install ./cardputerzero-ds5bridge_0.1.0-1_arm64.deb
   ```

2. 从 APPLaunch 打开 **DualSense Bridge**，输入 `2` 再按 Enter 打开配对。让手柄断开 USB 并关机，长按 **PS + Create**，直到灯条闪烁。按下方命令完成配对。已有配对时，可用 `connect` 重连。 [Sony 配对说明](https://www.playstation.com/zh-hans-cn/support/hardware/pair-dualsense-controller-bluetooth/)

3. 将机身左侧的 **USB Switch** 拨到 **Slave**，用数据线把机身右侧的 **USB-C2** 接到电脑。在设备本机或 Wi-Fi SSH 中运行 `ls /sys/class/udc`。若目录为空，或之前用 ADB 传过安装包，请先按下节准备 USB-C2。Slave 模式会断开板载 USB Hub 和有线网口。 [M5Stack USB 接口说明](https://docs.m5stack.com/zh_CN/compute/cardputerzero/usage)

4. 回到桥接菜单，输入 `3` 启动。启动和停止可能要求设备的 sudo 密码。用 `1` 查状态、`5` 查日志、`4` 停止。`Q` 只退出菜单。电脑端可先测试手柄按键和摇杆，再用支持原生 DualSense 的游戏验证扳机和触觉反馈。

### 出厂系统如何释放 USB-C2

`ls /sys/class/udc` 有输出且 `cat /sys/class/udc/*/function` 为空时，接口已就绪，可以直接启动。若没有 UDC，在出厂启动器打开 **Settings → Developer → ADB**，按界面提示完成设置，并在要求时重启。出厂工具会把 CM0 设置为 USB 设备模式。某些镜像在关闭这个设置时会把下一次启动改回 Host 模式。 [M5Stack ADB 指南](https://docs.m5stack.com/en/compute/cardputerzero/adb) · [出厂 USB 角色设置脚本](https://github.com/CardputerZero/launcher/blob/master/projects/APPLaunch/APPLaunch/adb/cardputer-adb)

若出厂 ADB 正占用接口，在**设备本机终端或 Wi-Fi SSH** 临时停止它，再启动桥接。ADB 终端本身会随服务断开。

```sh
sudo systemctl stop cardputer-adb-hotplug.service
sudo systemctl stop adbd.service
cardputerzero-ds5bridge start
```

旧镜像若提示没有 `cardputer-adb-hotplug.service`，可跳过该服务。测试结束后，可用以下命令恢复刚才暂停的 ADB 服务。其他 USB gadget 若占用接口，请通过对应应用停止该功能。

```sh
cardputerzero-ds5bridge stop
sudo systemctl start adbd.service
sudo systemctl start cardputer-adb-hotplug.service
```

### 终端用法

在 Cardputer Zero 执行 `cardputerzero-ds5bridge pair` 后，在 `bluetoothctl` 提示符内依次输入。把 `XX:XX:XX:XX:XX:XX` 换成扫描到的手柄地址。

```text
power on
agent on
default-agent
scan on
pair XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
info XX:XX:XX:XX:XX:XX
scan off
quit
```

若 `info` 没有显示 `Connected: yes`，先执行 `connect XX:XX:XX:XX:XX:XX` 再退出。使用中若手柄断开，重新连接后再启动桥接。

```sh
cardputerzero-ds5bridge start
cardputerzero-ds5bridge status
cardputerzero-ds5bridge logs
cardputerzero-ds5bridge stop
```

默认自动选择手柄、ALSA PCM 和 USB 设备控制器。故障排查时，`start` 接受 `--hidraw PATH`、`--alsa PCM`、`--udc NAME`。也可在停止菜单启动的进程后，用 `sudo /usr/lib/cardputerzero-ds5bridge/ds5bridge` 前台运行，按 Ctrl+C 停止。

内核需要提供 USB gadget、UAC2 和支持 `GADGET_HID_WRITE_GET_REPORT` 的 `f_hid`。日志若显示 `Cannot register USB feature reports`，请核对设备系统的内核版本和 HID gadget 驱动。

## 构建和测试

在 Debian 13 ARM64 环境编译。Python 打包脚本也可在 macOS 处理已经编好的 ARM64 Linux 可执行文件。

```sh
sudo apt install build-essential cmake pkg-config libasound2-dev libopus-dev python3
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure
python3 packaging/build-deb.py build/ds5bridge
dpkg-deb -I dist/cardputerzero-ds5bridge_0.1.0-1_arm64.deb
dpkg-deb -c dist/cardputerzero-ds5bridge_0.1.0-1_arm64.deb
```

在一次性 Linux 测试虚拟机中，可用以下命令复现 USB 和蓝牙报告验证。虚拟机需要 `alsa-utils`，以及提供下列模块的 Linux 内核。

```sh
sudo modprobe -a uhid libcomposite usbip-vudc vhci-hcd snd-aloop
c++ -std=c++20 -pthread -Isrc tests/gadget_lifecycle.cpp src/USBGadget.cpp src/USBHID.cpp -o build/test_gadget
sudo build/test_gadget usbip-vudc.0
sudo python3 tests/virtual_bridge.py build/ds5bridge
```

虚拟主机用于验证 USB 枚举、按键和触摸输入、向手柄回传扳机指令，以及退出时释放接口。Linux 6.12 的 USB/IP 虚拟设备控制器不传送等时音频数据，测试使用 ALSA 回环将四声道 PCM 注入桥接器，校验它产生的 Opus 音频和左右触觉数据。实机还需验证 USB-C2 音频传输、板载蓝牙、游戏触觉与 APPLaunch 操作。[内核 USB/IP 实现](https://github.com/torvalds/linux/blob/v6.12/drivers/usb/usbip/vudc_transfer.c) · [终端菜单预览](packaging/screenshots/menu-preview.png)

项目从 DS5Dongle Linux 移植，沿用 MIT 许可证。启动器和打包按 CardputerZero AppBuilder 约定准备，预览版通过本仓库的 Releases 分发。 [上游项目](https://github.com/awalol/DS5Dongle_linux) · [许可证](LICENSE) · [CardputerZero AppBuilder](https://github.com/CardputerZero/AppBuilder)
