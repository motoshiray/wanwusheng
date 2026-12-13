#!/usr/bin/env python3
"""不接 MCP 客户端也能玩：命令行调同一套工具，返回和 MCP 完全一样的 JSON。

用法：
  python3 play.py help
  python3 play.py start_world '{"chapter_id": "eternal_night"}'
  python3 play.py take_action '{"world_id": 1, "action": "EXTEND", "params": {"vein_id": "#1", "new_word": "冻土"}}'
存档与裁判的选择同 MCP 服务（WWS_PLAYER / WWS_DB / WWS_JUDGE …）。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wanwusheng.db import default_db_path  # noqa: E402
from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import default_judge  # noqa: E402
from wanwusheng.server import dumps, instructions, render, tools  # noqa: E402


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("help", "-h", "--help"):
        print(instructions())
        print()
        for tool in tools():
            print("【%s】%s" % (tool["name"], tool["description"]))
            print("  参数：%s" % json.dumps(tool["inputSchema"]["properties"], ensure_ascii=False))
            print()
        return
    name = sys.argv[1]
    try:
        args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    except ValueError as e:
        print(json.dumps({"result": "precondition_failed", "code": "bad_json", "message": "参数不是合法的 JSON：%s" % e},
                         ensure_ascii=False))
        sys.exit(2)
    engine = Engine(default_db_path(), default_judge())
    try:
        print(render(engine, name, args))
    except KeyError:
        print(dumps({"result": "precondition_failed", "code": "bad_tool", "message": "没有这个工具：%s" % name}))


if __name__ == "__main__":
    main()
