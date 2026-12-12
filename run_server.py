#!/usr/bin/env python3
"""MCP 启动入口：python3 /path/to/wanwusheng/run_server.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wanwusheng.server import main  # noqa: E402

if __name__ == "__main__":
    main()
