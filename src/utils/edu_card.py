"""Gerador de Cartão Educativo Compartilhável com QR Code (WhatsApp / Condomínios / Escolas)."""

from __future__ import annotations

import io
import textwrap

import qrcode
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Carrega fonte TrueType disponível no Windows/Linux com fallback seguro."""
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    max_chars: int,
    font: ImageFont.ImageFont,
    fill: str,
    line_spacing: int = 8,
) -> int:
    """Desenha texto com quebra de linha controlada e retorna o novo cursor Y."""
    curr_y = y
    for line in textwrap.wrap(text, width=max_chars):
        draw.text((x, curr_y), line, font=font, fill=fill)
        bbox = draw.textbbox((x, curr_y), line, font=font)
        curr_y += (bbox[3] - bbox[1]) + line_spacing
    return curr_y


def generate_educational_card_png(
    local_padronizado: str,
    bairro: str,
    distrito_oficial: str,
    tipo_estrutura: str,
    capacidade_total_litros: int,
    url_destino: str,
    status_atual: str = "Aguardando verificação",
) -> bytes:
    """Gera um cartão educativo PNG (1080x1350) pronto para WhatsApp ou impressão."""
    width, height = 1080, 1350
    img = Image.new("RGB", (width, height), color="#F4F7F5")
    draw = ImageDraw.Draw(img)

    font_tag = _load_font(24, bold=True)
    font_title = _load_font(44, bold=True)
    font_sub = _load_font(30, bold=True)
    font_body = _load_font(26, bold=False)
    font_body_bold = _load_font(26, bold=True)
    font_small = _load_font(22, bold=False)

    # Cabeçalho institucional verde-serrano
    draw.rectangle([(0, 0), (width, 230)], fill="#14532D")
    draw.text(
        (56, 40),
        "OBSERVATÓRIO DE RECICLAGEM DE NOVA FRIBURGO • SIMIRS",
        font=font_tag,
        fill="#86EFAC",
    )
    draw.text((56, 86), "GUIA RÁPIDO ANTI-CONTAMINAÇÃO", font=font_title, fill="#FFFFFF")
    draw.text(
        (56, 154),
        "Evite desperdiçar 40% da coleta seletiva na Usina de Córrego Dantas",
        font=font_body,
        fill="#DCFCE7",
    )

    # Cartão do Ponto / Bairro
    draw.rounded_rectangle(
        [(48, 258), (width - 48, 455)],
        radius=22,
        fill="#FFFFFF",
        outline="#BBF7D0",
        width=3,
    )
    draw.text((80, 282), f"{tipo_estrutura.upper()} • {capacidade_total_litros:,} L".replace(",", "."), font=font_tag, fill="#166534")
    y_after_name = _draw_wrapped(
        draw,
        local_padronizado,
        x=80,
        y=318,
        max_chars=42,
        font=font_sub,
        fill="#0F172A",
        line_spacing=6,
    )
    draw.text(
        (80, min(y_after_name + 4, 398)),
        f"Bairro: {bairro}  |  {distrito_oficial}",
        font=font_body,
        fill="#334155",
    )
    draw.text(
        (80, 422),
        f"Status comunitário (TTL 7 dias): {status_atual}",
        font=font_small,
        fill="#475569",
    )

    # Bloco Verde: O QUE VAI NO PEV
    draw.rounded_rectangle(
        [(48, 480), (524, 915)],
        radius=20,
        fill="#ECFDF5",
        outline="#10B981",
        width=3,
    )
    draw.text((76, 508), "VAI PRO PEV (LIMPO E SECO)", font=font_body_bold, fill="#065F46")
    yes_items = [
        "• Garrafas PET e potes plásticos sem resto",
        "• Papelão, jornais e caixas secos",
        "• Longa vida (Tetra Pak) escorrida",
        "• Latas de alumínio e conserva limpas",
        "• Vidro INTEIRO (garrafas e potes)",
        "• Regra dos 10s: escorra, achate e feche!",
    ]
    cy = 562
    for item in yes_items:
        cy = _draw_wrapped(draw, item, x=76, y=cy, max_chars=27, font=font_body, fill="#064E3B", line_spacing=4)
        cy += 8

    # Bloco Vermelho: NÃO JOGUE NO PEV
    draw.rounded_rectangle(
        [(556, 480), (width - 48, 915)],
        radius=20,
        fill="#FEF2F2",
        outline="#EF4444",
        width=3,
    )
    draw.text((584, 508), "NÃO JOGUE AQUI (REJEITO)", font=font_body_bold, fill="#991B1B")
    no_items = [
        "• Caixa de pizza e papel engordurado",
        "• Vidro QUEBRADO (fere os 5 triadores!)",
        "• Lixo de banheiro, fraldas e esponjas",
        "• Restos de comida e isopor sujo",
        "• Retalhos têxteis, pilhas e lâmpadas",
        "• Na dúvida, não misture no PEV!",
    ]
    cy = 562
    for item in no_items:
        cy = _draw_wrapped(draw, item, x=584, y=cy, max_chars=27, font=font_body, fill="#7F1D1D", line_spacing=4)
        cy += 8

    # Bloco inferior com QR Code de Rota Google Maps
    draw.rounded_rectangle(
        [(48, 945), (width - 48, 1250)],
        radius=22,
        fill="#FFFFFF",
        outline="#CBD5E1",
        width=3,
    )

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url_destino)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGB")
    qr_img = qr_img.resize((245, 245))
    img.paste(qr_img, (80, 975))

    draw.text((360, 985), "APONTE A CÂMERA E TRACE A ROTA", font=font_sub, fill="#14532D")
    _draw_wrapped(
        draw,
        "Escaneie o QR Code para abrir a rota direta até este ponto no Google Maps "
        "e compartilhe este cartão no grupo do seu condomínio, escola ou bairro.",
        x=360,
        y=1038,
        max_chars=42,
        font=font_body,
        fill="#334155",
        line_spacing=8,
    )
    draw.text(
        (360, 1185),
        "Proteja os 5 triadores da Usina de Córrego Dantas!",
        font=font_body_bold,
        fill="#166534",
    )

    # Rodapé de governança
    draw.text(
        (56, 1278),
        "Observatório independente de educação ambiental e controle social (não substitui canais oficiais Prefeitura/EBMA).",
        font=font_small,
        fill="#64748B",
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
