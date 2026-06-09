"""
엑셀 업로드 / 다운로드 핸들러
"""

import io
import os
from datetime import datetime

import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from database import get_db
import models


# ─────────────────────────────────────────────
# 공통 스타일 헬퍼
# ─────────────────────────────────────────────

HEADER_FILL = PatternFill("solid", fgColor="1B3A6B")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
ALT_FILL = PatternFill("solid", fgColor="EEF2FF")
BORDER = Border(
    left=Side(style="thin", color="CCCCCC"),
    right=Side(style="thin", color="CCCCCC"),
    top=Side(style="thin", color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)


def _style_sheet(ws, headers):
    """헤더 스타일 + 열 너비 자동 조정"""
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = max(len(str(header)) * 2.2, 14)
    ws.row_dimensions[1].height = 22

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for i, cell in enumerate(row):
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center")
            if cell.row % 2 == 0:
                cell.fill = ALT_FILL


def _make_response_bytes(wb):
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


# ─────────────────────────────────────────────
# 다운로드
# ─────────────────────────────────────────────

def download_branches():
    branches = models.get_all_branches()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "지점정보"
    headers = ["지점명", "지역", "수도권여부", "영업직원수", "업무직원수", "주소"]
    ws.append(headers)
    for b in branches:
        ws.append([b["name"], b["region"], b["is_metro"], b["sales_staff"], b["ops_staff"],
                   b["address"] if "address" in b.keys() else ""])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_specialists():
    specs = models.get_all_specialists()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "파견전문직"
    headers = ["이름", "주재점포", "자택주소", "수도권전용(Y/N)"]
    ws.append(headers)
    for s in specs:
        ws.append([s["name"], s["home_branch_name"] or "", s["home_address"] or "",
                   s["metro_only"] if "metro_only" in s.keys() else "N"])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_travel_times():
    tts = models.get_all_travel_times()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "이동시간"
    headers = ["파견전문직명", "지점명", "이동시간(분)"]
    ws.append(headers)
    for t in tts:
        ws.append([t["spec_name"], t["branch_name"], t["minutes"]])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_leaves():
    leaves = models.get_all_leaves()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "휴가일정"
    headers = ["파견전문직명", "휴가일자"]
    ws.append(headers)
    for l in leaves:
        ws.append([l["spec_name"], l["leave_date"]])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_requests():
    reqs = models.get_all_requests()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "파견요청"
    headers = ["요청일자", "지점명", "휴가자", "상태"]
    ws.append(headers)
    for r in reqs:
        leave_names = r["on_leave_names"] if "on_leave_names" in r.keys() else ""
        ws.append([r["request_date"], r["branch_name"], leave_names or "", r["status"]])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_assignments(date_str=None):
    assigns = models.get_all_assignments()
    if date_str:
        assigns = [a for a in assigns if a["request_date"] == date_str]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "배정결과"
    headers = ["배정일자", "지점명", "배정자", "배정상태", "배정사유", "이동시간(분)", "최근3개월횟수"]
    ws.append(headers)
    for a in assigns:
        ws.append([
            a["request_date"],
            a["branch_name"],
            a["spec_name"] or "배정불가",
            a["status"],
            a["reason"] or "",
            a["travel_minutes"] or "",
            a["recent_count"] if a["recent_count"] is not None else "",
        ])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_changes():
    changes = models.get_all_changes()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "수동재배정이력"
    headers = ["변경일시", "배정일자", "지점명", "변경전배정자", "변경후배정자", "변경사유", "변경관리자"]
    ws.append(headers)
    for c in changes:
        ws.append([
            c["changed_at"],
            c["request_date"],
            c["branch_name"],
            c["before_name"] or "",
            c["after_name"] or "",
            c["change_reason"] or "",
            c["changed_by"] or "",
        ])
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


def download_calendar(year_month):
    """파견 달력을 업로드 파일과 같은 '세로형 주간 표' 형식으로 엑셀 생성"""
    board = models.get_weekly_board(year_month)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"파견달력 {year_month}"

    # 스타일 정의
    title_font = Font(name="맑은 고딕", bold=True, size=16)
    head_font = Font(name="맑은 고딕", bold=True, size=11)
    base_font = Font(name="맑은 고딕", size=11)
    holiday_font = Font(name="맑은 고딕", bold=True, size=11, color="FF0000")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    fill_head = PatternFill("solid", fgColor="E7E6E6")      # 요일/날짜 헤더 회색
    fill_label = PatternFill("solid", fgColor="DDDDDD")     # 구분 라벨
    fill_home = PatternFill("solid", fgColor="DEEAF6")      # 주재점포(파랑 계열)
    fill_pending = PatternFill("solid", fgColor="FFFF00")   # 파견 미정(노랑)
    fill_cancel = PatternFill("solid", fgColor="FCE4D6")    # 파견 취소 X(주황 계열)
    thin = Side(style="thin", color="BBBBBB")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # 제목
    y, m = year_month[:4], int(year_month[5:7])
    ws.cell(row=1, column=2, value=f"파견 달력 ({y}.{m}.1~{y}.{m}월말)")
    ws.cell(row=1, column=2).font = title_font
    ws.merge_cells(start_row=1, start_column=2, end_row=1, end_column=7)

    # 범례
    ws.cell(row=2, column=2, value="주재점포").fill = fill_home
    ws.cell(row=2, column=3, value="파견 미정").fill = fill_pending
    ws.cell(row=2, column=4, value="파견 취소(X)").fill = fill_cancel
    for col in (2, 3, 4):
        ws.cell(row=2, column=col).font = head_font
        ws.cell(row=2, column=col).alignment = center

    # 열 너비
    ws.column_dimensions["A"].width = 3
    ws.column_dimensions["B"].width = 13
    for col in ["C", "D", "E", "F", "G"]:
        ws.column_dimensions[col].width = 22

    weekday_names = ["월", "화", "수", "목", "금"]
    r = 4  # 시작 행

    for wk in board["weeks"]:
        # 요일 헤더 행
        ws.cell(row=r, column=2, value="구분")
        for i, wd in enumerate(weekday_names):
            ws.cell(row=r, column=3 + i, value=wd)
        for col in range(2, 8):
            cell = ws.cell(row=r, column=col)
            cell.font = head_font
            cell.fill = fill_head
            cell.alignment = center
            cell.border = border
        r += 1

        # 날짜 행
        ws.cell(row=r, column=2, value="")
        for i, day in enumerate(wk["days"]):
            cell = ws.cell(row=r, column=3 + i, value=day["label"])
            cell.font = holiday_font if day["is_holiday"] else head_font
            cell.fill = fill_head
            cell.alignment = center
            cell.border = border
        ws.cell(row=r, column=2).fill = fill_head
        ws.cell(row=r, column=2).border = border
        r += 1

        # 파견요청자 / 파견자 쌍을 줄마다
        for row in wk["rows"]:
            # 각 칸의 상태별 색 결정 (요청자·파견자 공통 적용)
            def cell_fill(cd):
                if cd["status"] == "배정불가":
                    return fill_cancel
                if cd["status"] == "대기" and cd["requester"]:
                    return fill_pending
                if "(주재점포)" in (cd["assignee"] or ""):
                    return fill_home
                return None

            # 파견요청자 줄
            lc = ws.cell(row=r, column=2, value="파견요청자")
            lc.font = base_font; lc.fill = fill_label; lc.alignment = center; lc.border = border
            for i, cd in enumerate(row["cells"]):
                c = ws.cell(row=r, column=3 + i, value=cd["requester"])
                c.font = base_font
                c.alignment = center
                c.border = border
                f = cell_fill(cd)
                if f:
                    c.fill = f
            r += 1

            # 파견자 줄
            lc = ws.cell(row=r, column=2, value="파견자")
            lc.font = base_font; lc.fill = fill_label; lc.alignment = center; lc.border = border
            for i, cd in enumerate(row["cells"]):
                c = ws.cell(row=r, column=3 + i, value=cd["assignee"])
                c.font = base_font
                c.alignment = center
                c.border = border
                f = cell_fill(cd)
                if f:
                    c.fill = f
            r += 1

        r += 1  # 주 사이 빈 줄

    return _make_response_bytes(wb)


def download_stats():
    """통계 종합 엑셀 (시트 3개)"""
    wb = openpyxl.Workbook()

    # 시트1: 파견전문직별 통계
    ws1 = wb.active
    ws1.title = "전문직별통계"
    h1 = ["이름", "누적배정횟수", "최근3개월횟수"]
    ws1.append(h1)
    for row in models.get_stats_by_specialist():
        ws1.append([row["name"], row["total_count"], row["recent_3m"]])
    _style_sheet(ws1, h1)

    # 시트2: 지점별 통계
    ws2 = wb.create_sheet("지점별통계")
    h2 = ["지점명", "수도권여부", "요청횟수", "배정완료", "배정불가"]
    ws2.append(h2)
    for row in models.get_stats_by_branch():
        ws2.append([row["branch_name"], row["is_metro"], row["request_cnt"],
                    row["assigned_cnt"], row["unassigned_cnt"]])
    _style_sheet(ws2, h2)

    # 시트3: 월별 현황
    ws3 = wb.create_sheet("월별현황")
    h3 = ["월", "전체요청", "배정완료", "배정불가"]
    ws3.append(h3)
    for row in models.get_monthly_total():
        ws3.append([row["month"], row["total_req"], row["assigned"], row["unassigned"]])
    _style_sheet(ws3, h3)

    return _make_response_bytes(wb)


# ─────────────────────────────────────────────
# 업로드 템플릿 다운로드
# ─────────────────────────────────────────────

def download_template(kind):
    """빈 업로드 양식 반환"""
    templates = {
        "branch":     ["지점명", "지역", "수도권여부(Y/N)", "영업직원수", "업무직원수", "주소"],
        "specialist": ["이름", "주재점포", "자택주소", "수도권전용(Y/N)"],
        "travel":     ["파견전문직명", "지점명", "이동시간분"],
        "leave":      ["파견전문직명", "휴가일자(YYYY-MM-DD)"],
        "request":    ["요청일자(YYYY-MM-DD)", "지점명", "휴가자"],
    }
    if kind not in templates:
        return None
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "업로드양식"
    headers = templates[kind]
    ws.append(headers)
    _style_sheet(ws, headers)
    return _make_response_bytes(wb)


# ─────────────────────────────────────────────
# 업로드 처리
# ─────────────────────────────────────────────

def _read_excel(file_storage):
    """Flask FileStorage → pandas DataFrame"""
    buf = io.BytesIO(file_storage.read())
    df = pd.read_excel(buf, dtype=str)
    df.columns = df.columns.str.strip()
    df = df.dropna(how="all")
    return df


def upload_branches(file_storage):
    required = {"지점명", "지역", "수도권여부", "영업직원수", "업무직원수"}
    df = _read_excel(file_storage)
    # 컬럼명 유연 처리 (괄호 포함 템플릿명도 허용)
    df.columns = [c.replace("(Y/N)", "").strip() for c in df.columns]
    missing = required - set(df.columns)
    if missing:
        return False, f"컬럼 누락: {', '.join(missing)}"

    has_addr = "주소" in df.columns

    conn = get_db()
    count = 0
    errors = []
    for idx, row in df.iterrows():
        try:
            name = str(row["지점명"]).strip()
            region = str(row["지역"]).strip()
            is_metro = str(row["수도권여부"]).strip().upper()
            sales = int(float(row["영업직원수"]))
            ops = int(float(row["업무직원수"]))
            if not name or not region:
                continue
            address = ""
            if has_addr:
                address = str(row["주소"]).strip()
                if address.lower() == "nan":
                    address = ""
            conn.execute("""
                INSERT INTO branch (name, region, is_metro, sales_staff, ops_staff, address)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(name) DO UPDATE SET
                    region=excluded.region,
                    is_metro=excluded.is_metro,
                    sales_staff=excluded.sales_staff,
                    ops_staff=excluded.ops_staff,
                    address=excluded.address
            """, (name, region, is_metro, sales, ops, address))
            count += 1
        except Exception as e:
            errors.append(f"행{idx+2}: {e}")
    conn.commit()
    conn.close()
    msg = f"{count}건 처리 완료"
    if errors:
        msg += f" / 오류 {len(errors)}건: {'; '.join(errors[:3])}"
    return True, msg


def upload_specialists(file_storage):
    required = {"이름", "주재점포", "자택주소"}
    df = _read_excel(file_storage)
    # '수도권전용(Y/N)' → '수도권전용' 으로 정규화
    df.columns = [c.split("(")[0].strip() for c in df.columns]
    missing = required - set(df.columns)
    if missing:
        return False, f"컬럼 누락: {', '.join(missing)}"

    has_metro_col = "수도권전용" in df.columns

    conn = get_db()
    count = 0
    errors = []
    for idx, row in df.iterrows():
        try:
            name = str(row["이름"]).strip()
            branch_name = str(row["주재점포"]).strip()
            address = str(row["자택주소"]).strip()
            if not name:
                continue
            # 수도권전용: 칼럼이 있으면 값 사용, 없으면 기본 'N'
            metro_only = "N"
            if has_metro_col:
                val = str(row["수도권전용"]).strip().upper()
                metro_only = "Y" if val == "Y" else "N"

            branch = conn.execute("SELECT id FROM branch WHERE name=?", (branch_name,)).fetchone()
            branch_id = branch["id"] if branch else None

            # 같은 이름이 있으면 수정, 없으면 신규 등록
            existing = conn.execute("SELECT id FROM specialist WHERE name=?", (name,)).fetchone()
            if existing:
                conn.execute("""
                    UPDATE specialist
                    SET home_branch_id=?, home_address=?, metro_only=?
                    WHERE id=?
                """, (branch_id, address, metro_only, existing["id"]))
            else:
                conn.execute("""
                    INSERT INTO specialist (name, home_branch_id, home_address, metro_only)
                    VALUES (?,?,?,?)
                """, (name, branch_id, address, metro_only))
            count += 1
        except Exception as e:
            errors.append(f"행{idx+2}: {e}")
    conn.commit()
    conn.close()
    msg = f"{count}건 처리 완료"
    if errors:
        msg += f" / 오류 {len(errors)}건: {'; '.join(errors[:3])}"
    return True, msg


def upload_travel_times(file_storage):
    df = _read_excel(file_storage)
    df.columns = [c.replace("(분)", "").replace("분", "").strip() for c in df.columns]
    required = {"파견전문직명", "지점명", "이동시간"}
    missing = required - set(df.columns)
    if missing:
        return False, f"컬럼 누락: {', '.join(missing)}"

    conn = get_db()
    count = 0
    errors = []
    for idx, row in df.iterrows():
        try:
            spec_name = str(row["파견전문직명"]).strip()
            branch_name = str(row["지점명"]).strip()
            minutes = int(float(row["이동시간"]))
            spec = conn.execute("SELECT id FROM specialist WHERE name=?", (spec_name,)).fetchone()
            branch = conn.execute("SELECT id FROM branch WHERE name=?", (branch_name,)).fetchone()
            if not spec or not branch:
                errors.append(f"행{idx+2}: '{spec_name}' 또는 '{branch_name}' 미등록")
                continue
            conn.execute("""
                INSERT INTO travel_time (specialist_id, branch_id, minutes)
                VALUES (?,?,?)
                ON CONFLICT(specialist_id, branch_id) DO UPDATE SET minutes=excluded.minutes
            """, (spec["id"], branch["id"], minutes))
            count += 1
        except Exception as e:
            errors.append(f"행{idx+2}: {e}")
    conn.commit()
    conn.close()
    msg = f"{count}건 처리 완료"
    if errors:
        msg += f" / 오류 {len(errors)}건: {'; '.join(errors[:3])}"
    return True, msg


def upload_leaves(file_storage):
    df = _read_excel(file_storage)
    df.columns = [c.split("(")[0].strip() for c in df.columns]
    required = {"파견전문직명", "휴가일자"}
    missing = required - set(df.columns)
    if missing:
        return False, f"컬럼 누락: {', '.join(missing)}"

    conn = get_db()
    count = 0
    errors = []
    for idx, row in df.iterrows():
        try:
            spec_name = str(row["파견전문직명"]).strip()
            leave_date = str(row["휴가일자"]).strip()[:10]
            spec = conn.execute("SELECT id FROM specialist WHERE name=?", (spec_name,)).fetchone()
            if not spec:
                errors.append(f"행{idx+2}: '{spec_name}' 미등록")
                continue
            conn.execute("""
                INSERT INTO leave (specialist_id, leave_date) VALUES (?,?)
                ON CONFLICT DO NOTHING
            """, (spec["id"], leave_date))
            count += 1
        except Exception as e:
            errors.append(f"행{idx+2}: {e}")
    conn.commit()
    conn.close()
    msg = f"{count}건 처리 완료"
    if errors:
        msg += f" / 오류 {len(errors)}건: {'; '.join(errors[:3])}"
    return True, msg


def upload_requests(file_storage):
    df = _read_excel(file_storage)
    df.columns = [c.split("(")[0].strip() for c in df.columns]
    required = {"요청일자", "지점명"}
    missing = required - set(df.columns)
    if missing:
        return False, f"컬럼 누락: {', '.join(missing)}"

    has_leave = "휴가자" in df.columns

    conn = get_db()
    count = 0
    errors = []
    for idx, row in df.iterrows():
        try:
            req_date = str(row["요청일자"]).strip()[:10]
            branch_name = str(row["지점명"]).strip()
            branch = conn.execute("SELECT id FROM branch WHERE name=?", (branch_name,)).fetchone()
            if not branch:
                errors.append(f"행{idx+2}: '{branch_name}' 미등록")
                continue
            leave_names = ""
            if has_leave:
                leave_names = str(row["휴가자"]).strip()
                if leave_names.lower() == "nan":
                    leave_names = ""
            conn.execute("""
                INSERT INTO dispatch_request (request_date, branch_id, on_leave_names)
                VALUES (?,?,?)
                ON CONFLICT(request_date, branch_id) DO UPDATE SET
                    on_leave_names=excluded.on_leave_names
            """, (req_date, branch["id"], leave_names))
            count += 1
        except Exception as e:
            errors.append(f"행{idx+2}: {e}")
    conn.commit()
    conn.close()
    msg = f"{count}건 처리 완료"
    if errors:
        msg += f" / 오류 {len(errors)}건: {'; '.join(errors[:3])}"
    return True, msg
