# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""数据驱动本地响应引擎：意图、24 情绪矩阵、槽位组合、上下文、去重、分层兜底。"""
from __future__ import annotations

import inspect
import random
import tempfile
import unittest
from pathlib import Path

from tests._support import ROOT  # noqa: F401
from core import emotion as emotion_module
from core import response_engine as rengine
from core.emotion import EMOTIONS, EmotionEngine
from core.response_data import (
    ADDRESS_TIERS,
    CORES,
    FALLBACK_BASE_WEIGHTS,
    FALLBACK_TEMPLATES_NO_CONTEXT,
    EMOTION_TONE_GROUP,
    FALLBACK_CATEGORIES,
    FALLBACK_TEMPLATES,
    FOLLOWUP_CORES,
    IDENTITY_INNER_CORES,
    INTENTS,
    INTENT_TONE_OVERRIDES,
    LEADS,
    NO_QUESTION_INTENTS,
    SWEET_ADDRESSES,
    STYLES,
    TAILS,
    TEMPLATES,
    slot_combination_lower_bound,
    template_count,
)


class IntentTests(unittest.TestCase):
    def test_high_frequency_intents_are_hit(self):
        cases = [
            ("你好呀", "greeting"), ("嗨", "greeting"), ("下午好", "greeting"),
            ("晚安", "farewell"), ("拜拜", "farewell"), ("我先走了，再见", "farewell"),
            ("你好可爱", "compliment"), ("你真棒", "compliment"),
            ("我喜欢你", "affection"), ("好想你呀", "affection"),
            ("对不起", "apology"), ("我错了", "apology"),
            ("好烦啊", "complaint"), ("今天好累", "complaint"),
            ("你心情怎么样", "ask_mood"), ("你现在开心吗", "ask_mood"),
            ("你身体怎么样", "ask_health"), ("你好点了吗", "ask_health"),
            ("好无聊", "bored"), ("没事干", "bored"),
            ("睡不着", "late_night"), ("深夜了，心里很难过", "late_night"),
            ("今天天气不错", "smalltalk"), ("刚刚看了一部电影", "smalltalk"),
            ("咕噜咕噜", "fallback"), ("量子振荡", "fallback"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(rengine.classify_intent(text), expected)
                match = rengine.match_intent(text)
                self.assertEqual(match["intent"], expected)
                self.assertIn(match["label"], [cfg["label"] for cfg in INTENTS.values()])
        self.assertEqual(INTENTS["greeting"]["label"], "问候")
        self.assertEqual(INTENTS["late_night"]["label"], "深夜倾诉")
        self.assertEqual(INTENTS["fallback"]["label"], "未命中")
        # 覆盖约 10 个高频意图：实际 11 个有主题意图 + 未命中兜底
        themed = [intent for intent in INTENTS if intent != "fallback"]
        self.assertGreaterEqual(len(themed), 10)

    def test_each_intent_has_synonyms_or_regex(self):
        for intent, cfg in INTENTS.items():
            if intent == "fallback":
                continue
            with self.subTest(intent=intent):
                self.assertTrue(cfg["patterns"] or cfg["keywords"])
                for example in cfg["examples"]:
                    self.assertEqual(rengine.classify_intent(example), intent, example)

    def test_late_night_context_hour_can_trigger(self):
        self.assertEqual(rengine.classify_intent("心里有点难过", hour=23), "late_night")
        self.assertEqual(rengine.classify_intent("心里有点难过", hour=14), "complaint")
        self.assertEqual(rengine.classify_intent("心里有点难过", hour=2), "late_night")

    def test_empty_or_non_string_is_fallback_without_error(self):
        for value in ("", "   ", None, 123, []):
            self.assertEqual(rengine.classify_intent(value), "fallback")


class TemplateMatrixTests(unittest.TestCase):
    def test_full_emotion_intent_matrix_and_slot_shape(self):
        self.assertEqual(len(EMOTIONS), 24)
        self.assertEqual(set(EMOTION_TONE_GROUP), set(EMOTIONS))
        self.assertEqual(set(TEMPLATES), set(CORES))
        self.assertEqual(template_count() > 0, True)
        for intent, matrix in TEMPLATES.items():
            with self.subTest(intent=intent):
                self.assertEqual(set(matrix), set(EMOTIONS))
                # 同一意图在不同情绪下使用不同的模板集合
                template_sets = {tuple(group) for group in matrix.values()}
                self.assertGreaterEqual(len(template_sets), 5)
                for emotion, templates in matrix.items():
                    self.assertTrue(templates)
                    for template in templates:
                        for slot in ("{发语词}", "{称呼}", "{核心内容}", "{语气尾词}"):
                            self.assertIn(slot, template)
                self.assertNotEqual(matrix["happy"], matrix["sad"])
                self.assertNotEqual(matrix["normal"], matrix["angry"])
                self.assertGreaterEqual(len(CORES[intent]["gentle"]), 4)
                self.assertGreaterEqual(len(CORES[intent]["playful"]), 4)
                self.assertGreaterEqual(len(CORES[intent]["calm"]), 4)

    def test_slot_libraries_are_rich(self):
        for style in STYLES:
            self.assertGreaterEqual(len(LEADS[style]), 5)
            self.assertGreaterEqual(len(FOLLOWUP_CORES[style]), 4)
        for _threshold, _label, addresses in ADDRESS_TIERS:
            self.assertGreaterEqual(len(addresses), 3)
        for group, tails in TAILS.items():
            self.assertGreaterEqual(len(tails), 5, group)
            self.assertTrue(any("？" in tail for tail in tails), group)
        for category, by_style in FALLBACK_TEMPLATES.items():
            self.assertIn(category, FALLBACK_CATEGORIES)
            for style in STYLES:
                self.assertTrue(by_style[style], (category, style))
                for template in by_style[style]:
                    for slot in ("{称呼}", "{语气尾词}"):
                        self.assertIn(slot, template)
        # 最保守组合下界就远超百句，实际池更大
        self.assertGreater(slot_combination_lower_bound(), 100)

    def test_runtime_slots_time_previous_interaction_and_address(self):
        self.assertEqual(rengine.time_period(7), "清晨")
        self.assertEqual(rengine.time_period(12), "午间")
        self.assertEqual(rengine.time_period(15), "午后")
        self.assertEqual(rengine.time_period(20), "晚上")
        self.assertEqual(rengine.time_period(1), "深夜")
        low_tier = rengine.address_tier(0)
        high_tier = rengine.address_tier(95)
        self.assertEqual(low_tier[1], "初识")
        self.assertEqual(high_tier[1], "挚友")
        self.assertNotEqual(low_tier[2], high_tier[2])
        section = {"response": {}}
        engine = rengine.ResponseEngine(section["response"], rng=random.Random(3))
        result = engine.respond(
            "今天天气不错", emotion="normal", intimacy=50,
            hour=15, interaction_count=123,
        )
        self.assertTrue(result["text"])
        self.assertNotIn("{", result["text"])
        # 核心语料确实存在引用时间段/互动次数的模板，渲染后不会留下花括号。
        texts = "".join(
            phrase for intent in CORES.values() for style in intent.values() for phrase in style
        )
        self.assertIn("{时间段}", texts)
        self.assertIn("{互动次数}", texts)
        self.assertIn("{上一轮内容}", "".join(
            p for phrases in FOLLOWUP_CORES.values() for p in phrases
        ))

    def test_no_recent_repetition_and_large_pool(self):
        state = {"response": {}}
        engine = rengine.ResponseEngine(state["response"], rng=random.Random(2025))
        first_pool = engine._template_pool(
            "greeting", "normal", "calm", False,
            LEADS["calm"], rengine.address_tier(40)[2], TAILS["lively"], {"时间段": "清晨"},
        )
        self.assertGreater(len(first_pool), 100)
        replies = []
        for _ in range(60):
            recent_before = set(engine.recent_replies)
            result = engine.respond(
                "你好呀", emotion="normal", intimacy=40, hour=9, interaction_count=0,
            )
            self.assertEqual(result["intent"], "greeting")
            self.assertTrue(result["text"])
            self.assertNotIn(result["text"], recent_before)
            replies.append(result["text"])
        self.assertGreater(len(set(replies)), 50)
        recent = engine.recent_replies
        self.assertEqual(len(recent), rengine.MAX_RECENT_REPLIES)
        self.assertEqual(len(set(recent)), len(recent))
        self.assertEqual(state["response"]["turn_count"], 60)

    def test_same_intent_different_emotion_routes_different_tone(self):
        def reply_for(emotion_name, seed=11):
            engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(seed))
            result = engine.respond(
                "你好呀", emotion=emotion_name, intimacy=55, hour=10,
                tone_weights={"gentle": 2.0, "playful": 2.0, "calm": 2.0},
            )
            return result

        happy = reply_for("happy")
        sad = reply_for("sad")
        angry = reply_for("angry")
        self.assertEqual(happy["intent"], "greeting")
        self.assertEqual(sad["intent"], "greeting")
        self.assertEqual(happy["tone_group"], "bright")
        self.assertEqual(sad["tone_group"], "low")
        self.assertEqual(angry["tone_group"], "storm")
        self.assertNotEqual(happy["text"], sad["text"])
        self.assertNotEqual(sad["text"], angry["text"])
        self.assertGreater(len({happy["text"], sad["text"], angry["text"]}), 2)

    def test_replies_default_to_statements_and_question_tail_weight_is_low(self):
        # 新规则：每个语气组最多一个问句尾词，其余为陈述；默认以陈述句结尾。
        for group, tails in TAILS.items():
            with self.subTest(group=group):
                question_tails = [t for t in tails if "？" in t or "?" in t]
                self.assertLessEqual(len(question_tails), 1)
                self.assertEqual(len(tails), len(set(tails)))
        self.assertLess(rengine.QUESTION_WEIGHT, 0.25)
        engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(77))
        replies = [
            engine.respond("你好呀", emotion="normal", intimacy=60, hour=20)["text"]
            for _ in range(300)
        ]
        questions = [text for text in replies if text.rstrip().endswith(("？", "?"))]
        # 仍保留低概率结问，但绝大多数回复以陈述句收尾，不再“句句反问”。
        self.assertTrue(questions, "低概率问句尾词仍然可用")
        self.assertLess(len(questions), len(replies) * 0.15)


class ContextAndStyleTests(unittest.TestCase):
    def test_context_followup_references_previous_reply(self):
        state = {"response": {}}
        engine = rengine.ResponseEngine(state["response"], rng=random.Random(5))
        first = engine.respond("今天天气不错", emotion="normal", intimacy=60, hour=15)
        self.assertEqual(first["intent"], "smalltalk")
        self.assertFalse(first["followup"])
        self.assertEqual(engine.last_intent, "smalltalk")
        second = engine.respond("然后呢", emotion="normal", intimacy=60, hour=15)
        self.assertEqual(second["intent"], "smalltalk")
        self.assertTrue(second["followup"])
        excerpt = rengine._excerpt(first["text"])
        self.assertIn(excerpt, second["text"])
        self.assertIn("「", second["text"])
        self.assertEqual(engine.state["turn_count"], 2)
        self.assertEqual(engine.state["last_user_text"], "然后呢")
        self.assertEqual(engine.state["last_reply"], second["text"])
        self.assertIn(second["text"], engine.recent_replies)

        # 换了主题以后追问会承接新主题，而不是一直粘着旧主题。
        engine.respond("我今天好累", emotion="sad", intimacy=60, hour=21)
        self.assertEqual(engine.last_intent, "complaint")
        third = engine.respond("为什么", emotion="sad", intimacy=60, hour=21)
        self.assertEqual(third["intent"], "complaint")
        self.assertTrue(third["followup"])

    def test_followup_without_previous_falls_back(self):
        engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(5))
        result = engine.respond("然后呢", emotion="normal", intimacy=20, hour=12)
        self.assertEqual(result["intent"], "fallback")
        self.assertFalse(result["followup"])
        self.assertTrue(result["fallback_category"])

    def test_recent_reply_context_is_persisted_in_plain_state(self):
        state = {"response": {}}
        engine = rengine.ResponseEngine(state["response"], rng=random.Random(8))
        engine.respond("你好呀", emotion="happy", intimacy=40, hour=10)
        self.assertEqual(state["response"]["last_intent"], "greeting")
        self.assertEqual(state["response"]["last_emotion"], "happy")
        self.assertTrue(state["response"]["last_reply"])
        self.assertEqual(len(state["response"]["recent_replies"]), 1)
        restored = rengine.ResponseEngine(state["response"], rng=random.Random(8))
        self.assertEqual(restored.last_intent, "greeting")
        self.assertEqual(restored.state["turn_count"], 1)
        # 重启后第一次追问仍能引用上一轮内容
        follow = restored.respond("是吗", emotion="happy", intimacy=40, hour=10)
        self.assertTrue(follow["followup"])
        self.assertIn(rengine._excerpt(state["response"]["recent_replies"][0]), follow["text"])

    def test_style_weights_follow_individual_and_intimacy(self):
        gentle = rengine.style_weights(
            {"gentle": 10.0, "playful": 1.0, "calm": 1.0}, 50.0, "normal"
        )
        playful = rengine.style_weights(
            {"gentle": 1.0, "playful": 10.0, "calm": 1.0}, 50.0, "normal"
        )
        self.assertGreater(gentle["gentle"], gentle["playful"])
        self.assertGreater(playful["playful"], playful["gentle"])

        weights = {"gentle": 1.0, "playful": 1.0, "calm": 1.0}
        low = rengine.style_weights(weights, 0.0, "normal")
        high = rengine.style_weights(weights, 100.0, "normal")
        self.assertGreater(high["playful"], low["playful"])
        self.assertLess(high["calm"], low["calm"])
        self.assertEqual(
            rengine.style_weights({"gentle": 0, "playful": 0, "calm": 0}, 50),
            rengine.style_weights({"gentle": 1, "playful": 1, "calm": 1}, 50),
        )

        self.assertEqual(rengine.choose_style(
            {"gentle": 100.0, "playful": 0.01, "calm": 0.01}, 0, "normal", rng=random.Random(1)
        ), "gentle")
        self.assertEqual(rengine.choose_style(
            {"gentle": 0.01, "playful": 100.0, "calm": 0.01}, 100, "happy", rng=random.Random(1)
        ), "playful")

    def test_individual_tone_changes_generated_sentence(self):
        gentle_state, playful_state = {"response": {}}, {"response": {}}
        gentle_engine = rengine.ResponseEngine(gentle_state["response"], rng=random.Random(4))
        playful_engine = rengine.ResponseEngine(playful_state["response"], rng=random.Random(4))
        gentle = gentle_engine.respond(
            "你好", emotion="normal", intimacy=50, hour=10,
            tone_weights={"gentle": 100.0, "playful": 0.01, "calm": 0.01},
        )
        playful = playful_engine.respond(
            "你好", emotion="normal", intimacy=50, hour=10,
            tone_weights={"gentle": 0.01, "playful": 100.0, "calm": 0.01},
        )
        self.assertEqual(gentle["style"], "gentle")
        self.assertEqual(playful["style"], "playful")
        self.assertNotEqual(gentle["text"], playful["text"])

    def test_fallback_category_weights_change_with_emotion_and_intimacy(self):
        engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(1))
        low = engine.fallback_category_weights("normal", 0.0)
        high = engine.fallback_category_weights("normal", 100.0)
        self.assertGreater(high["act_cute"], low["act_cute"])
        self.assertGreater(low["shift_topic"], high["shift_topic"])
        sad = engine.fallback_category_weights("sad", 30.0)
        happy = engine.fallback_category_weights("happy", 30.0)
        self.assertNotEqual(sad, happy)
        self.assertGreater(sad["shift_topic"], happy["shift_topic"])
        self.assertGreater(happy["act_cute"], sad["act_cute"])

    def test_fallback_is_layered_various_and_deduped(self):
        state = {"response": {}}
        engine = rengine.ResponseEngine(state["response"], rng=random.Random(19))
        replies = []
        categories = []
        for _ in range(48):
            recent_before = set(engine.recent_replies)
            result = engine.respond(
                "咕噜咕噜量子振荡", emotion="normal", intimacy=75, hour=16, interaction_count=3,
            )
            self.assertEqual(result["intent"], "fallback")
            self.assertIn(result["fallback_category"], FALLBACK_CATEGORIES)
            self.assertTrue(result["text"])
            self.assertNotIn(result["text"], recent_before)
            replies.append(result["text"])
            categories.append(result["fallback_category"])
        self.assertEqual(len(set(replies)), len(replies))
        self.assertGreaterEqual(len(set(categories)), 2)
        self.assertEqual(state["response"]["last_intent"], "fallback")


class EmotionIntegrationTests(unittest.TestCase):
    def test_on_text_no_longer_random_choice_and_keeps_24_emotions(self):
        source = inspect.getsource(emotion_module.EmotionEngine.on_text)
        self.assertNotIn("random.choice", source)
        self.assertNotIn("random.choice(REPLIES", inspect.getsource(emotion_module))
        self.assertEqual(len(EMOTIONS), 24)
        self.assertEqual(len(emotion_module.EMOTIONS), 24)
        data_source = Path(ROOT / "core" / "response_data.py").read_text(encoding="utf-8")
        eng_source = Path(ROOT / "core" / "response_engine.py").read_text(encoding="utf-8")
        for forbidden in ("requests", "urllib", "http", "socket", "websocket"):
            self.assertNotIn("import " + forbidden, eng_source)
            self.assertNotIn("from " + forbidden, data_source)

        engine = EmotionEngine()
        seen = {}

        def responder(emotion_name, user_text):
            seen["emotion"] = emotion_name
            seen["text"] = user_text
            return "自定义离线回应"

        emotion_name, reply = engine.on_text("你好可爱呀", responder=responder)
        self.assertEqual(emotion_name, "happy")
        self.assertEqual(seen, {"emotion": "happy", "text": "你好可爱呀"})
        self.assertEqual(reply, "自定义离线回应")

        engine2 = EmotionEngine()
        first = engine2.on_text("你好")
        # "你好" 不在 TEXT_RULES 词库里，走“在听”兜底 → trust（不再是 normal）。
        self.assertEqual(first[0], "trust")
        self.assertTrue(first[1])
        angry = engine2.on_text("滚开")
        self.assertEqual(angry[0], "angry")
        self.assertTrue(angry[1])
        love = engine2.on_text("我爱你")
        self.assertEqual(love[0], "love")
        self.assertTrue(love[1])
        # 回复不再是固定唯一一句
        replies = {EmotionEngine().on_text("你好")[1] for _ in range(20)}
        self.assertGreater(len(replies), 5)

    def test_on_text_handles_failing_responder(self):
        engine = EmotionEngine()

        def broken(_emotion, _text):
            raise RuntimeError("boom")

        emotion_name, reply = engine.on_text("你好", responder=broken)
        # 回复器抛异常不影响情绪：仍按“在听”兜底给 trust，回复取兼容短句。
        self.assertEqual(emotion_name, "trust")
        self.assertTrue(reply)


class EngineDialogueIntegrationTests(unittest.TestCase):
    def test_dialogue_history_context_emotion_intimacy_and_persistence(self):
        from core.pet_interface import _PetEngine

        clock = [1_700_000_000]
        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            engine.handle_input("panel_talk", {"text": "你好可爱呀"})
            state = engine.view_state()
            messages = state["dialogue"]["messages"]
            self.assertEqual(len(messages), 2)
            self.assertEqual([m["role"] for m in messages], ["user", "pet"])
            self.assertEqual(messages[0]["text"], "你好可爱呀")
            self.assertEqual(messages[1]["text"], engine._bubble_text)
            self.assertEqual(messages[1]["time"], clock[0])
            self.assertEqual(state["emotion"], "happy")
            self.assertEqual(state["response"]["last_intent"], "compliment")
            self.assertEqual(state["response"]["last_emotion"], "happy")
            self.assertEqual(state["response"]["turn_count"], 1)
            self.assertEqual(state["intimacy_stats"]["dialogue_total"], 1)
            self.assertTrue(any(record["text"] == messages[1]["text"]
                                for record in state["records"]["speech"]))
            self.assertEqual(state["economy"]["spirit_stones"], 3)
            first_reply = messages[1]["text"]

            engine.handle_input("panel_talk", {"text": "然后呢"})
            state = engine.view_state()
            messages = state["dialogue"]["messages"]
            self.assertEqual(len(messages), 4)
            self.assertEqual(state["response"]["turn_count"], 2)
            self.assertEqual(state["response"]["last_intent"], "compliment")
            # 追问由本地对话大脑顺着上一轮话题接，不再复述宠物自己刚说过的话。
            follow_text = messages[3]["text"]
            self.assertTrue(follow_text.strip())
            self.assertNotEqual(follow_text, first_reply)
            self.assertNotIn(rengine._excerpt(first_reply), follow_text)
            self.assertEqual(state["intimacy_stats"]["dialogue_total"], 2)

            # 重启（重新读取存档）后仍保留对话历史与响应上下文。
            engine.flush()
            reloaded = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            rstate = reloaded.view_state()
            self.assertEqual(len(rstate["dialogue"]["messages"]), 4)
            self.assertEqual(rstate["response"]["turn_count"], 2)
            self.assertEqual(rstate["response"]["last_intent"], "compliment")
            self.assertEqual(rstate["response"]["last_style"], state["response"]["last_style"])
            self.assertFalse(rstate["keymouse"]["enabled"])
            self.assertTrue(rstate["keymouse"]["privacy_mode"])
            self.assertEqual(rstate["keymouse"]["last_key"], "")
            self.assertEqual(rstate["keymouse"]["bounce_offset"], 0.0)
            self.assertEqual(rstate["keymouse"]["gaze_x"], 0.0)
            self.assertEqual(rstate["keymouse"]["gaze_y"], 0.0)

    def test_dialogue_still_drives_profanity_and_emotion_state_machine(self):
        from core.pet_interface import _PetEngine

        clock = [1_700_000_000]
        with tempfile.TemporaryDirectory() as tmp:
            engine = _PetEngine(800, 600, Path(tmp), clock=lambda: clock[0])
            engine._save["intimacy"].update({"current": 0.5, "max_ever": 0.5})
            engine._save["intimacy_stats"].update({
                "last_use_time": clock[0], "last_active_day": 738000,
            })
            # 直接设置初始亲密度后重算一次关系
            engine.intimacy.normalize(clock[0])
            engine.handle_input("panel_talk", {"text": "滚开"})
            state = engine.view_state()
            self.assertEqual(state["intimacy"]["current"], 0.0)
            self.assertEqual(state["life"]["status"], "dying")
            self.assertEqual(state["emotion"], "angry")
            self.assertEqual(state["response"]["last_emotion"], "angry")
            self.assertEqual(len(state["dialogue"]["messages"]), 2)
            self.assertIn("decline_profanity", {rule["id"] for rule in state["rules"] if rule["unlocked"]})


class DialogueRefactorTests(unittest.TestCase):
    """本次对话改造：三类新意图、否定词、负面语气联动、空称呼、兜底降反问。"""

    def test_new_intents_cover_required_phrases(self):
        ask_doing = (
            "你在干嘛", "你在干什么", "你忙什么呢", "在做什么", "你现在干嘛",
            "你在做什么", "你现在在做什么", "你在忙什么", "在干嘛",
        )
        for text in ask_doing:
            with self.subTest(text=text):
                self.assertEqual(rengine.classify_intent(text), "ask_doing")
        identity = (
            "你是谁", "你叫什么", "你会什么", "你能做什么", "你是机器人吗",
            "你是人工智能吗", "你有自我意识吗", "你有感情吗",
            "你啥时候能有自我意识", "你什么时候能有感情", "你是AI吗",
        )
        for text in identity:
            with self.subTest(text=text):
                self.assertEqual(rengine.classify_intent(text), "identity_capability")
        taunt = (
            "你是人工智障吗", "人工智障", "智障", "你真笨", "好蠢", "小傻瓜",
            "废物", "你真没用", "不靠谱", "气死我了", "你是不是傻", "你啥都不会",
        )
        for text in taunt:
            with self.subTest(text=text):
                self.assertEqual(rengine.classify_intent(text), "taunt")
        self.assertEqual(INTENTS["taunt"]["label"], "嘲讽与质疑")
        self.assertEqual(INTENTS["identity_capability"]["label"], "身份与能力提问")
        self.assertEqual(INTENTS["ask_doing"]["label"], "询问在做什么")
        for intent in ("taunt", "identity_capability", "ask_doing"):
            for style in STYLES:
                self.assertGreaterEqual(len(CORES[intent][style]), 4)
        self.assertEqual(INTENT_TONE_OVERRIDES.get("taunt"), "storm")
        self.assertEqual(INTENT_TONE_OVERRIDES.get("complaint"), "uneasy")
        self.assertIn("ask_doing", NO_QUESTION_INTENTS)
        self.assertIn("identity_capability", NO_QUESTION_INTENTS)
        self.assertIn("taunt", NO_QUESTION_INTENTS)

    def test_negation_does_not_trigger_positive_or_insult_intents(self):
        for text in ("我不喜欢你", "我不想你", "我没想你", "我才不想你呢", "我不爱你"):
            with self.subTest(text=text):
                self.assertNotIn(rengine.classify_intent(text), ("affection",))
        for text in ("你不笨", "你一点也不笨", "你不是废物", "你不是傻瓜", "你不傻", "你一点都不蠢"):
            with self.subTest(text=text):
                self.assertNotEqual(rengine.classify_intent(text), "taunt")
        for text in ("我不累", "我不生气", "别难过", "我不无聊", "我不喜欢你"):
            with self.subTest(text=text):
                self.assertNotIn(rengine.classify_intent(text), ("complaint", "bored", "affection"))
        # 否定词只否定紧邻的肯定词；句首口头禅“不是，”不能妨碍后面的嘲讽命中。
        self.assertEqual(rengine.classify_intent("不是，你是人工智障吗"), "taunt")
        self.assertEqual(rengine.classify_intent("你是不是傻"), "taunt")
        self.assertEqual(rengine.classify_intent("你真不靠谱"), "taunt")
        self.assertEqual(rengine.classify_intent("你好靠谱"), "compliment")
        self.assertEqual(rengine.classify_intent("我喜欢你"), "affection")
        self.assertEqual(rengine.classify_intent("我想你了"), "affection")

    def test_three_bad_cases_get_direct_non_canned_non_question_replies(self):
        expectations = {
            "你在干嘛": "ask_doing",
            "不是，你是人工智障吗": "taunt",
            "你啥时候能有自我意识": "identity_capability",
        }
        for text, expected in expectations.items():
            replies = set()
            groups = set()
            styles = set()
            for seed in range(14):
                engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(seed))
                result = engine.respond(
                    text, emotion="normal", intimacy=100, hour=22,
                    tone_weights={"gentle": 1.0, "playful": 9.0, "calm": 1.0},
                )
                with self.subTest(text=text, seed=seed):
                    self.assertEqual(result["intent"], expected)
                    reply = result["text"]
                    self.assertTrue(reply)
                    self.assertNotIn("{", reply)
                    self.assertNotIn("刚才的话题", reply)
                    self.assertNotIn("你说呢", reply)
                    self.assertFalse(reply.rstrip().endswith(("？", "?")), reply)
                    self.assertNotIn("我的小太阳", reply)
                    self.assertNotIn("最珍贵的伙伴", reply)
                    replies.add(reply)
                    groups.add(result["tone_group"])
                    styles.add(result["style"])
            self.assertGreaterEqual(len(replies), 8, (text, replies))
            if expected == "taunt":
                self.assertEqual(groups, {"storm"})
                self.assertNotIn("playful", styles)
            if expected == "identity_capability":
                self.assertTrue(all(
                    any(k in r for k in ("自我意识", "意识", "情感", "程序", "本地", "小伙伴"))
                    for r in replies
                ), replies)
        # 另验证“感情/自我意识”类追问走专门的正面回答语料，不是泛泛自我介绍。
        for style in STYLES:
            self.assertGreaterEqual(len(IDENTITY_INNER_CORES[style]), 4)
            for sentence in IDENTITY_INNER_CORES[style]:
                self.assertNotIn("？", sentence)

    def test_negative_user_input_overrides_pet_mood_tone_and_restores_friendly(self):
        for text in ("不是，你是人工智障吗", "气死我了", "你真笨"):
            engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(3))
            result = engine.respond(
                text, emotion="happy", intimacy=100, hour=12,
                tone_weights={"gentle": 1.0, "playful": 100.0, "calm": 1.0},
            )
            with self.subTest(text=text):
                self.assertEqual(result["tone_group"], "storm")
                self.assertIn(result["style"], ("gentle", "calm"))
                self.assertNotIn("小太阳", result["text"])
                self.assertNotIn("最珍贵的伙伴", result["text"])
                # 用户恢复友好：语气回到由宠物当前情绪决定的正常分组。
                friendly = engine.respond("你好呀", emotion="happy", intimacy=100, hour=12)
                self.assertEqual(friendly["intent"], "greeting")
                self.assertEqual(friendly["tone_group"], "bright")
        for text in ("今天好累", "好烦啊", "我心里很难过"):
            engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(11))
            result = engine.respond(
                text, emotion="happy", intimacy=100, hour=12,
                tone_weights={"gentle": 1.0, "playful": 100.0, "calm": 1.0},
            )
            with self.subTest(text=text):
                self.assertEqual(result["intent"], "complaint")
                self.assertEqual(result["tone_group"], "uneasy")
                self.assertIn(result["style"], ("gentle", "calm"))
                self.assertNotIn("小太阳", result["text"])

    def test_tails_have_at_most_one_question_and_ask_back_weight_is_lowered(self):
        for group, tails in TAILS.items():
            with self.subTest(group=group):
                self.assertLessEqual(sum(1 for t in tails if "？" in t), 1)
        engine = rengine.ResponseEngine({"response": {}})
        weights = engine.fallback_category_weights("normal", 100.0)
        self.assertLess(weights["ask_back"], weights["head_tilt"])
        self.assertLess(weights["ask_back"], weights["shift_topic"])
        self.assertLess(FALLBACK_BASE_WEIGHTS["ask_back"], 1.0)
        self.assertGreater(FALLBACK_BASE_WEIGHTS["head_tilt"], FALLBACK_BASE_WEIGHTS["ask_back"])

    def test_fallback_without_previous_context_never_quotes_missing_history(self):
        self.assertEqual(rengine._excerpt(""), "")
        for seed in range(25):
            engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(seed))
            result = engine.respond("咕噜咕噜量子振荡", emotion="normal", intimacy=100, hour=20)
            reply = result["text"]
            with self.subTest(seed=seed):
                self.assertEqual(result["intent"], "fallback")
                self.assertTrue(result["fallback_category"])
                self.assertNotIn("刚才的话题", reply)
                self.assertNotIn("上一轮", reply)
                self.assertNotIn("{", reply)
                self.assertNotIn("「」", reply)
                self.assertNotIn("这句话，我还没", reply)
        # head_tilt 确实提供“有上一轮 / 无上一轮”两套；无上下文一套不含上一轮占位。
        for style in STYLES:
            with_ctx = FALLBACK_TEMPLATES["head_tilt"][style]
            without_ctx = FALLBACK_TEMPLATES_NO_CONTEXT["head_tilt"][style]
            self.assertTrue(with_ctx and without_ctx)
            self.assertTrue(any("{上一轮内容}" in t for t in with_ctx))
            self.assertTrue(all("{上一轮内容}" not in t for t in without_ctx))
            for template in without_ctx:
                self.assertIn("{称呼}", template)
                self.assertIn("{语气尾词}", template)
        self.assertEqual(
            rengine.ResponseEngine({"response": {}}).respond(
                "然后呢", emotion="normal", intimacy=20
            )["intent"], "fallback"
        )

    def test_consecutive_fallbacks_never_repeat_same_category(self):
        engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(19))
        categories = []
        for _ in range(40):
            result = engine.respond("咕噜咕噜量子振荡", emotion="normal", intimacy=75, hour=16)
            self.assertEqual(result["intent"], "fallback")
            categories.append(result["fallback_category"])
        for previous, current in zip(categories, categories[1:]):
            self.assertNotEqual(previous, current)
        self.assertGreaterEqual(len(set(categories)), 2)

    def test_address_pool_has_empty_option_and_reduced_sweet_names(self):
        for threshold, _label, addresses in ADDRESS_TIERS:
            with self.subTest(threshold=threshold):
                self.assertIn("", addresses)
                self.assertGreaterEqual(len(addresses), 3)
        lower = [addr for threshold, _label, addrs in ADDRESS_TIERS if threshold < 90 for addr in addrs]
        self.assertFalse(any(addr in SWEET_ADDRESSES for addr in lower))
        top = ADDRESS_TIERS[-1][2]
        self.assertIn("我的小太阳", top)
        self.assertLess(sum(1 for a in top if a in SWEET_ADDRESSES) / len(top), 0.5)
        # 空称呼渲染出的句子不应以逗号/感叹号等悬空标点开头，也不应有重复标点。
        engine = rengine.ResponseEngine({"response": {}}, rng=random.Random(1))
        pool = engine._template_pool(
            "greeting", "normal", "gentle", False,
            LEADS["gentle"], ("",), TAILS["lively"], {"时间段": "清晨"},
        )
        self.assertTrue(pool)
        for sentence in pool:
            self.assertFalse(sentence.startswith(("，", ",", "。", "！", "～", " ")), sentence)
            self.assertNotIn("，，", sentence)
            self.assertNotIn("，。", sentence)
            self.assertNotIn("{", sentence)
        # 负面/嘲讽语境下不出现甜蜜称呼。
        for seed in range(12):
            eng = rengine.ResponseEngine({"response": {}}, rng=random.Random(seed))
            reply = eng.respond("气死我了", emotion="happy", intimacy=100, hour=20)["text"]
            self.assertNotIn("小太阳", reply)
            self.assertNotIn("最珍贵的伙伴", reply)


if __name__ == "__main__":
    unittest.main()
