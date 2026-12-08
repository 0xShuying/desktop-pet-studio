# 桌宠工坊

导入 JPG、JPEG、PNG 或 GIF，抠掉纯色背景，把会动的角色放上 Windows 桌面。内置一只叫「团团」的月亮兔，可以直接体验。

## Windows 上启动

1. 在 GitHub 仓库选择 Code → Download ZIP，解压后进入包含 `app.py` 的文件夹。
2. 双击 `Start-Desktop-Pet.cmd`。第一次会在当前项目内创建 Python 虚拟环境并安装 Pillow，随后打开设置窗口。需要已安装 Python 3.10 或更新版本及 Tkinter。
3. 点「放到桌面」。单击会播放短动作，按住并移动鼠标可以拖动。设置页以及桌宠右键菜单可以打开工具。

也可以在项目目录手动启动。

```powershell
python -m pip install -r requirements.txt
python app.py
```

设置、导入的图片和专注记录保存在当前用户的 `%LOCALAPPDATA%\DeskPetStudio` 中。关闭设置窗口会退出程序，下次启动会恢复上次保存的配置。桌宠可以通过「收回桌宠」隐藏，下次启动后也会保持该状态。使用独立数据目录进行测试时，可以运行 `python app.py --data-dir .\demo-data`。

## 功能

- 导入 JPG、JPEG、PNG 或 GIF 后，「抠掉纯色背景」默认开启，适合白底、浅色底等边缘底色一致的图片。已有透明背景可直接显示。关闭该选项可恢复原背景。
- GIF 会按每帧时长在设置页、换装预览和桌面循环播放。开启抠图后，程序也可以处理左右底色接近的灰色渐变和横向色带。收藏时会保存原 GIF，切换角色和重新启动后还可以继续播放。支持 32 MB 内、最多 600 帧的 GIF，超大画布的动画需要先缩小。
- **收藏夹**保存当前桌宠的图片、名字、大小、位置和配件。双击已有条目可切换，进一步调整也会保存进该收藏。
- **双宠同屏**可在收藏夹选另一只，点「作为第二只上桌」。两只都能独立拖动、切换置顶和散步，右键可以单独收回。重启会恢复上次上桌的桌宠。专注时主桌宠安静陪伴，第二只可以照常散步。
- **桌宠便签**可添加待办、贴到桌宠旁或标为完成。桌宠拖动和散步时，便签会一起移动。
- **陪伴手账**按日历显示已有专注记录，也可以给任意一天写小结。专注倒计时到期或提前结束时会保存实际用时。
- **自动散步**默认关闭。打开后桌宠会在当前高度间歇横着走，到屏幕边缘折返。拖动时会暂停散步。
- **换装**包含日常休闲、清新出游、甜酷、冬日等十套通用预设。可以逐件添加、拖动、按 50%～160% 缩放或取下配件，点「应用到桌宠」生效。「保存为搭配」可以给搭配命名，并给其他桌宠复用。换装页的「配件跟随 GIF」默认开启，会按透明轮廓跟随角色的位置。帽子、发卡跟随头部，铃铛跟随身体。暂停 GIF 预览后可在首帧摆放配件，再播放整轮检查。

## Python 实现

- `app.py` 用 Tkinter 构建设置页、桌面浮窗和历史窗口。浮窗的透明色由 Windows Tk 属性处理。
- `pet_core.py` 用 Pillow 读取图片并等比缩放。抠图从边缘向内查找相近底色，保留被角色轮廓包围的同色区域。静态图保存为 PNG，GIF 保留原文件及每帧时长。
- 动画把角色图划成网格，分别改变头部、手部附近和身体右侧的形状，用 `after()` 播放不同帧。鼠标移动达到 6 像素时进入拖动，短按触发回应动画。
- `pet_data.py` 保存收藏、便签、每日小结和命名搭配，`pet_windows.py` 负责相应的操作面板。已有的专注数据继续由 `profile.json` 读取。收藏和其他工具的数据放在同一数据目录下的 `desk-tools.json` 和 `companions/`。预设和换装编辑器分别位于 `pet_outfits.py` 和 `pet_wardrobe.py`。
- 专注计时用单调时钟计算经过时长，使用本地日期和时间显示历史。

## 验证与课堂演示

```powershell
python -m unittest discover -s tests -v
```

测试覆盖图片导入、抠图、拖动与散步折返、配件绘制、收藏恢复、便签完成和每日小结。课堂上可以给两只角色分别换装并收藏，再一起放到桌面，演示独立拖动和收回。

本次对提交目录的验证在 Windows 上使用 Python 3.13.1 和 requirements.txt 中指定的 Pillow 版本运行。实际测试输出如下。

```text
----------------------------------------------------------------------
Ran 29 tests in 0.147s

OK
```

## AI 使用记录

初版程序、测试和文档由 work Buddy 协助生成。内置示例 `assets/tuantuan.png` 通过内置图像生成工具制作。试用时发现 GIF 有残留背景、配饰没有跟随角色移动，随后提出这两项改进需求。work Buddy 协助修改代码，并在提交副本上运行了上述自动化测试。

<details>
<summary>示例角色的生成提示</summary>

> Use case: illustration-story. One original cute desktop pet sticker, a lavender-blue rabbit-like moon creature called Mochi, large oversized round head, upright gently floppy ears with mauve interiors, two small ink navy eyes, a small understated smile, light peach cheeks, short stubby legs, little navy star-shaped scarf charm at the neck. Front view, seated pose, outfit none except tiny cream scarf. Stylized crisp 2D illustration, gentle painterly shading, restrained navy outer line, warm lavender palette, readable at 120 px, design intentionally distinct and original, friendly without looking like a known franchise. Bounding silhouette single connected subject, avoid star particles, no objects outside the silhouette. Square composition, centered, full ears and feet with margin. Genuinely transparent surrounding alpha, no floor, no scenery, no cast shadow, no white mat, no background, no border, no text, no watermark.

</details>
