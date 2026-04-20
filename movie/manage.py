#!/usr/bin/env python
import os
import sys
import argparse

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "movierecomend.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc

    # 如果没有参数，添加默认命令
    if len(sys.argv) == 1:
        sys.argv.append("runserver")
    # 如果只有一个参数（manage.py 本身），也添加默认命令
    elif len(sys.argv) == 2 and sys.argv[1] in ["-h", "--help", "help"]:
        # 显示帮助信息
        execute_from_command_line([sys.argv[0], "help"])
        sys.exit(0)

    execute_from_command_line(sys.argv)