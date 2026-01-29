from flask import Flask, render_template, request, jsonify
from playwright.sync_api import sync_playwright
import time
import re
from collections import Counter, defaultdict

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
        result = scrape_data_with_playwright(url)
        return jsonify(result)
    except Exception as e:
        print(f"Scraping failed: {e}")
        return jsonify({'error': str(e)}), 500

def scrape_data_with_playwright(url):
    images = []
    reviews_data = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_viewport_size({"width": 1280, "height": 800})

            print(f"Navigating to {url}...")
            page.goto(url, timeout=60000)
            page.wait_for_load_state("networkidle")

            # Scroll loop
            last_height = page.evaluate("document.body.scrollHeight")
            scroll_attempts = 0
            max_scrolls = 15

            while scroll_attempts < max_scrolls:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(1.5)

                new_height = page.evaluate("document.body.scrollHeight")
                if new_height == last_height:
                    time.sleep(1)
                    new_height = page.evaluate("document.body.scrollHeight")
                    if new_height == last_height:
                        break
                last_height = new_height
                scroll_attempts += 1
                print(f"Scrolled {scroll_attempts}/{max_scrolls}")

            # --- Extract Images ---
            print("Extracting images...")
            img_elements = page.query_selector_all('img')
            seen_imgs = set()
            for img in img_elements:
                src = img.get_attribute('src')
                if not src: continue
                if 'image-farm.s.zigzag.kr' in src or 'product-image' in src:
                    clean_url = src.split('?')[0]
                    if clean_url not in seen_imgs:
                        images.append(src) # Keep original with query for now
                        seen_imgs.add(clean_url)

            # --- Extract Review Metadata ---
            print("Extracting review metadata...")
            review_elements = page.query_selector_all('div[data-review-feed-index]')

            for review_el in review_elements:
                review_info = {}

                # 1. Body Info (Info)
                body_info = review_el.evaluate("""el => {
                    const allDivs = Array.from(el.querySelectorAll('div'));
                    const infoLabel = allDivs.find(d => d.innerText === '정보');
                    if (infoLabel) {
                        const parent = infoLabel.parentElement;
                        if (parent) {
                             return parent.innerText.replace('정보', '').trim();
                        }
                    }
                    return null;
                }""")
                if body_info:
                    review_info['body_info'] = body_info.split('\n')

                # 2. Attributes (Size, Quality, Comfort)
                for attr in ['사이즈', '퀄리티', '착용감']:
                    val = review_el.evaluate(f"""el => {{
                        const allDivs = Array.from(el.querySelectorAll('div'));
                        const label = allDivs.find(d => d.innerText === '{attr}');
                        if (label) {{
                            const parent = label.parentElement;
                            if (parent) {{
                                return parent.innerText.replace('{attr}', '').trim();
                            }}
                        }}
                        return null;
                    }}""")
                    if val:
                        review_info[attr] = val

                # 3. Options
                # Important: Extract the full option string to use as a key
                option_val = review_el.evaluate("""el => {
                    const allDivs = Array.from(el.querySelectorAll('div'));
                    const label = allDivs.find(d => d.innerText === '옵션');
                    if (label) {
                        const parent = label.parentElement;
                        return parent ? parent.innerText.replace('옵션', '').trim() : null;
                    }
                    return null;
                }""")
                if option_val:
                    # Clean up option string (replace newlines with spaces for consistent keys)
                    review_info['option'] = option_val.replace('\n', ' ')

                if review_info:
                    reviews_data.append(review_info)

        finally:
            browser.close()

    # --- Aggregate Statistics per Option ---
    # Structure:
    # {
    #   'Overall': { ... },
    #   'Option A': { ... },
    #   'Option B': { ... }
    # }

    # Helper to init stats object
    def init_stats_obj():
        return {
            'count': 0,
            'attributes': {
                '사이즈': Counter(),
                '퀄리티': Counter(),
                '착용감': Counter()
            },
            'body_stats': {
                'heights': [],
                'weights': []
            }
        }

    stats_by_option = defaultdict(init_stats_obj)
    overall_key = 'Overall' # Global stats

    for r in reviews_data:
        # Determine the keys to update (always Overall, plus specific option if exists)
        keys_to_update = [overall_key]
        if 'option' in r and r['option']:
            keys_to_update.append(r['option'])

        for key in keys_to_update:
            target = stats_by_option[key]
            target['count'] += 1

            # Attributes
            for attr in ['사이즈', '퀄리티', '착용감']:
                if attr in r and r[attr]:
                    target['attributes'][attr][r[attr]] += 1

            # Body Info
            if 'body_info' in r and r['body_info']:
                raw_info = r['body_info']
                for item in raw_info:
                    h_match = re.search(r'(\d{3})cm', item)
                    if h_match:
                        target['body_stats']['heights'].append(int(h_match.group(1)))

                    w_match = re.search(r'(\d{2,3})kg', item)
                    if w_match:
                        target['body_stats']['weights'].append(int(w_match.group(1)))

    return {'images': images, 'stats_by_option': stats_by_option}

if __name__ == '__main__':
    app.run(debug=True, port=5000)
