from playwright.sync_api import sync_playwright, expect
import os

def run(playwright):
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()

    # 1. Go to Home
    page.goto("http://127.0.0.1:5000/")
    expect(page.get_by_role("heading", name="가상 피팅 모델 사진 업로드")).to_be_visible()
    page.screenshot(path="/home/jules/verification/1_home.png")

    # 2. Upload Model
    # Need absolute path for upload
    image_path = os.path.abspath("test_image.jpg")
    page.set_input_files("input[type='file']", image_path)
    page.click("button[type='submit']")

    # 3. Check Mode Selection
    expect(page.get_by_role("heading", name="피팅 방식 선택")).to_be_visible()
    page.screenshot(path="/home/jules/verification/2_mode.png")

    # 4. Click Reference Mode
    page.click("a[href*='mode=reference']")

    # 5. Check Upload Garments
    expect(page.get_by_role("heading", name="옷 업로드 (레퍼런스)")).to_be_visible()
    page.screenshot(path="/home/jules/verification/3_upload.png")

    browser.close()

with sync_playwright() as playwright:
    run(playwright)
