import os
import json
import re
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
STATE_FILE = "state.json"

TOYVENGERS_URL = "https://smartstore.naver.com/toyvengers/category/ALL?st=RECENT"
POKEMON_URL = "https://pokemonstore.co.kr/pages/product/product-list.html?categoryNo=488361&sortType=RECENT_PRODUCT&direction=&pageSize=20&pageNumber=1"


def send_telegram(message):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("[알림 생략] TELEGRAM_TOKEN 또는 CHAT_ID가 비어 있습니다.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": False,
    }
    try:
        requests.post(url, data=payload, timeout=10)
    except Exception as e:
        print(f"[텔레그램 전송 실패] {e}")


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"toyvengers": {}, "pokemon_avail": {}, "initialized": False}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fetch_toyvengers_products(page):
    page.goto(TOYVENGERS_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(3500)
    page.mouse.wheel(0, 800)
    page.wait_for_timeout(1500)

    soup = BeautifulSoup(page.content(), "html.parser")
    products = {}

    for a_tag in soup.find_all("a", href=re.compile(r"/products/\d+")):
        href = a_tag.get("href", "")
        match = re.search(r"/products/(\d+)", href)
        if not match:
            continue
        prod_id = match.group(1)
        title = a_tag.get_text(" ", strip=True)
        if not title or len(title) < 2:
            parent = a_tag.find_parent(["li", "div"])
            if parent:
                title = parent.get_text(" ", strip=True)[:60]
        if title:
            products[prod_id] = {
                "title": title,
                "url": f"https://smartstore.naver.com/toyvengers/products/{prod_id}",
            }
    return products


def fetch_pokemon_available(page):
    page.goto(POKEMON_URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(2500)
    soup = BeautifulSoup(page.content(), "html.parser")

    available_products = {}
    items = soup.select("li.product-list__item, div.product-item, li[class*='item']")
    for item in items:
        text = item.get_text(" ", strip=True)
        link_tag = item.find("a", href=True)
        if not link_tag:
            continue

        href = link_tag["href"]
        full_url = href if href.startswith("http") else f"https://pokemonstore.co.kr{href}"

        upper_text = text.upper()
        is_sold_out = ("품절" in text) or ("SOLD OUT" in upper_text)
        if not is_sold_out and len(text) > 3:
            title_el = item.select_one("[class*='name'], [class*='title'], strong")
            title = title_el.get_text(strip=True) if title_el else text[:30]
            available_products[full_url] = title

    return available_products


def main():
    state = load_state()
    known_toy = state.get("toyvengers", {})
    known_poke = state.get("pokemon_avail", {})
    initialized = state.get("initialized", False)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
        )
        page = context.new_page()

        try:
            current_toy = fetch_toyvengers_products(page)
            if initialized and current_toy:
                for pid, info in current_toy.items():
                    if pid not in known_toy:
                        msg = f"🆕 [토이벤져스 신상품 등록]\n{info['title']}\n{info['url']}"
                        print(msg)
                        send_telegram(msg)
            if current_toy:
                known_toy.update(current_toy)

            current_poke = fetch_pokemon_available(page)
            if initialized and current_poke:
                for url, title in current_poke.items():
                    if url not in known_poke:
                        msg = f"🔥 [포켓몬스토어 입고/품절해제]\n{title}\n{url}"
                        print(msg)
                        send_telegram(msg)
            if current_poke is not None:
                known_poke = current_poke

            save_state({
                "toyvengers": known_toy,
                "pokemon_avail": known_poke,
                "initialized": True,
            })
            print(f"점검 완료: 토이벤져스 {len(known_toy)}개 / 포켓몬스토어 구매가능 {len(known_poke)}개")
        finally:
            browser.close()


if __name__ == "__main__":
    main()