# Camisaria Diferente — Gerador de Propostas

Sistema local para geração de propostas de uniformes. Substitui o fluxo manual (Nano Banana → Photoshop → PDF) por um mini-site HTML autocontido e interativo.

## O que faz

1. Preenche um formulário com dados do cliente, modelo, cores e logo
2. Arrasta o logo para posicionar na camisa (frente, costas, mangas)
3. Clica em **Gerar Proposta** — o sistema:
   - Coloriza a camisa digitalmente para cada variante (multiply blend)
   - Aplica o logo nas posições definidas
   - Usa GPT-4o para descrever o logo
   - Gera 5 fotos realistas via DALL-E 3 (detalhe da aplicação no tecido)
   - Exporta um mini-site HTML completo e autocontido

## Mini-site gerado

- Hero com camisa girando pelas 4 vistas (animação 3D)
- Troca de cor em tempo real com tema dinâmico
- Galeria de 5 fotos realistas geradas por IA
- Ficha técnica completa (material, tamanhos, aplicações, paleta)
- Zoom + pan na camisa (scroll / pinch)
- Botão de download do HTML (funciona offline, sem servidor)

## Estrutura

```
app.py                  # servidor Flask
templates/
  index.html            # formulário de criação
  proposta_site.html    # template do mini-site gerado
config/
  products.json         # modelos e posições de aplicação
shirts/                 # imagens base das camisas (PNG cinza, fundo branco)
uploads/                # logos enviados (gerado em runtime)
proposals/              # propostas geradas em {pid}.html + {pid}.json
```

## Setup

```bash
# 1. copiar e preencher a chave
cp .env.example .env
# editar .env: OPENAI_API_KEY=sk-...

# 2. rodar
./run.sh
# abre http://localhost:5001
```

## Dependências

```
Flask, Pillow, numpy, openai, python-dotenv
```
Python 3.11 (`/opt/homebrew/opt/python@3.11/bin/python3.11`)

## Sem chave OpenAI

O sistema funciona normalmente — compositing, drag, rotação, ficha técnica. A galeria de fotos IA fica desabilitada e mostra instruções para configurar a chave.

## Modelos de camisa

As imagens em `shirts/` são PNGs em escala de cinza com fundo branco. A colorização acontece via **multiply blend** (CSS no preview, numpy no servidor) — qualquer cor hexadecimal pode ser aplicada sem precisar de um PNG por cor.

Para adicionar novos modelos: adicionar PNGs em `shirts/` e uma entrada em `config/products.json`.
