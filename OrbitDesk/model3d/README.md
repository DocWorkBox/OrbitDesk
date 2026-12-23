# 星眸桌搭三维模型

运行时只需 `OrbitDesk.glb` 和客户端已有的 Three.js 加载器。模型自带 38 个网格、六张程序生成的 PNG 纹理、闪电黄基础材质和一张可替换的待机表情。无需下载外部图像、字体或几何解码器。

相对比例来自外观参考。打开面罩时全高约 92 mm，转轴中心离底面约 60.4 mm。绝对尺寸、开合角度和表面光学参数均为视觉拟合值，适合软件预览和产品动画。机械加工或装配请使用实际测量数据。

## 接入场景

glTF 采用米制，正 Y 向上，正 Z 朝正面观察者。根节点 `OrbitDesk` 原点位于四只脚垫所在平面的中心。旋转展示时可围绕 `(0, 0.046, 0)` 运镜。

| 节点 | 用途 |
| --- | --- |
| `Base` | 金属底座、开孔、实体接口、按钮、扬声器织网和脚垫 |
| `Head` | 头壳、黑色内衬、可换屏幕和固定轴帽 |
| `VisorPivot` | 透明面罩、卷边、两个贯穿轴孔及随动垫圈的共同转轴 |
| `PivotCapL`、`PivotCapR` | 两侧固定的同心拉丝轴帽 |
| `Display` | 前屏发光面，宽高比约 2.417，UV 原点在左上 |
| `DisplayGlass` | 屏幕表面反射层，与可升降的 `Visor` 分离 |

```js
const pivot = model.getObjectByName('VisorPivot')
const screen = model.getObjectByName('Display')
pivot.rotation.x = THREE.MathUtils.clamp(closedFraction, 0, 1) * Math.PI / 2
const texture = new THREE.CanvasTexture(canvas)
texture.flipY = false
texture.colorSpace = THREE.SRGBColorSpace
screen.material = new THREE.MeshBasicMaterial({map: texture, toneMapped: false})
```

创建屏幕材质后可复用同一画布。内容更新时设置 `texture.needsUpdate = true`。换色时遍历所有同名材质，保留原有纹理和法线。下表每格依次为 sRGB、金属度和粗糙度。

| 材质 | 闪电黄 | 太空银 |
| --- | --- | --- |
| `HelmetPaint` | `#ffcb00` / 0.035 / 0.227 | `#d0d2d5` / 0.640 / 0.253 |
| `BodyPaint` | `#505053` / 0.540 / 0.345 | `#d3d4d6` / 0.670 / 0.309 |
| `RacingStripe` | `#17171b` / 0.180 / 0.265 | `#ffcc12` / 0.135 / 0.244 |

客户端使用低透明度混合和环境反射。Blender 场景使用实体双层面罩的折射、独立边缘材质和摄影棚灯光。两种渲染方式在不同显卡、环境和色彩管理设置下会有外观差异。

## 从源码构建

在本目录中运行以下命令。实测工具链为 Python 3.12.10、NumPy 2.4.2、Pillow 12.1.1 和 Blender 4.5.18 LTS。重新生成 GLB 只需要 Python、NumPy 和 Pillow。

```powershell
python -B export_model.py --out build/OrbitDesk.glb
python -B export_model.py --studio --motion --out build/OrbitDesk-Yellow.glb
python -B export_model.py --studio --motion --finish silver --out build/OrbitDesk-Silver.glb
python -B verify_model.py build/OrbitDesk.glb build/OrbitDesk-Yellow.glb build/OrbitDesk-Silver.glb
```

`--studio` 加密外壳和转轴曲面，提升贴图分辨率，并将织网起伏写入顶点。运行时版本保留相同的编织方向，以颜色和法线贴图表现纱线。加上 `--motion` 会写入三秒的 `VisorCycle`，从抬起到降下再回到抬起。

`verify_model.py` 检查内嵌资源、顶点与索引范围、法线、三角面方向、节点层级、屏幕 UV 和可选动画。Blender 的 `--check-travel` 还会每隔 1° 用三角网格检测面罩组件与头部固定件之间的碰撞。

```powershell
blender -b --factory-startup --python-exit-code 1 -P studio.py -- --input build/OrbitDesk-Yellow.glb --output build/stills --save-blend build/OrbitDesk-Studio.blend --check-travel --size 2400 --samples 96 --views hero cover half back hinge socket base
```

Blender 使用 Z 向上、−Y 朝前。转轴仍沿本地 X 旋转。摄影棚保存在 `Photo Studio` 集合中。默认渲染采用深色背景，可用 `--studio light` 切换浅色摄影棚，或用 `--transparent` 输出带透明通道的 PNG。需要纯 CPU 渲染时可加 `--cpu`。

在动作编辑器中给 `VisorPivot` 选择 `Visor travel in 3 seconds` 即可预览开合。该动作默认未绑定，方便独立设置镜头和关键帧。要替换表情，在 `Display` 材质中更换 `DisplayImage` 图像节点。
