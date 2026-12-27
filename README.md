# 虚生桌宠

> **独有归属标记**：2xY · 王＆李 · yanwu_5751@qq.com · `XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39`
> 该标记同步写入全部自研源文件头、程序「关于」窗口与安装包发布者信息；它是归属水印，不是许可校验或加密。

> 通用灵宠 · 本地离线 · 陪伴养成 · 透明 PNG 立绘

「虚生桌宠」不再把形象写死为猫：猫只是初始模板，名称、图标、货币（灵石）、道具、动作和数据结构都为未来多种灵宠形态留好扩展位。本版为 v3 综合改造版，**不联网、不接支付、core 不 import 任何 GUI 库**；语音识别是唯一的外部依赖 `sherpa-onnx`（可选，缺失时自动降级为纯文字）。

## 应急修复：安装后聊天只停在「……」（2026-12-27 午间）

- **现象**：朋友的新安装版能打开面板、输入的消息也显示成右侧蓝色气泡，但头顶一直是「……」，聊天区没有宠物回复；重启后依旧。截图与已装程序的日志把范围收敛到本地模型首轮启动，而不是安装漏模型、存档或聊天面板刷新。
- **阻塞点**：安装版只带 0.5B 模型，旧逻辑却默认先探测 Vulkan 并尝试 `-ngl 99`。开发机（RTX 4060）纯 GPU 冷启动实测也要约 11.5 秒，比纯 CPU 的约 3.2 秒更慢；换到显卡驱动较慢/不兼容的机器，首条消息会长时间停在进行中占位，后续消息还会在同一线程池（`maxThreadCount=1`）里排队。这个等待期间没有规则兜底，最长卡在 `ensure_started(timeout=120)`，所以看起来像“宕机”。
- **修复**：`ui/llm_client.py` 对小于 2GB 的模型默认纯 CPU（不探测 Vulkan），7B 仍可选 GPU，支持 `PET_LLM_BACKEND=cpu|gpu` 强制覆盖；`chat()` 的启动等待从 120 秒收紧到最多 15 秒，线程数按 CPU 核数取 2–8。
- **不再让用户干等**：`ui/main.py` 在界面就绪后后台预热，预热期间 `_try_local_model` / `_request_click_line` 不发起模型请求，聊天和点击直接走内置规则即时回复；预热完成信号回主线程后才启用本地模型。预热失败时保持规则对话可用，面板底部显示状态并提示可关闭再打开重试。
- **可诊断**：新增 `logs/app.log`（JSON 行，只记模型名、后端、预热耗时/错误、请求与回复的耗时和字数，不记用户或宠物原话），与原有 `logs/llama-server.log` 一起用于排障。
- **实测与测试**：真实安装版模型在开发机冷启动 3.2 秒；预热中点发送 0.02 秒内由规则回复，预热完成后下一条约 1.6 秒由本地模型回复。新增 `tests/test_llm_startup_fallback.py` 6 项，覆盖小模型走 CPU、显式 GPU/CPU 覆盖、启动等待上限、预热期间规则秒回、失败兜底与状态提示。

## macOS 适配（2026-12-27 晚，待 Mac 实机构建验证）

- **目标**：Apple Silicon / macOS 14+。当前这台 Windows 不能交叉编译 `.app/.dmg`，本次交付的是 macOS 适配源码 + 一键 DMG 构建脚本 + GitHub Actions 云构建工作流；最终 DMG 需在 Mac 上运行 `bash macos/build_macos.sh` 生成，详见 `macOS适配与构建说明.md`。
- **适配内容**：`core/paths.py` 把 macOS 打包态存档/日志改写到 `~/Library/Application Support/虚生桌宠`，并从 `.app` 内嵌资源找模型/引擎；`ui/llm_client.py` 支持无后缀 macOS `llama-server`、Metal `-ngl 99/-ub 512` 与 CPU `-ngl 0`；`ui/pet_window.py` 给 macOS 桌宠窗口设置 `WA_MacAlwaysShowToolWindow`；`.app` 的 Info.plist 添加 macOS 14 最低版本与麦克风用途说明。
- **保留的降级**：Windows 专用的全局 F8 热键、全局键鼠同步、输入活动探测和跨应用趴栏在 macOS 自动关闭；聊天、立绘、控制面板、本地模型与语音按钮保留。7B 默认不打包，可用 `PET_MACOS_WITH_7B=1` 另构。
- **测试**：新增 `tests/test_macos_port.py` 覆盖 macOS 路径/命令与 Windows 旧路径不回归；真实 Mac 构建/运行需在 Apple Silicon 上继续验收。

## 亲密度与健康规则定稿（2026-12-26）

- **复活币 5 个**：`INITIAL_REVIVE_COINS` 从 3 改为 5，正好用满 100→80→60→40→20→0 的上限序列，第 5 次唤醒后进入坟墓。总量固定、用完不补，`core/revive_coin.py` 的「待定」标记收口为 `FREE_COIN_RULES_PENDING = False`，领取接口保留但恒返回 False；商店对应条目改标「不会补货」，点进去提示“复活币就 5 个”。
- **健康没满就回**：`LifeSystem.settle()` 的恢复分支删掉 `revive_count > 0`，只要 `0 < health < health_max` 每满 3600 秒 +1（暖棉窝的 `recovery_multiplier` 照旧生效），不再要求必须先复活过。
- **熬夜扣健康**：新增 `last_late_night_day` 存档字段（保留在同一 `life` 段，旧存档 normalize 时补 0）。健康状态下 `0:00~5:59` 结算时，当天首次扣 1 点，`LATE_NIGHT_FLOOR = 20` 兜底；扣血放在本小时恢复之后，避免被同一轮恢复抵消。dying 状态本来每天掉 1，不叠加。
- **规则图鉴 15 条**：`life_revive`、`life_recover_hourly`、`revive_coin_free` 文案按新规则重写，新增 `life_late_night`（页签标题随之变成 x/15）。`life_revive` 只在复活过或上限被削过时解锁，`life_recover_hourly` 在 healthy 且健康不满时解锁，`life_late_night` 在发生过熬夜扣血后解锁。
- **测试**：新增 `tests/test_life.py::LateNightTests` 4 项（每天一次、白天不扣、20 点下限、dying 不叠加），同步各测试的期望值，全量 **558 项**离线测试通过。

## 语音输入与语音操控（2026-12-26）

- **两个入口**：控制面板「对话」页输入框右侧「🎙 按住说话」，以及全局热键 **F8**（可在 `settings.json` 的 `voice.hotkey` 改，F1–F12）；都是“按住录音、松开识别”。热键复用已有 `ui/keymouse_listener.py` 的 `WH_KEYBOARD_LL` 全局钩子，命中热键时吞掉按键、不驱动打字帧；键鼠同步关闭时不会因为热键而转发其它按键。
- **离线识别**：`ui/voice_input.py` 用 sherpa-onnx + SenseVoice（`models/asr/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/`，只保留 int8 模型 228MB 与 `tokens.txt`）。录音走 PySide6 自带 QtMultimedia（`QAudioSource` + `QBuffer`），优先协商 16kHz/单声道/Int16，不支持时取设备首选格式再纯 Python 线性重采样；单句上限 15 秒、短于 0.35 秒丢弃。模型懒加载一次约 1.2 秒，之后单句识别 0.1–0.4 秒。录音只在内存里，不落盘、不联网。
- **语义与动作**：`ui/voice_command.py` 是纯逻辑解析（不含 Qt）：`move` 九个绝对方位（左上/右上/左下/右下/上/下/左/右/中间）、`move_rel` 相对挪动（“往左一点”，每步 140px）、`come`（过来/回来/回原位 → 屏幕底部居中）、`stop`（别动/站住 → 原地 90 秒、不推进自主状态机）、`mode`（待机/巡逻/自动 → 切长期行为模式），其余一律按 `talk` 走原对话链路。字段优先级：带方位词的句子仍按移动处理（“去左边待着”不会被模式词吃掉），疑问句保护：含“为什么/怎么/什么/是不是”且不含“去/到/移/飞/跑/跳”的句子不当作指令。`resolve_anchor()` 负责窗口坐标换算与多屏夹取。
- **行为模式**：`ui/autonomy.py` 增加 `MODE_AUTO / MODE_IDLE / MODE_PATROL`，只替换状态权重表——待机模式权重仅 `idle/sit/sleep/groom`（不漫游、不自主打字），巡逻模式以 `roam` 为主（80）、不带 `sleep/type`；`_enter_state` 加模式守卫，拖拽松手、语音移动等路径也无法把宠物带进被排除的状态。`set_mode()` 切换时若当前状态不合法立即回 idle。面板「外观显示 → 互动偏好」的下拉与语音指令共用 `main._set_behavior_mode()`，写入 `settings.json` 的 `behavior.mode` 并在启动时恢复。
- **执行**：移动用 `QVariantAnimation`（520ms、OutCubic）平滑飞过去，期间播 `fly_r / fly_l` 帧并跳过自主位移；`talk` 走 `EVENT_PANEL_TALK` 并补进对话气泡。识别在线程池里跑（`_VoiceWorker`），结果用带令牌的 `_VoiceResultBus` 回主线程，过期结果直接丢弃，避免连按两次时旧结果乱动。
- **缩放指令**：`ui/voice_command.py` 的 `zoom` 动作支持“放大一点 / 变大一点 / 缩小一点 / 变小一点 / 恢复默认大小 / 放到最大 / 缩到最小”等说法；`ui/main.py` 的 `_perform_zoom_command` 驱动 `PetWindow.set_pet_size(..., animate=True)`。上和下各约 20%，默认 200、范围 80–600；到边界会说“已经最大/最小了”。语音与文字输入框都生效，文字指令会作为一条对话回复记入记录；尺寸沿用现有 `settings.json.window` 持久化。
- **降级**：没有麦克风、没有模型或 `sherpa_onnx` 未安装时，语音按钮置灰并提示“语音不可用”，文字输入与其它功能完全不受影响。
- **打包**：`DesktopPet.spec` / `打包成exe.bat` 会带上 `sherpa_onnx` 与其 native dll，但**不把模型塞进 exe**；脚本使用 PyInstaller **onedir**（onefile 在含中文的路径下自解包会失败），把 exe 与 `_internal` 摊平到 `dist` 根目录，再把 `models/asr`、`models/tts` 所需的 ZipVoice + vocos + my_voice、`models/*.gguf` 与 `tools/llama` 复制到 `dist` 对应位置。分发时要连同 `dist\DesktopPet.exe`、`dist\_internal`、`dist\models`、`dist\tools` 一起带走。
- **测试**：新增 `tests/test_voice_command.py`、`tests/test_voice_input.py`、`tests/test_voice_e2e.py`（端到端用 offscreen 真跑移动/相对位移/停止暂停/聊天/过期令牌）、`tests/test_behavior_mode.py`（模式权重、状态守卫、语音与面板双入口），全量 **558 项**离线测试通过。

## 语音回复：离线克隆参考音色（2026-12-26）

- **入口**：控制面板「对话」页底部「🗣 语音回复：关/开」可勾选按钮 + 右侧音色下拉（当前一套「序列1-阳子」；旧名「我的声音」的存档读取时自动迁移）。开关与音色写进 `settings.json` 的 `voice.reply` / `voice.profile`，启动时恢复；面板复选框契约仍是 2 个（此处用可勾选按钮，不新增 QCheckBox）。
- **说话热键与玩法引导（2026-12-26 深夜）**：对话页「🎙 按住说话（F8）」按钮直接显示当前语音热键（跟随 `voice.hotkey`）；新增 `ui/guide_dialog.py`，首次正常启动自动展示一次「玩法引导」，汇总陪玩/说话/指令/换装/自主动作/键鼠同步，关闭后可从对话页右上角「玩法引导」按钮、右键菜单或托盘菜单重开。是否已读保存在 `settings.json.guide.seen`，离屏自动化默认不弹。
- **聊天记录直接清空（2026-12-27 凌晨）**：对话页右上角新增「清空聊天记录」按钮，确认后发送 `EVENT_PANEL_CLEAR_CHAT`：清空 `dialogue.messages`、`records.speech`（完整档案→说过的话）、`response` 的上一轮上下文与内存 `ChatBrain`，同时取消在途本地模型回复、正在合成/播放的语音和当前气泡。亲密度、规则、灵石、道具、外观、健康、心情与轨迹保持不变，清空结果立即落盘；空记录时按钮自动置灰。
- **按条选择删除（2026-12-27）**：保留原来的一键「清空聊天记录」。新增独立的「选择删除」模式：每条气泡靠气泡一侧出现勾选按钮，可选中一条或多条；「删除所选（N）」确认后只发送 `EVENT_PANEL_DELETE_CHAT_MESSAGES {indices}`，删除选中下标对应的 `dialogue.messages` 与匹配的 `records.speech`，清掉短时上下文并在途旧回复作废。其余聊天保留，亲密度、规则、灵石、道具、外观等不变；有新消息刷新时自动退出选择模式避免错删。
- **合成**：`ui/voice_output.py` 用 sherpa-onnx + ZipVoice 零样本克隆（`models/tts/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia` + 必须显式传入的声码器 `models/tts/vocos_24khz.onnx`）。参考音色是随包参考录音片段 `models/tts/my_voice/reference.wav`（16k/单声道/16bit，7.5 秒）与逐字对应的 `reference.txt`。参数定稿 `guidance_scale=2.5`、`t_shift=0.5`、`num_steps=4`、CPU 4 线程，输出 24kHz，实时率约 1.0~1.3（1 秒语音合成约 1~1.5 秒；长句 3~4 秒）。
- **后处理链（顺序固定）**：裁尾静音（**开头一律不裁**，否则会削掉「好」这类弱起清音）→ 谱减去噪（过减 1.2 / floor 0.12）→ 静音门（**只清低于语音峰值 1.2% 的真静音，60ms 平滑**）→ 7kHz 低通 → 2.4:1 软压缩（阈值 -26 dB）→ **按有声段 RMS 统一响度到 -16.5 dBFS**（不是按峰值），峰值留 1.6 dB 余量 → 末尾补 40ms 纯静音。句间响度差 0 dB、句内起伏 3~9 dB，解决“一会高一会低”。
- **句首杂音的修正（2026-12-26 晚）**：旧静音门用「噪声 6 倍阈值 + 97 点平滑」，而 97 个 6.7ms 帧≈650ms，等于把每个句首的清辅音起音（“好”的 h、“去”的 q、“是”的 sh）先压掉约 30dB、再用 100~650ms 慢慢放开，听起来就是「说话前先有一段沙沙声」。现在阈值改为语音峰值的 1.2%、平滑窗 9 帧（60ms），起音完整保留；同时末尾补 40ms 静音，让播放设备在静音里完成启动，避免开口前一声设备切换的“噗”。同一句做 ASR 反查，“好呀”从被压成“吵呀”恢复为正确。
- **播放层：常驻 QAudioSink（2026-12-26 深夜）**。原先用 QMediaPlayer，它每念一句都要 `setSource` + `play` 重开一条音频流，Windows 上流启动的瞬态就变成「每句开口前一声闷响」——后处理再干净也去不掉，因为那不是音频内容的问题。现在 `VoicePlayer` 改成一条 `QAudioSink`（push 模式）**常驻**：开语音回复（或程序启动时已开着）就静音建流、音量 0 里先灌 200ms 热身静音，之后所有句子都写同一条流，并用每 100ms 的静音保活让设备不进入休眠；每句前面垫 80ms 静音、音量 70ms 渐入。写入按 `bytesFree()` 分批（`_pump`），长句不会卡主线程；`stop()` 只 `reset` 缓冲、保留流本身。采样率不一致时做线性重采样，不再为了一句话重开流。
- **播放与调度**：合成在线程池（`_TtsWorker`）里跑，结果经带令牌的 `_TtsResultBus` 回主线程交给 `VoicePlayer`。新的一句会作废并掐掉还没念完的旧一句。
- **只念对话**：`dispatch_input(EVENT_PANEL_TALK)` 与语音指令回应会打 `_speak_pending` 标记，`_on_frame` 检测到气泡文字变化才念；打字提示、回来欢迎、点击台词这类系统气泡不念。本地模型思考时的“……”占位也不送 TTS，且不提前消费本轮语音标记，等正式回复出现才念。录音期间不出声（防串音）。
- **降级**：缺模型/声码器/参考音色或未装 numpy 时，`available` 为 False，面板开关置灰并说明原因，气泡与语音输入不受影响。
- **测试**：`tests/test_voice_output.py` 16 项（模型定位、后处理峰值/裁尾/极小输入安全、播放器可用性与安全关闭、面板开关与音色回填、端到端“开着才念、同一气泡不重复念、系统气泡/思考占位不念”，并检查 `voice.reply` 落盘重读后仍在）。
- **设置与进程修复（2026-12-26 晚）**：`core.storage.normalize_settings` 现在保留设备本地的 `chat.local_model` 与 `voice.reply/profile/hotkey`；`ui.llm_client` 会在启动超时或旧子进程不健康时先收掉旧进程，并用 Windows Job Object（KILL_ON_JOB_CLOSE）+ atexit 兜底，主程序被强杀也不会留下常驻 `llama-server`。
- **待机/表情朝向修正（2026-12-26 晚）**：待机、害羞等情绪帧和小动作原画默认朝左。朝向镜像只在窗口中心落在屏幕**左** 1/3 时做（翻成朝右、脸朝屏幕内）；中间和右 1/3 保持原画。键盘帧继续使用自带朝左/朝右变体、飞行帧按行进方向，不参与整图镜像。修复了此前条件写反、待机/害羞帧在左右两侧都朝屏幕外的问题。
- **打字朝向变体透明修复（2026-12-26 晚）**：`_l/_r` 的 16 张键鼠帧原来是直接按亮度阈值把接近白的像素清成透明，导致白发、白外套等整片半透明，只有居中时才正常。已从原图重新做 GrabCut 前景分割、补全内部 alpha 并去除地面灰线，替换两形态的 `type_rest/type_r/type_l/mouse` 朝向变体；基础帧未动。新增 `TypingFacingAlphaTests` 检查变体平均 alpha 覆盖不得明显低于对应基础帧，当前全量 **587 项**通过。

## 最新改造（2026-12-25）：对话质量与键鼠四帧

- **对话**：新增 `ask_doing`（询问在做什么）、`identity_capability`（身份/能力/自我意识）、`taunt`（嘲讽/质疑）三类意图；增加否定词局部判定（“不想你”“你不笨”不再误命中）；兜底区分“有上一轮/无上一轮”，删除“刚才的话题”占位复述；每语气组最多保留 1 个问句尾词并降低其抽样权重，`ask_back` 兜底权重下调，连续两次兜底不重复类别；称呼池加入空称呼、降低甜蜜称呼并只在最高亲密度层保留；命中嘲讽/质疑或明显负面输入时强制走 `storm` / `uneasy` 语气并禁用甜蜜称呼，用户恢复友好后自动恢复正常语气映射。高频直答意图用空称呼/空发语词/纯陈述短句。
- **人形态键鼠四帧**：旧 `typing_01~03` 全身抖动循环替换为 `type_rest / type_r / type_l / mouse` 四张 1024×1024 透明帧（同一蒙版，除手部键盘区外逐像素一致；键盘朝向角色本人——长空格键在靠近腹部的上侧后缘、功能键行在靠近膝盖的下侧前缘，不镜像/翻转）。无活动静止；击键按主键区左右半区分派抬手帧（左右半区各对应画面一手，无键位信息/隐私模式按拍交替）；抬手以 0.32s 为一拍（`TYPING_TAP_HOLD_SECONDS=0.32`）：每拍至少停留 0.32s 才换手，拍内再快的连打也只把「换另一只手」的请求排队到节拍边界，因此最多约 3 次/秒，停手后回静止；鼠标移动切 `mouse` 待命帧，约 0.6s 无活动回静止；鼠标左键按下/松开只保持 `mouse` 待命帧，不做压暗、下沉或闪烁（点击时不忽闪）；键鼠同时活动时 `mouse` 优先。事件状态机在 `ui/sprite_animator.py::TypingMotion`，由 `ui/main.py` 接真实事件，不新增存档字段、不改 core 固定接口与监听钩子。
- **内存**：`SpriteStore` 支持按实际显示尺寸（逻辑像素×设备像素比）用 `QImageReader` 直接缩尺寸解码，默认 LRU 上限 8 帧；切换形态释放其它形态缓存；窗口缩放按新尺寸换档。
- **测试**：当前 **568 项**离线测试全部通过（新增/更新见 `tests/test_response_engine.py`、`tests/test_sprite_animator.py`、`tests/test_sprite_assets.py`、`tests/test_typing_ui.py`、`tests/test_interface.py`、`tests/test_ui.py`）。

## 自主行为改造（2026-12-25）

- 新增 `ui/autonomy.py` 纯逻辑自主状态机（不碰 QPixmap、不移动窗口）：`idle / roam / sit / sleep / groom / type`，每帧输出显示 key 与整数位移；窗口移动仍经 `PetWindow.move_by` 夹取。
- 时长随机：idle 6–15s、sit 10–25s、sleep 白天 20–60s / 夜间 60–180s、groom 3–8s、type 8–20s；roam 目标点与当前位置保持距离、恒速 40–60px/s，按距离折算 3–12s；type 仅人形态与 Q版、白狼永不进入。
- 权重：白天 roam35/sit25/groom20/sleep10/type10；夜晚 sleep60/sit20/idle10/roam5/groom5；最近 3 个状态乘 0.2（不禁用）；每次切换重新随机时长。
- 走路：三形态各新增 `walk_01 / walk_02`（1024 透明 PNG）；`Autonomy` 按每步距离/速度切换两帧，`SpriteAnimator.FORM_CLIPS` 也接入 `walk` clip。Q版新增 `type_rest / type_r / type_l` 三帧，支持自主打字；白狼无任何键盘（代码键盘也不再叠加）。
- `PetView` 新增 150ms cross-fade（新帧作为不透明底层先画，旧帧在上层 1→0 渐隐，QPainter.setOpacity；不整体透底、不忽闪），只多持有一张上一帧，结束后释放；拖拽用 `animate=False` 立即切换。动作节奏已放缓：type 0.28s/帧，walk 帧约 0.30–0.45s/次（随速度），groom 1.8–3.2s/次，idle/sit 小动作间隔与停留加长，保证每次 150ms 溶解完成后再切下一帧。
- 打断：点击/双击/对话/拖拽立即 `Autonomy.interrupt()` 回 idle；点击反应仍由 `BehaviorBrain.decide_reaction` 选 clip、播完回 idle；拖拽固定 `jump_02` 并在结束位置同步继续自主行为；生命状态 grave/fakedead/dying 优先于自主状态。
- **键鼠同步模式**：开启“开启键鼠同步”且显示键盘时（人形态/Q版），暂停自主行为并由真实键盘/鼠标事件驱动 `TypingMotion`：按下 A/Q/W 等左半区键→`type_r`，L/P/Enter 等右半区键→`type_l`，每次击键抬手至少约 80ms，鼠标移动→`mouse` 待命帧（停止约 0.6s 后回 `type_rest`），隐私模式按击键次数左右交替；关闭同步后恢复自主行为，`type` 只作为低概率自主状态。白狼没有 type、不显示任何键盘，即使开启同步也只走自主行为；白狼所有素材只用 `assets/生物形态` 下已有素材（groom 用 `lick` + `front` 替代素材库中不存在的 stretch）。

## 本版亮点

- **正式改名与统一图标**：窗口标题、托盘提示、面板标题全部使用「虚生桌宠」；`ui/icon_factory.py` 从 `assets/白狼透明底.png`（1536×1536、带 alpha 透明通道的彩绘白狼）加载图标；由于源图白狼本体只占画幅约 75%×78%、透明留白过多，缩放前先按 alpha 包围盒（阈值 `ICON_ALPHA_THRESHOLD=8`）求主体轮廓，以包围盒中心裁出正方形窗口并让本体最长边占画幅的 `ICON_CONTENT_FILL_RATIO=0.95`（四周仍留透明呼吸位，不裁到内容），再按 `ICON_SIZES=(16,32,48,64,128,256)` 用 `Qt.SmoothTransformation` 平滑缩放生成各尺寸 QPixmap 并保留透明通道，不再用 QPainter 绘制；图标外框仍为原尺寸，白狼可见本体线性放大约 20%，标题栏/任务栏/托盘里更清晰醒目。资源路径由 `resolve_icon_asset_path()` 解析：存在 `sys._MEIPASS` 时优先取 `<MEIPASS>/assets/白狼透明底.png`，开发态取项目根目录 `assets/白狼透明底.png`；图片缺失/损坏时打印告警并回退到纯色（`#B9C0C8`）QIcon，不抛异常。应用、窗口、面板、托盘共用同一份 `make_app_icon()`；六尺寸预览在 `preview_v3/icon_v3_{16,32,48,64,128,256}.png`，总览见 `preview_v3/icon_v3_preview.png`。
- **角色改画透明 PNG（第一阶段静态 + 第二阶段动作）**：新增 `ui/sprite_assets.py`，形态表 `FORM_SPECS` 集中定义 `wolf → 生物形态 / human → 人形态 / chibi → Q版`（默认 `DEFAULT_FORM = "chibi"`，`PetApp._sprite_form` 为当前形态变量）；`resource_path()` 兼容开发态项目根、PyInstaller `sys._MEIPASS` 与 exe 目录；`SpriteStore` 以 `(form, key)` 缓存 `QPixmap`，`get()` 缺失返回 `None`，`get_or_fallback()` 回退同形态 `normal`（仍缺失返回 `None`，绝不抛异常），全局单例 `get_sprite_store()`。`ui/main.py::_resolve_sprite_key(frame, state)` 按 **生命状态**（grave→normal / fakedead→sleep / dying→sad，healthy 继续）→ **互动模式**（quiet→lie，look/approach/company 落情绪）→ **情绪**（10 核心直用；14 复合按表回退）解析 key。`PetView` 新增 `set_sprite(pixmap)`，`paintEvent` 开 `SmoothPixmapTransform` + `Antialiasing` 按控件大小等比缩放居中画 `QPixmap`（保留透明背景，空 pixmap 不绘制）；`set_scene` 保留但不再驱动角色，旧 `paint_scene` 暂留未调用；主窗口与面板头像都改画同一份立绘。第二阶段新增 `ui/sprite_animator.py`：内部 `QTimer` 以 **130ms/帧** 播放 `jump/wag/shake/yawn` 多帧循环与随机 idle 小动作（白狼含 wag/shake，人形态/Q版用各自素材），只在 healthy + idle 模式 + 情绪 normal 时触发，非 normal 状态立即打断，切帧只换 pixmap、不改窗口尺寸/位置，底边中心保持一致。
- **新布局**：左侧窄状态列 = 宠物档案 / 亲密度 / 健康（亲密度与健康是两张独立卡片）；右侧 `QTabWidget` 固定四页：对话 / 道具商店 / 饲养规则 / 外观显示。宠物档案卡纵向伸展并吸收左列剩余高度（头像/名字/心情/按钮整组在卡内垂直居中），亲密度、健康两张卡随之下移，健康卡底边与右侧页签面板底边在任意窗口高度下严格对齐；四个页签整体右移 16px（等于面板圆角半径），选中页签左下角与面板直边无缝贴合。预览见 `preview_v3/panel_left_aligned.png` 与 `preview_v3/tab_bar_fixed.png`。
- **信息披露收紧**：未触发前不出现任何复活相关字样/按钮；亲密度只显示固定一句「多和你的伙伴互动可以让它更喜欢你哦」，健康只显示「好好照顾它，健康会慢慢恢复的」。
- **聊天式对话**：可滚动多轮气泡（用户靠右、伙伴靠左）、多行输入框、Enter 发送 / Ctrl+Enter 换行；对话历史、用户原话与伙伴回复全部本地持久化。
- **数据驱动响应引擎**：纯离线、零大模型。12 类意图（含未命中兜底）、24 情绪 × 意图模板矩阵、发语词/称呼/核心内容/语气尾词槽位组合、时间段/上一轮内容/互动次数变量、最近 40 条去重队列、追问承接、个体语气权重、亲密度放松度与四类分层兜底。`EmotionEngine.on_text` 已替换固定/随机话术，保留原有情绪状态机与 24 情绪。
- **原创键鼠同步联动**：`ui/keymouse_listener.py` 仅用 Python 标准库 `ctypes` 调用 Win32 `WH_KEYBOARD_LL` / `WH_MOUSE_LL`，原创实现，未使用 Clack-Clack 或任何第三方键鼠库的源码、美术、音频。键盘触发点头弹跳，并在每个键帽表面常驻显示键名标签（scene `text` 图元，不走头顶气泡），鼠标移动切换人形态鼠标待命帧（立绘不再跟随光标位移）；有总开关与隐私模式。按键名/坐标只存在内存，用于实时动画，不保存、不上传，不读取剪贴板或输入法。完整肢体动作只预留事件接口（`core/keymouse.py` 的 `make_reserved_motion_event`，`implemented=False`）。
- **纯代码参数化键盘（常驻键帽标签·长标签窄键自动缩字）**：`core/keyboard_layout.py` 提供 5 行 61 键主键区 + 空格的结构化布局，`core/appearance.py` 用圆角矩形点列生成独立键盘道具（暖米色底板、圆角键帽），位于头部下方且全部在 200×200 基准画布内；随窗口缩放，零图片素材。非隐私且键盘显示时，每个键帽表面常驻输出一个 scene `text` 图元：文本=键帽 label、深棕 `#5A4532`、非粗体、alpha=1.0、以键帽矩形中心居中；字号由纯函数 `_key_label_font_size(key)` 按高度约束 `height×0.53` 与宽度约束 `width×0.72/len(label)` 取小并设下限 2.0。宽度估算 `_label_em_width(label)` 把**每个字符统一按 1.0em** 计（em 总宽 = len(label)，不再区分中英文，与离线 QFontMetrics 等宽兜底口径一致），修复了旧版把英文按 0.58em 低估导致 Esc/Ctrl 等长标签在窄键帽上溢出的问题。所有单字符键（字母/数字/单标点）由高度约束主导，`font_size` 恒为 `6.7×0.53≈3.551`（约占键帽高度 53%），保持已确认“正好”的观感不变；长标签窄键自动缩字：Esc≈2.47、Ctrl(1.25键)≈2.38、Ctrl(1.5键)≈2.90、Caps≈3.42、Win/Alt≈3.17，Tab/Shift/菜单/退格/回车/空格仍为 3.55。`ui/pet_view.py` 在设备像素坐标中按 `round(font_size×渲染缩放)` 绘制文字（不再被 QPainter 世界变换二次放大），所以等比放大只改变物理像素、字在键帽内的宽度占比恒定：实测每个标签 advance ≤ 键帽宽×0.80、相邻文字半宽之和 ≤ 两键帽中心间距，任意放大倍数下不重叠、不越出键帽。真实按键按下时对应键帽高亮暖橙并下沉、松开立即回弹，常驻键名仍保持深色可读并随键帽移动；不再使用浮动键名（`key_echo_shape` 纯函数与 keymouse 回显状态作为后续能力保留，但 `build_scene` 不输出）。隐私模式下键帽空白、不输出任何 `text` 图元，不映射具体键位，只做整体金橙反馈；键盘隐藏时也无 `text`。`外观显示 → 键鼠同步联动` 的「显示/隐藏键盘」开关默认跟随键鼠同步总开关，设备本地的显示状态保存到 `settings.json` 的可选 `keyboard.visible`，不影响 `pet_save.json` 的 `keymouse` 两字段结构与旧存档兼容。键盘是独立场景道具，仍不实现身体/四肢/伸爪动作。
- **scene 文字图元协议**：`shapes` 新增 `{"type":"text","text","x","y","font_size","color","bold","alpha","align":"center"}` 九字段文字图元，旧 `paint_scene` 用 QPainter/QFont 在共享基准画布变换内居中绘制并缩放字号、按 alpha 渐隐；无 `type` 的多边形仍按 polygon 处理，五个固定接口与 `pet_update` 六字段不变。透明 PNG 立绘改造后 `PetView` 只绘制 PNG 立绘，`scene` 点列不再用于角色/键鼠显示；这些 core 场景数据与对应单元测试仍保留。
- **灵石商店**：通用免费货币「灵石」，通过每日首次活跃、连续签到/连签里程碑、有效对话与互动累计、首次解锁规则获得，无充值/支付。货架只剩外观装扮的 5 件 **Q版专用**装饰（樱粉蝴蝶结、雏菊花饰、碎星小皇冠、月晕光环、星屑伴饰）；商品卡与外观看板都会标注「Q版专用」，人形态不显示但装备值保留。数据表在 `core/items.py`，价格可覆盖（`PRICE_OVERRIDES` 或 `ShopSystem(price_overrides=...)`）。买下后可随时「装备」或「卸下」：卸下不消耗所有权、不扣灵石，之后还可以再次装备。余额不足会提示且不成交，购买与佩戴状态持久化。
- **饲养规则图鉴**：页签标题实时显示「饲养规则（已解锁 x/15）」；未解锁只显示灰色「？？？」；首次触发永久解锁并出现轻提示与新规则高亮。复活/假死/坟墓等规则默认隐藏。
- **存档升级 v3**：`save_version = 3`，新增 `economy` / `inventory` / `purchases` / `dialogue` / `response` / `keymouse` 等段；v1/v2 旧存档读取时自动迁移，补齐默认值，旧进度不丢。仍保留临时文件 → fsync → os.replace 原子写与脏数据容错。
- **完整档案弹窗**：点击「完整档案」查看心情记录、说过的话、行动轨迹；轨迹默认只显示最近 3 条，可点「……」展开/收起，每条为时间 + 坐标；三类记录各自最多 50 条（core 落盘与弹窗双重截断）。

## 固定接口（保持不变）

```python
pet_init(screen_width=..., screen_height=...) -> dict
pet_update(delta_time) -> dict
pet_input(event_type, param) -> None
pet_set_skin(skin_name) -> bool
pet_get_skin_list() -> list[str]
```

`pet_update` 返回字段严格只有六个：

```python
{
    "image_path": "", "offset_x": 0, "offset_y": 0,
    "show_bubble": False, "bubble_text": "", "emotion": "normal",
}
```

`image_path` 仍固定为 `""`（UI 依据状态 key 从 `assets/` 读取透明 PNG 立绘）；场景点列仍由扩展只读接口 `pet_get_scene()` 提供，但不再驱动 `PetView` 角色显示。事件、只读状态字段详见 [docs/接口约定.md](docs/接口约定.md)，v3 改造清单见 [docs/v3改造说明.md](docs/v3改造说明.md)。

## 目录结构

```text
run.py                     启动入口（python run.py）
main.py                    兼容入口
requirements.txt           仅 PySide6（无新增第三方依赖）
core/                      纯 Python 标准库核心，不 import GUI / 网络库
  pet_interface.py         5 个固定接口 + 只读/生命周期扩展，总装各子系统
  storage.py               v3 存档、旧版迁移、脏数据容错、原子写
  response_data.py         意图词典、24 情绪模板矩阵、槽位/兜底语料（结构化数据）
  response_engine.py       离线响应引擎：意图、模板组合、上下文、去重、分层兜底
  dialogue.py              对话消息历史（user/pet，最多 200 条）
  keymouse.py              键鼠联动核心状态机（弹跳/视线/键帽回显/隐私/总开关/预留动作）
  keyboard_layout.py       纯代码参数化键盘布局（5 行 61 键，含空格）与键名映射
  items.py                 道具数据表、分类、经济规则、价格覆盖
  shop.py                  灵石经济、购买/库存/使用/装备与效果
  appearance.py            纯代码通用灵物几何、皮肤/头饰/配饰/视线/弹跳
  emotion.py               24 情绪状态机（on_text 已接入响应引擎）
  intimacy.py / life.py / rules.py / records.py / ... 原有养成逻辑
  geometry.py              点列几何原语
assets/                    图标 + 角色透明 PNG 立绘（共 75 张 PNG）
  白狼透明底.png           1536×1536 带 alpha 的白狼图标源图
  Q版/ 人形态/ 生物形态/   三形态立绘：各形态 <前缀>_<key>.png（10 核心情绪 + 姿态 + idle）
ui/                        界面外壳：只显示、转发与本机输入适配
  icon_factory.py          加载 assets/白狼透明底.png 的多尺寸应用图标（SmoothTransformation、兼容 _MEIPASS、缺失回退）
  sprite_assets.py         三形态表、resource_path、SpriteStore(QPixmap 缓存 / normal 回退) 与全局单例
  sprite_animator.py       内部 130ms 计时器：jump/wag/shake/yawn 多帧循环 + 随机 idle（只输出 key）
  pet_view.py              PetView.set_sprite 等比居中绘制透明 PNG（旧 paint_scene 暂留未调用）
  control_panel.py         左状态列 + 四标签页主面板
  profile_dialog.py        完整档案弹窗
  keymouse_listener.py     原创 Win32 低级键鼠钩子（可注入后端测试）
  main.py                  应用装配、标题/图标、监听开关与设置
  tray.py / pet_window.py / pet_view.py / bubble.py / ...
docs/                      接口约定、v3 改造说明、历史设计文档
tests/                     离线 unittest（不污染根目录存档）
```

## 运行

界面预览（Windows 字体环境下的离屏渲染，位于 `preview_v3/`）：

- 对话页：![对话页](preview_v3/ui_v3_font_chat.png)
- 道具商店：![道具商店](preview_v3/ui_v3_font_shop.png)
- 完整档案：![完整档案](preview_v3/ui_v3_font_profile.png)
- 应用图标（`assets/白狼透明底.png`，按 alpha 包围盒放大主体至画幅 95% 后 `Qt.SmoothTransformation` 平滑缩放、保留 alpha）六尺寸总览：
  ![白狼图标六尺寸总览](preview_v3/icon_v3_preview.png)
  单尺寸原图：`preview_v3/icon_v3_16.png` · `preview_v3/icon_v3_32.png` · `preview_v3/icon_v3_48.png` · `preview_v3/icon_v3_64.png` · `preview_v3/icon_v3_128.png` · `preview_v3/icon_v3_256.png`（256px：![白狼图标](preview_v3/icon_v3_256.png)）
  放大前后对比（左改前 / 右改后，下排为 16/24/32px 常见小尺寸）：![应用图标放大前后对比](preview_v3/icon_v3_before_after.png)
- 常驻键帽标签键盘（长标签窄键自动缩字、放大不重叠）：100% 原生画布 ![100% 键帽标签](preview_v3/keyboard_labels_100.png) · 放大 5× ![放大 5× 的键帽标签](preview_v3/keyboard_labels_zoom.png) · 2× 标准预览 ![每个键帽常驻显示键名](preview_v3/keyboard_labels.png) · 按下高亮下沉但深色键名仍可读：![2× 按下 A/空格/菜单](preview_v3/keyboard_labels_pressed.png) / [5× 按下预览](preview_v3/keyboard_labels_pressed_zoom.png) · 隐私模式键帽空白：[整体反馈](preview_v3/keyboard_labels_privacy.png)
- 下拉框修复预览（弹出项深棕文字 + 白底）：![皮肤下拉](preview_v3/combo_skin_popup.png) · ![互动强度下拉](preview_v3/combo_intensity_popup.png)

```powershell
python -m pip install -r requirements.txt
python run.py
```

Windows 10/11 上可直接双击 `启动.bat`（需已安装 Python 与 PySide6；首次安装依赖会联网，软件本身运行时不联网）。启动后显示桌宠与控制面板，首次启动可选择互动强度。

## 自测

```powershell
python -m unittest discover -s tests -v
```

透明 PNG 立绘最小离屏自检（含 `grab()` 非空与透明边角断言）：`python run.py --self-test`；打包后的 exe 也支持 `DesktopPet.exe --self-test`。

测试全程离线，使用临时目录读写存档，不安装真实键鼠钩子（监听器用假后端验证），不会修改项目根目录的 `settings.json` / `pet_save.json`；若在 offscreen 平台测试，可设置 `PET_DISABLE_ACTIVITY_PROBE=1`、`PET_DISABLE_KEYMOUSE_HOOK=1`（测试文件已自动设置）。
当前共 **568 项**离线测试：最初的 188 项业务/接口/商店/响应等测试保持通过；`tests/test_keyboard.py` 17 项覆盖参数化键盘；`tests/test_combo_popup.py` 7 项覆盖 QComboBox 弹出视图；`tests/test_key_echo_text.py` 7 项验证历史 `key_echo_shape` 纯函数与 keymouse 运行态仍保留、但场景不再输出浮动图元；`tests/test_key_labels.py` 13 项覆盖每键常驻 text 图元、坐标居中、字号公式与范围（每个字符统一 1.0em、宽度 `width×0.72/len(label)`、下限 2.0；46 个单字符键恒为 3.551；Esc≈2.47、Ctrl(1.25键)≈2.38、Ctrl(1.5键)≈2.90、Caps≈3.42、Win/Alt≈3.17；Tab/Shift/菜单/退格/回车/空格恒为 3.55）、QFontMetrics 实测每个标签 advance ≤ 键帽宽×0.80 且高度不越界、小/大 pixelSize（8×/24×，模拟放大）下宽度占比恒定且无越界、相邻键帽文字半宽之和 ≤ 中心间距、QImage 在 100%/4×/8× 离屏实绘下文字像素不越出所属键帽矩形且每个键帽都有深色文字像素、隐私/隐藏无 text 与按下只改键帽反馈。原“键名走头顶气泡/浮动键名”的旧断言已同步更新。`tests/test_branding_icons.py` 共 12 项：正式名与标题、应用/窗口/面板/托盘共用同一新图标、六尺寸离屏出图与 alpha/非透明覆盖率合理、各尺寸与「按 alpha 包围盒放大主体（`ICON_CONTENT_FILL_RATIO=0.95`）→ SmoothTransformation 缩放」逐像素一致（且不同于最近邻 FastTransformation）、新增放大专项验证图标外框不变而白狼可见本体线性放大约 1.2 倍且各尺寸不越界（大尺寸四周保留透明呼吸位）、`_MEIPASS` 优先解析（并实际加载该处的探针图）与开发态路径、图片缺失/损坏时发出 RuntimeWarning 并向 stderr 打印告警且回退纯色 QIcon、公开函数签名保持、源码加载 PNG 而非 QPainter 绘制、spec 与打包脚本携带 assets 目录。`test_key_labels.py` 中 `_label_em_width("A中") == 2.0` 的断言已核对通过。`tests/test_sprite_assets.py` 覆盖形态表、开发态/`_MEIPASS`/exe 目录资源解析、SpriteStore 缓存与 normal 回退（含缺失/损坏文件）、状态优先级与 24 情绪映射、PetView 透明背景/等比居中/`grab()` 非空/忽略旧 scene，以及 spec/bat/pack.py 携带整个 assets；`tests/test_sprite_animator.py` 覆盖 130ms 内部计时器、所有配置帧素材存在、jump/wag/shake/yawn 多帧循环、随机 idle 与状态优先级打断；`test_ui.py` 的旧 scene/set_scene 断言已改为 PNG 立绘 + core 键鼠状态断言。

## 存档位置

源码运行在项目根目录；PyInstaller 打包后在 exe 同目录；可用环境变量 `PET_DATA_DIR` 指定其他目录。

- `settings.json`：设备本地（窗口位置/尺寸、互动强度偏好），`save_version = 3`。
- `pet_save.json`：宠物本体（陪伴进度、灵石/库存/购买记录、对话与响应上下文、键鼠开关/隐私设置等），`save_version = 3`；不含任何按键内容或鼠标坐标。

## 待定 / 预留（明确不实现）

- 复活币规则已定稿：总量 5 个、用完不补、无免费入口；仅当伙伴进入假死状态后，商店才展示对应条目。
- 完整四肢动作（交替敲键、握持鼠标、换形态交接动画）：依赖后续身体/四肢参数化模型，本版只登记并返回 `implemented=False` 的保留事件。
- 跨端迁移租约：`core/migration.py` 仍为设计占位，不联网同步。
- 多灵宠形态：v3 默认物种为 `cat`（猫模板），道具表已支持 `species` 过滤，后续可新增形态数据。
