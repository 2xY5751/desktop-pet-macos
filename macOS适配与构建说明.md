# macOS 适配与 DMG 构建说明

> 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39

## 当前状态（必须先看）

**macOS 的 `.app/.dmg` 目前没有在 Mac 上编译，也没有在 Mac 上实机运行验证。** 本机是 Windows；PyInstaller 不能从 Windows 交叉编译 macOS `.app`，Qt/PySide6、sherpa-onnx、llama-server 的 macOS 二进制只能在 Mac 上取得并签名。因此这次交付的是**已经改好 macOS 适配的源码 + 一键 DMG 构建脚本 + GitHub Actions 云构建工作流**，不是一个已经产出的 DMG 文件。请在 Mac 上运行 `bash macos/build_macos.sh`，或把项目推到 GitHub 后在 Actions 手动运行 `Build macOS DMG`，再下载构建好的 `.dmg`。

目标平台：**Apple Silicon（arm64）+ macOS 14 Sonoma 及以上**。PySide6 6.12.1 的 macOS wheel 是 `macosx_14_0_universal2`；官方 llama.cpp 的 macOS 二进制为 arm64。Intel Mac 不在这次可用范围内。

## 已完成哪些真正的 macOS 适配

- 新增 `core/paths.py`：统一解析数据目录与资源根目录。
  - macOS 打包态的存档/设置/日志/语音缓存改写到 `~/Library/Application Support/虚生桌宠`，避免往只读的 `.app` 包内写 `pet_save.json`。
  - mac 包内从 `sys._MEIPASS`、`Contents/Resources`、`Contents/Frameworks` 依次找内嵌 `models/` 与 `tools/llama/`；Windows 仍用 exe 同目录的外置模型，行为不变。
- `ui/llm_client.py`：
  - macOS 找无后缀的 `llama-server`（Windows 仍找 `.exe`）。
  - macOS 大小模型均不调用 Windows 的 `--list-devices` / `--device`；小模型 `-ngl 0` 纯 CPU，大模型 `-ngl 99` 走 Metal。
  - Metal 不用 Vulkan 的 `-ub 1` 着色器规避，默认 `-ub 512`，给 7B 留出正常吞吐。
- `ui/pet_window.py`：macOS 给桌宠窗口加 `WA_MacAlwaysShowToolWindow`，否则 `Qt.Tool` 窗口会在切到别的应用时被系统隐藏。
- macOS 原生 `.app` 的 Info.plist：最小系统 14.0、 microphone 用途描述、高分辨率、禁止多开。
- 已有自动降级继续生效：全局键鼠监听、输入活动探测、Windows 窗口枚举在非 Windows 下已返回禁用/空，不会阻塞主界面。因此第一版 mac 版**不含**全局 F8 热键、全局键鼠同步、系统级打字/空闲探测和跨应用趴栏；聊天、立绘、控制面板、内置规则、0.5B 本地模型和语音按钮仍在。

## 在 Mac 上本地构建

环境：macOS 14+、Apple Silicon、Python 3.11（arm64）、Xcode 命令行工具（`xcode-select --install`，提供 `codesign/hdiutil/sips/iconutil`）、约 5 GB 空闲磁盘、能访问 GitHub/PyPI。

```bash
cd /path/to/桌面宠物
bash macos/build_macos.sh
```

脚本会：

1. 建 `.venv_macos`，安装 `requirements.txt`、`numpy` 与 PyInstaller 6.22.3；
2. 下载官方 llama.cpp `b13729` 的 `macos-arm64` 包（含 `llama-server`、`libllama*.dylib`、`libggml-metal*.dylib` 等）；
3. 把 ASR/TTS 模型、0.5B 模型、llama 引擎、立绘资源整理进包的暂存目录；
4. 生成 `.icns` 并用 `macos/DesktopPet_macOS.spec` 构建 `虚生桌宠.app`；
5. 做 ad-hoc 签名并运行离屏自检 `DesktopPet --self-test`；
6. 生成带 Applications 拖放替身的 DMG 与 `.sha256`，输出在 `dist_macos/虚生桌宠_v1.1_macOS_arm64.dmg`。

可选环境变量：

- `PET_LLAMA_DIR=/path/to/含 llama-server 和 dylib 的目录`：使用你准备好的自包含 macOS llama.cpp 目录，不下载。
- `PET_LLAMA_VERSION=b13729`：换其他官方 arm64 release 编号（不要带 `b` 前缀）。
- `PET_MACOS_WITH_7B=1`：把两个 7B 分片一起打进 app（体积 +4.68 GB；Metal 加速；未在 mac 实测）。
- `MACOS_SIGN_IDENTITY="Developer ID Application: ..."`：改用 Developer ID 签名（仍需另外用 `xcrun notarytool` 公证）；未设置时为 ad-hoc 签名。
- `PYTHON_BIN=/path/to/python3.11`：指定 arm64 Python 3.11。

## 用 GitHub Actions 出 DMG（没有本地 Mac 构建环境时）

1. 把项目推到你的 GitHub 仓库（至少包含源码、`assets/`、`models/` 中 `asr/`、`tts/` 必需的 ZipVoice/my_voice/vocos 与 `qwen2.5-0.5b...gguf`、`macos/`、`.github/`、依赖文件和说明文件；`dist/`、`build/`、`dist_macos/` 不用提交）。模型文件超过 GitHub 单文件 100 MB 上限，需先把大文件加入 Git LFS（`git lfs track 'models/**/*.onnx' 'models/**/*.wav' 'models/**/*.gguf'` 后提交）；工作流已开启 `lfs: true`，否则 checkout 只有指针文件、构建会失败。
2. 打开仓库 **Actions → Build macOS DMG → Run workflow**；或推一个 `macos-*` 标签触发。
3. 等待 job 完成，在该次运行页面底部 **Artifacts → XSPet-macOS-arm64** 下载 zip，里面是 DMG 和 SHA-256 文件。

工作流使用 `macos-15`（Apple Silicon）标准 runner。未配置签名 Secrets 时输出 ad-hoc 签名 DMG，首次打开需右键 → 打开；若想免警告分发给朋友，需要 Apple Developer ID 证书、公证和 Secrets 配置，这属于后续发布步骤，当前脚本只提供了 `MACOS_SIGN_IDENTITY` 入口。

## 本机（Windows）已经做过的验证

- 新增 `tests/test_macos_port.py`：macOS 数据目录、打包资源定位、无后缀 llama-server、Metal 设备识别、0.5B CPU 与 7B Metal 命令参数、桌宠窗口 macOS 属性，以及 Windows 旧路径行为不回归。
- 在 Windows 上通过真实 `llama-server.exe` 验证了同一套模型选择与 GPU 进程逻辑；真实 Mac 二进制、`.app` 启动、Metal 推理、音频权限和 Gatekeeper 行为**只能在上述 Mac 构建流程里再验证**，见构建脚本的 `--self-test`。

## 交付文件

- `macos/build_macos.sh`：Mac 一键构建
- `macos/DesktopPet_macOS.spec`：.app 打包配置
- `macos/requirements-macos.txt`：依赖版本说明（脚本实际使用根目录 `requirements.txt`）
- `.github/workflows/macos-build.yml`：云端构建 DMG
- `macos/构建macOS版.command`：Finder 里双击即可在 Mac 上触发构建（也可 `bash macos/build_macos.sh`）
- `macOS版说明.txt`：将放进 DMG 的用户说明
- `core/paths.py`、`ui/llm_client.py`、`ui/pet_window.py`、`core/pet_interface.py`、`ui/main.py`：适配代码
- `tests/test_macos_port.py`：回归测试
