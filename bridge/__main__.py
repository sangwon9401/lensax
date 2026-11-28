"""실행: python -m bridge --hub http://<허브주소>:8000 --user kim"""
import argparse
import logging

import uvicorn

from .app import create_app
from .speaker import Speaker


def main() -> None:
    p = argparse.ArgumentParser(description="LENSAX 브릿지 (자리 PC용)")
    p.add_argument("--hub", default="http://127.0.0.1:8000", help="사내 LENSAX 허브 주소")
    p.add_argument("--user", required=True, help="이 자리 사용자 ID (예: kim)")
    p.add_argument("--port", type=int, default=8765, help="안경이 접속할 포트")
    p.add_argument("--no-tts", action="store_true", help="음성 대신 화면에만 출력")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = create_app(a.hub, a.user, Speaker(enabled=not a.no_tts))
    print(f"LENSAX 브릿지 시작: 안경 설정의 BRIDGE_HOST에 이 PC의 IP, BRIDGE_PORT={a.port}")
    uvicorn.run(app, host="0.0.0.0", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
