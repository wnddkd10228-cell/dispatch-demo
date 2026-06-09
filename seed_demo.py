# -*- coding: utf-8 -*-
"""데모용 가상 샘플 데이터 생성 스크립트 (실제 인물/회사와 무관한 허구 데이터)"""
import database, models
from auto_assign import run_auto_assign

database.init_db()

# ── 지점 12개 (가상) ──
# (이름, 지역, 수도권여부, 영업직원, 업무직원, 주소)
branches = [
    ("강남지점", "서울", "Y", 25, 4, "서울특별시 강남구 테헤란로 100"),
    ("서초지점", "서울", "Y", 18, 3, "서울특별시 서초구 서초대로 200"),
    ("송파지점", "서울", "Y", 15, 3, "서울특별시 송파구 올림픽로 300"),
    ("분당지점", "경기", "Y", 20, 4, "경기도 성남시 분당구 판교로 400"),
    ("일산지점", "경기", "Y", 12, 2, "경기도 고양시 일산동구 중앙로 500"),
    ("수원지점", "경기", "Y", 22, 5, "경기도 수원시 영통구 광교로 600"),
    ("인천지점", "인천", "Y", 16, 3, "인천광역시 남동구 예술로 700"),
    ("대전지점", "대전", "N", 14, 3, "대전광역시 서구 둔산로 800"),
    ("대구지점", "대구", "N", 19, 4, "대구광역시 수성구 동대구로 900"),
    ("부산지점", "부산", "N", 24, 4, "부산광역시 해운대구 센텀로 101"),
    ("광주지점", "광주", "N", 13, 2, "광주광역시 서구 상무대로 202"),
    ("울산지점", "울산", "N", 11, 2, "울산광역시 남구 삼산로 303"),
]
for b in branches:
    models.upsert_branch(*b)

bmap = {x["name"]: x["id"] for x in models.get_all_branches()}

# ── 파견전문직 5명 (가상) ──
# (이름, 주재점포, 자택주소, 수도권전용)
specialists = [
    ("김서연", bmap["강남지점"], "서울특별시 강남구 역삼동", "N"),
    ("이준호", bmap["분당지점"], "경기도 성남시 분당구 정자동", "N"),
    ("박지민", None, "서울특별시 송파구 잠실동", "Y"),   # 수도권 전용
    ("최유나", None, "부산광역시 해운대구 우동", "N"),
    ("정민석", None, "대구광역시 수성구 범어동", "N"),
]
for s in specialists:
    models.upsert_specialist(s[0], s[1], s[2], s[3])

smap = {x["name"]: x["id"] for x in models.get_all_specialists()}

# ── 이동시간 (가상, 분) ──
# 간단히 규칙적으로 부여: 주재점포 20분, 같은 권역 40~70분, 타권역 90~130분
import random
random.seed(42)
metro_branches = {"강남지점","서초지점","송파지점","분당지점","일산지점","수원지점","인천지점"}
for sname, sid in smap.items():
    for bname, bid in bmap.items():
        # 주재점포면 20분
        spec_row = [x for x in models.get_all_specialists() if x["id"]==sid][0]
        if spec_row["home_branch_id"] == bid:
            mins = 20
        elif bname in metro_branches:
            mins = random.choice([35, 45, 55, 65, 75])
        else:
            mins = random.choice([95, 110, 125, 140])
        # 박지민(수도권 전용)은 비수도권 이동시간 미등록(자연스럽게 후보 제외됨)
        if sname == "박지민" and bname not in metro_branches:
            continue
        models.upsert_travel_time(sid, bid, mins)

# ── 공휴일 (가상 예시) ──
models.add_holiday("2026-06-06", "현충일")

# ── 6월 파견요청 + 배정 (가상) ──
# 1주차
requests = [
    ("2026-06-01", "강남지점", "한지우"),
    ("2026-06-01", "수원지점", "오세훈"),
    ("2026-06-02", "강남지점", "한지우"),
    ("2026-06-02", "분당지점", "임채원"),
    ("2026-06-03", "일산지점", "강태オ".replace("オ","오")),
    ("2026-06-04", "부산지점", "신예은"),
    ("2026-06-05", "대구지점", "윤도현"),
    # 2주차
    ("2026-06-08", "서초지점", "배수지"),
    ("2026-06-09", "서초지점", "배수지"),
    ("2026-06-10", "인천지점", "조민규"),
    ("2026-06-11", "송파지점", "황보름"),
    ("2026-06-12", "광주지점", "남기훈"),
    # 3주차
    ("2026-06-15", "분당지점", "임채원"),
    ("2026-06-16", "강남지점", "한지우"),
    ("2026-06-17", "대전지점", "서jun* ".replace("jun* ","준영")),
    ("2026-06-18", "수원지점", "오세훈"),
    ("2026-06-19", "울산지점", "표지훈"),
]
for date, bname, leave_person in requests:
    models.add_request(date, bmap[bname], leave_person)

# 날짜별 자동배정 실행
dates = sorted(set(r[0] for r in requests))
for d in dates:
    run_auto_assign(d)

print("데모 샘플 데이터 생성 완료")
print(f"  지점 {len(models.get_all_branches())}개")
print(f"  파견전문직 {len(models.get_all_specialists())}명")
print(f"  파견요청 {len(models.get_all_requests())}건")
