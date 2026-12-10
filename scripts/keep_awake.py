"""Streamlit 무료 앱이 잠들지 않게: 사이트를 실제 브라우저로 열어 본다 (잠들어 있으면 깨우기 버튼을 누른다).

Streamlit Community Cloud는 한동안 아무도 안 들어오면 앱을 재운다. 그러면 다음 사람이 깨우기 버튼을 누르고
1분쯤 기다려야 한다. GitHub가 몇 시간마다 대신 들어가 주면 항상 깨어 있다.
"""
import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("APP_URL", "https://food-search.streamlit.app/")


def main() -> None:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        p = b.new_page()
        p.goto(URL, timeout=120_000)
        p.wait_for_timeout(8_000)
        wake = p.get_by_role("button", name="Yes, get this app back up!")
        if wake.count():
            print("잠들어 있어서 깨웠어요.")
            wake.click()
            p.wait_for_timeout(90_000)
        else:
            print("깨어 있어요.")
        # 앱 화면(iframe) 안까지 다 뜰 때까지 조금 더 기다린다
        p.wait_for_timeout(20_000)
        b.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # 깨우기 실패는 다음 번에 다시 하면 되므로 작업을 실패로 만들지 않는다
        print("확인 실패:", e)
        sys.exit(0)
