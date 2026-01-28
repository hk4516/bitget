import os
import time
import base64
import io
import google.generativeai as genai
from PIL import Image
from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = 'supersecretkey'  # Needed for session

# Configure Google Generative AI
API_KEY = os.getenv("GOOGLE_API_KEY")
if not API_KEY:
    print("Warning: GOOGLE_API_KEY not found in environment variables.")

genai.configure(api_key=API_KEY)

# Use the requested model
MODEL_NAME = 'models/nano-banana-pro-preview'
model = genai.GenerativeModel(MODEL_NAME)

UPLOAD_FOLDER = 'static/uploads'
RESULT_FOLDER = 'static/results'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['RESULT_FOLDER'] = RESULT_FOLDER

# Ensure folders exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULT_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_image_from_model(prompt, content_images):
    """Helper function to call the API and save the result."""
    try:
        response = model.generate_content([prompt, *content_images])

        generated_image_data = None

        if hasattr(response, 'parts'):
            for part in response.parts:
                if hasattr(part, 'inline_data') and part.inline_data:
                     generated_image_data = part.inline_data.data
                     break

        if not generated_image_data:
             print("No image data found in response.")
             # Fallback or error handling
             return None, "No image data returned from API. Text: " + response.text

        result_filename = f"result_{int(time.time())}.png"
        result_path = os.path.join(app.config['RESULT_FOLDER'], result_filename)

        with open(result_path, 'wb') as f:
            f.write(generated_image_data)

        return result_filename, None

    except Exception as e:
        print(f"API Error: {e}")
        return None, str(e)

@app.route('/')
def index():
    """Step 1: Upload Model Photo"""
    return render_template('index.html')

@app.route('/upload_model', methods=['POST'])
def upload_model():
    if 'model_image' not in request.files:
        return redirect(request.url)

    file = request.files['model_image']

    if file.filename == '':
        return redirect(request.url)

    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        session['model_image'] = filename
        return redirect(url_for('select_mode'))

    return redirect(request.url)

@app.route('/select_mode')
def select_mode():
    """Step 2: Choose Fitting Mode"""
    if 'model_image' not in session:
        return redirect(url_for('index'))
    return render_template('select_mode.html')

@app.route('/upload_garments')
def upload_garments():
    """Step 3: Upload Garments based on mode"""
    if 'model_image' not in session:
        return redirect(url_for('index'))

    mode = request.args.get('mode')
    if mode not in ['separate', 'reference']:
        return redirect(url_for('select_mode'))

    session['mode'] = mode
    return render_template('upload_garments.html', mode=mode)

@app.route('/generate', methods=['POST'])
def generate():
    if 'model_image' not in session or 'mode' not in session:
        return redirect(url_for('index'))

    mode = session['mode']
    model_img_filename = session['model_image']
    model_img_path = os.path.join(app.config['UPLOAD_FOLDER'], model_img_filename)

    try:
        model_pil = Image.open(model_img_path)
    except Exception as e:
        print(f"Error opening model image: {e}")
        return redirect(url_for('index'))

    prompt = ""
    content_images = [model_pil]

    if mode == 'separate':
        top_file = request.files.get('top_image')
        bottom_file = request.files.get('bottom_image')

        if not top_file or not bottom_file:
             return redirect(url_for('upload_garments', mode=mode))

        top_filename = secure_filename(top_file.filename)
        bottom_filename = secure_filename(bottom_file.filename)

        top_path = os.path.join(app.config['UPLOAD_FOLDER'], top_filename)
        bottom_path = os.path.join(app.config['UPLOAD_FOLDER'], bottom_filename)

        top_file.save(top_path)
        bottom_file.save(bottom_path)

        # Save to session for rerun
        session['top_image'] = top_filename
        session['bottom_image'] = bottom_filename

        content_images.append(Image.open(top_path))
        content_images.append(Image.open(bottom_path))

        prompt = "Here is a model (first image), a top (second image), and a bottom (third image). Generate a realistic image of the model wearing this top and bottom. Keep the model's pose and face exactly the same."

    elif mode == 'reference':
        ref_file = request.files.get('reference_image')
        if not ref_file:
             return redirect(url_for('upload_garments', mode=mode))

        ref_filename = secure_filename(ref_file.filename)
        ref_path = os.path.join(app.config['UPLOAD_FOLDER'], ref_filename)
        ref_file.save(ref_path)

        # Save to session for rerun
        session['reference_image'] = ref_filename

        content_images.append(Image.open(ref_path))

        prompt = "Here is a model (first image) and a reference style image (second image). Generate a realistic image of the model wearing the clothes from the reference image. Keep the model's pose and face exactly the same."

    # Call Helper
    result_filename, error = generate_image_from_model(prompt, content_images)

    if result_filename:
        session['result_image'] = result_filename
        return redirect(url_for('result'))
    else:
        return f"Generation Failed: {error}"

@app.route('/generate_rerun')
def generate_rerun():
    # Logic to reuse files from session
    if 'model_image' not in session or 'mode' not in session:
        return redirect(url_for('index'))

    mode = session['mode']
    model_img_filename = session['model_image']
    model_img_path = os.path.join(app.config['UPLOAD_FOLDER'], model_img_filename)

    try:
        model_pil = Image.open(model_img_path)
    except Exception:
        return redirect(url_for('index'))

    content_images = [model_pil]
    prompt = ""

    if mode == 'separate':
        if 'top_image' not in session or 'bottom_image' not in session:
            return redirect(url_for('upload_garments', mode='separate'))

        top_path = os.path.join(app.config['UPLOAD_FOLDER'], session['top_image'])
        bottom_path = os.path.join(app.config['UPLOAD_FOLDER'], session['bottom_image'])

        content_images.append(Image.open(top_path))
        content_images.append(Image.open(bottom_path))
        prompt = "Here is a model (first image), a top (second image), and a bottom (third image). Generate a realistic image of the model wearing this top and bottom. Keep the model's pose and face exactly the same."

    elif mode == 'reference':
        if 'reference_image' not in session:
            return redirect(url_for('upload_garments', mode='reference'))

        ref_path = os.path.join(app.config['UPLOAD_FOLDER'], session['reference_image'])
        content_images.append(Image.open(ref_path))
        prompt = "Here is a model (first image) and a reference style image (second image). Generate a realistic image of the model wearing the clothes from the reference image. Keep the model's pose and face exactly the same."

    # Call Helper
    result_filename, error = generate_image_from_model(prompt, content_images)

    if result_filename:
        session['result_image'] = result_filename
        return redirect(url_for('result'))
    else:
        return f"Rerun Failed: {error}"

@app.route('/result')
def result():
    if 'result_image' not in session:
        return redirect(url_for('index'))
    return render_template('result.html', image_file=session['result_image'])

@app.route('/rerun')
def rerun():
    return redirect(url_for('generate_rerun'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)
