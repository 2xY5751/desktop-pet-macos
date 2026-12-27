#!/bin/bash
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
# macOS（Apple Silicon / Intel，macOS 14+）一键构建 .app 与 .dmg。
# 必须在 macOS 终端或 GitHub Actions 的 macOS runner 上运行；Windows 不能交叉编译。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "[错误] 本脚本只能在 macOS 上运行；当前系统是 $(uname -s)。"
  exit 1
fi

ARCH="$(uname -m)"
BUILD="$ROOT/build_macos"
OUT="$ROOT/dist_macos"
VENV="$ROOT/.venv_macos"
STAGE="$BUILD/bundle_data"
APP="$BUILD/pyinstaller_dist/虚生桌宠.app"
if [ "$ARCH" = "arm64" ]; then
  LLAMA_VERSION="${PET_LLAMA_VERSION:-13729}"
  LLAMA_ASSET="macos-arm64"
elif [ "$ARCH" = "x86_64" ]; then
  LLAMA_VERSION="${PET_LLAMA_VERSION:-13171}"
  LLAMA_ASSET="macos-x64"
else
  echo "[错误] 不支持的 macOS 架构：$ARCH"
  exit 1
fi
LLAMA_VERSION="${LLAMA_VERSION#b}"
PYINSTALLER_VERSION="6.22.3"
mkdir -p "$BUILD" "$OUT"

echo "[1/7] 检查 Python 与构建依赖（需 Python 3.11，${ARCH}）..."
if [ -n "${PYTHON_BIN:-}" ]; then
  PY="$PYTHON_BIN"
else
  PY=""
  for candidate in python3.11 /opt/homebrew/bin/python3.11 /usr/local/bin/python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then PY="$(command -v "$candidate")"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "[错误] 未找到 Python 3.11。请先安装 Python 3.11（https://www.python.org/downloads/macos/）。"
  exit 1
fi
"$PY" - "$ARCH" <<'PY'
import platform, sys
if sys.version_info[:2] != (3, 11):
    raise SystemExit("需要 Python 3.11，当前 %s" % sys.version.split()[0])
expected = sys.argv[1]
if platform.machine() != expected:
    raise SystemExit("Python 架构 %s 与系统架构 %s 不一致" % (platform.machine(), expected))
PY
if [ ! -x "$VENV/bin/python" ]; then
  "$PY" -m venv "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt "numpy>=2.0" "pyinstaller==$PYINSTALLER_VERSION"

echo "[2/7] 准备 macOS 版 llama-server（Metal + CPU）..."
if [ -n "${PET_LLAMA_DIR:-}" ]; then
  LLAMA_SRC="$PET_LLAMA_DIR"
elif [ "$ARCH" = "arm64" ] || [ "$ARCH" = "x86_64" ]; then
  LLAMA_SRC="$BUILD/llama_${ARCH}_$LLAMA_VERSION"
  if [ ! -x "$LLAMA_SRC/llama-server" ]; then
    LLAMA_ARCHIVE="$BUILD/llama-b$LLAMA_VERSION-$LLAMA_ASSET.tar.gz"
    URL="https://github.com/ggml-org/llama.cpp/releases/download/b$LLAMA_VERSION/llama-b$LLAMA_VERSION-bin-$LLAMA_ASSET.tar.gz"
    echo "    下载 $URL"
    curl -fL --retry 3 --retry-delay 3 "$URL" -o "$LLAMA_ARCHIVE"
    rm -rf "$BUILD/llama_extract"
    mkdir -p "$BUILD/llama_extract"
    tar -xzf "$LLAMA_ARCHIVE" -C "$BUILD/llama_extract"
    FOUND="$(find "$BUILD/llama_extract" -type f -name llama-server | head -n 1)"
    if [ -z "$FOUND" ]; then
      echo "[错误] 下载包中没有 llama-server。"
      exit 1
    fi
    rm -rf "$LLAMA_SRC"
    cp -R "$(dirname "$FOUND")" "$LLAMA_SRC"
  fi
else
  echo "[错误] 当前架构 $ARCH 没有预置 macOS llama-server。请设置 PET_LLAMA_DIR 指向自包含的 macOS 版 llama-server 目录。"
  exit 1
fi
if [ ! -x "$LLAMA_SRC/llama-server" ]; then
  echo "[错误] 找不到可执行的 $LLAMA_SRC/llama-server。"
  exit 1
fi
echo "    llama-server: $LLAMA_SRC/llama-server"
"$LLAMA_SRC/llama-server" --version 2>&1 | head -n 3 || true

echo "[3/7] 整理内嵌模型与推理引擎..."
rm -rf "$STAGE"
mkdir -p "$STAGE/models/tts" "$STAGE/tools/llama"
cp -R "$ROOT/models/asr" "$STAGE/models/asr"
# 只带语音回复实际用到的 ZipVoice 模型、声码器与参考音色，避免把其它试音模型打进包。
cp -R "$ROOT/models/tts/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia" "$STAGE/models/tts/"
cp -R "$ROOT/models/tts/my_voice" "$STAGE/models/tts/my_voice"
cp "$ROOT/models/tts/vocos_24khz.onnx" "$STAGE/models/tts/"
# GitHub 仓库为避开单文件 100 MB 限制，会把三个超大文件分成 .part* 小块；
# 本地完整构建包里文件原样存在时直接使用，分块时先在 build_macos 下拼回再打进 app。
MODEL_STAGE="$BUILD/model_sources"
mkdir -p "$MODEL_STAGE"
materialize_model() {
  local rel="$1"
  local src="$ROOT/$rel"
  local out
  out="$MODEL_STAGE/$(basename "$rel")"
  if [ -f "$src" ]; then
    printf '%s\n' "$src"
    return 0
  fi
  cat "$src".part* > "$out"
  printf '%s\n' "$out"
}
QWEN_SRC="$(materialize_model models/qwen2.5-0.5b-instruct-q4_k_m.gguf)"
ASR_SRC="$(materialize_model models/asr/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/model.int8.onnx)"
TTS_DECODER_SRC="$(materialize_model models/tts/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia/decoder.int8.onnx)"
cp "$QWEN_SRC" "$STAGE/models/"
cp "$ASR_SRC" "$STAGE/models/asr/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/model.int8.onnx"
cp "$TTS_DECODER_SRC" "$STAGE/models/tts/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia/decoder.int8.onnx"
if [ "${PET_MACOS_WITH_7B:-0}" = "1" ]; then
  cp "$ROOT/models/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf" "$STAGE/models/"
  cp "$ROOT/models/qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf" "$STAGE/models/"
fi
find "$LLAMA_SRC" -maxdepth 1 \( -type f -o -type l \) \( -name "llama-server" -o -name "*.dylib" \) \
  -exec cp -a {} "$STAGE/tools/llama/" \;
chmod +x "$STAGE/tools/llama/llama-server"
if [ ! -e "$STAGE/tools/llama/libllama.1.dylib" ] && [ ! -e "$STAGE/tools/llama/libllama.dylib" ]; then
  echo "[错误] llama-server 目录缺少 libllama*.dylib，请确认 PET_LLAMA_DIR 是自包含发行包。"
  exit 1
fi

echo "[4/7] 生成 macOS 图标 .icns..."
ICONSET="$BUILD/AppIcon.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
ICON_SRC="$ROOT/assets/白狼透明底.png"
for spec in "16 icon_16x16.png" "32 icon_16x16@2x.png" "32 icon_32x32.png" "64 icon_32x32@2x.png" \
            "128 icon_128x128.png" "256 icon_128x128@2x.png" "256 icon_256x256.png" \
            "512 icon_256x256@2x.png" "512 icon_512x512.png" "1024 icon_512x512@2x.png"; do
  ICON_SIZE="${spec%% *}"
  ICON_NAME="${spec#* }"
  sips -z "$ICON_SIZE" "$ICON_SIZE" "$ICON_SRC" --out "$ICONSET/$ICON_NAME" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$BUILD/AppIcon.icns"

echo "[5/7] PyInstaller 生成 虚生桌宠.app（约 1~3 分钟）..."
rm -rf "$BUILD/pyinstaller_build" "$BUILD/pyinstaller_dist"
PET_MACOS_STAGE="$STAGE" PET_MACOS_ICON="$BUILD/AppIcon.icns" \
  python -m PyInstaller --noconfirm --clean \
  --workpath "$BUILD/pyinstaller_build" --distpath "$BUILD/pyinstaller_dist" \
  macos/DesktopPet_macOS.spec

if [ ! -d "$APP" ]; then
  echo "[错误] 打包后未找到 $APP"
  exit 1
fi
# PyInstaller 的 datas 复制不保证保留可执行位；推理引擎必须可执行后才能签名与拉起。
find "$APP" -type f -path "*/tools/llama/llama-server" -exec chmod +x {} \;

echo "[6/7] 签名与自检..."
if [ -n "${MACOS_SIGN_IDENTITY:-}" ]; then
  codesign --force --deep --options runtime --timestamp --sign "$MACOS_SIGN_IDENTITY" "$APP"
else
  echo "    未提供 MACOS_SIGN_IDENTITY，使用本机 ad-hoc 签名；首次打开需右键 → 打开。"
  codesign --force --deep --sign - "$APP"
fi
codesign --verify --deep --strict --verbose=2 "$APP"
# 无需显示器即可验证 .app 能启动 Qt、透明窗口与内置资源。
mkdir -p "$BUILD/smoke_data"
QT_QPA_PLATFORM=offscreen PET_DISABLE_ACTIVITY_PROBE=1 PET_DISABLE_GUIDE=1 \
  PET_DISABLE_LOCAL_MODEL=1 PET_DATA_DIR="$BUILD/smoke_data" \
  "$APP/Contents/MacOS/DesktopPet" --self-test

echo "[7/7] 生成 DMG..."
DMG_STAGE="$BUILD/dmg_stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE"
ditto "$APP" "$DMG_STAGE/虚生桌宠.app"
ln -s /Applications "$DMG_STAGE/Applications"
cp "$ROOT/使用说明.txt" "$DMG_STAGE/使用说明.txt"
cp "$ROOT/macOS版说明.txt" "$DMG_STAGE/macOS版说明.txt"
DMG="$OUT/虚生桌宠_v1.1_macOS_${ARCH}.dmg"
rm -f "$DMG" "$DMG.sha256"
hdiutil create -volname "虚生桌宠" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG"
hdiutil verify "$DMG"
(cd "$OUT" && shasum -a 256 "$(basename "$DMG")" > "$(basename "$DMG").sha256")
echo
echo "构建完成：$DMG"
echo "SHA-256：$(shasum -a 256 "$DMG" | awk '{print $1}')"
echo "这是 ad-hoc 签名、未苹果公证的安装包；朋友首次打开请右键 → 打开。"
