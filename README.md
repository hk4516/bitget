# Zigzag Review Gallery Viewer

이 애플리케이션은 Zigzag 리뷰 갤러리 페이지의 URL을 입력받아, 해당 페이지에 있는 이미지들을 추출하여 그리드 형태로 보여주는 웹 뷰어입니다.
Playwright를 사용하여 자동으로 페이지를 스크롤하고 이미지를 로딩합니다.

## 기능

- **자동 스크롤 스크래핑**: 페이지를 자동으로 스크롤하여 동적으로 로딩되는 이미지를 모두 가져옵니다.
- **갤러리 뷰**: 추출된 이미지를 깔끔한 그리드 형태로 보여줍니다.
- **크게 보기 (Lightbox)**: 이미지를 클릭하면 고화질로 크게 볼 수 있습니다.
- **다운로드**: 크게 보기 화면에서 "Download Image" 버튼을 제공합니다.

## 설치 방법

1. Python (3.7 이상)이 설치되어 있어야 합니다.
2. 프로젝트 폴더로 이동한 후, 필요한 패키지를 설치합니다:

```bash
pip install -r requirements.txt
```

3. Playwright 브라우저를 설치합니다:

```bash
playwright install chromium
```

## 실행 방법

1. 애플리케이션을 실행합니다:

```bash
python app.py
```

2. 웹 브라우저를 열고 아래 주소로 접속합니다:

```
http://localhost:5000
```

3. 입력창에 Zigzag 리뷰 갤러리 URL을 입력하고 "View Gallery" 버튼을 클릭합니다.
   - 예시 URL: `https://zigzag.kr/review/gallery/167473826`
   - **주의**: 이미지를 가져오는데 몇 초 정도 걸릴 수 있습니다 (자동 스크롤 진행 중).

## 문제 해결

- **이미지가 안 보일 때**: URL이 올바른지 확인해주세요.
- **서버 오류**: 터미널 로그를 확인해주세요. Playwright 관련 오류라면 `playwright install chromium`을 다시 실행해보세요.
