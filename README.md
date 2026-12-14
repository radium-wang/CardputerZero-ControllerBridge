# CardputerZero Controller Bridge

用 Cardputer Zero 把一支蓝牙 DualSense 接到电脑。手柄通过蓝牙连接 Cardputer Zero，Cardputer Zero 通过 USB-C2 向电脑呈现有线 DualSense。接收器把按键、摇杆和触摸输入送到电脑，把兼容游戏的自适应扳机指令和触觉音频传回手柄。

**设备安装包是预览版。** 适用于 Raspberry Pi CM0 版 Cardputer Zero、Debian 13（Trixie）ARM64、标准 DualSense（`054c:0ce6`）和 DualSense Edge（`054c:0df2`），通过 APPLaunch 主页的像素界面操作。双向报告已在 ARM64 Linux 虚拟环境验证，Edge 已在 Zero 上验证蓝牙配对、输入和校准报告。Mac 已通过 USB-C2 识别有线 DualSense 和四声道音频输出。实际游戏的触觉和扳机兼容性仍在测试。Edge 在电脑端使用标准 DualSense 的 USB 接口，专属配置文件编辑未适配。Switch 手柄、麦克风回传和 ESP32 版 Cardputer / Cardputer-Adv 均不在此安装包的支持范围。

## 安装、配对与启动

1. **安装到 Cardputer Zero。** 将 [ARM64 预览包](https://github.com/radium-wang/CardputerZero-ControllerBridge/releases/download/v0.1.0-preview.6/cardputerzero-controllerbridge_0.1.0-6_arm64.deb) 复制到设备，在安装包所在目录运行以下命令。

   ```sh
   dpkg --print-architecture
   sudo apt install ./cardputerzero-controllerbridge_0.1.0-6_arm64.deb
   ```

2. **配对手柄。** 在 APPLaunch 主页打开 **Controller Bridge**，按 Enter 选择「配对手柄」。手柄关机后按住 PS + Create，等灯条快闪，搜索并确认手柄地址尾号。

3. **连接电脑。** 将机身左侧 **USB Switch** 向上拨到 **Slave（外设）**，用 USB 数据线把机身右侧的 **USB-C2** 接到电脑。此模式会断开板载 USB Hub 和有线网口。在设备本机或 Wi-Fi SSH 中运行 `ls /sys/class/udc`，确认有设备控制器。若目录为空或 ADB 正占用接口，请先准备 USB-C2。[准备 USB-C2](#准备-usb-c2) · [M5Stack 接口说明](https://docs.m5stack.com/zh_CN/compute/cardputerzero/usage)

4. **启动接收器。** 在首页选「启动接收」，按 Enter 确认。需要管理员确认时，在 Zero 上输入本机密码并按 Enter。短按 Esc 或 Home 展开页签，上下立即切页，再按同一键收起。自检页按 Tab 切换反馈，M 打开陀螺仪，Enter 回正。长按 Esc 或按 Q 退出界面。停止接收须在首页单独确认。

接收器由用户手动启停，退出界面后仍可转发。启动和停止时，短时管理员操作负责创建和回收本应用的 USB 设备。转发进程以启动者的普通账户运行。安装不会启用开机自启，也不会在 Linux 桌面创建快捷方式。

### 反馈自检与已知限制

- 先停止接收，保持手柄通过蓝牙连接。在自检页按 Tab，选择左或右握把，按 Enter 播放约 14 秒的《小星星》。从 0.1.0-6 开始，旋律通过双帧纯触觉报告送往所选握把，扬声器保持静音。再按一次 Enter、切页或退出会停止。选择 L2 或 R2 可测试 4 秒阻力。
- 0.1.0-5 修复了 Mac 重新接入后 USB 扳机指令超时的问题。实测两次 USB 重新枚举，均收到右侧开启、左侧开启、两侧关闭的手柄回报。测试时请确认电脑使用 USB DualSense，避免同时通过蓝牙直连 Edge。网页显示按键输入不能证明扳机或触觉输出可用。
- 使用有线网口、U 盘或键盘时，把 USB Switch 向下拨回 Host（主机）。两个档位均可通过 USB-C2 充电。

## 接收器界面预览

[![接收器首页、手柄管理、振动与扳机、连接诊断，以及四款手柄的按键自检和 DualSense 姿态视图](docs/screenshots/gallery/overview.png)](docs/screenshots/gallery/overview.png)

[查看 Zero 实机截图和内存测量](docs/screenshots/zero/)

上方拼图截自 Apple Silicon Mac 上的 CardputerZero 模拟器。首行依次为接收器首页、手柄管理、振动与扳机、连接诊断。第二排展示四款手柄的按键自检，第三排展示初代灰 DualSense 转动时的四个视角。[查看各型号原图](docs/screenshots/) · [页签切换动图](docs/screenshots/gallery/menu.png)

在 Mac 上双击 `simulator/emulator/Run.command` 可启动图形预览。短按 Esc 或 Home 打开页签，上下移动即切页。在自检页按 Tab 测反馈、按 M 看姿态。[启动脚本](simulator/emulator/Run.command) · [运行说明](simulator/emulator/README.md)

## 设备操作与排查

### 蓝牙配对命令

终端命令 `cardputerzero-controllerbridge pair` 会打开 `bluetoothctl`。用扫描到的手柄地址替换下面的示例地址。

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

接收器自动选择手柄、ALSA PCM 和 USB 设备控制器。排查时可以给 `start` 传 `--hidraw PATH`、`--alsa PCM`、`--udc NAME`。可用 `/usr/lib/cardputerzero-controllerbridge/controllerbridge --probe` 单独检查蓝牙输入，不改动 USB。

内核需支持 USB gadget、UAC2 和带有 `GADGET_HID_WRITE_GET_REPORT` 的 `f_hid`。若日志提示 `Cannot register USB feature reports`，请检查内核版本和 HID gadget 驱动。本节安装后也可离线查阅，路径为 `/usr/share/doc/cardputerzero-controllerbridge/README.md`。

## 开发与来源

| 目录 | 内容 |
| --- | --- |
| [device/](device/) | 真机像素界面、键盘、蓝牙与 3D 绘制 |
| [src/](src/) | Linux 接收器，处理手柄蓝牙报告、USB gadget 和触觉音频 |
| [packaging/](packaging/) | APPLaunch 菜单、图标和 ARM64 Debian 打包脚本 |
| [tests/](tests/) | 音频帧、USB 枚举和蓝牙双向报告测试 |
| [simulator/](simulator/) | Mac 模拟器启动器、像素界面和陀螺仪三维模型 |
| [docs/](docs/) | [构建与验证](docs/development.md)和[模拟器截图](docs/screenshots/) |

原 `design-previews/` 目录保留了本地预览和截图的兼容入口。模型署名与许可随资源提供。[三维模型来源](simulator/gyro-mesh/ASSETS.md)

接收器移植自 DS5Dongle Linux，使用 MIT 许可证。安装包按 CardputerZero AppBuilder 约定准备。[上游项目](https://github.com/awalol/DS5Dongle_linux) · [许可证](LICENSE) · [CardputerZero AppBuilder](https://github.com/CardputerZero/AppBuilder)
