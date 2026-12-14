# Cardputer Zero 图形版 0.1.0-3

本目录记录已安装程序在 Cardputer Zero 上绘制的 320 × 170 图像。截图读取程序的内存画面，未采集系统桌面。拍摄时没有配对手柄，USB-C2 可用。姿态页展示回正后的模型。

| 接收器 | 手柄管理 | 连接诊断 |
| --- | --- | --- |
| ![首页](installed-home.png) | ![手柄管理](installed-manage.png) | ![连接诊断](installed-diag.png) |
| **按键自检** | **反馈测试** | **陀螺仪** |
| ![按键自检](installed-test.png) | ![反馈测试](installed-feedback.png) | ![陀螺仪](installed-gyro.png) |

在 Zero 上运行下列检查。最后两项从源码根目录执行。按键用例以管道代替键盘，以临时文件代替 LCD，不接管系统主页或发送反馈指令。

```sh
app=/usr/lib/cardputerzero-controllerbridge
"$app/applaunch.py" --check
python3 tests/device_ui.py "$app"
python3 tests/lcd_smoke.py "$app/applaunch.py"
```

应用主进程依次绘制首页、自检和陀螺仪后，常驻内存为 23592、24912、27296 KiB。测量值不包含后台桥接服务及临时启动的命令。游戏中的振动、扳机阻力和姿态响应仍需用真手柄验证。
