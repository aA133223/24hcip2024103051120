import queue
import threading
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from app.config import Config


class MySQLPool:
    """极简连接池：复用连接，避免每次请求新建连接拖慢发送接口。"""

    def __init__(self, size=10):
        self._idle = queue.Queue(maxsize=size)
        self._size = size
        self._created = 0
        self._lock = threading.Lock()

    @staticmethod
    def _connect():
        return pymysql.connect(
            host=Config.MYSQL_HOST,
            port=Config.MYSQL_PORT,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD,
            database=Config.MYSQL_DATABASE,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
            connect_timeout=3,
            read_timeout=5,
            write_timeout=5,
        )

    def acquire(self):
        try:
            conn = self._idle.get_nowait()
        except queue.Empty:
            with self._lock:
                if self._created < self._size:
                    conn = self._connect()
                    self._created += 1
                    return conn
            conn = self._idle.get(timeout=3)
        try:
            conn.ping(reconnect=True)
        except Exception:
            conn.close()
            conn = self._connect()
        return conn

    def release(self, conn):
        try:
            self._idle.put_nowait(conn)
        except queue.Full:
            conn.close()
            with self._lock:
                self._created -= 1


pool = MySQLPool()


@contextmanager
def get_conn():
    conn = pool.acquire()
    try:
        yield conn
    finally:
        pool.release(conn)


@contextmanager
def transaction():
    """写操作统一入口：正常提交，异常回滚。"""
    with get_conn() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def ping():
    """健康探测：MySQL 不可用时服务层据此降级。"""
    try:
        conn = pool.acquire()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            conn.commit()
        finally:
            pool.release(conn)
        return True
    except Exception:
        return False
