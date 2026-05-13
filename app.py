from flask import Flask, render_template, request, jsonify, send_from_directory, url_for
import os, json, uuid, base64, io
from datetime import datetime
from PIL import Image
import numpy as np

BASE         = os.path.dirname(__file__)
UPLOAD_DIR   = os.path.join(BASE, 'uploads')
PROPOSAL_DIR = os.path.join(BASE, 'proposals')
os.makedirs(UPLOAD_DIR,   exist_ok=True)
os.makedirs(PROPOSAL_DIR, exist_ok=True)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024

# load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE, '.env'))
except ImportError:
    pass


def load_products():
    with open(os.path.join(BASE, 'config', 'products.json'), encoding='utf-8') as f:
        return json.load(f)


# ── image helpers ──────────────────────────────────────────────────────────────

def hex_to_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def img_to_b64(img: Image.Image, fmt='JPEG', quality=88) -> str:
    buf = io.BytesIO()
    if fmt == 'JPEG':
        img = img.convert('RGB')
    img.save(buf, format=fmt, quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()

def composite_view(modelo, view, color_hex, logo_filename, apps, size=700):
    """Coloriza a camisa (multiply) e aplica o logo nas posições definidas."""
    shirt_path = os.path.join(BASE, 'shirts', f'{modelo}_{view}.png')
    shirt = Image.open(shirt_path).convert('RGBA').resize((size, size), Image.LANCZOS)

    arr = np.array(shirt, dtype=np.float32)

    # Remove fundo branco → transparente
    rgb = arr[:, :, :3]
    is_white = np.all(rgb > 235, axis=2)
    arr[is_white, 3] = 0

    # Multiply blend: aplica a cor da camisa preservando sombras/volumes
    r, g, b = hex_to_rgb(color_hex)
    has_pixel = arr[:, :, 3] > 0
    arr[has_pixel, 0] *= r / 255
    arr[has_pixel, 1] *= g / 255
    arr[has_pixel, 2] *= b / 255

    colored = Image.fromarray(arr.astype(np.uint8), 'RGBA')

    # Fundo branco final
    result = Image.new('RGBA', (size, size), (255, 255, 255, 255))
    result.paste(colored, (0, 0), colored)

    # Aplica logotipo
    logo_path = os.path.join(UPLOAD_DIR, logo_filename)
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert('RGBA')
        for ap in apps:
            if ap.get('view') != view:
                continue
            lw = max(1, int(ap.get('size', 20) / 100 * size))
            lh = max(1, int(logo.height * lw / max(logo.width, 1)))
            logo_r = logo.resize((lw, lh), Image.LANCZOS)
            x = int(ap.get('x', 50) / 100 * size) - lw // 2
            y = int(ap.get('y', 50) / 100 * size) - lh // 2
            result.paste(logo_r, (x, y), logo_r)

    return result


# ── IA helpers ─────────────────────────────────────────────────────────────────

def describe_logo(logo_filename: str) -> str:
    key = os.getenv('OPENAI_API_KEY', '')
    if not key:
        return 'company logo with text and icon'
    logo_path = os.path.join(UPLOAD_DIR, logo_filename)
    if not os.path.exists(logo_path):
        return 'company logo'
    with open(logo_path, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode()
    try:
        import openai
        client = openai.OpenAI(api_key=key)
        resp = client.chat.completions.create(
            model='gpt-4o',
            messages=[{'role': 'user', 'content': [
                {'type': 'text', 'text': 'Describe this logo in one sentence for an AI image generation prompt. Focus on shapes, text, and colors. Be concise.'},
                {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b64}', 'detail': 'low'}}
            ]}],
            max_tokens=80
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        print(f'[describe_logo] {e}')
        return 'company logo with branding elements'


def generate_ai_photos(app_type: str, color_name: str, logo_desc: str, n=5) -> list:
    key = os.getenv('OPENAI_API_KEY', '')
    if not key:
        return []

    type_map = {
        'dtf':    'DTF (Direct-to-Film) heat transfer print',
        'silk':   'silk screen print',
        'bordado':'machine embroidery',
    }
    td = type_map.get(app_type, 'print application')

    prompts = [
        f'Extreme macro photography of a {td} on a {color_name} polo shirt. {logo_desc}. Fabric weave texture visible, studio lighting, commercial product photo, shallow depth of field.',
        f'Close-up detail shot of {td} branding on {color_name} polo shirt fabric. {logo_desc}. High detail, photorealistic, white studio background.',
        f'Macro product photography of {color_name} polo shirt chest area with {td} logo. {logo_desc}. Shallow depth of field, professional studio lighting.',
        f'Ultra-close macro of {td} application texture on {color_name} polo fabric. Shows {td.split()[0]} technique detail. {logo_desc}. Commercial quality.',
        f'Editorial flat lay photo of {color_name} polo shirt with {td} branding on white surface. {logo_desc}. Clean, minimalist, fashion photography.',
    ]

    import openai
    client = openai.OpenAI(api_key=key)
    photos = []
    for i, prompt in enumerate(prompts[:n]):
        try:
            resp = client.images.generate(
                model='dall-e-3',
                prompt=prompt,
                size='1024x1024',
                response_format='b64_json',
                quality='standard',
                n=1,
            )
            photos.append(resp.data[0].b64_json)
            print(f'[AI photo {i+1}/{n}] ok')
        except Exception as e:
            print(f'[AI photo {i+1}] failed: {e}')
    return photos


# ── routes ─────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html',
                           products=load_products(),
                           today=datetime.now().strftime('%d/%m/%Y'))


@app.route('/api/upload-logo', methods=['POST'])
def upload_logo():
    if 'logo' not in request.files:
        return jsonify(error='Nenhum arquivo'), 400
    file = request.files['logo']
    raw  = file.read()
    filename = uuid.uuid4().hex + '.png'

    try:
        img = Image.open(io.BytesIO(raw)).convert('RGBA')
    except Exception as e:
        return jsonify(error=f'Imagem inválida: {e}'), 400

    img.save(os.path.join(UPLOAD_DIR, filename))

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    b64 = base64.b64encode(buf.getvalue()).decode()

    return jsonify(filename=filename, preview=f'data:image/png;base64,{b64}', msg='Logo carregado ✓')


@app.route('/api/gerar', methods=['POST'])
def gerar():
    data    = request.get_json()
    pid     = uuid.uuid4().hex[:8].upper()
    products = load_products()
    modelo  = data.get('modelo', 'polo')
    views   = products[modelo]['views']

    # 1 ── composite: variant × view
    composited = {}   # str(vi) → {view: b64_jpeg}
    for vi, variant in enumerate(data.get('variants', [])):
        composited[str(vi)] = {}
        for view in views:
            try:
                img = composite_view(modelo, view, variant['color'],
                                     data['logo'], data.get('apps', []))
                composited[str(vi)][view] = img_to_b64(img, 'JPEG', 88)
            except Exception as e:
                print(f'[composite {view} v{vi}] {e}')
                composited[str(vi)][view] = ''

    # 2 ── AI photos (for first variant / first app)
    ai_photos  = []
    logo_desc  = describe_logo(data['logo'])
    first_app  = data['apps'][0] if data.get('apps') else {}
    app_type   = first_app.get('type', 'dtf')
    color_name = data['variants'][0]['name'] if data.get('variants') else 'azul'
    ai_photos  = generate_ai_photos(app_type, color_name, logo_desc)

    # 3 ── render self-contained HTML
    html = render_template(
        'proposta_site.html',
        data=data, composited=composited, ai_photos=ai_photos,
        products=products, views=views, pid=pid, logo_desc=logo_desc,
    )

    # 4 ── save
    with open(os.path.join(PROPOSAL_DIR, f'{pid}.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    with open(os.path.join(PROPOSAL_DIR, f'{pid}.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return jsonify(id=pid, url=url_for('serve_proposal', pid=pid))


@app.route('/proposta/<pid>')
def serve_proposal(pid):
    path = os.path.join(PROPOSAL_DIR, f'{pid}.html')
    if not os.path.exists(path):
        return 'Proposta não encontrada', 404
    with open(path, encoding='utf-8') as f:
        return f.read(), 200, {'Content-Type': 'text/html; charset=utf-8'}


@app.route('/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.route('/shirts/<path:filename>')
def serve_shirt(filename):
    return send_from_directory(os.path.join(BASE, 'shirts'), filename)


if __name__ == '__main__':
    app.run(debug=True, port=5001)
