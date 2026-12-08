"""F1 昵称登录：并发 10 次登录同一昵称，仅 1 次成功，账号表仅 1 行。"""

import concurrent.futures
import sys

import requests

from _common import BASE, cleanup, query, report

NICK = "race_nick"
THREADS = 10


def try_login(_):
    session = requests.Session()
    resp = session.post(
        BASE + "/login", data={"nickname": NICK}, allow_redirects=False
    )
    return resp.status_code


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=THREADS) as pool:
        codes = list(pool.map(try_login, range(THREADS)))

    success = sum(1 for code in codes if code == 302)
    rejected = sum(1 for code in codes if code == 409)
    rows = query("SELECT COUNT(*) AS c FROM account WHERE nickname = %s", (NICK,))[0]["c"]

    ok = report(
        "F1 并发昵称唯一",
        success == 1 and rows == 1,
        "并发={} 成功={} 拒绝={} 账号表行数={}".format(THREADS, success, rejected, rows),
    )
    cleanup(NICK)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
