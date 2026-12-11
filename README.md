# CardputerZero Controller Bridge

用 Cardputer Zero 把一支蓝牙 DualSense 接到电脑。手柄通过蓝牙连接 Cardputer Zero，Cardputer Zero 通过 USB-C2 向电脑呈现有线 DualSense。接收器把按键、摇杆和触摸输入送到电脑，把兼容游戏的自适应扳机指令和触觉音频传回手柄。

**设备安装包是预览版。** 适用于 Raspberry Pi CM0 版 Cardputer Zero、Debian 13（Trixie）ARM64 和标准 DualSense（`054c:0ce6`），通过 APPLaunch 终端菜单操作。双向报告已在 ARM64 Linux 虚拟环境验证，板载蓝牙、实际 USB-C2 音频及游戏振感仍待实机联调。DualSense Edge、Switch 手柄、麦克风回传和 ESP32 版 Cardputer / Cardputer-Adv 均不在此安装包的支持范围。

## 安装、配对与启动

1. **安装到 Cardputer Zero。** 从预览发行下载 `cardputerzero-controllerbridge_0.1.0-2_arm64.deb` 并复制到设备。在设备上确认架构为 `arm64`，然后从安装包所在目录运行以下命令。[下载 v0.1.0-preview.2](https://github.com/radium-wang/CardputerZero-ControllerBridge/releases/tag/v0.1.0-preview.2)

   ```sh
   dpkg --print-architecture
   sudo apt install ./cardputerzero-controllerbridge_0.1.0-2_arm64.deb
   ```

2. **配对手柄。** 从 APPLaunch 打开 **Controller Bridge**，输入 `2` 并按 Enter。拔掉手柄 USB 线并关机，长按 **PS + Create** 直到灯条闪烁。在 `bluetoothctl` 中扫描、配对并确认 `Connected: yes`。[蓝牙配对命令](#蓝牙配对命令) · [Sony 配对说明](https://www.playstation.com/zh-hans-cn/support/hardware/pair-dualsense-controller-bluetooth/)

3. **连接电脑。** 将机身左侧 **USB Switch** 拨到 **Slave**，用 USB 数据线把机身右侧的 **USB-C2** 接到电脑。此模式会断开板载 USB Hub 和有线网口。在设备本机或 Wi-Fi SSH 中运行 `ls /sys/class/udc`，确认有设备控制器。若目录为空或 ADB 正占用接口，请先准备 USB-C2。[准备 USB-C2](#准备-usb-c2) · [M5Stack 接口说明](https://docs.m5stack.com/zh_CN/compute/cardputerzero/usage)

4. **启动接收器。** 回到菜单，输入 `3` 并按 Enter，按提示输入 sudo 密码。先在电脑上检查按键和摇杆，再用支持原生 DualSense 的游戏测试扳机和触觉。菜单中 `1` 查状态、`5` 查日志、`4` 停止桥接。`Q` 退出菜单，已启动的桥接会继续运行。[设备菜单截图](packaging/screenshots/menu-preview.png)

## 接收器界面预览

[![接收器首页、手柄管理、振动与扳机、连接诊断，以及四款手柄的按键自检和 DualSense 姿态视图](docs/screenshots/gallery/overview.png)](docs/screenshots/gallery/overview.png)

这些画面截自 Apple Silicon Mac 上的 CardputerZero 模拟器。首行依次为接收器首页、手柄管理、振动与扳机、连接诊断。第二排展示四款手柄的按键自检，第三排展示初代灰 DualSense 转动时的四个视角。[查看各型号原图](docs/screenshots/) · [页签切换动图](docs/screenshots/gallery/menu.png)

在 Mac 上双击 `simulator/emulator/Run.command` 可启动图形预览。短按 Esc 或 Home 打开页签，上下移动即切页。在自检页按 Tab 测反馈、按 M 看姿态。[启动脚本](simulator/emulator/Run.command) · [运行说明](simulator/emulator/README.md)

## 设备操作与排查

### 蓝牙配对命令

菜单 `2` 和终端命令 `cardputerzero-controllerbridge pair` 都会打开 `bluetoothctl`。输入以下命令，把 `XX:XX:XX:XX:XX:XX` 换成扫描到的 DualSense 或 Wireless Controller 地址。

```text
power on
agent on
default-agent
scan on
pair XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
info XX:XX:XX:XX:XX:XX
```

若 `info` 尚未显示 `Connected: yes`，输入 `connect XX:XX:XX:XX:XX:XX` 并再次查询。已配对的手柄可直接用 `connect` 重连。连接成功后输入 `scan off` 和 `quit` 返回菜单。使用中若手柄断开，重新连接后再启动桥接。

### 准备 USB-C2

在 Cardputer Zero 上检查设备控制器和当前占用它的功能。

```sh
ls /sys/class/udc
cat /sys/class/udc/*/function
```

第一条有输出、第二条为空时，可以启动接收器。若没有设备控制器，在出厂启动器打开 **Settings → Developer → ADB**，按提示完成设置，需要时重启。出厂工具会把 CM0 设为 USB 设备模式。某些镜像关闭这项设置后，下次启动会回到 Host 模式。[M5Stack ADB 指南](https://docs.m5stack.com/en/compute/cardputerzero/adb) · [出厂 USB 角色脚本](https://github.com/CardputerZero/launcher/blob/master/projects/APPLaunch/APPLaunch/adb/cardputer-adb)

若出厂 ADB 占用 USB-C2，在**设备本机或 Wi-Fi SSH** 中临时停止 ADB，再启动接收器。通过 USB 连接的 ADB 终端会随服务停止而断开。

```sh
sudo systemctl stop cardputer-adb-hotplug.service
sudo systemctl stop adbd.service
cardputerzero-controllerbridge start
```

测试后停止接收器，并恢复刚才暂停的服务。旧镜像若没有 `cardputer-adb-hotplug.service`，跳过涉及该服务的命令。若占用者是其他 USB gadget，请通过相应应用释放接口。

```sh
cardputerzero-controllerbridge stop
sudo systemctl start adbd.service
sudo systemctl start cardputer-adb-hotplug.service
```

### 终端控制与日志

```sh
cardputerzero-controllerbridge start
cardputerzero-controllerbridge status
cardputerzero-controllerbridge logs
cardputerzero-controllerbridge stop
```

接收器自动选择手柄、ALSA PCM 和 USB 设备控制器。排查时可以给 `start` 传 `--hidraw PATH`、`--alsa PCM`、`--udc NAME`。停止菜单启动的进程后，也可用 `sudo /usr/lib/cardputerzero-controllerbridge/controllerbridge` 前台运行，按 Ctrl+C 停止。

内核需支持 USB gadget、UAC2 和带有 `GADGET_HID_WRITE_GET_REPORT` 的 `f_hid`。若日志提示 `Cannot register USB feature reports`，请检查内核版本和 HID gadget 驱动。本节安装后也可离线查阅，路径为 `/usr/share/doc/cardputerzero-controllerbridge/README.md`。

## 开发与来源

| 目录 | 内容 |
| --- | --- |
| [src/](src/) | Linux 接收器，处理手柄蓝牙报告、USB gadget 和触觉音频 |
| [packaging/](packaging/) | APPLaunch 菜单、图标和 ARM64 Debian 打包脚本 |
| [tests/](tests/) | 音频帧、USB 枚举和蓝牙双向报告测试 |
| [simulator/](simulator/) | Mac 模拟器启动器、像素界面和陀螺仪三维模型 |
| [docs/](docs/) | [构建与验证](docs/development.md)和[模拟器截图](docs/screenshots/) |

原 `design-previews/` 目录保留了本地预览和截图的兼容入口。模型署名与许可随资源提供。[三维模型来源](simulator/gyro-mesh/ASSETS.md)

接收器移植自 DS5Dongle Linux，使用 MIT 许可证。安装包按 CardputerZero AppBuilder 约定准备。[上游项目](https://github.com/awalol/DS5Dongle_linux) · [许可证](LICENSE) · [CardputerZero AppBuilder](https://github.com/CardputerZero/AppBuilder)
