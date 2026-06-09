from database import get_db
from datetime import datetime, timedelta, date
import calendar


# ─────────────────────────────────────────────
# 관리자
# ─────────────────────────────────────────────

def get_admin_by_username(username):
    conn = get_db()
    row = conn.execute("SELECT * FROM admin WHERE username=?", (username,)).fetchone()
    conn.close()
    return row


# ─────────────────────────────────────────────
# 지점
# ─────────────────────────────────────────────

def get_all_branches():
    conn = get_db()
    rows = conn.execute("SELECT * FROM branch ORDER BY is_metro DESC, region, name").fetchall()
    conn.close()
    return rows


def get_branch(branch_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM branch WHERE id=?", (branch_id,)).fetchone()
    conn.close()
    return row


def get_branch_by_name(name):
    conn = get_db()
    row = conn.execute("SELECT * FROM branch WHERE name=?", (name,)).fetchone()
    conn.close()
    return row


def upsert_branch(name, region, is_metro, sales_staff, ops_staff, address=None, branch_id=None):
    conn = get_db()
    if branch_id:
        conn.execute(
            "UPDATE branch SET name=?, region=?, is_metro=?, sales_staff=?, ops_staff=?, address=? WHERE id=?",
            (name, region, is_metro, sales_staff, ops_staff, address, branch_id)
        )
    else:
        conn.execute(
            "INSERT INTO branch (name, region, is_metro, sales_staff, ops_staff, address) VALUES (?,?,?,?,?,?)",
            (name, region, is_metro, sales_staff, ops_staff, address)
        )
    conn.commit()
    conn.close()


def delete_branch(branch_id):
    conn = get_db()
    conn.execute("DELETE FROM branch WHERE id=?", (branch_id,))
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 파견전문직
# ─────────────────────────────────────────────

def get_all_specialists():
    conn = get_db()
    rows = conn.execute("""
        SELECT s.*, b.name AS home_branch_name
        FROM specialist s
        LEFT JOIN branch b ON s.home_branch_id = b.id
        ORDER BY s.name
    """).fetchall()
    conn.close()
    return rows


def get_specialist(spec_id):
    conn = get_db()
    row = conn.execute("""
        SELECT s.*, b.name AS home_branch_name
        FROM specialist s
        LEFT JOIN branch b ON s.home_branch_id = b.id
        WHERE s.id=?
    """, (spec_id,)).fetchone()
    conn.close()
    return row


def get_specialist_by_name(name):
    conn = get_db()
    row = conn.execute("SELECT * FROM specialist WHERE name=?", (name,)).fetchone()
    conn.close()
    return row


def upsert_specialist(name, home_branch_id, home_address, metro_only='N', spec_id=None):
    conn = get_db()
    if spec_id:
        conn.execute(
            "UPDATE specialist SET name=?, home_branch_id=?, home_address=?, metro_only=? WHERE id=?",
            (name, home_branch_id, home_address, metro_only, spec_id)
        )
    else:
        conn.execute(
            "INSERT INTO specialist (name, home_branch_id, home_address, metro_only) VALUES (?,?,?,?)",
            (name, home_branch_id, home_address, metro_only)
        )
    conn.commit()
    conn.close()


def delete_specialist(spec_id):
    conn = get_db()
    conn.execute("DELETE FROM specialist WHERE id=?", (spec_id,))
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 이동시간
# ─────────────────────────────────────────────

def get_all_travel_times():
    conn = get_db()
    rows = conn.execute("""
        SELECT tt.*, s.name AS spec_name, b.name AS branch_name
        FROM travel_time tt
        JOIN specialist s ON tt.specialist_id = s.id
        JOIN branch b ON tt.branch_id = b.id
        ORDER BY s.name, b.name
    """).fetchall()
    conn.close()
    return rows


def get_travel_time(spec_id, branch_id):
    conn = get_db()
    row = conn.execute(
        "SELECT minutes FROM travel_time WHERE specialist_id=? AND branch_id=?",
        (spec_id, branch_id)
    ).fetchone()
    conn.close()
    return row["minutes"] if row else None


def upsert_travel_time(spec_id, branch_id, minutes):
    conn = get_db()
    conn.execute("""
        INSERT INTO travel_time (specialist_id, branch_id, minutes) VALUES (?,?,?)
        ON CONFLICT(specialist_id, branch_id) DO UPDATE SET minutes=excluded.minutes
    """, (spec_id, branch_id, minutes))
    conn.commit()
    conn.close()


def delete_travel_time(tt_id):
    conn = get_db()
    conn.execute("DELETE FROM travel_time WHERE id=?", (tt_id,))
    conn.commit()
    conn.close()


def auto_fill_travel_times(spec_id=None, overwrite=False):
    """
    구글맵으로 이동시간을 일괄 계산해 저장.
    - spec_id 가 주어지면 그 사람만, 없으면 전체 파견전문직 대상.
    - overwrite=False 면 이미 등록된 (사람,지점) 조합은 건너뜀.
    반환: 결과 요약 dict
    """
    from maps_helper import get_transit_minutes

    # 대상 파견전문직
    if spec_id:
        specs = [get_specialist(spec_id)]
        specs = [s for s in specs if s]
    else:
        specs = get_all_specialists()

    branches = get_all_branches()

    success, skipped, failed = 0, 0, 0
    errors = []

    conn = get_db()
    # 기존 등록된 (spec,branch) 조합 미리 조회
    existing = set()
    for r in conn.execute("SELECT specialist_id, branch_id FROM travel_time").fetchall():
        existing.add((r["specialist_id"], r["branch_id"]))

    for s in specs:
        home = (s["home_address"] or "").strip()
        if not home:
            errors.append(f"{s['name']}: 자택 주소가 없어 건너뜀")
            failed += 1
            continue

        for b in branches:
            # 이미 있고 덮어쓰기 안 함 → 건너뜀
            if not overwrite and (s["id"], b["id"]) in existing:
                skipped += 1
                continue

            dest = (b["address"] or "").strip()
            if not dest:
                errors.append(f"{b['name']}: 지점 주소가 없어 건너뜀")
                failed += 1
                continue

            minutes, err = get_transit_minutes(home, dest)
            if err:
                errors.append(f"{s['name']}→{b['name']}: {err}")
                failed += 1
                continue

            conn.execute("""
                INSERT INTO travel_time (specialist_id, branch_id, minutes) VALUES (?,?,?)
                ON CONFLICT(specialist_id, branch_id) DO UPDATE SET minutes=excluded.minutes
            """, (s["id"], b["id"], minutes))
            success += 1

    conn.commit()
    conn.close()

    return {
        "success": success,
        "skipped": skipped,
        "failed": failed,
        "errors": errors[:10],  # 처음 10개만
    }


# ─────────────────────────────────────────────
# 휴가 일정
# ─────────────────────────────────────────────

def get_all_leaves():
    conn = get_db()
    rows = conn.execute("""
        SELECT l.*, s.name AS spec_name
        FROM leave l
        JOIN specialist s ON l.specialist_id = s.id
        ORDER BY l.leave_date DESC, s.name
    """).fetchall()
    conn.close()
    return rows


def get_leaves_for_date(date_str):
    """특정 날짜에 휴가인 specialist_id 목록 반환"""
    conn = get_db()
    rows = conn.execute(
        "SELECT specialist_id FROM leave WHERE leave_date=?", (date_str,)
    ).fetchall()
    conn.close()
    return [r["specialist_id"] for r in rows]


def add_leave(spec_id, leave_date):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO leave (specialist_id, leave_date) VALUES (?,?)",
            (spec_id, leave_date)
        )
        conn.commit()
    except Exception:
        pass
    conn.close()


def add_leave_range(spec_id, start_date, end_date, include_weekend=False):
    """
    시작일~종료일 사이의 날짜를 휴가로 일괄 등록.
    include_weekend=False 이면 주말(토·일)은 제외.
    반환: 등록된 날짜 수
    """
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError:
        return 0
    if end < start:
        start, end = end, start

    conn = get_db()
    count = 0
    cur = start
    while cur <= end:
        # weekday(): 월=0 ... 토=5, 일=6
        if include_weekend or cur.weekday() < 5:
            try:
                conn.execute(
                    "INSERT INTO leave (specialist_id, leave_date) VALUES (?,?)",
                    (spec_id, cur.strftime("%Y-%m-%d"))
                )
                count += 1
            except Exception:
                pass  # 이미 등록된 날짜(UNIQUE 충돌)는 무시
        cur += timedelta(days=1)
    conn.commit()
    conn.close()
    return count


def delete_leave(leave_id):
    conn = get_db()
    conn.execute("DELETE FROM leave WHERE id=?", (leave_id,))
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 파견 요청
# ─────────────────────────────────────────────

def get_all_requests():
    conn = get_db()
    rows = conn.execute("""
        SELECT dr.*, b.name AS branch_name, b.is_metro, b.sales_staff, b.ops_staff
        FROM dispatch_request dr
        JOIN branch b ON dr.branch_id = b.id
        ORDER BY dr.request_date DESC, b.name
    """).fetchall()
    conn.close()
    return rows


def get_requests_for_date(date_str):
    conn = get_db()
    rows = conn.execute("""
        SELECT dr.*, b.name AS branch_name, b.is_metro, b.sales_staff, b.ops_staff
        FROM dispatch_request dr
        JOIN branch b ON dr.branch_id = b.id
        WHERE dr.request_date=?
        ORDER BY b.name
    """, (date_str,)).fetchall()
    conn.close()
    return rows


def add_request(request_date, branch_id, on_leave_names=""):
    conn = get_db()
    try:
        # 같은 날짜+지점이 이미 있으면 휴가자만 업데이트, 없으면 신규
        conn.execute("""
            INSERT INTO dispatch_request (request_date, branch_id, on_leave_names)
            VALUES (?,?,?)
            ON CONFLICT(request_date, branch_id) DO UPDATE SET
                on_leave_names=excluded.on_leave_names
        """, (request_date, branch_id, on_leave_names))
        conn.commit()
    except Exception:
        pass
    conn.close()


def delete_request(req_id):
    conn = get_db()
    try:
        # 이 요청에 딸린 배정 id들을 먼저 찾아 이력→배정→요청 순으로 정리
        arows = conn.execute(
            "SELECT id FROM assignment WHERE request_id=?", (req_id,)
        ).fetchall()
        for a in arows:
            conn.execute("DELETE FROM assignment_change WHERE assignment_id=?", (a["id"],))
        conn.execute("DELETE FROM assignment WHERE request_id=?", (req_id,))
        conn.execute("DELETE FROM dispatch_request WHERE id=?", (req_id,))
        conn.commit()
    finally:
        conn.close()


def delete_requests_bulk(req_ids):
    """여러 파견 요청을 한 번에 삭제 (딸린 배정·이력도 함께 정리)"""
    if not req_ids:
        return 0
    conn = get_db()
    count = 0
    try:
        for req_id in req_ids:
            arows = conn.execute(
                "SELECT id FROM assignment WHERE request_id=?", (req_id,)
            ).fetchall()
            for a in arows:
                conn.execute("DELETE FROM assignment_change WHERE assignment_id=?", (a["id"],))
            conn.execute("DELETE FROM assignment WHERE request_id=?", (req_id,))
            cur = conn.execute("DELETE FROM dispatch_request WHERE id=?", (req_id,))
            count += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return count



def get_request(req_id):
    conn = get_db()
    row = conn.execute("""
        SELECT dr.*, b.name AS branch_name
        FROM dispatch_request dr
        JOIN branch b ON dr.branch_id = b.id
        WHERE dr.id=?
    """, (req_id,)).fetchone()
    conn.close()
    return row


def update_request(req_id, request_date, branch_id, on_leave_names=""):
    """파견 요청 수정"""
    conn = get_db()
    conn.execute(
        "UPDATE dispatch_request SET request_date=?, branch_id=?, on_leave_names=? WHERE id=?",
        (request_date, branch_id, on_leave_names, req_id)
    )
    conn.commit()
    conn.close()


def add_request_range(start_date, end_date, branch_id, on_leave_names="", include_weekend=False):
    """
    시작일~종료일 사이의 평일에 같은 지점 요청을 일괄 등록.
    공휴일(설정에 등록된 날)은 제외한다.
    휴가자는 기간 내내 동일 적용.
    반환: (등록 건수, 건너뛴 공휴일 수)
    """
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError:
        return 0, 0
    if end < start:
        start, end = end, start

    conn = get_db()
    # 기간에 걸친 모든 공휴일 한 번에 조회
    hol_rows = conn.execute(
        "SELECT holiday_date FROM holiday WHERE holiday_date >= ? AND holiday_date <= ?",
        (start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    ).fetchall()
    holidays = set(h["holiday_date"] for h in hol_rows)

    count = 0
    holiday_skipped = 0
    cur = start
    while cur <= end:
        ds = cur.strftime("%Y-%m-%d")
        is_weekday = cur.weekday() < 5
        if (include_weekend or is_weekday):
            if ds in holidays:
                holiday_skipped += 1   # 공휴일은 등록하지 않음
            else:
                try:
                    conn.execute("""
                        INSERT INTO dispatch_request (request_date, branch_id, on_leave_names)
                        VALUES (?,?,?)
                        ON CONFLICT(request_date, branch_id) DO UPDATE SET
                            on_leave_names=excluded.on_leave_names
                    """, (ds, branch_id, on_leave_names))
                    count += 1
                except Exception:
                    pass
        cur += timedelta(days=1)
    conn.commit()
    conn.close()
    return count, holiday_skipped


# ─────────────────────────────────────────────
# 공휴일
# ─────────────────────────────────────────────

def get_all_holidays():
    conn = get_db()
    rows = conn.execute("SELECT * FROM holiday ORDER BY holiday_date DESC").fetchall()
    conn.close()
    return rows


def get_holidays_in_month(year_month):
    """해당 월의 공휴일 날짜 집합 반환"""
    conn = get_db()
    rows = conn.execute(
        "SELECT holiday_date FROM holiday WHERE substr(holiday_date,1,7)=?",
        (year_month,)
    ).fetchall()
    conn.close()
    return set(r["holiday_date"] for r in rows)


def add_holiday(holiday_date, name=""):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO holiday (holiday_date, name) VALUES (?,?) "
            "ON CONFLICT(holiday_date) DO UPDATE SET name=excluded.name",
            (holiday_date, name)
        )
        conn.commit()
    except Exception:
        pass
    conn.close()


def delete_holiday(holiday_id):
    conn = get_db()
    conn.execute("DELETE FROM holiday WHERE id=?", (holiday_id,))
    conn.commit()
    conn.close()


def get_request_dates():
    conn = get_db()
    rows = conn.execute(
        "SELECT DISTINCT request_date FROM dispatch_request ORDER BY request_date DESC"
    ).fetchall()
    conn.close()
    return [r["request_date"] for r in rows]


def get_request_months():
    """요청이 존재하는 월 목록 반환 (예: ['2026-07', '2026-08'])"""
    conn = get_db()
    rows = conn.execute(
        "SELECT DISTINCT substr(request_date,1,7) AS m FROM dispatch_request ORDER BY m DESC"
    ).fetchall()
    conn.close()
    return [r["m"] for r in rows]


def get_weeks_of_month(year_month):
    """
    'YYYY-MM' 을 받아 월요일 시작 기준 주차 목록을 반환.
    각 주차는 그 주에 포함된 평일(월~금)만 담는다.
    반환 예:
      [{'label':'1주차 (07-01~07-03)', 'dates':['2026-07-01', ...]}, ...]
    """
    year, month = int(year_month[:4]), int(year_month[5:7])
    num_days = calendar.monthrange(year, month)[1]

    weeks = []
    current = []
    week_no = 0
    for day in range(1, num_days + 1):
        d = date(year, month, day)
        weekday = d.weekday()  # 월=0 ... 일=6
        # 평일만 수집
        if weekday < 5:
            current.append(d)
        # 일요일이거나 월말이면 한 주 마감
        if weekday == 6 or day == num_days:
            if current:
                week_no += 1
                start = current[0].strftime("%m-%d")
                end = current[-1].strftime("%m-%d")
                weeks.append({
                    "label": f"{week_no}주차 ({start}~{end})",
                    "dates": [x.strftime("%Y-%m-%d") for x in current],
                })
                current = []
    return weeks


def get_request_dates_in(date_list):
    """주어진 날짜들 중 실제 파견 요청이 있는 날짜만 반환"""
    if not date_list:
        return []
    conn = get_db()
    placeholders = ",".join("?" * len(date_list))
    rows = conn.execute(
        f"SELECT DISTINCT request_date FROM dispatch_request "
        f"WHERE request_date IN ({placeholders}) ORDER BY request_date",
        list(date_list)
    ).fetchall()
    conn.close()
    return [r["request_date"] for r in rows]


def get_dates_in_month(year_month):
    """해당 월의 평일(월~금) 전체 날짜 목록 ('YYYY-MM-DD')"""
    year, month = int(year_month[:4]), int(year_month[5:7])
    num_days = calendar.monthrange(year, month)[1]
    result = []
    for day in range(1, num_days + 1):
        d = date(year, month, day)
        if d.weekday() < 5:
            result.append(d.strftime("%Y-%m-%d"))
    return result


def get_calendar_data(year_month):
    """
    달력 화면용 데이터.
    해당 월의 모든 파견 요청과 배정 상태를 날짜별로 묶어서 반환.
    반환 형태:
      {
        '2026-07-03': {
            'total': 3, 'done': 2, 'fail': 1, 'pending': 0,
            'items': [
              {'branch_name':'강남금융센터', 'spec_name':'홍길동', 'status':'배정완료'},
              ...
            ]
        }, ...
      }
    """
    conn = get_db()
    rows = conn.execute("""
        SELECT dr.request_date, dr.id AS request_id, dr.status AS req_status,
               dr.on_leave_names, dr.branch_id,
               b.name AS branch_name,
               a.status AS assign_status,
               s.name AS spec_name,
               CASE WHEN s.home_branch_id = dr.branch_id THEN 1 ELSE 0 END AS is_home
        FROM dispatch_request dr
        JOIN branch b ON dr.branch_id = b.id
        LEFT JOIN assignment a ON a.request_id = dr.id
        LEFT JOIN specialist s ON a.specialist_id = s.id
        WHERE substr(dr.request_date,1,7) = ?
        ORDER BY dr.request_date, b.name
    """, (year_month,)).fetchall()
    conn.close()

    data = {}
    for r in rows:
        d = r["request_date"]
        if d not in data:
            data[d] = {"total": 0, "done": 0, "fail": 0, "pending": 0, "req_list": []}

        # 상태 판정: 배정 결과가 있으면 그 상태, 없으면 '대기'
        if r["assign_status"] == "배정완료":
            status = "배정완료"
            data[d]["done"] += 1
        elif r["assign_status"] == "배정불가":
            status = "배정불가"
            data[d]["fail"] += 1
        else:
            status = "대기"
            data[d]["pending"] += 1

        data[d]["total"] += 1
        data[d]["req_list"].append({
            "branch_name": r["branch_name"],
            "branch_id": r["branch_id"],
            "spec_name": r["spec_name"],
            "status": status,
            "on_leave_names": r["on_leave_names"] or "",
            "is_home": r["is_home"] == 1,
        })
    return data


def get_calendar_months():
    """달력에서 선택 가능한 월 목록 (요청 있는 월 + 이번 달 보장)"""
    conn = get_db()
    rows = conn.execute(
        "SELECT DISTINCT substr(request_date,1,7) AS m FROM dispatch_request"
    ).fetchall()
    conn.close()
    months = set(r["m"] for r in rows)
    months.add(datetime.now().strftime("%Y-%m"))  # 이번 달은 항상 포함
    return sorted(months, reverse=True)


def build_calendar_grid(year_month, holidays=None):
    """
    월요일 시작, 월~일 7칸 격자.
    주말(토·일)과 공휴일 표시 정보를 함께 담는다.
    holidays: 공휴일 날짜 집합(set). None이면 빈 집합.
    반환: 주 단위 리스트. 각 칸은 None(다른 달) 또는
          {'date','day','is_weekend','is_holiday'}
    """
    if holidays is None:
        holidays = set()
    year, month = int(year_month[:4]), int(year_month[5:7])
    cal = calendar.Calendar(firstweekday=0)  # 0=월요일
    weeks = []
    for week in cal.monthdatescalendar(year, month):
        row = []
        for d in week:
            if d.month != month:
                row.append(None)
            else:
                ds = d.strftime("%Y-%m-%d")
                row.append({
                    "date": ds,
                    "day": d.day,
                    "is_weekend": d.weekday() >= 5,
                    "is_holiday": ds in holidays,
                })
        weeks.append(row)
    return weeks


def prev_next_month(year_month):
    """이전 달, 다음 달 'YYYY-MM' 반환"""
    year, month = int(year_month[:4]), int(year_month[5:7])
    # 이전 달
    if month == 1:
        prev = f"{year-1}-12"
    else:
        prev = f"{year}-{month-1:02d}"
    # 다음 달
    if month == 12:
        nxt = f"{year+1}-01"
    else:
        nxt = f"{year}-{month+1:02d}"
    return prev, nxt


def get_weekly_board(year_month):
    """
    업로드 파일과 같은 '세로형 주간 표' 데이터를 만든다.
    한 주(월~금)마다 날짜 헤더가 있고, 그 아래로
    (파견요청자 = 지점+휴가자, 파견자 = 배정자) 쌍이 세로로 쌓인다.

    반환 형태:
      {
        'weeks': [
          {
            'days': [  # 월~금 5개
              {'date':'2026-06-01', 'label':'6월 1일', 'is_holiday':False, 'is_weekend':False},
              ...
            ],
            'rows': [  # 이 주에서 가장 많은 요청 수만큼의 줄
              {  # 한 줄 = 각 요일의 (요청자/배정자) 한 칸씩
                'cells': [
                  {'requester':'은평 강보경', 'assignee':'황나영(주재점포)', 'status':'배정완료'},
                  {...}, ... (요일 수만큼)
                ]
              }, ...
            ]
          }, ...
        ],
        'holidays': set(...)
      }
    """
    holidays = get_holidays_in_month(year_month)
    cal_data = get_calendar_data(year_month)  # 날짜별 req_list 재사용

    year, month = int(year_month[:4]), int(year_month[5:7])
    cal = calendar.Calendar(firstweekday=0)  # 월요일 시작

    weeks = []
    for week in cal.monthdatescalendar(year, month):
        # 평일(월~금)만
        weekdays = [d for d in week if d.weekday() < 5]
        # 이 주에 현재 월 날짜가 하나도 없으면 건너뜀
        if not any(d.month == month for d in weekdays):
            continue

        days = []
        # 각 요일별로 branch_id → 항목 딕셔너리 구성
        day_maps = []   # [{branch_id: item, ...}, ...] 요일 순
        branch_order = []  # 지점이 처음 등장한 순서 (행 순서 결정)

        for d in weekdays:
            ds = d.strftime("%Y-%m-%d")
            in_month = (d.month == month)
            label = f"{d.month}월 {d.day}일" if in_month else ""
            days.append({
                "date": ds if in_month else "",
                "label": label,
                "is_holiday": ds in holidays,
                "is_weekend": False,
                "in_month": in_month,
            })

            day_map = {}
            if in_month and ds in cal_data:
                for it in cal_data[ds]["req_list"]:
                    bid = it["branch_id"]
                    # 파견요청자 = "지점명 휴가자"
                    requester = it["branch_name"]
                    if it["on_leave_names"]:
                        requester = f"{it['branch_name']} {it['on_leave_names']}"
                    # 파견자 표시
                    if it["status"] == "배정불가":
                        assignee = "X"
                    elif it["status"] == "대기" or not it["spec_name"]:
                        assignee = ""
                    else:
                        assignee = it["spec_name"]
                        if it.get("is_home"):
                            assignee += "(주재점포)"
                    day_map[bid] = {
                        "requester": requester,
                        "assignee": assignee,
                        "status": it["status"],
                    }
                    if bid not in branch_order:
                        branch_order.append(bid)
            day_maps.append(day_map)

        # ── 행 압축: 날짜가 겹치지 않으면 같은 행에 끼워넣기 ──
        ncols = len(weekdays)

        # 지점별 일정 구성: bid → {요일인덱스: 항목}
        branch_schedule = {}
        for di in range(ncols):
            for bid, item in day_maps[di].items():
                branch_schedule.setdefault(bid, {})[di] = item

        # 각 행은 ncols 칸짜리 슬롯. 빈 행부터 훑어 들어갈 자리를 찾음
        rows_slots = []   # 각 원소: {요일인덱스: 항목}
        for bid in branch_order:
            sched = branch_schedule[bid]
            used_cols = set(sched.keys())
            placed = False
            for slot in rows_slots:
                # 이 행에서 사용 중인 요일과 겹치지 않으면 끼워넣기
                if not (used_cols & set(slot.keys())):
                    slot.update(sched)
                    placed = True
                    break
            if not placed:
                rows_slots.append(dict(sched))

        # 슬롯을 화면용 셀 배열로 변환
        rows = []
        for slot in rows_slots:
            cells = []
            for di in range(ncols):
                cell = slot.get(di)
                if cell:
                    cells.append(cell)
                else:
                    cells.append({"requester": "", "assignee": "", "status": "none"})
            rows.append({"cells": cells})

        weeks.append({"days": days, "rows": rows})

    return {"weeks": weeks, "holidays": holidays}


# ─────────────────────────────────────────────
# 배정 결과
# ─────────────────────────────────────────────

def get_assignments_for_date(date_str):
    conn = get_db()
    rows = conn.execute("""
        SELECT a.*, dr.request_date, dr.branch_id,
               b.name AS branch_name, b.is_metro, b.ops_staff, b.sales_staff,
               s.name AS spec_name
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN branch b ON dr.branch_id = b.id
        LEFT JOIN specialist s ON a.specialist_id = s.id
        WHERE dr.request_date=?
        ORDER BY b.name
    """, (date_str,)).fetchall()
    conn.close()
    return rows


def get_all_assignments():
    conn = get_db()
    rows = conn.execute("""
        SELECT a.*, dr.request_date, b.name AS branch_name,
               s.name AS spec_name
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN branch b ON dr.branch_id = b.id
        LEFT JOIN specialist s ON a.specialist_id = s.id
        ORDER BY dr.request_date DESC, b.name
    """).fetchall()
    conn.close()
    return rows


def get_assignment_by_request(request_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM assignment WHERE request_id=?", (request_id,)).fetchone()
    conn.close()
    return row


def save_assignment(request_id, specialist_id, status, reason, travel_minutes, recent_count):
    conn = get_db()
    existing = conn.execute("SELECT id FROM assignment WHERE request_id=?", (request_id,)).fetchone()
    if existing:
        conn.execute("""
            UPDATE assignment SET specialist_id=?, status=?, reason=?, travel_minutes=?, recent_count=?
            WHERE request_id=?
        """, (specialist_id, status, reason, travel_minutes, recent_count, request_id))
    else:
        conn.execute("""
            INSERT INTO assignment (request_id, specialist_id, status, reason, travel_minutes, recent_count)
            VALUES (?,?,?,?,?,?)
        """, (request_id, specialist_id, status, reason, travel_minutes, recent_count))
    conn.commit()
    assignment_id = conn.execute("SELECT id FROM assignment WHERE request_id=?", (request_id,)).fetchone()["id"]
    conn.close()
    return assignment_id


def update_assignment_specialist(assignment_id, after_spec_id):
    conn = get_db()
    conn.execute(
        "UPDATE assignment SET specialist_id=?, status='배정완료', reason='수동재배정' WHERE id=?",
        (after_spec_id, assignment_id)
    )
    conn.commit()
    conn.close()


def get_assignment_by_id(assignment_id):
    conn = get_db()
    row = conn.execute("""
        SELECT a.*, dr.request_date, b.name AS branch_name,
               s.name AS spec_name
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN branch b ON dr.branch_id = b.id
        LEFT JOIN specialist s ON a.specialist_id = s.id
        WHERE a.id=?
    """, (assignment_id,)).fetchone()
    conn.close()
    return row


# ─────────────────────────────────────────────
# 수동 재배정 이력
# ─────────────────────────────────────────────

def add_assignment_change(assignment_id, before_id, after_id, reason, changed_by):
    conn = get_db()
    conn.execute("""
        INSERT INTO assignment_change
        (assignment_id, before_specialist_id, after_specialist_id, change_reason, changed_by)
        VALUES (?,?,?,?,?)
    """, (assignment_id, before_id, after_id, reason, changed_by))
    conn.commit()
    conn.close()


def get_all_changes():
    conn = get_db()
    rows = conn.execute("""
        SELECT ac.*,
               a.id AS assign_id,
               dr.request_date,
               b.name AS branch_name,
               sb.name AS before_name,
               sa.name AS after_name
        FROM assignment_change ac
        JOIN assignment a ON ac.assignment_id = a.id
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN branch b ON dr.branch_id = b.id
        LEFT JOIN specialist sb ON ac.before_specialist_id = sb.id
        LEFT JOIN specialist sa ON ac.after_specialist_id = sa.id
        ORDER BY ac.changed_at DESC
    """).fetchall()
    conn.close()
    return rows


# ─────────────────────────────────────────────
# 통계
# ─────────────────────────────────────────────

def get_recent_count(spec_id, ref_date_str=None):
    """최근 3개월 배정 횟수"""
    conn = get_db()
    if ref_date_str is None:
        ref_date_str = datetime.now().strftime("%Y-%m-%d")
    ref = datetime.strptime(ref_date_str, "%Y-%m-%d")
    start = (ref - timedelta(days=90)).strftime("%Y-%m-%d")
    count = conn.execute("""
        SELECT COUNT(*) AS cnt
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        WHERE a.specialist_id=? AND a.status='배정완료'
          AND dr.request_date >= ? AND dr.request_date < ?
    """, (spec_id, start, ref_date_str)).fetchone()["cnt"]
    conn.close()
    return count


def get_stats_by_specialist():
    conn = get_db()
    rows = conn.execute("""
        SELECT s.id, s.name,
               COUNT(CASE WHEN a.status='배정완료' THEN 1 END) AS total_count,
               SUM(CASE WHEN a.status='배정완료'
                        AND dr.request_date >= date('now','-90 days') THEN 1 ELSE 0 END) AS recent_3m
        FROM specialist s
        LEFT JOIN assignment a ON a.specialist_id = s.id
        LEFT JOIN dispatch_request dr ON a.request_id = dr.id
        GROUP BY s.id, s.name
        ORDER BY total_count DESC
    """).fetchall()
    conn.close()
    return rows


def get_monthly_stats():
    conn = get_db()
    rows = conn.execute("""
        SELECT substr(dr.request_date,1,7) AS month,
               s.name AS spec_name,
               COUNT(*) AS cnt
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN specialist s ON a.specialist_id = s.id
        WHERE a.status='배정완료'
        GROUP BY month, s.name
        ORDER BY month, s.name
    """).fetchall()
    conn.close()
    return rows


def get_stats_by_branch():
    conn = get_db()
    rows = conn.execute("""
        SELECT b.name AS branch_name, b.is_metro,
               COUNT(dr.id) AS request_cnt,
               COUNT(CASE WHEN a.status='배정완료' THEN 1 END) AS assigned_cnt,
               COUNT(CASE WHEN a.status='배정불가' THEN 1 END) AS unassigned_cnt
        FROM branch b
        LEFT JOIN dispatch_request dr ON dr.branch_id = b.id
        LEFT JOIN assignment a ON a.request_id = dr.id
        GROUP BY b.id, b.name, b.is_metro
        HAVING request_cnt > 0
        ORDER BY request_cnt DESC
    """).fetchall()
    conn.close()
    return rows


def get_metro_stats():
    conn = get_db()
    rows = conn.execute("""
        SELECT b.is_metro,
               COUNT(CASE WHEN a.status='배정완료' THEN 1 END) AS cnt
        FROM assignment a
        JOIN dispatch_request dr ON a.request_id = dr.id
        JOIN branch b ON dr.branch_id = b.id
        GROUP BY b.is_metro
    """).fetchall()
    conn.close()
    return rows


def get_monthly_total():
    conn = get_db()
    rows = conn.execute("""
        SELECT substr(dr.request_date,1,7) AS month,
               COUNT(dr.id) AS total_req,
               COUNT(CASE WHEN a.status='배정완료' THEN 1 END) AS assigned,
               COUNT(CASE WHEN a.status='배정불가' THEN 1 END) AS unassigned
        FROM dispatch_request dr
        LEFT JOIN assignment a ON a.request_id = dr.id
        GROUP BY month
        ORDER BY month
    """).fetchall()
    conn.close()
    return rows


def get_manual_change_count():
    conn = get_db()
    row = conn.execute("SELECT COUNT(*) AS cnt FROM assignment_change").fetchone()
    conn.close()
    return row["cnt"]


def get_dashboard_summary():
    conn = get_db()
    today = datetime.now().strftime("%Y-%m-%d")
    # 오늘 요청 수
    today_req = conn.execute(
        "SELECT COUNT(*) AS cnt FROM dispatch_request WHERE request_date=?", (today,)
    ).fetchone()["cnt"]
    # 오늘 배정완료 수
    today_done = conn.execute("""
        SELECT COUNT(*) AS cnt FROM assignment a
        JOIN dispatch_request dr ON a.request_id=dr.id
        WHERE dr.request_date=? AND a.status='배정완료'
    """, (today,)).fetchone()["cnt"]
    # 미처리 요청 (배정이 없는 요청)
    pending = conn.execute("""
        SELECT COUNT(*) AS cnt FROM dispatch_request dr
        LEFT JOIN assignment a ON a.request_id=dr.id
        WHERE a.id IS NULL
    """).fetchone()["cnt"]
    # 전체 배정불가 수
    unassigned = conn.execute(
        "SELECT COUNT(*) AS cnt FROM assignment WHERE status='배정불가'"
    ).fetchone()["cnt"]
    conn.close()
    return {
        "today_req": today_req,
        "today_done": today_done,
        "pending": pending,
        "unassigned": unassigned,
        "today": today
    }
