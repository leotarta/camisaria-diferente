# Conversa de desenvolvimento — Camisaria Diferente

**Data:** maio 2026  
**Objetivo:** substituir o fluxo manual de propostas (Nano Banana → Photoshop → PDF) por um sistema automatizado com IA.

---

## Ponto de partida

O amigo do Leo tem uma confecção de uniformes. O processo atual é manual e demorado. A ideia foi criar um sistema local em Python/Flask onde o vendedor preenche um formulário, arrasta o logo sobre a camisa e gera uma proposta bonita automaticamente.

---

## Decisões de arquitetura

### Por que Flask local (não web)?
- Sem necessidade de servidor, hospedagem ou banco de dados
- Roda no computador do vendedor com `./run.sh`
- Propostas salvas como HTML autocontido — pode ser enviada por e-mail ou WhatsApp

### Por que multiply blend para colorização?
- Uma única imagem cinza da camisa serve para qualquer cor
- CSS: `mix-blend-mode: multiply` + background colorido
- Servidor: numpy multiply blend sobre array RGBA
- Sem precisar de um PNG por cor

### Por que base64 no HTML gerado?
- Mini-site completamente autocontido — funciona sem internet e sem servidor
- Uma proposta = um arquivo `.html` (~1.5–2MB)
- Pode ser baixado, arquivado e aberto em qualquer navegador anos depois

---

## O que foi construído

### `app.py` — servidor Flask

**Rotas:**
- `GET /` → formulário de criação
- `POST /api/upload-logo` → salva logo (PNG RGBA, sem remover fundo)
- `POST /api/gerar` → gera a proposta completa
- `GET /proposta/<pid>` → serve o HTML gerado

**Funções principais:**
- `composite_view(modelo, view, color_hex, logo_filename, apps)` — coloriza a camisa com numpy multiply e cola o logo nas posições x/y/size definidas
- `describe_logo(filename)` — manda o logo pro GPT-4o Vision, recebe descrição em 1 frase para usar como prompt
- `generate_ai_photos(app_type, color_name, logo_desc, n=5)` — gera 5 imagens DALL-E 3 com prompts variados (macro textura, close-up, flat lay, etc.)

### `templates/index.html` — formulário

- Painel esquerdo (360px): dados do cliente, cores, upload do logo, posições de aplicação
- Painel direito: preview da camisa com drag-to-position do logo
- Scroll/pinch zoom no preview (1×–4×, pan enquanto zoom > 1, duplo-clique reseta)
- Colorização CSS multiply em tempo real
- Sliders de tamanho do logo por posição
- Tabs para alternar entre vistas (frente, costas, mangas)

### `templates/proposta_site.html` — mini-site gerado

**Seções:**
1. **Hero** — camisa girando entre 4 vistas com animação 3D (CSS rotateY + perspective), setas ← →, atalhos de teclado, zoom/pan, swatches de cor
2. **Galeria** — 5 fotos realistas geradas por DALL-E 3 com scroll-reveal e lightbox
3. **Ficha Técnica** — tabela cliente/material/tamanhos, cards de aplicação com miniatura, paleta de cores, observações
4. **Footer** — referência e data

**Funcionalidades JS:**
- `applyAccent(hex)` — muda o tema de cor do site inteiro ao trocar de variante
- `setView(idx)` / `rotate(dir)` — troca a vista com animação de rotação
- `setVariant(vi)` — troca cor da camisa, atualiza swatches e tema
- `dlHtml()` — baixa o HTML completo como arquivo local
- IntersectionObserver para animação das fotos na galeria
- Lightbox nativo (sem jQuery)

### `config/products.json`
Define modelos de camisa: vistas disponíveis, labels, posições padrão de hotspot.

### `shirts/`
PNGs em escala de cinza com fundo branco (~700×700px). Uma imagem por vista por modelo.

---

## Problemas resolvidos durante o desenvolvimento

| Problema | Solução |
|---|---|
| `rembg` lançava `SystemExit` (não `Exception`) | Capturado com `BaseException`, depois removido — usuário sempre envia logo com fundo transparente |
| Python 3.14 como default, pacotes em 3.11 | Todos os comandos usam `/opt/homebrew/opt/python@3.11/bin/python3.11` explicitamente |
| Chaves int no dict `composited` viravam string no JSON | Jinja acessa via `composited[vi|string][view]` |
| White blob no polo_costas gerado pela IA | Usuário refez a imagem no Photoshop |
| Template referenciando `data.applications` após renomear para `apps` | Corrigido para `APPS = data.apps` no template |

---

## Configuração

```bash
# Dependências
pip install Flask Pillow numpy openai python-dotenv

# Chave OpenAI (platform.openai.com → API keys)
echo "OPENAI_API_KEY=sk-..." > .env

# Rodar
./run.sh
# http://localhost:5001
```

**Custo por proposta:** ~$0.20 (5 imagens DALL-E 3 standard 1024×1024 + GPT-4o Vision)

---

## Repositório

https://github.com/leotarta/camisaria-diferente

---

## Próximos passos possíveis

- Adicionar mais modelos (camiseta, moletom, jaleco)
- Exportar PDF real via Puppeteer/wkhtmltopdf em vez de `window.print()`
- Histórico de propostas na página inicial
- Campo de quantidade por tamanho com cálculo de custo estimado
- Envio direto por WhatsApp/e-mail via botão na proposta
