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

AI_PHOTOS_COUNT = 1  # aumentar para 5 depois de validar

# carrega .env e confirma a chave no startup
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE, '.env'))
except ImportError:
    pass
_key = os.getenv('OPENAI_API_KEY', '')
print(f'[startup] OPENAI_API_KEY: {"ok (" + _key[:12] + "...)" if _key else "NAO ENCONTRADA"}')
_gkey = os.getenv('GOOGLE_API_KEY', '')
print(f'[startup] GOOGLE_API_KEY: {"ok (" + _gkey[:12] + "...)" if _gkey else "NAO ENCONTRADA — verifique o .env"}')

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


def generate_ai_photos(shirt_composite, logo_path: str, app_type: str, color_name: str, logo_desc: str = '', n=1) -> list:
    """
    Gemini recebe:
      IMAGE 1 — composite Pillow (camisa colorida + logo já posicionado)
      IMAGE 2 — logo original do upload
    Tarefa: tornar IMAGE 1 fotorrealista preservando logo idêntico ao IMAGE 2.
    """
    gkey = os.getenv('GOOGLE_API_KEY', '')
    if not gkey or shirt_composite is None:
        print('[AI photos] Google key nao encontrada ou sem imagem base')
        return []
    if not logo_path or not os.path.exists(logo_path):
        print('[AI photos] logo nao encontrado')
        return []

    print(f'[AI photos] gerando {n} foto(s) — Gemini fotorrealismo sobre composite')

    tech_map = {
        'dtf': {
            'name': 'DTF (Direct-to-Film) heat transfer print',
            'look': (
                'The logo surface is smooth and slightly raised from the fabric, '
                'with vivid full-color ink that sits on top of the weave. '
                'Colors are bold and exact. Edges are crisp with a very slight glossy finish. '
                'Fabric texture is visible around the print but not through it.'
            ),
        },
        'silk': {
            'name': 'silk screen print',
            'look': (
                'The logo is flat ink directly on the fabric. '
                'The piquet weave texture is subtly visible through the ink. '
                'Ink edges are slightly soft. Colors are solid and opaque. '
                'The print feels like part of the fabric surface.'
            ),
        },
        'bordado': {
            'name': 'machine embroidery',
            'look': (
                'The logo is stitched with raised thread — 3D textile relief clearly visible. '
                'Individual thread rows and stitching direction catch the light differently. '
                'Thread sheen contrasts with the matte fabric. '
                'Edges have a slight underlay padding giving the logo volume and depth.'
            ),
        },
    }
    tech = tech_map.get(app_type, {'name': 'print', 'look': 'applied on fabric surface'})
    logo_hint = f'\nLogo description: {logo_desc}.' if logo_desc else ''

    prompt = (
        f'You are a professional advertising photographer.\n\n'
        f'You have two reference images:\n'
        f'- IMAGE 1: a flat digital mockup of a {color_name} polo shirt with the client logo already composited in position.\n'
        f'- IMAGE 2: the original company logo shown on a dark background so its true colors are visible.{logo_hint}\n\n'

        f'## YOUR TASK\n'
        f'Transform IMAGE 1 into a high-end advertising product photograph. '
        f'The result should look like it was shot in a professional studio — not a digital render.\n\n'

        f'## CAMERA & LIGHTING\n'
        f'- Lens: 50mm equivalent, f/2.8 aperture — shallow depth of field\n'
        f'- Angle: diagonal overhead close-up, camera tilted ~45° from above, aimed at the chest/logo area\n'
        f'- Focus point: the logo — razor sharp, with the shirt fabric falling slightly soft toward edges\n'
        f'- Lighting: soft box key light from upper left, subtle fill from right, no harsh shadows\n'
        f'- Background: clean white, slightly blown out\n\n'

        f'## SHIRT\n'
        f'- Color: {color_name}\n'
        f'- Fabric: piquet polo weave — show realistic cotton texture, natural micro-creases and drape\n'
        f'- The shirt collar and button placket should be partially visible for context\n\n'

        f'## LOGO APPLICATION\n'
        f'- Technique: {tech["name"]}\n'
        f'- Visual quality: {tech["look"]}\n'
        f'- Position: keep EXACTLY as shown in IMAGE 1 — do not move or rescale the logo\n'
        f'- The logo must be reproduced PIXEL-PERFECT from IMAGE 2: same colors, same typography, same proportions, same shapes\n\n'

        f'## CRITICAL CONSTRAINTS\n'
        f'1. The logo is COMPLETE as shown in IMAGE 2 — it has NO additional icons, symbols, monograms, or graphic elements above, below, or beside it. Do not add any.\n'
        f'2. Reproduce IMAGE 2 with absolute fidelity: exact colors (including white elements that appear white on the dark background), exact typography, exact proportions, exact shapes — nothing added, nothing removed, nothing altered.\n'
        f'3. There is ONE logo on the shirt, positioned exactly as in IMAGE 1. Do not place any second logo, symbol, or decorative mark anywhere else on the shirt.\n'
        f'4. The logo must look physically integrated with {tech["name"]} texture — not a flat digital paste, not floating.\n'
        f'5. Final image: portrait orientation preferred, magazine/catalog quality, suitable for a commercial proposal.'
    )

    from google import genai as gai
    from google.genai import types as gtypes
    gclient = gai.Client(api_key=gkey)

    buf = io.BytesIO()
    shirt_composite.convert('RGB').save(buf, format='PNG')
    composite_bytes = buf.getvalue()

    # Coloca o logo em fundo escuro para que elementos brancos/claros fiquem visíveis ao Gemini
    logo_orig = Image.open(logo_path).convert('RGBA')
    logo_bg = Image.new('RGBA', logo_orig.size, (30, 30, 30, 255))
    logo_bg.paste(logo_orig, (0, 0), logo_orig)
    logo_buf = io.BytesIO()
    logo_bg.convert('RGB').save(logo_buf, format='PNG')
    logo_bytes = logo_buf.getvalue()

    photos = []
    for i in range(n):
        try:
            resp = gclient.models.generate_content(
                model='gemini-3.1-flash-image-preview',
                contents=[
                    gtypes.Part.from_bytes(data=composite_bytes, mime_type='image/png'),
                    gtypes.Part.from_bytes(data=logo_bytes,      mime_type='image/png'),
                    prompt,
                ],
                config=gtypes.GenerateContentConfig(response_modalities=['IMAGE', 'TEXT'])
            )
            for part in resp.candidates[0].content.parts:
                if hasattr(part, 'inline_data') and part.inline_data:
                    img = Image.open(io.BytesIO(part.inline_data.data)).convert('RGB')
                    photos.append(img_to_b64(img, 'JPEG', 92))
                    print(f'[AI photo {i+1}/{n}] ok')
                    break
            else:
                print(f'[AI photo {i+1}/{n}] gemini nao retornou imagem')
        except Exception as e:
            print(f'[AI photo {i+1}/{n}] failed: {e}')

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

    # 2 ── AI photos: Gemini recebe composite (camisa+logo) + logo original → fotorrealismo
    first_app  = data['apps'][0] if data.get('apps') else {}
    app_type   = first_app.get('type', 'dtf')
    app_view   = first_app.get('view', views[0])
    color_name = data['variants'][0]['name'] if data.get('variants') else 'azul'
    logo_desc  = describe_logo(data['logo'])

    try:
        # composite COM logo — serve de referência visual de posição para o Gemini
        shirt_composite = composite_view(modelo, app_view, data['variants'][0]['color'],
                                         data['logo'], data.get('apps', []))
    except Exception as e:
        print(f'[shirt_composite] {e}')
        shirt_composite = None

    logo_path = os.path.join(UPLOAD_DIR, data['logo'])
    ai_photos = generate_ai_photos(shirt_composite, logo_path, app_type, color_name,
                                   logo_desc=logo_desc, n=AI_PHOTOS_COUNT)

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
