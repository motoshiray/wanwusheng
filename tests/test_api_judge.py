# -*- coding: utf-8 -*-
"""API 裁判后端：用一个假的 anthropic 模块顶替 SDK，核对请求的形状、输出解析与错误归类。

这里验证的是本项目自己的接线，不是 SDK 本身；真连通要跑 check_judge.py。
"""

import json
import os
import sys
import types
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng import judge as judge_mod  # noqa: E402
from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import AnthropicApiJudge, JudgeError, LazyJudge, default_judge  # noqa: E402


def fake_sdk(reply=None, raises=None, stop_reason="end_turn"):
    sdk = types.ModuleType("anthropic")
    sdk.calls = []

    class APIStatusError(Exception):
        def __init__(self, status_code=500, message="boom"):
            super().__init__(message)
            self.status_code, self.message = status_code, message

    for name in ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "RateLimitError"):
        setattr(sdk, name, type(name, (APIStatusError,), {}))
    sdk.APIStatusError = APIStatusError
    sdk.APIConnectionError = type("APIConnectionError", (Exception,), {})
    sdk.APITimeoutError = type("APITimeoutError", (sdk.APIConnectionError,), {})
    sdk.client_kwargs = []

    class Messages:
        def create(self, **kwargs):
            sdk.calls.append(kwargs)
            if raises:
                raise raises(sdk)
            blocks = [types.SimpleNamespace(type="thinking", thinking=""),
                      types.SimpleNamespace(type="text", text=json.dumps(reply, ensure_ascii=False))]
            return types.SimpleNamespace(content=blocks, stop_reason=stop_reason)

    class BetaMessages(Messages):
        def create(self, **kwargs):
            return super().create(_beta=True, **kwargs)

    class Anthropic:
        def __init__(self, **kwargs):
            sdk.client_kwargs.append(kwargs)
            self.messages = Messages()
            self.beta = types.SimpleNamespace(messages=BetaMessages())

    sdk.Anthropic = Anthropic
    return sdk


PASS = {"verdict": "pass", "reason": "", "tags": ["土"], "feedback": "冻土开裂。",
        "visual_tags": {"palette": "frost_silver", "terrain": "tundra_rock", "particle": "none", "atmosphere": "still"}}


class ApiJudgeTest(unittest.TestCase):
    def judge(self, sdk):
        with mock.patch.dict(sys.modules, {"anthropic": sdk}), mock.patch.dict(os.environ, {}, clear=False):
            for name in ("WWS_JUDGE_MODEL", "WWS_JUDGE_EFFORT", "WWS_JUDGE_WRITER_MODEL", "WWS_JUDGE_WRITER_EFFORT"):
                os.environ.pop(name, None)
            return AnthropicApiJudge()

    def test_request_shape_and_parsing(self):
        sdk = fake_sdk(PASS)
        out = self.judge(sdk).evolve("永夜之境", "本界没有太阳", "接词", ["冻土"], "裂隙")
        self.assertEqual((out["verdict"], out["tags"], out["visual_tags"]["palette"]), ("pass", ["土"], "frost_silver"))
        call = sdk.calls[0]
        self.assertEqual(set(call), {"model", "max_tokens", "system", "messages", "output_config"})
        self.assertEqual((call["model"], call["output_config"]["effort"]), ("claude-haiku-5-5", "low"))
        self.assertEqual(sdk.client_kwargs[-1], {"timeout": 90.0, "max_retries": 2})      # 时限 90 秒，网络层重试两次
        fmt = call["output_config"]["format"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertEqual(fmt["schema"]["properties"]["tags"]["items"]["enum"], judge_mod.TAGS)
        self.assertFalse(fmt["schema"]["additionalProperties"])
        self.assertEqual(call["messages"][0]["role"], "user")
        self.assertEqual(json.loads(call["messages"][0]["content"])["新词"], "裂隙")
        self.assertIn("本界没有太阳", call["system"])
        self.assertIn("默认只打 1 个标签，且必须落在这个词的核心实体本体上", call["system"])
        self.assertNotIn("temperature", call)   # 这些模型不接受非默认的采样参数

    def test_describe_and_world_context(self):
        sdk = fake_sdk({"feedback": "暗水里静了下来。", "visual_tags": {
            "palette": "abyss_indigo", "terrain": "abyss_water", "particle": "none", "atmosphere": "still"}})
        world = {"种子": "夜", "活跃词脉": ["夜 → 深海"], "已定型造物": []}
        out = self.judge(sdk).describe("永夜之境", "分枝", ["夜"], "寂静", ["声"], world)
        self.assertEqual((out["feedback"], out["visual_tags"]["terrain"]), ("暗水里静了下来。", "abyss_water"))
        call = sdk.calls[0]
        payload = json.loads(call["messages"][0]["content"])
        self.assertEqual((payload["世界背景"], payload["新词标签"], call["model"]), (world, ["声"], "claude-haiku-5-5"))
        self.assertEqual(set(call["output_config"]["format"]["schema"]["properties"]), {"feedback", "visual_tags"})
        sdk2 = fake_sdk(PASS)
        self.judge(sdk2).evolve("永夜之境", None, "接词", ["夜"], "深海", world)
        self.assertEqual(json.loads(sdk2.calls[0]["messages"][0]["content"])["世界背景"], world)
        self.assertIn("本体优先", judge_mod.prompt_imagery())

    def test_writer_tasks_use_better_model_with_fallback(self):
        sdk = fake_sdk({"world_name": "不眠寒光谷", "chronicle": "此界以寒为始。"})
        j = self.judge(sdk)
        self.assertEqual(j.chronicle({"种子词": "寒"})["world_name"], "不眠寒光谷")
        call = sdk.calls[0]
        self.assertTrue(call.pop("_beta"))
        self.assertEqual((call["model"], call["output_config"]["effort"]), ("claude-sonnet-5-5", "medium"))
        self.assertEqual((call["betas"], call["fallbacks"]), (["server-side-fallback-2026-07-01"], "default"))
        sdk2 = fake_sdk({"matched_ids": ["EN-03", "不存在"]})
        ids = self.judge(sdk2).imagery("磷光菌林", "寒 → 磷光菌林", "光·生", [{"id": "EN-03", "imagery": "发光的林"}])
        self.assertEqual((ids, sdk2.calls[0]["model"]), (["EN-03"], "claude-sonnet-5-5"))
        sdk3 = fake_sdk({"tags": ["土"]})
        self.judge(sdk3).tag_seed("盐")
        self.assertEqual((sdk3.calls[0]["model"], "_beta" in sdk3.calls[0]), ("claude-haiku-5-5", False))

    def test_bad_output_is_technical_error(self):
        for reply in (dict(PASS, tags=["土", "寒", "暗"]), dict(PASS, verdict="maybe")):
            with self.assertRaises(JudgeError):
                self.judge(fake_sdk(reply)).evolve("自由创世", None, "接词", ["石"], "岩")
        with self.assertRaises(JudgeError):
            self.judge(fake_sdk(PASS, stop_reason="refusal")).evolve("自由创世", None, "接词", ["石"], "岩")

    def test_errors_become_judge_errors(self):
        cases = {
            "凭据无效": lambda s: s.AuthenticationError(401, "bad key"),
            "限流": lambda s: s.RateLimitError(429, "slow down"),
            "没有这个模型": lambda s: s.NotFoundError(404, "nope"),
            "API 返回 529": lambda s: s.APIStatusError(529, "overloaded"),
            "连不上": lambda s: s.APIConnectionError(),
        }
        for expect, raises in cases.items():
            with self.assertRaises(JudgeError) as ctx:
                self.judge(fake_sdk(raises=raises)).tag_seed("盐")
            self.assertIn(expect, str(ctx.exception))

    def test_missing_sdk_surfaces_in_game_not_at_startup(self):
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "anthropic_api"}):
            lazy = default_judge()                      # 不报错：服务能启动
        self.assertIsInstance(lazy, LazyJudge)
        engine = Engine(":memory:", lazy)
        wid = engine.start_world("eternal_night", "寒")["state"]["world_id"]   # 章节种子不需要裁判
        with mock.patch.dict(sys.modules, {"anthropic": None}):                # 模拟没装 SDK
            out = engine.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "冻土"})
        self.assertEqual(out["result"], "technical_error")
        self.assertIn("anthropic", out["message"])
        self.assertEqual(out["state"]["turn"]["used"], 0)
        with mock.patch.dict(sys.modules, {"anthropic": fake_sdk(dict(PASS, tags=["土", "寒"]))}):  # 装好后同一进程即可用
            out = engine.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "冻土"})
        self.assertEqual((out["result"], out["detail"]["tags"]), ("ok", ["土", "寒"]))

    def test_unknown_backend(self):
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "gpt"}):
            with self.assertRaises(JudgeError):
                default_judge()


if __name__ == "__main__":
    unittest.main()
