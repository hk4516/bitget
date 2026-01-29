from flask import Flask, render_template, request, jsonify
from playwright.sync_api import sync_playwright
import time
import re
from collections import Counter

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
            # We select all review containers. Assuming they have data-review-feed-index
            review_elements = page.query_selector_all('div[data-review-feed-index]')

            for review_el in review_elements:
                review_info = {}

                # Helper to extract text from a sibling of a label
                def get_text_for_label(label_text):
                    # Find element containing the label
                    # We use XPath to find text node "Label" then go up to parent, then find sibling
                    # or just traverse the text content of the container
                    try:
                        # Find a div that contains exactly the label text
                        # This is tricky with simple selectors.
                        # Let's get the inner text of the whole review element and parse it,
                        # OR use more specific locators if possible.
                        # Using JS evaluation is often easier for this structure
                        pass
                    except:
                        pass

                # Let's use evaluate on the element to get structured text
                # We look for specific blocks based on the HTML structure analysis

                # 1. Body Info (Info)
                # Look for "정보" text and get following spans
                body_info = review_el.evaluate("""el => {
                    const spans = Array.from(el.querySelectorAll('span'));
                    // The body info usually appears in a group of spans like "155cm", "47kg"
                    // We can heuristically find them or look for the "정보" label parent

                    // Strategy: Find element with text "정보", then look in its parent/siblings
                    const allDivs = Array.from(el.querySelectorAll('div'));
                    const infoLabel = allDivs.find(d => d.innerText === '정보');
                    if (infoLabel) {
                        // The values are usually in a sibling div
                        const parent = infoLabel.parentElement;
                        if (parent) {
                             const valueContainer = parent.querySelector('div span').parentElement;
                             // Or just get all text from parent and filter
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
                            // The structure is typically: <div>Label</div> <div>Value</div> wrapped in a flex container
                            // So we check the next sibling or the parent text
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
                    review_info['option'] = option_val

                if review_info:
                    reviews_data.append(review_info)

        finally:
            browser.close()

    # --- Aggregate Statistics ---
    stats = {
        'total_reviews_scanned': len(reviews_data),
        'attributes': {
            '사이즈': Counter(),
            '퀄리티': Counter(),
            '착용감': Counter()
        },
        'options': Counter(),
        'body_stats': {
            'heights': [],
            'weights': []
        }
    }

    for r in reviews_data:
        # Attributes
        for key in ['사이즈', '퀄리티', '착용감']:
            if key in r and r[key]:
                stats['attributes'][key][r[key]] += 1

        # Options
        if 'option' in r and r['option']:
            # Option string might be complex, simplify if needed or keep full string
            # e.g., "Color: Black\nSize: M" -> just keep unique string
            stats['options'][r['option'].replace('\n', ' ')] += 1

        # Body Info parsing (heuristic)
        if 'body_info' in r and r['body_info']:
            # Expected format list: ['155cm', '47kg', ...]
            # The JS extraction might return a single string or list depending on implementation
            # Currently it returns a list of strings if split by \n
            raw_info = r['body_info']
            for item in raw_info:
                # Find height
                h_match = re.search(r'(\d{3})cm', item)
                if h_match:
                    stats['body_stats']['heights'].append(int(h_match.group(1)))

                # Find weight
                w_match = re.search(r'(\d{2,3})kg', item)
                if w_match:
                    stats['body_stats']['weights'].append(int(w_match.group(1)))

    return {'images': images, 'stats': stats}

if __name__ == '__main__':
    app.run(debug=True, port=5000)
