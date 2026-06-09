"""
구글맵 이동시간 자동 조회 모듈
─────────────────────────────────────
파견전문직 자택 주소 → 지점 주소까지 대중교통 이동시간(분)을
구글 Routes API(computeRoutes)로 계산합니다.
"""

import json
import urllib.request
import urllib.error

from config import get_api_key

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"


def get_transit_minutes(origin_address, destination_address):
    """
    출발지 주소 → 도착지 주소 대중교통 이동시간(분)을 반환.
    성공 시 (분(int), None), 실패 시 (None, 오류메시지(str))
    """
    api_key = get_api_key()
    if not api_key:
        return None, "API 키가 설정되지 않았습니다. config.py를 확인하세요."

    if not origin_address or not destination_address:
        return None, "출발지 또는 도착지 주소가 비어 있습니다."

    body = {
        "origin": {"address": origin_address},
        "destination": {"address": destination_address},
        "travelMode": "TRANSIT",
        "languageCode": "ko-KR",
        "units": "METRIC",
    }

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        # 필요한 필드만 요청 (이동시간만)
        "X-Goog-FieldMask": "routes.duration",
    }

    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(ROUTES_URL, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            err_body = e.read().decode("utf-8")
            err_json = json.loads(err_body)
            msg = err_json.get("error", {}).get("message", err_body)
        except Exception:
            msg = str(e)
        return None, f"구글맵 오류: {msg}"
    except urllib.error.URLError as e:
        return None, f"네트워크 오류: {e.reason}"
    except Exception as e:
        return None, f"알 수 없는 오류: {e}"

    routes = result.get("routes", [])
    if not routes:
        return None, "경로를 찾을 수 없습니다. (대중교통 경로가 없거나 주소가 부정확할 수 있습니다)"

    # duration 은 "1234s" 형태의 초 단위 문자열
    duration_str = routes[0].get("duration", "")
    if not duration_str.endswith("s"):
        return None, "이동시간 형식을 해석할 수 없습니다."

    try:
        seconds = int(duration_str[:-1])
    except ValueError:
        return None, "이동시간 숫자를 해석할 수 없습니다."

    minutes = round(seconds / 60)
    return minutes, None
