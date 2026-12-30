import threading
import time
import traceback
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

LOST = (psycopg.OperationalError, psycopg.InterfaceError)       # 연결이 끊겼거나 DB가 꺼짐


def trace(log, what, e):
    """오류의 종류와 자리만 적는다. 오류 글에는 직원이 쓴 글이나 매뉴얼 내용이 섞여 있을 수 있어 남기지 않는다."""
    log.error("%s: %s\n%s", what, type(e).__name__, "".join(traceback.format_tb(e.__traceback__)))


class Problem(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


class Down(psycopg.OperationalError):
    """DB가 꺼진 것을 이미 알고 있어 기다리지 않고 바로 돌려보냄."""


class Database:
    def __init__(self, config):
        self.config, self.up, self.trouble = config, True, threading.Event()
        self._lock, self.active, self.pool = threading.Lock(), 0, None
        self.reopen()

    def reopen(self):
        old, config = self.pool, self.config
        self.pool = ConnectionPool(
            kwargs=config.dsn("academy_app", config.credentials["app"]) | {
                "row_factory": dict_row, "options": "-c search_path=academy,pg_catalog -c lock_timeout=8000"},
            min_size=2, max_size=16, timeout=6, check=ConnectionPool.check_connection, open=True)
        if old:
            old.close(timeout=1)

    @contextmanager
    def tx(self):
        """한 요청의 읽기·쓰기를 한 트랜잭션으로 묶는다. 예외가 나면 모두 되돌린다."""
        if not self.up:
            raise Down("DB가 꺼져 있습니다.")
        with self._lock:
            self.active += 1
        try:
            with self.pool.connection() as conn:
                yield conn
        except LOST:
            self.trouble.set()              # 지킴이가 바로 확인하게 한다
            raise
        finally:
            with self._lock:
                self.active -= 1

    def patiently(self, work):
        """뒤에서 도는 일이 다 만든 결과를 잃지 않게, DB가 돌아올 때까지 기다렸다 저장한다."""
        while True:
            try:
                with self.tx() as db:
                    return work(db)
            except LOST:
                time.sleep(1)


def one(db, query, args=(), missing="찾는 내용이 없습니다. 삭제되었거나 볼 수 없는 자료입니다."):
    row = db.execute(query, args).fetchone()
    if row is None:
        raise Problem(404, missing)
    return row
