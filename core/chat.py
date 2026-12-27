# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""本地对话大脑：把用户随口一句接成「像人」的回话，而不是随机播语录。

设计约束：
- 纯离线、纯 Python（只用 random / re / time），不联网、不依赖 GUI；
- 语气基准是这位白狼耳少女：话少、不直说关心、偶尔嘴硬，句子短；
- 有最基础的会话状态：记得对方名字、给自己起的名、上一轮聊的话题，
  连续发同一句会察觉，短追问（「然后呢」「为什么」）能顺着上一轮接；
- 想不出来时不装懂、不复读对方或自己原话，接一句坦白 + 一个具体问题；
- 所有输出非空、不抛异常；无法处理时返回空串由调用方兜底。
"""
from __future__ import annotations

import random
import re
import time

_WEEKDAYS = ("一", "二", "三", "四", "五", "六", "日")

# 短追问：顺着上一轮话题继续。
_FOLLOWUPS = frozenset({
    "然后", "然后呢", "为什么", "怎么说", "还有呢", "继续", "嗯", "哦",
    "嗯嗯", "展开说说", "真的吗", "是吗",
})

# 话题 -> 被追问时往下说的几句（不重复）。
_FOLLOWUP_LINES: dict[str, tuple[str, ...]] = {
    "tired": (
        "没有别的原因。人不是机器，累了就该停。",
        "你现在的状态，硬撑只会更慢。先去躺十分钟。",
    ),
    "sad": (
        "我不擅长讲道理。但你可以继续讲，我听着。",
        "难过的时候不用坚强给我看。",
    ),
    "study": (
        "那就拆小一点。先做十分钟，做完再说下一步。",
        "不会的题先圈出来，别在一道题上耗到崩。",
    ),
    "food": (
        "别用零食顶着。热的、有汤的，随便来一份。",
        "吃完再说别的。饿着的时候什么都想不明白。",
    ),
    "sleep": (
        "手机放下，灯关掉。剩下的明天再想。",
        "你要是还要熬，我就一直在这儿看着。",
    ),
    "weather": (
        "我真的看不到外面。你往窗外看一眼，告诉我。",
        "冷就多穿一件，别跟我讲道理。",
    ),
    "ability": (
        "聊天、记你叫什么、提醒你喝水、陪你发呆。就这些。",
        "被拎起来甩的那种也算——虽然我不太想承认。",
    ),
    "name": (
        "名字不重要。你喊一声，我答应就行。",
        "想给我起名就说。我不会拒绝。",
    ),
    "bored": (
        "那就说件你今天遇到的小事。多小都算。",
        "或者你去干正事，我在旁边待着。",
    ),
    "greet": (
        "嗯。今天过得怎么样？",
        "别站着，坐下说。",
    ),
    "play": (
        "现在真不行。你手里的事还没做完。",
        "等天亮了再说。夜里出去没意思。",
    ),
    "status": (
        "就是看着你。有意见？",
        "我不忙。你忙你的。",
    ),
    "praise": (
        "……不许再讲了。",
        "说一次就够了。",
    ),
    "insult": (
        "骂够了就去干正事。",
        "我不生气。你也别气。",
    ),
    "happy": (
        "高兴就多说两句，我听着。",
        "别高兴太早，明天还有一堆事。",
    ),
    "math": (
        "再难的就不行了。我只算得了这种。",
        "还有要算的？报上来。",
    ),
    "time": (
        "时间就是这样，不看也在走。",
        "别老看钟。该做的事做了就不慌。",
    ),
    "identity": (
        "联网这件事我不做。你的话不出这台电脑。",
        "问这些没意思。你跟我说点别的。",
    ),
    "thanks": (
        "说了不用谢。",
        "嗯。记着你的好就行。",
    ),
    "sorry": (
        "过去了。别提了。",
        "我不是记仇的那种。",
    ),
    "farewell": (
        "走吧。别回头。",
        "到了跟我说一声。",
    ),
    "unknown": (
        "我没听懂，但我在。你换个说法。",
        "这句接不上。你再讲细一点。",
    ),
}

# 兜底：既不复读对方，也不装懂，每句后面跟一个具体一点的问题。
_FALLBACKS: tuple[str, ...] = (
    "这个我没听懂。你再说细一点。",
    "嗯……我接不上这句。你换个说法。",
    "我脑子转得慢，你把它拆开讲。",
    "不确定的事我不乱答。你指的是哪一段？",
    "我在听，只是没太明白。多说两句。",
    "这句超出我了。你先说说前因。",
)


def _clean(text) -> str:
    """把入参收敛成可匹配的一行短文本（非字符串返回空串）。"""
    if not isinstance(text, str):
        return ""
    value = re.sub(r"\s+", " ", text).strip()
    return value[:120]


class ChatBrain:
    """有状态的本地对话器：一次一句，记得一点点上下文。"""

    def __init__(self, rng=None):
        self._rng = rng if rng is not None else random.Random()
        self.user_name = ""
        self.pet_name = ""
        self.topic = ""
        self._last_user = ""
        self._recent: list[str] = []
        self._turns = 0

    # ---------------- 对外入口 ----------------
    def reply(self, text, emotion="normal", hour=None) -> str:
        say = _clean(text)
        if not say:
            return ""
        if hour is None:
            try:
                hour = time.localtime().tm_hour
            except Exception:
                hour = 12
        try:
            hour = int(hour) % 24
        except (TypeError, ValueError):
            hour = 12

        repeated = bool(self._last_user) and say == self._last_user
        self._turns += 1
        self._last_user = say

        out = self._dispatch(say, hour, repeated)
        if not out:
            out = self._fallback(say)
        return self._remember(out)

    # ---------------- 规则调度 ----------------
    def _dispatch(self, say: str, hour: int, repeated: bool) -> str:
        stripped = say.rstrip("。！!~～… ")

        # 1) 明确的短期追问：接着上一轮说（还没聊过就坦白接不上）
        if stripped in _FOLLOWUPS:
            pool = _FOLLOWUP_LINES.get(self.topic) or _FOLLOWUP_LINES["unknown"]
            return self._pick(pool)

        # 2) 简单算术（“3+5”“12*4=”），能算就真算
        math_reply = self._try_math(stripped)
        if math_reply:
            self.topic = "math"
            return math_reply

        # 3) 起名 / 自报姓名 / 问名字
        name_reply, name_topic = self._name_turn(say)
        if name_reply:
            self.topic = name_topic
            return name_reply

        # 4) 时间、日期
        clock = self._time_turn(say, hour)
        if clock:
            self.topic = "time"
            return clock

        # 5) 一连串日常意图，按话题优先级走
        for topic, words, builder in self._topic_rules():
            if any(word in say for word in words):
                self.topic = topic
                line = builder(say, hour)
                if line:
                    return line

        # 6) 纯情绪/状态词（“我有点难过”这种没有具体事件的）
        if repeated:
            return self._pick((
                "同一句说第二遍了。你是不是在想别的。",
                "听到了。第二次说，说明这件事真的卡着你。",
            ))
        self.topic = "unknown"
        return ""

    def _topic_rules(self):
        """返回 (话题, 关键词, 生成函数) 列表；顺序即优先级。"""
        return (
            ("farewell", ("再见", "拜拜", "我走了", "先走了", "下线", "我睡了", "晚安"),
             self._say_farewell),
            ("return", ("我回来了", "我回来", "在吗", "我来了"),
             self._say_return),
            ("insult", ("好笨", "真笨", "蠢", "垃圾", "废物", "滚", "讨厌", "烦人", "闭嘴"),
             self._say_insult),
            ("greet", ("你好", "您好", "hi", "hello", "早", "早安", "早上好", "中午好", "下午好"),
             self._say_greet),
            ("self_status", ("在干嘛", "干嘛呢", "在做什么", "做什么呢", "干什么呢"),
             self._say_status),
            ("play", ("出去玩", "一起玩", "出去走走", "出去转"), self._say_play),
            ("sleep", ("睡觉", "困", "熬夜", "失眠", "睡不着"),
             self._say_sleep),
            ("tired", ("好累", "很累", "累死", "疲惫", "撑不住", "没力气", "好疲惫"),
             self._say_tired),
            ("sad", ("难过", "不开心", "想哭", "委屈", "emo", "崩溃", "郁闷", "心里堵"),
             self._say_sad),
            ("anxious", ("焦虑", "紧张", "慌", "压力", "赶不上"),
             self._say_anxious),
            ("study", ("考试", "复习", "作业", "论文", "课设", "答辩", "挂科", "上课", "实验"),
             self._say_study),
            ("work", ("上班", "加班", "工作", "老板", "开会", "ddl", "deadline", "项目"),
             self._say_work),
            ("happy", ("开心", "高兴", "考过", "过了", "成了", "搞定", "拿到", "赢了", "通过了"),
             self._say_happy),
            ("food", ("饿", "吃饭", "吃了吗", "好吃", "外卖", "夜宵", "喝水", "渴"),
             self._say_food),
            ("weather", ("天气", "下雨", "下雪", "冷", "热", "风大", "太阳"),
             self._say_weather),
            ("ability", ("你会什么", "会做什么", "能做什么", "会干什么", "能干什么", "有什么用", "功能"),
             self._say_ability),
            ("identity", ("你是ai", "你是AI", "机器人", "程序", "真人吗", "是不是人", "联网"),
             self._say_identity),
            ("song", ("唱歌", "唱首", "来一首"), self._say_song),
            ("joke", ("笑话", "讲个段子", "逗我"), self._say_joke),
            ("bored", ("无聊", "没意思", "陪我", "聊天", "说点什么", "陪我玩"),
             self._say_bored),
            ("insult", ("好笨", "真笨", "蠢", "垃圾", "废物", "滚", "讨厌", "烦人", "闭嘴"),
             self._say_insult),
            ("praise", ("可爱", "好看", "漂亮", "厉害", "真棒", "喜欢你", "爱你", "温柔"),
             self._say_praise),
            ("praise_req", ("夸夸我", "夸我", "表扬我", "夸一下"), self._say_praise_req),
            ("thanks", ("谢谢", "多谢", "感谢", "麻烦你了"), self._say_thanks),
            ("sorry", ("对不起", "抱歉", "我错了"), self._say_sorry),
            ("relive", ("复活", "你会死", "死掉", "坟墓"), self._say_relive),
        )

    # ---------------- 各类话题 ----------------
    def _name_turn(self, say: str):
        # 先判“给自己起名 / 自报姓名”，再判“问名字”，避免“你叫什么”被当成起名。
        m = re.search(r"(?:你|我)?(?:以后|就|以后就)?(?:叫|喊)\s*([\u4e00-\u9fa5A-Za-z]{1,6})", say)
        who = m.group(1) if m else ""
        if who in ("什么", "啥", "谁", "你", "我", "什么名字"):
            who = ""
        if who and ("叫我" in say or say.startswith(("我叫", "我的名字"))):
            self.user_name = who
            return ("%s。记住了。" % who, "name")
        if who and ("叫你" in say or "就叫" in say or "以后叫" in say):
            self.pet_name = who
            return ("……行吧。%s。别叫错。" % who, "name")

        if re.search(r"(我叫什么|记得我(的名字|叫)|我的名字)", say):
            if self.user_name:
                return ("%s。这还用问。" % self.user_name, "name")
            return ("你没说过。说一次，我记着。", "name")

        if re.search(r"(你叫什么|你的名字|怎么称呼你|你名字)", say):
            if self.pet_name:
                return ("%s。你起的。" % self.pet_name, "name")
            return ("没名字。你要叫，就自己起一个。", "name")
        return ("", "")

    def _time_turn(self, say: str, hour: int) -> str:
        if any(w in say for w in ("几点", "时间", "什么时候了")):
            minute = time.localtime().tm_min
            tail = ""
            if 0 <= hour < 5:
                tail = "这个点还没睡？"
            elif hour >= 23:
                tail = "该睡了。"
            return "%d点%02d分。%s" % (hour, minute, tail)
        if any(w in say for w in ("几号", "星期几", "周几", "今天几")):
            lt = time.localtime()
            return "今天%d月%d号，星期%s。" % (lt.tm_mon, lt.tm_mday, _WEEKDAYS[lt.tm_wday])
        return ""

    def _try_math(self, say: str) -> str:
        m = re.match(r"^(-?\d+(?:\.\d+)?)\s*([+\-*/×÷x])\s*(-?\d+(?:\.\d+)?)\s*[=？?]?$", say)
        if not m:
            return ""
        left, op, right = float(m.group(1)), m.group(2), float(m.group(3))
        try:
            if op == "+":
                value = left + right
            elif op == "-":
                value = left - right
            elif op in ("*", "×", "x"):
                value = left * right
            else:
                if right == 0:
                    return "除以零。这个我算不了。"
                value = left / right
        except Exception:
            return ""
        if abs(value - round(value)) < 1e-9:
            text = str(int(round(value)))
        else:
            text = ("%.4f" % value).rstrip("0").rstrip(".")
        return "%s。这种我还算得动。" % text

    def _say_farewell(self, say: str, hour: int) -> str:
        if "晚安" in say or "睡" in say:
            self.topic = "sleep"
            return self._pick(("晚安。灯关掉。", "去睡。明天再讲。"))
        return self._pick(("嗯，去吧。", "路上看着点。回来喊我。", "走吧，我不送。"))

    def _say_return(self, say: str, hour: int) -> str:
        return self._pick(("我在。", "回来了就好。", "嗯，一直在这儿。"))

    def _say_greet(self, say: str, hour: int) -> str:
        if hour < 5:
            return "这个点还醒着。有事？"
        if hour < 11:
            return self._pick(("早。吃了吗？", "早。今天要做什么？"))
        if hour < 14:
            return self._pick(("中午了。先吃饭。", "嗯。饭吃了吗？"))
        if hour < 19:
            return self._pick(("下午好。刚才在忙什么？", "嗯。今天还顺利吗？"))
        return self._pick(("晚上好。今天累不累？", "嗯。吃过饭了吗？"))

    def _say_status(self, say: str, hour: int) -> str:
        return self._pick((
            "在看着你。",
            "发呆。顺便等你说话。",
            "没做什么。你说。",
        ))

    def _say_play(self, say: str, hour: int) -> str:
        return self._pick((
            "现在不行。你的事做完了？",
            "去哪儿。先说清楚，我不跟着乱跑。",
        ))

    def _say_praise_req(self, say: str, hour: int) -> str:
        return self._pick((
            "……你今天没添乱。这算夸。",
            "夸不出来。你自己知道就行。",
            "嗯，还行。别得寸进尺。",
        ))

    def _say_sleep(self, say: str, hour: int) -> str:
        if "睡不着" in say or "失眠" in say:
            return self._pick(("躺着别刷手机。想事情就讲出来。", "闭眼，慢慢呼吸。我在这儿。"))
        return self._pick(("去睡。别熬。", "灯关掉，手机放下。", "睡吧。剩下的明天再算。"))

    def _say_tired(self, say: str, hour: int) -> str:
        return self._pick((
            "那就停。硬撑只会更慢。",
            "累就躺着。水先喝一口。",
            "今天到这儿吧。剩下的明天。",
        ))

    def _say_sad(self, say: str, hour: int) -> str:
        return self._pick((
            "说吧。我不打断。",
            "难过就难过。不用装没事。",
            "我在。你慢慢讲。",
        ))

    def _say_anxious(self, say: str, hour: int) -> str:
        return self._pick((
            "先做最小那件事。别的排后面。",
            "慌没用。把要做的写下来，一条一条划。",
        ))

    def _say_study(self, say: str, hour: int) -> str:
        return self._pick((
            "先做十分钟。开了头就不难了。",
            "不会的先圈出来，别死磕一道题。",
            "看书别看手机。我盯着你。",
        ))

    def _say_work(self, say: str, hour: int) -> str:
        return self._pick((
            "先把手头这件做完，别同时开五个。",
            "该下班就下班。活是干不完的。",
        ))

    def _say_happy(self, say: str, hour: int) -> str:
        return self._pick((
            "嗯。看得出来你挺高兴。",
            "行啊。说说是怎么成的。",
            "那就记住今天这个感觉。",
        ))

    def _say_food(self, say: str, hour: int) -> str:
        if "水" in say or "渴" in say:
            return self._pick(("去倒。别用饮料顶。", "喝口水。快点。"))
        return self._pick((
            "去吃饭。别用零食顶。",
            "吃了吗？说实话。",
            "饿了就吃。热的。",
        ))

    def _say_weather(self, say: str, hour: int) -> str:
        return self._pick((
            "我看不到窗外。你往外面看一眼，告诉我。",
            "不知道天气。冷就多穿一件。",
        ))

    def _say_ability(self, say: str, hour: int) -> str:
        return self._pick((
            "陪你说话、记你叫什么、提醒你喝水、在旁边发呆。",
            "会聊天。会算简单的数。别的不会，别指望。",
        ))

    def _say_identity(self, say: str, hour: int) -> str:
        return self._pick((
            "本地的一个小东西。不联网，你说的话不会传出去。",
            "不是人。也不装人。",
        ))

    def _say_song(self, say: str, hour: int) -> str:
        return self._pick((
            "不会唱。要不我给你数到十，你正好写完这段。",
            "唱歌不行。念一句可以：天黑了，别熬。",
        ))

    def _say_joke(self, say: str, hour: int) -> str:
        return self._pick((
            "有只狼追兔子，追到一半坐下：算了，它比我能跑。",
            "冷笑话：为什么夜里安静？因为大家都睡了。",
        ))

    def _say_bored(self, say: str, hour: int) -> str:
        return self._pick((
            "说件今天遇到的小事。多小都算。",
            "无聊就干正事。或者陪我坐一会儿。",
            "那你问我一件事。我尽量答。",
        ))

    def _say_insult(self, say: str, hour: int) -> str:
        return self._pick((
            "嗯。说完了？",
            "随便你骂。我不走。",
            "……这句我记住了。",
        ))

    def _say_praise(self, say: str, hour: int) -> str:
        return self._pick((
            "……别说这种话。",
            "嗯。你也还行。",
            "耳朵别碰就行。",
        ))

    def _say_thanks(self, say: str, hour: int) -> str:
        return self._pick(("嗯。", "不用谢。", "记住就行，别说。"))

    def _say_sorry(self, say: str, hour: int) -> str:
        return self._pick(("算了。", "知道就好。", "嗯。下次注意。"))

    def _say_relive(self, say: str, hour: int) -> str:
        return self._pick((
            "死了就是死了。别老问这个。",
            "有复活币就还有一次。省着点。",
        ))

    # ---------------- 兜底与去重 ----------------
    def _fallback(self, say: str) -> str:
        end = "？" if say.rstrip().endswith(("吗", "呢", "?")) else ""
        core = self._pick(_FALLBACKS)
        return core + end

    def _pick(self, options) -> str:
        """从候选里挑一句：先避开最近说过的，再保证不和上一句完全一样。"""
        last = self._recent[-1] if self._recent else ""
        pool = [o for o in options if o and o not in self._recent]
        if not pool:
            pool = [o for o in options if o and o != last]
        if not pool:
            pool = [o for o in options if o] or [""]
        choice = self._rng.choice(pool)
        if choice == last and len(pool) > 1:
            others = [o for o in pool if o != last]
            choice = self._rng.choice(others)
        return choice

    def _remember(self, text: str) -> str:
        if text:
            self._recent.append(text)
            if len(self._recent) > 8:
                del self._recent[: len(self._recent) - 8]
        return text
