#!/usr/bin/env python3
"""列出并导出本机飞书桌面客户端的个人自定义表情。"""

import argparse
import sys

from fsync.exporter import cmd_export, cmd_list


def main():
    parser = argparse.ArgumentParser(
        prog="feishu-sticker-sync",
        description="批量导出飞书个人自定义表情，用于备份或迁移",
    )
    subcommands = parser.add_subparsers(dest="cmd", required=True)

    list_parser = subcommands.add_parser("list", help="列出本机各账号的表情缓存")
    list_parser.set_defaults(func=cmd_list)

    export_parser = subcommands.add_parser("export", help="导出指定账号的个人表情")
    export_parser.add_argument("--account", required=True, help="账号标识，见 list 输出")
    export_parser.add_argument("--out", default="./out", help="导出目录，默认 ./out")
    export_parser.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
