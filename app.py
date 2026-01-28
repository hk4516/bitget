from flask import Flask, render_template, request, jsonify
from playwright.sync_api import sync_playwright
import time
import re

app = Flask(__name__)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/scrape', methods=['POST'])
def scrape():
    data = request.get_json()
    url = data.get('url')

    if not url:
        return jsonify({'error': 'URL is required'}), 400

    try:
        images = scrape_images_with_playwright(url)
        return jsonify({'images': images})
    except Exception as e:
        print(f"Scraping failed: {e}")
        return jsonify({'error': str(e)}), 500

def scrape_images_with_playwright(url):
    images = []
    with sync_playwright() as p:
        # Launch browser
        browser = p.chromium.launch(headless=True)
        try:
            # Create a new page
            page = browser.new_page()

            # Set viewport to something reasonable
            page.set_viewport_size({"width": 1280, "height": 800})

            # Go to URL
            print(f"Navigating to {url}...")
            page.goto(url, timeout=30000)

            # Wait for initial load
            page.wait_for_load_state("networkidle")

            # Scroll repeatedly to load more content
            # The user wants "keep getting new images".
            # We'll scroll a decent amount (e.g., 20 times or until no new content)
            last_height = page.evaluate("document.body.scrollHeight")
            scroll_attempts = 0
            max_scrolls = 15  # Adjust based on desired volume

            while scroll_attempts < max_scrolls:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(1) # Wait for network requests

                new_height = page.evaluate("document.body.scrollHeight")
                if new_height == last_height:
                    # Maybe reached bottom, but let's give it one more chance
                    # as sometimes network is slow
                    time.sleep(1)
                    new_height = page.evaluate("document.body.scrollHeight")
                    if new_height == last_height:
                        break

                last_height = new_height
                scroll_attempts += 1
                print(f"Scrolled {scroll_attempts}/{max_scrolls}")

            # Extract images
            # Zigzag reviews usually store high-res images in specific patterns
            # We look for img tags and try to get the best quality URL

            print("Extracting images...")
            img_elements = page.query_selector_all('img')

            seen = set()
            for img in img_elements:
                src = img.get_attribute('src')
                if not src:
                    continue

                # Filter for relevant images (Zigzag CDN)
                if 'image-farm.s.zigzag.kr' in src or 'product-image' in src:
                    # Try to get the original/high-quality version if possible
                    # Zigzag URLs often have query params for resizing: ?width=400...
                    # We can strip them to get the original
                    clean_url = src.split('?')[0]

                    # Deduplicate
                    if clean_url not in seen:
                        images.append(src) # Keep original src for display, or clean?
                        # User wants to view large image.
                        # Let's store the 'clean' (large) URL for the lightbox,
                        # but maybe return both?
                        # For simplicity, let's return the URL as found, and let frontend handle HQ.
                        # Actually, removing query params usually gives the full image.

                        # Let's return the clean URL for better quality downloading
                        # But sometimes the thumbnail is separate.
                        # Let's stick to the clean URL for the list.

                        seen.add(clean_url)

            # Convert set to list (using the seen set which has clean urls)
            images = list(seen)

        finally:
            browser.close()

    return images

if __name__ == '__main__':
    app.run(debug=True, port=5000)
