#!/bin/bash
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
# 在 Finder 双击即可在 Mac 上构建 DMG；等价于在项目根目录执行 bash macos/build_macos.sh。
cd "$(dirname "$0")/.." || exit 1
if bash macos/build_macos.sh; then
  echo
  echo "构建成功，DMG 在 dist_macos 文件夹里。"
else
  echo
  echo "构建没有成功，请把上面的报错发给维护者。"
fi
printf "按回车键关闭这个窗口..."
read -r _
