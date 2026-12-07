# Sublender

Blender 插件：导入 Substance `.sbsar` 文件，在 Blender 里直接调参数，调用 Substance 的 `sbsrender` 命令行渲染贴图，并按工作流模板自动搭材质节点。还带一个材质库（Library），用 Blender 后台渲染预览球。

- 支持 Blender **3.3 LTS 及以上**（代码用了 Python 3.10 语法，`X | Y` 类型注解在模块级别求值，3.3 以下跑不了）。
- 4.2+ 既可以按旧式插件（`bl_info`）安装，也可以按扩展（`blender_manifest.toml`）安装。
- 仓库根目录本身就是插件包，包名是 `sublender`（扩展模式下是 `bl_ext.<repo>.sublender`），**代码里不要写死 `"sublender"`**，用 `__package__` / `preference.get_preferences()`。

## 目录结构

| 路径 | 作用 |
| --- | --- |
| `__init__.py` | `bl_info`、注册/卸载、`load_pre`/`load_post`/`save_*` handler |
| `wheels/` | 第三方依赖加载器。发布包里带 `.whl`，运行时解压到用户缓存目录（按 Python 版本分目录）再加入 `sys.path`；能直接 import 就跳过 |
| `parser/sbsarlite.py` | 解析 sbsar：用 py7zr 解出其中的 xml，xmltodict 转字典，再转成 dataclass（`SbsarPackageData` → `SbsarGraphData` → 输入/输出/预设） |
| `parser/__init__.py` | 参数分组树、属性名生成（`uid_prop`）、`visibleIf` 表达式转换 |
| `property_group/` | 按 graph 动态生成 `PropertyGroup` 类并挂到 `bpy.types.Material.<clss_name>`；动态生成参数子面板 |
| `props/` | 固定的属性组：场景设置、材质设置（`material.sublender`）、材质库 |
| `render/command_line.py` | 拼 `sbsrender render ...` 命令行参数 |
| `render/texture_render*.py` | 异步调用 sbsrender 渲染贴图并加载到 Blender |
| `render/sublender_library.py` | 材质库：预览渲染（后台起一个 Blender 渲染模板 .blend）、预设、`config.json` 读写 |
| `async_loop.py` | asyncio 事件循环和 Blender 模态算子的桥接（来自 Blender Cloud 插件） |
| `sbsar_import/` | 打开文件时重新加载 sbsar、生成属性类；`EvalDelegate` 给 `visibleIf` 求值用 |
| `scene_importer/`、`library_importer/` | 导入到场景 / 导入到材质库的算子 |
| `workflow/` | 材质节点模板（json）和按模板搭节点 |
| `ui/` | 面板 |
| `globalvar/` | 全局运行时状态（已解析的包、已注册的类、材质库数据等） |
| `consts/`、`formatting/`、`datatypes/`、`utils/` | 常量、命名规则、数据结构、杂项 |
| `scripts/` | 打包发布、开发环境、下载 Blender、跑测试的脚本 |
| `tests/unit/` | 纯 Python 单元测试（pytest），用 `tests/unit/bpy_stub.py` 假的 `bpy` |
| `tests/blender/` | 在真实 Blender 里跑的测试（unittest，后台模式） |

## 开发和测试

本地测试在 macOS 上跑（Linux 实例里用 `mac <命令>` 调过去）。

```bash
# 一次性：用 uv 建 .venv 并装 requirements-dev.txt
bash scripts/setup_dev.sh

# 单元测试（不需要 Blender）
.venv/bin/python -m pytest tests/unit

# Blender 测试：自动下载指定版本的 Blender 到 .cache/blender/ 并解压（不用系统安装的），
# 用该 Blender 自带的 Python 装好依赖后后台跑 tests/blender
bash scripts/run_blender_tests.sh 4.2        # 可传多个版本；不传默认跑 3.3 4.2 5.0 5.3

# 端到端测试（需要装 Substance 3D Designer）：真实 sbsrender 渲染贴图、加载进材质、渲染材质库预览球。
# 自动找 sbsrender，用 Designer 自带的 sbscooker 把它自带的几个 PBR 材质编译成 sbsar（.cache/e2e/sbsar）
bash scripts/run_sbsrender_tests.sh 3.3 5.3  # 不传默认跑 4.2 5.0 5.3

# 手动测试：打开下载的 Blender（带界面），直接加载仓库里的插件；配置和材质库都在 .cache/dev-home/<版本>，不碰自己的 Blender 配置
bash scripts/run_blender_dev.sh 5.3
```

- `.cache/`、`.venv/` 都在 `.gitignore` 里。
- CI（`.github/workflows/test.yml`）在 Linux 上跑单元测试（Python 3.10/3.11/3.13）和 Blender 3.3/3.6/4.2/4.5/5.0/5.3 的测试。
- Blender 测试用 `tests/fixtures/samples.py` 里合成的 sbsar（py7zr 现场打包），不需要真的 Substance 文件。`tests/blender/test_sbsrender.py` 只有设置了 `SUBLENDER_SBSRENDER` 和 `SUBLENDER_E2E_SBSAR` 才跑（`run_sbsrender_tests.sh` 会设置），CI 里没有 Substance，会跳过。
- 在 Linux 实例里跑：`mac zsh -lc 'cd <项目路径> && bash scripts/run_blender_tests.sh 4.2'`（脚本、uv 都在 Mac 上执行）。
- 打包：`python scripts/release.py`（`git archive` 当前分支 + 下载 wheel 塞进 `wheels/`）。`.gitattributes` 里的 `export-ignore` 决定哪些文件不进发布包。

## 必须知道的坑

- **动态属性名不能改**：`formatting.gen_clss_name()`、`parser.uid_prop()`、`sb_output_*_to_prop()` 生成的名字就是 .blend 文件里存参数值用的键，改了老文件的参数会全部丢失。
- **Blender 5.0 起不能用字典方式访问 bpy.props 定义的属性**（`pg["prop"]`、`pg.get("prop")`、`scene["sublender_library"]["active_material"]` 都不行）。判断"用户有没有改过这个参数"用 `pg.is_property_set(name)`，取值用 `getattr`。带 `get`/`set` 回调的枚举，把下标存到单独的隐藏 `IntProperty` 里（见 `props/enum_index_helper.py`）。
- **EEVEE 引擎名**：4.2～4.5 是 `BLENDER_EEVEE_NEXT`，3.x～4.1 和 5.0+ 是 `BLENDER_EEVEE`。不要按版本号判断，用 `render/sublender_library.py` 里的 `eevee_engine_id()`（读 RNA 枚举）。
- **`displacement_method`**：4.1 起在 `Material` 上，之前在 `material.cycles` 上。
- **`invoke_props_dialog(title=...)`** 4.1 才有。
- **Python 3.13（Blender 5.1+）**：不要依赖 `asyncio.get_event_loop()` 自动建循环，统一用 `async_loop.get_loop()`。
- **属性的 update 回调里不要直接调用模态/异步算子**：回调也会在弹窗（取色器、下拉菜单、文件浏览器）里执行，在那里启动的模态算子会随弹窗一起被 Blender 丢掉。统一用 `async_loop.call_operator_later()`。asyncio 循环由 `bpy.app.timers` 驱动（`async_loop.ensure_async_loop()`），不是模态算子。
- **子进程**：`asyncio.create_subprocess_exec` 不要 `stdout=PIPE` 又只 `wait()`，输出多了会卡死；要么 `DEVNULL`，要么 `communicate()`。
- **依赖版本**：`requirement.txt` 是唯一来源（`scripts/build_wheel.py` 读它）。`py7zr` 必须 ≥ 1.0：0.20.x 依赖的 `pyppmd<1.2` 没有 Python 3.13 预编译包，Blender 5.1+ 的发布包做不出来。改版本后用 `uv pip install --dry-run --only-binary :all: --python <Blender 自带 python>` 确认 3.10/3.11/3.13 都能解析。
- sbsar 的 xml 里，元素只有一个时 xmltodict 给的是字典而不是列表，`count="0"` 时子元素直接不存在。统一用 `sbsarlite._as_list()`。
- `parser/sbsarlite.py` 里 widget 是 xml 里的原始字符串，和 `SBSARWidgetEnum` 比较时要用 `.value`。
- 注册的动态类（`globalvar.graph_clss`、`globalvar.sub_panel_clss_list`）在加载新文件（`load_pre`）和卸载插件时要清掉，先删 `bpy.types.Material` 上的指针属性再注销类，统一走 `property_group.unregister_all()`。
- 插件 import 时不要碰 `bpy.context` 和 `bpy.data`（注册阶段是受限上下文）。
- 后台模式（`blender -b`）下不做初始化（模态算子跑不起来）。

## 约定

- 提交信息用英文 conventional commits（`fix:`、`feat:`、`chore:`、`test:`、`ci:`）。
- 没有格式化工具配置，保持现有风格（4 空格、双引号）。
