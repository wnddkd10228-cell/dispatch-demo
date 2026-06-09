"""
자동배정 엔진
─────────────────────────────────────
실행 흐름:
1. 요청 지점 목록을 우선순위 점수로 정렬
2. 정렬된 순서대로 각 지점에 파견전문직 배정
3. 후보 필터링 → 우선순위 정렬 → 최적 1명 선정
4. 배정 결과 DB 저장
"""

from database import get_db
from models import (
    get_requests_for_date, get_all_specialists,
    get_leaves_for_date, get_travel_time,
    get_recent_count, save_assignment
)

# 이동시간이 이 값을 초과하면 배정에서 제외 (분)
MAX_TRAVEL_MINUTES = 120


def _is_metro_only(spec_row):
    """파견전문직이 '수도권 전용'인지 안전하게 확인"""
    try:
        return str(spec_row["metro_only"]).upper() == "Y"
    except (KeyError, IndexError, TypeError):
        return False


def calc_branch_priority(branch):
    """
    지점 우선순위 점수 계산 (방식 A: 업무직원이 적을수록 우선)

    1순위 기준 — 업무직원 수 (적을수록 공백 위험이 커서 우선):
        2명 → +400, 3명 → +300, 4명 → +200, 5명 → +100, 6명 이상 → +0
      ※ 단계 간격(100)이 영업직원 최대치보다 크므로
        업무직원이 적은 지점이 항상 먼저 배정됨.
    2순위 기준 — 영업직원 수 (업무직원 수가 같을 때 많을수록 우선): +영업직원수
    3순위 기준 — 수도권 여부 (그래도 같으면): +0.5
    """
    score = 0

    # 1순위: 업무직원 수가 적을수록 높은 점수
    ops = branch["ops_staff"]
    if ops <= 2:
        score += 400
    elif ops == 3:
        score += 300
    elif ops == 4:
        score += 200
    elif ops == 5:
        score += 100
    else:  # 6명 이상
        score += 0

    # 2순위: 영업직원 수 (보조 기준)
    score += branch["sales_staff"]

    # 3순위: 수도권 여부 (영업직원 수까지 같을 때만 영향)
    if branch["is_metro"] == "Y":
        score += 0.5

    return score


def run_auto_assign(date_str):
    """
    지정 날짜의 모든 파견 요청에 대해 자동배정 실행
    반환값: 배정 결과 리스트 (딕셔너리 형태)
    """
    # ── 1. 해당 날짜 요청 지점 가져오기 ──────────────────────
    requests = get_requests_for_date(date_str)
    if not requests:
        return []

    # ── 2. 요청 지점 우선순위 정렬 ───────────────────────────
    sorted_requests = sorted(
        requests,
        key=lambda r: calc_branch_priority(r),
        reverse=True
    )

    # ── 3. 전체 파견전문직 목록 ──────────────────────────────
    all_specialists = get_all_specialists()
    if not all_specialists:
        # 파견전문직이 없으면 전부 배정불가
        results = []
        for req in sorted_requests:
            aid = save_assignment(req["id"], None, "배정불가", "등록된 파견전문직 없음", None, None)
            results.append({
                "branch_name": req["branch_name"],
                "spec_name": None,
                "status": "배정불가",
                "reason": "등록된 파견전문직 없음",
                "travel_minutes": None,
                "recent_count": None,
            })
        return results

    # ── 4. 오늘 휴가자 ID 목록 ───────────────────────────────
    on_leave_ids = set(get_leaves_for_date(date_str))

    # ── 5. 당일 이미 배정된 specialist_id 추적용 집합 ─────────
    assigned_today = set()

    results = []

    for req in sorted_requests:
        branch_id = req["branch_id"]
        branch_name = req["branch_name"]
        branch_is_metro = req["is_metro"]  # 'Y' 또는 'N'

        # ── 6. 후보 필터링 ───────────────────────────────────
        # 조건: 휴가 아님 + 오늘 이미 배정 안 됨
        #      + 수도권 전용자는 비수도권 지점에 배정 불가
        #      + 이동시간이 등록되어 있고 120분 이하인 사람만
        candidates = []
        for s in all_specialists:
            if s["id"] in on_leave_ids:
                continue
            if s["id"] in assigned_today:
                continue
            if _is_metro_only(s) and branch_is_metro != "Y":
                continue
            # 이동시간: 미등록(None)이면 제외, 120분 초과면 제외
            travel = get_travel_time(s["id"], branch_id)
            if travel is None or travel > MAX_TRAVEL_MINUTES:
                continue
            candidates.append(s)

        if not candidates:
            # 배정불가 사유 세분화
            reason = "배정 가능 인원 없음"
            # 휴가/중복만 빼고 남는 사람들을 다시 보고 원인 추정
            non_blocked = [
                s for s in all_specialists
                if s["id"] not in on_leave_ids and s["id"] not in assigned_today
            ]
            if non_blocked:
                if branch_is_metro != "Y" and all(_is_metro_only(s) for s in non_blocked):
                    reason = "배정 가능 인원 없음(잔여 인원 모두 수도권 전용)"
                else:
                    # 수도권 전용 제약은 통과하지만 이동시간 때문에 막힌 경우
                    reachable = [
                        s for s in non_blocked
                        if not (_is_metro_only(s) and branch_is_metro != "Y")
                    ]
                    if reachable:
                        reason = "배정 가능 인원 없음(이동시간 미등록 또는 120분 초과)"
            save_assignment(req["id"], None, "배정불가", reason, None, None)
            results.append({
                "branch_name": branch_name,
                "spec_name": None,
                "status": "배정불가",
                "reason": reason,
                "travel_minutes": None,
                "recent_count": None,
            })
            continue

        # ── 7. 각 후보별 우선순위 지표 계산 ─────────────────
        scored = []
        for s in candidates:
            # 2순위: 주재점포 여부 (낮을수록 우선)
            is_home = 0 if s["home_branch_id"] == branch_id else 1
            # 3순위: 최근 3개월 배정 횟수
            recent = get_recent_count(s["id"], date_str)
            # 4순위: 이동시간 (후보는 모두 등록되어 있고 120분 이하)
            travel = get_travel_time(s["id"], branch_id)

            scored.append({
                "spec": s,
                "is_home": is_home,
                "recent": recent,
                "travel": travel,
            })

        # ── 8. 복합 정렬: (주재점포여부 ASC, 최근횟수 ASC, 이동시간 ASC) ──
        scored.sort(key=lambda x: (x["is_home"], x["recent"], x["travel"]))

        best = scored[0]
        spec = best["spec"]

        # 배정 사유 자동 생성
        reason_parts = []
        if best["is_home"] == 0:
            reason_parts.append("주재점포")
        if best["recent"] == min(x["recent"] for x in scored):
            reason_parts.append(f"최근3개월배정{best['recent']}회")
        reason_parts.append(f"이동{best['travel']}분")
        reason = " / ".join(reason_parts) if reason_parts else "자동배정"

        # ── 9. 배정 저장 ─────────────────────────────────────
        travel_val = best["travel"]
        save_assignment(
            req["id"],
            spec["id"],
            "배정완료",
            reason,
            travel_val,
            best["recent"]
        )

        # 당일 배정 완료 목록에 추가 (중복 방지)
        assigned_today.add(spec["id"])

        results.append({
            "branch_name": branch_name,
            "spec_name": spec["name"],
            "status": "배정완료",
            "reason": reason,
            "travel_minutes": travel_val,
            "recent_count": best["recent"],
        })

    return results


def run_auto_assign_range(date_list):
    """
    여러 날짜를 한 번에 자동배정 (월별/주별 일괄 실행).
    방식 B: 편중 방지(최근 3개월 횟수)는 각 날짜 기준 과거 90일만 보므로,
            같은 기간 내에서 방금 배정한 건은 다음 날 계산에 반영되지 않음.
    반환: 날짜별 결과 딕셔너리 리스트
    """
    all_results = []
    for date_str in sorted(date_list):
        day_results = run_auto_assign(date_str)
        if not day_results:
            continue  # 해당 날짜에 요청이 없으면 건너뜀
        done = sum(1 for r in day_results if r["status"] == "배정완료")
        fail = len(day_results) - done
        all_results.append({
            "date": date_str,
            "total": len(day_results),
            "done": done,
            "fail": fail,
            "details": day_results,
        })
    return all_results
