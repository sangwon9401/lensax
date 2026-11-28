"""하드웨어 없이 브릿지를 테스트하는 가짜 안경.

python tools/fake_glass.py hello
python tools/fake_glass.py photo  path/to/image.jpg
python tools/fake_glass.py ask    path/to/voice.wav  [path/to/image.jpg]
"""
import argparse
import sys
import time

import httpx


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["hello", "photo", "ask"])
    p.add_argument("files", nargs="*")
    p.add_argument("--bridge", default="http://127.0.0.1:8765")
    p.add_argument("--device", default="fake-glass")
    a = p.parse_args()
    sid = str(int(time.time()))
    q = f"device={a.device}&sid={sid}"
    with httpx.Client(base_url=a.bridge, timeout=20) as c:
        if a.action == "hello":
            r = c.get(f"/glass/hello?device={a.device}&rssi=-50&uptime=1")
        elif a.action == "photo":
            r = c.post(f"/glass/photo?{q}&mode=describe", content=open(a.files[0], "rb").read(),
                       headers={"Content-Type": "image/jpeg"})
        else:
            if len(a.files) > 1:
                c.post(f"/glass/photo?{q}&mode=attach", content=open(a.files[1], "rb").read(),
                       headers={"Content-Type": "image/jpeg"})
            r = c.post(f"/glass/voice?{q}", content=open(a.files[0], "rb").read(), headers={"Content-Type": "audio/wav"})
        print(r.status_code, r.text)
        sys.exit(0 if r.status_code == 200 else 1)


if __name__ == "__main__":
    main()
