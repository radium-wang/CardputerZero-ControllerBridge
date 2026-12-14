# Cardputer Zero 实机画面

本目录记录已安装程序在 Cardputer Zero 上绘制的 320 × 170 图像。截图读取程序的内存画面，未采集系统桌面。反馈测试页来自 0.1.0-8，Zero 通过蓝牙连接 DualSense Edge，选中「同时振动」。其他画面来自 0.1.0-3，拍摄时未配对手柄，USB-C2 可用。姿态页展示回正后的模型。

| 接收器 | 手柄管理 | 连接诊断 |
| --- | --- | --- |
| ![首页](installed-home.png) | ![手柄管理](installed-manage.png) | ![连接诊断](installed-diag.png) |
| **按键自检** | **反馈测试** | **陀螺仪** |
| ![按键自检](installed-test.png) | ![反馈测试](installed-feedback.png) | ![陀螺仪](installed-gyro.png) |

## 0.1.0-10 手柄自检

四张图均截自 Zero 上已安装的应用。截取时依次载入四款模型，按键和摇杆处于初始状态。Joy-Con 陀螺仪页使用指定的旋转角度展示模型。这组图片只展示界面，Switch 手柄的实际输入和转发尚未适配。

[![四款手柄的按键自检](four-controllers.png)](four-controllers.png)

[DualSense](test-ds5.png) · [DualSense Edge](test-edge.png) · [Joy-Con](test-joycon.png) · [Switch Pro](test-pro.png)

[![Joy-Con 陀螺仪页](gyro-joycon.png)](gyro-joycon-4x.png)

## 验证

在 Zero 上运行下列检查。最后两项从源码根目录执行。按键用例以管道代替键盘，以临时文件代替 LCD，不接管系统主页或发送反馈指令。

```sh
app=/usr/lib/ds5b
"$app/applaunch.py" --check
python3 tests/device_ui.py "$app"
python3 tests/lcd_smoke.py "$app/applaunch.py"
```

应用主进程依次绘制首页、自检和陀螺仪后，常驻内存为 23592、24912、27296 KiB。测量值不包含后台桥接服务及临时启动的命令。游戏中的振动、扳机阻力和姿态响应仍需用真手柄验证。
