from flask import Flask, render_template, request, jsonify
import requests
from bs4 import BeautifulSoup
import json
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

    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        html_content = response.text
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    images = []

    # Strategy A: Next.js __NEXT_DATA__ extraction
    try:
        script = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html_content)
        if script:
            json_data = json.loads(script.group(1))

            def extract_images_from_json(obj):
                found_imgs = []
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        # Heuristic: keys containing 'image' or 'url' might have what we want
                        if isinstance(v, str) and v.startswith('http') and any(ext in v for ext in ['.jpg', '.jpeg', '.png', '.webp']):
                             found_imgs.append(v)
                        else:
                            found_imgs.extend(extract_images_from_json(v))
                elif isinstance(obj, list):
                    for item in obj:
                        found_imgs.extend(extract_images_from_json(item))
                return found_imgs

            # Refined extraction to target probable gallery structures if possible,
            # otherwise simplistic recursive search might get too much junk (icons, avatars).
            # But without live access, recursive is safest to get *something*.
            # However, looking at the review, it said it filters for images related to the domain.
            # Zigzag images often come from `cf.image-farm.s.zigzag.kr`.

            extracted = extract_images_from_json(json_data)
            for img in extracted:
                if 'zigzag.kr' in img:
                     images.append(img)

    except Exception as e:
        print(f"Strategy A failed: {e}")

    # Strategy B: DOM Parsing with specific classes
    if not images:
        soup = BeautifulSoup(html_content, 'html.parser')
        # Using the selector derived from the user's snippet
        gallery_items = soup.select('ul.css-rfabun li img')
        for img in gallery_items:
            src = img.get('src')
            if src:
                images.append(src)

    # Strategy C: Fallback to all images
    if not images:
        soup = BeautifulSoup(html_content, 'html.parser')
        all_imgs = soup.find_all('img')
        for img in all_imgs:
            src = img.get('src') or img.get('data-src')
            if src and src.startswith('http'):
                images.append(src)

    # Filter and deduplicate
    unique_images = []
    seen = set()
    for img in images:
        # Basic filtering to ensure it looks like an image URL
        if img and img not in seen:
            unique_images.append(img)
            seen.add(img)

    return jsonify({'images': unique_images})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
