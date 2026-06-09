"""
설정 파일
─────────────────────────────────────
구글맵 API 키를 여기에 넣으면 '지점↔파견전문직 이동시간'을 자동 계산할 수 있습니다.
키가 없어도 시스템은 정상 작동하며, 이동시간만 수동으로 입력하면 됩니다.

[키 입력 방법]
  아래 GOOGLE_MAPS_API_KEY = "" 의 따옴표 안에 발급받은 키를 붙여넣으세요.

[환경변수로 설정]
  환경변수 GOOGLE_MAPS_API_KEY 로도 설정할 수 있습니다(배포 시 권장).
"""

import os

# 구글맵 API 키 (선택사항 — 비워두면 이동시간 자동계산만 비활성화됨)
GOOGLE_MAPS_API_KEY = ""


def get_api_key():
    """파일에 입력된 키 우선, 없으면 환경변수에서 읽음"""
    if GOOGLE_MAPS_API_KEY.strip():
        return GOOGLE_MAPS_API_KEY.strip()
    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
