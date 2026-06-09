"""
파견 인력 자동배정 시스템
Flask 메인 앱
"""

import os
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify, send_file, make_response
)
from werkzeug.security import check_password_hash
import io

from database import init_db, get_db
import models
from auto_assign import run_auto_assign, run_auto_assign_range
import excel_handler as eh

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "yuanta-dispatch-secret-2024")

# 앱 시작 시 DB 초기화
with app.app_context():
    init_db()


def rows_to_dicts(rows):
    """SQLite Row 목록을 일반 dict 목록으로 변환 (차트 JSON 변환용)"""
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────
# 로그인 데코레이터
# ─────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# ─────────────────────────────────────────────
# 인증
# ─────────────────────────────────────────────

@app.route("/", methods=["GET"])
def index():
    if "admin_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = models.get_admin_by_username(username)
        if admin and check_password_hash(admin["password_hash"], password):
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["username"]
            return redirect(url_for("dashboard"))
        flash("아이디 또는 비밀번호가 올바르지 않습니다.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ─────────────────────────────────────────────
# 대시보드
# ─────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def dashboard():
    summary = models.get_dashboard_summary()
    recent_changes = models.get_all_changes()[:5]
    monthly = models.get_monthly_total()
    spec_stats = models.get_stats_by_specialist()
    return render_template("dashboard.html",
                           summary=summary,
                           recent_changes=recent_changes,
                           monthly=rows_to_dicts(monthly),
                           spec_stats=rows_to_dicts(spec_stats))


@app.route("/calendar")
@login_required
def calendar_page():
    from datetime import datetime as _dt
    # 선택된 월 (없으면 이번 달)
    year_month = request.args.get("month", "").strip()
    if not year_month or len(year_month) != 7:
        year_month = _dt.now().strftime("%Y-%m")

    board = models.get_weekly_board(year_month)
    cal_data = models.get_calendar_data(year_month)
    prev_m, next_m = models.prev_next_month(year_month)
    months = models.get_calendar_months()

    # 화면 표시용 "2026년 7월"
    label = f"{year_month[:4]}년 {int(year_month[5:7])}월"

    resp = make_response(render_template("calendar.html",
                           board=board,
                           cal_data=cal_data,
                           year_month=year_month,
                           label=label,
                           prev_m=prev_m,
                           next_m=next_m,
                           months=months))
    # 수동 재배정 등 변경 후 항상 최신 데이터를 보여주도록 캐시 금지
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


# ─────────────────────────────────────────────
# 지점 관리
# ─────────────────────────────────────────────

@app.route("/branches")
@login_required
def branches():
    all_branches = models.get_all_branches()
    return render_template("branches.html", branches=all_branches)


@app.route("/branches/add", methods=["POST"])
@login_required
def add_branch():
    name = request.form.get("name", "").strip()
    region = request.form.get("region", "").strip()
    is_metro = request.form.get("is_metro", "N")
    sales = int(request.form.get("sales_staff", 0) or 0)
    ops = int(request.form.get("ops_staff", 0) or 0)
    address = request.form.get("address", "").strip()
    if not name or not region:
        flash("지점명과 지역은 필수입니다.", "danger")
        return redirect(url_for("branches"))
    models.upsert_branch(name, region, is_metro, sales, ops, address)
    flash(f"'{name}' 지점이 등록되었습니다.", "success")
    return redirect(url_for("branches"))


@app.route("/branches/edit/<int:bid>", methods=["POST"])
@login_required
def edit_branch(bid):
    name = request.form.get("name", "").strip()
    region = request.form.get("region", "").strip()
    is_metro = request.form.get("is_metro", "N")
    sales = int(request.form.get("sales_staff", 0) or 0)
    ops = int(request.form.get("ops_staff", 0) or 0)
    address = request.form.get("address", "").strip()
    models.upsert_branch(name, region, is_metro, sales, ops, address, branch_id=bid)
    flash("지점 정보가 수정되었습니다.", "success")
    return redirect(url_for("branches"))


@app.route("/branches/delete/<int:bid>", methods=["POST"])
@login_required
def delete_branch(bid):
    models.delete_branch(bid)
    flash("지점이 삭제되었습니다.", "success")
    return redirect(url_for("branches"))


# ─────────────────────────────────────────────
# 파견전문직 관리
# ─────────────────────────────────────────────

@app.route("/specialists")
@login_required
def specialists():
    all_specs = models.get_all_specialists()
    all_branches = models.get_all_branches()
    return render_template("specialists.html", specialists=all_specs, branches=all_branches)


@app.route("/specialists/add", methods=["POST"])
@login_required
def add_specialist():
    name = request.form.get("name", "").strip()
    home_branch_id = request.form.get("home_branch_id") or None
    home_address = request.form.get("home_address", "").strip()
    metro_only = "Y" if request.form.get("metro_only") == "Y" else "N"
    if not name:
        flash("이름은 필수입니다.", "danger")
        return redirect(url_for("specialists"))
    models.upsert_specialist(name, home_branch_id, home_address, metro_only)
    flash(f"'{name}' 파견전문직이 등록되었습니다.", "success")
    return redirect(url_for("specialists"))


@app.route("/specialists/edit/<int:sid>", methods=["POST"])
@login_required
def edit_specialist(sid):
    name = request.form.get("name", "").strip()
    home_branch_id = request.form.get("home_branch_id") or None
    home_address = request.form.get("home_address", "").strip()
    metro_only = "Y" if request.form.get("metro_only") == "Y" else "N"
    models.upsert_specialist(name, home_branch_id, home_address, metro_only, spec_id=sid)
    flash("파견전문직 정보가 수정되었습니다.", "success")
    return redirect(url_for("specialists"))


@app.route("/specialists/delete/<int:sid>", methods=["POST"])
@login_required
def delete_specialist(sid):
    models.delete_specialist(sid)
    flash("파견전문직이 삭제되었습니다.", "success")
    return redirect(url_for("specialists"))


# ─────────────────────────────────────────────
# 이동시간 관리
# ─────────────────────────────────────────────

@app.route("/travel-times")
@login_required
def travel_times():
    all_tt = models.get_all_travel_times()
    all_specs = models.get_all_specialists()
    all_branches = models.get_all_branches()
    return render_template("travel_times.html",
                           travel_times=all_tt,
                           specialists=all_specs,
                           branches=all_branches)


@app.route("/travel-times/add", methods=["POST"])
@login_required
def add_travel_time():
    spec_id = request.form.get("specialist_id")
    branch_id = request.form.get("branch_id")
    minutes = request.form.get("minutes", 0)
    models.upsert_travel_time(spec_id, branch_id, int(minutes))
    flash("이동시간이 등록/수정되었습니다.", "success")
    return redirect(url_for("travel_times"))


@app.route("/travel-times/delete/<int:tid>", methods=["POST"])
@login_required
def delete_travel_time(tid):
    models.delete_travel_time(tid)
    flash("이동시간이 삭제되었습니다.", "success")
    return redirect(url_for("travel_times"))


@app.route("/travel-times/auto-fill", methods=["POST"])
@login_required
def auto_fill_travel():
    from config import get_api_key
    if not get_api_key():
        flash("구글맵 API 키가 설정되지 않았습니다. config.py 파일에 키를 입력해주세요.", "danger")
        return redirect(url_for("travel_times"))

    spec_id = request.form.get("specialist_id") or None
    overwrite = request.form.get("overwrite") == "Y"

    result = models.auto_fill_travel_times(spec_id=spec_id, overwrite=overwrite)

    msg = f"자동 계산 완료 — 성공 {result['success']}건"
    if result["skipped"]:
        msg += f" / 건너뜀 {result['skipped']}건(이미 등록됨)"
    if result["failed"]:
        msg += f" / 실패 {result['failed']}건"
    category = "success" if result["failed"] == 0 else "warning"
    flash(msg, category)

    # 실패 상세가 있으면 추가로 표시
    if result["errors"]:
        flash("실패 상세: " + " | ".join(result["errors"]), "danger")

    return redirect(url_for("travel_times"))


# ─────────────────────────────────────────────
# 휴가 일정 관리
# ─────────────────────────────────────────────

@app.route("/leaves")
@login_required
def leaves():
    all_leaves = models.get_all_leaves()
    all_specs = models.get_all_specialists()
    return render_template("leaves.html", leaves=all_leaves, specialists=all_specs)


@app.route("/leaves/add", methods=["POST"])
@login_required
def add_leave():
    spec_id = request.form.get("specialist_id")
    mode = request.form.get("mode", "single")  # 'single' 또는 'range'

    if not spec_id:
        flash("파견전문직을 선택해주세요.", "danger")
        return redirect(url_for("leaves"))

    if mode == "range":
        start_date = request.form.get("start_date", "").strip()
        end_date = request.form.get("end_date", "").strip()
        if not start_date or not end_date:
            flash("시작일과 종료일을 모두 입력해주세요.", "danger")
            return redirect(url_for("leaves"))
        count = models.add_leave_range(spec_id, start_date, end_date, include_weekend=False)
        if count > 0:
            flash(f"휴가 {count}일이 등록되었습니다. (주말 제외)", "success")
        else:
            flash("등록된 휴가가 없습니다. 날짜를 확인해주세요. (이미 등록됐거나 주말만 선택된 경우)", "warning")
    else:
        leave_date = request.form.get("leave_date", "").strip()
        if not leave_date:
            flash("날짜를 입력해주세요.", "danger")
            return redirect(url_for("leaves"))
        models.add_leave(spec_id, leave_date)
        flash("휴가 일정이 등록되었습니다.", "success")

    return redirect(url_for("leaves"))


@app.route("/leaves/delete/<int:lid>", methods=["POST"])
@login_required
def delete_leave(lid):
    models.delete_leave(lid)
    flash("휴가 일정이 삭제되었습니다.", "success")
    return redirect(url_for("leaves"))


# ─────────────────────────────────────────────
# 파견 요청 관리
# ─────────────────────────────────────────────

@app.route("/requests")
@login_required
def dispatch_requests():
    all_requests = models.get_all_requests()
    all_branches = models.get_all_branches()
    dates = models.get_request_dates()
    return render_template("requests.html",
                           requests=all_requests,
                           branches=all_branches,
                           dates=dates)


@app.route("/requests/add", methods=["POST"])
@login_required
def add_request():
    mode = request.form.get("mode", "single")  # 'single' 또는 'range'
    branch_id = request.form.get("branch_id")
    on_leave_names = request.form.get("on_leave_names", "").strip()

    if not branch_id:
        flash("지점을 선택해주세요.", "danger")
        return redirect(url_for("dispatch_requests"))

    if mode == "range":
        start_date = request.form.get("start_date", "").strip()
        end_date = request.form.get("end_date", "").strip()
        if not start_date or not end_date:
            flash("시작일과 종료일을 모두 입력해주세요.", "danger")
            return redirect(url_for("dispatch_requests"))
        count, holiday_skipped = models.add_request_range(start_date, end_date, branch_id, on_leave_names, include_weekend=False)
        if count > 0:
            msg = f"파견 요청 {count}건이 등록되었습니다. (주말 제외"
            if holiday_skipped:
                msg += f", 공휴일 {holiday_skipped}일 제외"
            msg += ")"
            flash(msg, "success")
        else:
            flash("등록된 요청이 없습니다. 날짜를 확인해주세요. (주말·공휴일만 포함된 기간일 수 있습니다)", "warning")
    else:
        request_date = request.form.get("request_date", "").strip()
        if not request_date:
            flash("날짜를 입력해주세요.", "danger")
            return redirect(url_for("dispatch_requests"))
        models.add_request(request_date, branch_id, on_leave_names)
        flash("파견 요청이 등록되었습니다.", "success")

    return redirect(url_for("dispatch_requests"))


@app.route("/requests/edit/<int:rid>", methods=["POST"])
@login_required
def edit_request(rid):
    request_date = request.form.get("request_date", "").strip()
    branch_id = request.form.get("branch_id")
    on_leave_names = request.form.get("on_leave_names", "").strip()
    if not request_date or not branch_id:
        flash("날짜와 지점을 모두 입력해주세요.", "danger")
        return redirect(url_for("dispatch_requests"))
    models.update_request(rid, request_date, branch_id, on_leave_names)
    flash("파견 요청이 수정되었습니다.", "success")
    return redirect(url_for("dispatch_requests"))


@app.route("/requests/delete/<int:rid>", methods=["POST"])
@login_required
def delete_request(rid):
    models.delete_request(rid)
    flash("파견 요청이 삭제되었습니다.", "success")
    return redirect(url_for("dispatch_requests"))


@app.route("/requests/delete-bulk", methods=["POST"])
@login_required
def delete_requests_bulk():
    ids = request.form.getlist("req_ids")
    id_list = [int(x) for x in ids if x.isdigit()]
    if not id_list:
        flash("삭제할 항목을 선택해주세요.", "warning")
        return redirect(url_for("dispatch_requests"))
    count = models.delete_requests_bulk(id_list)
    flash(f"{count}건의 파견 요청이 삭제되었습니다.", "success")
    return redirect(url_for("dispatch_requests"))


# ─────────────────────────────────────────────
# 자동 배치
# ─────────────────────────────────────────────

@app.route("/auto-assign", methods=["GET"])
@login_required
def auto_assign_page():
    dates = models.get_request_dates()
    months = models.get_request_months()
    return render_template("auto_assign.html", dates=dates, months=months)


@app.route("/auto-assign/weeks")
@login_required
def auto_assign_weeks():
    """선택한 월의 주차 목록을 JSON으로 반환 (화면에서 드롭다운 채우기용)"""
    year_month = request.args.get("month", "")
    if not year_month:
        return jsonify([])
    weeks = models.get_weeks_of_month(year_month)
    return jsonify(weeks)


@app.route("/auto-assign/run", methods=["POST"])
@login_required
def run_assign():
    date_str = request.form.get("date_str", "").strip()
    if not date_str:
        flash("날짜를 선택해주세요.", "danger")
        return redirect(url_for("auto_assign_page"))

    requests_for_date = models.get_requests_for_date(date_str)
    if not requests_for_date:
        flash(f"{date_str} 날짜에 파견 요청이 없습니다.", "warning")
        return redirect(url_for("auto_assign_page"))

    results = run_auto_assign(date_str)
    total = len(results)
    done = sum(1 for r in results if r["status"] == "배정완료")
    fail = total - done

    flash(f"{date_str} 자동배정 완료 — 배정완료 {done}건 / 배정불가 {fail}건", "success" if fail == 0 else "warning")
    return redirect(url_for("results_page", date=date_str))


@app.route("/auto-assign/run-batch", methods=["POST"])
@login_required
def run_assign_batch():
    """월별 또는 주별 일괄 배치"""
    batch_type = request.form.get("batch_type", "")  # 'month' 또는 'week'

    date_list = []
    period_label = ""

    if batch_type == "month":
        year_month = request.form.get("month", "").strip()
        if not year_month:
            flash("월을 선택해주세요.", "danger")
            return redirect(url_for("auto_assign_page"))
        date_list = models.get_dates_in_month(year_month)
        period_label = f"{year_month} 전체"
    elif batch_type == "week":
        # 주차 선택 시 화면에서 해당 주의 날짜들을 콤마로 전달
        dates_csv = request.form.get("week_dates", "").strip()
        date_list = [d for d in dates_csv.split(",") if d]
        period_label = request.form.get("week_label", "선택한 주")
    else:
        flash("배치 단위를 선택해주세요.", "danger")
        return redirect(url_for("auto_assign_page"))

    # 실제 요청이 있는 날짜만 추림
    target_dates = models.get_request_dates_in(date_list)
    if not target_dates:
        flash(f"{period_label} 기간에 파견 요청이 없습니다.", "warning")
        return redirect(url_for("auto_assign_page"))

    batch_results = run_auto_assign_range(target_dates)
    total_done = sum(r["done"] for r in batch_results)
    total_fail = sum(r["fail"] for r in batch_results)
    day_count = len(batch_results)

    flash(
        f"{period_label} 일괄 배정 완료 — {day_count}일 처리 / 배정완료 {total_done}건 / 배정불가 {total_fail}건",
        "success" if total_fail == 0 else "warning"
    )
    # 첫 날짜 결과 화면으로 이동
    return redirect(url_for("results_page", date=target_dates[0]))


# ─────────────────────────────────────────────
# 배정 결과
# ─────────────────────────────────────────────

@app.route("/results")
@login_required
def results_page():
    date_str = request.args.get("date", "")
    dates = models.get_request_dates()
    assignments = []
    if date_str:
        assignments = models.get_assignments_for_date(date_str)
    return render_template("results.html",
                           assignments=assignments,
                           dates=dates,
                           selected_date=date_str)


# ─────────────────────────────────────────────
# 수동 재배정
# ─────────────────────────────────────────────

@app.route("/manual")
@login_required
def manual_page():
    dates = models.get_request_dates()
    date_str = request.args.get("date", "")
    assignments = []
    if date_str:
        assignments = models.get_assignments_for_date(date_str)
    all_specs = models.get_all_specialists()
    changes = models.get_all_changes()[:20]
    return render_template("manual.html",
                           assignments=assignments,
                           dates=dates,
                           selected_date=date_str,
                           specialists=all_specs,
                           changes=changes)


@app.route("/manual/change", methods=["POST"])
@login_required
def manual_change():
    assignment_id = request.form.get("assignment_id")
    after_spec_id = request.form.get("after_spec_id")
    reason = request.form.get("reason", "").strip()
    date_str = request.form.get("date_str", "")

    if not assignment_id or not after_spec_id:
        flash("배정 정보를 모두 입력해주세요.", "danger")
        return redirect(url_for("manual_page", date=date_str))

    # 현재 배정 정보 조회
    current = models.get_assignment_by_id(int(assignment_id))
    if not current:
        flash("배정 정보를 찾을 수 없습니다.", "danger")
        return redirect(url_for("manual_page", date=date_str))

    # 검증: 해당 날짜에 휴가인지
    on_leave = models.get_leaves_for_date(current["request_date"])
    if int(after_spec_id) in on_leave:
        flash("선택한 파견전문직은 해당 날짜에 휴가입니다.", "danger")
        return redirect(url_for("manual_page", date=date_str))

    # 검증: 당일 다른 지점에 이미 배정됐는지 (자기 자신 제외)
    day_assigns = models.get_assignments_for_date(current["request_date"])
    for da in day_assigns:
        if da["id"] != int(assignment_id) and da["specialist_id"] == int(after_spec_id):
            flash("선택한 파견전문직은 이미 다른 지점에 배정되어 있습니다.", "danger")
            return redirect(url_for("manual_page", date=date_str))

    before_spec_id = current["specialist_id"]
    models.update_assignment_specialist(int(assignment_id), int(after_spec_id))
    models.add_assignment_change(
        int(assignment_id),
        before_spec_id,
        int(after_spec_id),
        reason,
        session.get("admin_name", "admin")
    )
    flash("수동 재배정이 완료되었습니다.", "success")
    return redirect(url_for("manual_page", date=date_str))


# ─────────────────────────────────────────────
# 통계
# ─────────────────────────────────────────────

@app.route("/stats")
@login_required
def stats_page():
    spec_stats = models.get_stats_by_specialist()
    branch_stats = models.get_stats_by_branch()
    monthly = models.get_monthly_total()
    metro = models.get_metro_stats()
    monthly_spec = models.get_monthly_stats()
    manual_cnt = models.get_manual_change_count()
    return render_template("stats.html",
                           spec_stats=rows_to_dicts(spec_stats),
                           branch_stats=rows_to_dicts(branch_stats),
                           monthly=rows_to_dicts(monthly),
                           metro=rows_to_dicts(metro),
                           monthly_spec=rows_to_dicts(monthly_spec),
                           manual_cnt=manual_cnt)


# ─────────────────────────────────────────────
# 엑셀 업로드 / 다운로드
# ─────────────────────────────────────────────

@app.route("/excel")
@login_required
def excel_page():
    return render_template("excel.html")


@app.route("/excel/upload/<kind>", methods=["POST"])
@login_required
def excel_upload(kind):
    file = request.files.get("file")
    if not file or file.filename == "":
        flash("파일을 선택해주세요.", "danger")
        return redirect(url_for("excel_page"))

    upload_funcs = {
        "branch":     eh.upload_branches,
        "specialist": eh.upload_specialists,
        "travel":     eh.upload_travel_times,
        "leave":      eh.upload_leaves,
        "request":    eh.upload_requests,
    }
    func = upload_funcs.get(kind)
    if not func:
        flash("잘못된 업로드 종류입니다.", "danger")
        return redirect(url_for("excel_page"))

    ok, msg = func(file)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("excel_page"))


@app.route("/excel/download/<kind>")
@login_required
def excel_download(kind):
    date_str = request.args.get("date", "")
    month_str = request.args.get("month", "")
    today = datetime.now().strftime("%Y-%m-%d")
    this_month = datetime.now().strftime("%Y-%m")

    handlers = {
        "branch":      (eh.download_branches,     f"branches_{today}.xlsx"),
        "specialist":  (eh.download_specialists,   f"specialists_{today}.xlsx"),
        "travel":      (eh.download_travel_times,  f"travel_times_{today}.xlsx"),
        "leave":       (eh.download_leaves,        f"leaves_{today}.xlsx"),
        "request":     (eh.download_requests,      f"dispatch_requests_{today}.xlsx"),
        "assignment":  (lambda: eh.download_assignments(date_str or None),
                        f"dispatch_result_{date_str or today}.xlsx"),
        "change":      (eh.download_changes,       f"manual_changes_{today}.xlsx"),
        "stats":       (eh.download_stats,         f"stats_{today}.xlsx"),
        "calendar":    (lambda: eh.download_calendar(month_str or this_month),
                        f"calendar_{month_str or this_month}.xlsx"),
    }

    if kind not in handlers:
        flash("잘못된 다운로드 종류입니다.", "danger")
        return redirect(url_for("excel_page"))

    func, filename = handlers[kind]
    data = func()
    response = make_response(data)
    response.headers["Content-Type"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    response.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{filename}"
    return response


@app.route("/excel/template/<kind>")
@login_required
def excel_template(kind):
    today = datetime.now().strftime("%Y-%m-%d")
    names = {
        "branch":     f"template_branch_{today}.xlsx",
        "specialist": f"template_specialist_{today}.xlsx",
        "travel":     f"template_travel_{today}.xlsx",
        "leave":      f"template_leave_{today}.xlsx",
        "request":    f"template_request_{today}.xlsx",
    }
    data = eh.download_template(kind)
    if not data:
        flash("템플릿을 찾을 수 없습니다.", "danger")
        return redirect(url_for("excel_page"))
    response = make_response(data)
    response.headers["Content-Type"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    response.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{names.get(kind, 'template.xlsx')}"
    return response


# ─────────────────────────────────────────────
# 설정 (비밀번호 변경)
# ─────────────────────────────────────────────

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    from werkzeug.security import generate_password_hash
    if request.method == "POST":
        current_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")
        admin = models.get_admin_by_username(session["admin_name"])
        if not check_password_hash(admin["password_hash"], current_pw):
            flash("현재 비밀번호가 올바르지 않습니다.", "danger")
        elif new_pw != confirm_pw:
            flash("새 비밀번호가 일치하지 않습니다.", "danger")
        elif len(new_pw) < 6:
            flash("비밀번호는 6자 이상이어야 합니다.", "danger")
        else:
            conn = get_db()
            conn.execute(
                "UPDATE admin SET password_hash=? WHERE id=?",
                (generate_password_hash(new_pw), session["admin_id"])
            )
            conn.commit()
            conn.close()
            flash("비밀번호가 변경되었습니다.", "success")
    holidays = models.get_all_holidays()
    return render_template("settings.html", holidays=holidays)


@app.route("/holidays/add", methods=["POST"])
@login_required
def add_holiday():
    holiday_date = request.form.get("holiday_date", "").strip()
    name = request.form.get("name", "").strip()
    if not holiday_date:
        flash("공휴일 날짜를 입력해주세요.", "danger")
        return redirect(url_for("settings"))
    models.add_holiday(holiday_date, name)
    flash("공휴일이 등록되었습니다.", "success")
    return redirect(url_for("settings"))


@app.route("/holidays/delete/<int:hid>", methods=["POST"])
@login_required
def delete_holiday(hid):
    models.delete_holiday(hid)
    flash("공휴일이 삭제되었습니다.", "success")
    return redirect(url_for("settings"))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
