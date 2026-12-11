# 手柄三维资源

模拟器的陀螺仪页直接使用这四款 GLB。单文件界面内置同源的压缩几何，按键自检页保留各型号的二维像素画。可以在 Blender 中打开 GLB，也可以用浏览器打开[本地预览器](viewer.html)，选择同目录下的 GLB 后拖动。坐标为右手系，正面朝 +Z，右侧为 +X，顶部为 +Y。建模源的单位是毫米，GLB 使用米。

审阅图采用透视投影。相机围绕壳体中心旋转，每个型号的观察距离和焦距固定。Joy-Con 成对查看时使用两支壳体的共同中心。键帽近景从同一环绕视角放大裁切。[中心旋转动图](center-orbit.png) · [四款对照](four-views.png)

| 输出文件 | 模型 | 可选取的部件 |
| --- | --- | --- |
| `ds5.glb` | DualSense 30 周年配色 | 面壳、背壳、触摸板、左右摇杆、方向键、四个面键及顶面符号、两级肩键 |
| `edge.glb` | DualSense Edge 30 周年配色 | 深灰触摸板、下沿 Fn 键、双后拨片及安装座、行程调节滑块、分色背板 |
| `joycon.glb` | 初代 Switch Joy-Con 双柄 | `JoyCon_L` 和 `JoyCon_R` 为独立根节点，各有摇杆、按键、直导轨、SL/SR 和释放键，右柄有底部红外窗 |
| `pro.glb` | 初代 Switch Pro Controller | 烟灰色中央壳、两侧握把套、不对称摇杆、十字键、ABXY、两级肩键 |

## 离线重建

在本目录运行，Python 3 只需标准库。输出默认写入此目录。使用 `--out` 可将模型写入另一个目录，也可传入 `ds5`、`edge`、`joycon`、`pro` 以选择机型。

```sh
python3 build-models.py
python3 build-models.py --out review-output ds5 joycon
```

在本目录运行 `python3 export-views.py` 可以从四个 GLB 重建图像和旋转动图。此步骤使用 Node.js 与 Python 的 Pillow。Linux 可用 `REVIEW_FONT` 指定中文字体文件。

`sony.py` 读取随仓库提供的 `sony-base.json.gz`，添加按键、周年配色和 Edge 后部硬件。`joycon.py` 和 `pro.py` 包含两款 Nintendo 手柄的原创建模定义。`markings.py` 创建键帽印记几何，`glb_tools.py` 负责网格与 GLB 编码。外形、配色和按键仅用于模型辨识，尺寸及几何细节为视觉近似值。

## Sony 几何署名

DualSense 与 DualSense Edge 共用的基础几何来自 Taohid Animation 的 **PS5 Controller**，采用 CC BY 4.0 许可。SafaElmali 的 *dualsense-studio* 对部件进行了整理。此项目调整模型比例，按部件减面并转移法线，重建面键与顶面印记，重配周年材质，并为 Edge 加入 Fn 键、后拨片、触发行程调节和背部面板。上述来源及修改说明也写入两个 Sony GLB 的 `asset.extras`。分发共享基础几何及其衍生模型时应保留署名和许可信息。[作者](https://sketchfab.com/taohidanimation) · [原始作品](https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6) · [上游署名](https://github.com/SafaElmali/dualsense-studio/blob/77ad9437c85b0c8990b6a66b167a5f56332757a2/controller/ATTRIBUTION.md) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

如需从原始网格重做基础组件，`prepare_sony.py` 可读取固定版本的上游文件。可选预处理需要 NumPy 和 `fast-simplification==0.2.0`。脚本会校验输入的 SHA-256 为 `e55e172f3a6704769818954970fda2d29038a31f85ba7358a36d0549df4f9d30`。[固定版本的上游 GLB](https://raw.githubusercontent.com/SafaElmali/dualsense-studio/77ad9437c85b0c8990b6a66b167a5f56332757a2/controller/dualsense.glb)

```sh
python3 prepare_sony.py /path/to/upstream/dualsense.glb --output sony-base.json.gz
python3 build-models.py ds5 edge
```

## 外观参考

- Sony 周年款配色、Edge 按键与背部结构。[PlayStation 30 周年发布](https://blog.playstation.com/2024/09/19/celebrating-30-years-of-playstation-with-a-nostalgic-look/) · [DualSense Edge](https://www.playstation.com/en-us/accessories/dualsense-edge-wireless-controller/) · [周年 Edge 多角度实拍](https://kunkoku.jp/playstation5pro30th-cfizcp1j30.html)
- 初代 Nintendo Switch Pro 手柄轮廓、按钮高度与握把拼缝。[Nintendo 官方产品图](https://www.nintendo.com/us/store/products/pro-controller/) · [Nintendo 官方外设规格](https://www.nintendo.com/en-gb/Hardware/Accessories/Accessories-1183144.html)
- 初代 Joy-Con 尺寸、肩部、导轨和双色手柄部件。[Nintendo 官方单柄尺寸](https://www.nintendo.com/sg/hardware/switch/modal/specs/joy-con.html?width=960) · [iFixit 多角度实拍](https://www.ifixit.com/Teardown/Nintendo+Switch+Teardown/78263)
