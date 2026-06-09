import sqlite3
import os
from werkzeug.security import generate_password_hash

DB_PATH = os.environ.get("DB_PATH", "dispatch.db")


def get_db():
    # timeout: DB가 잠겨 있으면 최대 10초까지 기다렸다 재시도 (database is locked 방지)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # WAL 모드: 읽기/쓰기가 동시에 일어나도 충돌이 적어 잠금 오류가 크게 줄어듦
    conn.execute("PRAGMA journal_mode = WAL")
    # busy_timeout: 잠금 대기 시간(밀리초) 추가 보장
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    # 관리자 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )
    """)

    # 지점 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS branch (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            region TEXT NOT NULL,
            is_metro TEXT NOT NULL DEFAULT 'N',
            sales_staff INTEGER NOT NULL DEFAULT 0,
            ops_staff INTEGER NOT NULL DEFAULT 0,
            address TEXT
        )
    """)

    # 기존 DB에 address 칼럼이 없으면 추가 (구버전 호환)
    bcols = [r["name"] for r in c.execute("PRAGMA table_info(branch)").fetchall()]
    if "address" not in bcols:
        c.execute("ALTER TABLE branch ADD COLUMN address TEXT")

    # 파견전문직 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS specialist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            home_branch_id INTEGER,
            home_address TEXT,
            metro_only TEXT NOT NULL DEFAULT 'N',
            FOREIGN KEY (home_branch_id) REFERENCES branch(id)
        )
    """)

    # 기존 DB에 metro_only 칼럼이 없으면 추가 (구버전 호환)
    cols = [r["name"] for r in c.execute("PRAGMA table_info(specialist)").fetchall()]
    if "metro_only" not in cols:
        c.execute("ALTER TABLE specialist ADD COLUMN metro_only TEXT NOT NULL DEFAULT 'N'")

    # 이동시간 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS travel_time (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            specialist_id INTEGER NOT NULL,
            branch_id INTEGER NOT NULL,
            minutes INTEGER NOT NULL,
            FOREIGN KEY (specialist_id) REFERENCES specialist(id) ON DELETE CASCADE,
            FOREIGN KEY (branch_id) REFERENCES branch(id) ON DELETE CASCADE,
            UNIQUE(specialist_id, branch_id)
        )
    """)

    # 휴가 일정 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS leave (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            specialist_id INTEGER NOT NULL,
            leave_date TEXT NOT NULL,
            FOREIGN KEY (specialist_id) REFERENCES specialist(id) ON DELETE CASCADE,
            UNIQUE(specialist_id, leave_date)
        )
    """)

    # 파견 요청 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS dispatch_request (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_date TEXT NOT NULL,
            branch_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT '대기',
            on_leave_names TEXT,
            FOREIGN KEY (branch_id) REFERENCES branch(id),
            UNIQUE(request_date, branch_id)
        )
    """)

    # 기존 DB에 on_leave_names 칼럼이 없으면 추가 (구버전 호환)
    rcols = [r["name"] for r in c.execute("PRAGMA table_info(dispatch_request)").fetchall()]
    if "on_leave_names" not in rcols:
        c.execute("ALTER TABLE dispatch_request ADD COLUMN on_leave_names TEXT")

    # 배정 결과 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS assignment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL UNIQUE,
            specialist_id INTEGER,
            status TEXT NOT NULL DEFAULT '배정불가',
            reason TEXT,
            travel_minutes INTEGER,
            recent_count INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (request_id) REFERENCES dispatch_request(id) ON DELETE CASCADE,
            FOREIGN KEY (specialist_id) REFERENCES specialist(id)
        )
    """)

    # 수동 재배정 이력 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS assignment_change (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_id INTEGER NOT NULL,
            before_specialist_id INTEGER,
            after_specialist_id INTEGER,
            change_reason TEXT,
            changed_by TEXT,
            changed_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (assignment_id) REFERENCES assignment(id) ON DELETE CASCADE,
            FOREIGN KEY (before_specialist_id) REFERENCES specialist(id),
            FOREIGN KEY (after_specialist_id) REFERENCES specialist(id)
        )
    """)

    # 공휴일 테이블 (관리자가 직접 등록)
    c.execute("""
        CREATE TABLE IF NOT EXISTS holiday (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            holiday_date TEXT NOT NULL UNIQUE,
            name TEXT
        )
    """)

    # ── 기존 DB 마이그레이션 ───────────────────────────────
    # 옛 버전의 assignment_change 는 ON DELETE CASCADE 가 없어
    # 파견 요청 삭제 시 FOREIGN KEY 오류가 났음. 이를 새 구조로 재구성.
    ac_sql_row = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='assignment_change'"
    ).fetchone()
    if ac_sql_row and "ON DELETE CASCADE" not in (ac_sql_row["sql"] or ""):
        # 외래키 검사를 잠시 끄고 안전하게 테이블 교체
        c.execute("PRAGMA foreign_keys = OFF")
        c.execute("ALTER TABLE assignment_change RENAME TO assignment_change_old")
        c.execute("""
            CREATE TABLE assignment_change (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment_id INTEGER NOT NULL,
                before_specialist_id INTEGER,
                after_specialist_id INTEGER,
                change_reason TEXT,
                changed_by TEXT,
                changed_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (assignment_id) REFERENCES assignment(id) ON DELETE CASCADE,
                FOREIGN KEY (before_specialist_id) REFERENCES specialist(id),
                FOREIGN KEY (after_specialist_id) REFERENCES specialist(id)
            )
        """)
        c.execute("""
            INSERT INTO assignment_change
                (id, assignment_id, before_specialist_id, after_specialist_id,
                 change_reason, changed_by, changed_at)
            SELECT id, assignment_id, before_specialist_id, after_specialist_id,
                   change_reason, changed_by, changed_at
            FROM assignment_change_old
        """)
        c.execute("DROP TABLE assignment_change_old")
        c.execute("PRAGMA foreign_keys = ON")
        print("assignment_change 테이블을 새 구조로 업데이트했습니다.")

    # 기본 관리자 계정 생성 (admin / admin1234)
    existing = c.execute("SELECT id FROM admin WHERE username='admin'").fetchone()
    if not existing:
        c.execute(
            "INSERT INTO admin (username, password_hash) VALUES (?, ?)",
            ("admin", generate_password_hash("admin1234"))
        )

    conn.commit()
    conn.close()
    print("DB 초기화 완료")
