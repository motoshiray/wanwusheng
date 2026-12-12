#!/usr/bin/env python3
"""观察前端启动入口：python3 run_viewer.py  →  http://127.0.0.1:8791"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wanwusheng.viewer import main  # noqa: E402

if __name__ == "__main__":
    main()
