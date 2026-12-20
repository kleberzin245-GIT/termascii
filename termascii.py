#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
termascii — transforma fotos e vídeos em ASCII art, direto no terminal.

Uso rápido:
    termascii                         # abre o menu interativo
    termascii foto.jpg                # abre o menu já com a foto carregada
    termascii foto.jpg --color        # mostra colorido no terminal (modo direto)
    termascii foto.jpg -o saida.png --color
    termascii video.mp4               # toca no terminal (modo direto)
    termascii video.mp4 --velocidade 2                # toca em 2× no terminal
    termascii video.mp4 -o saida.mp4 --color -w 120   # gera vídeo com áudio

Dependências (Arch): sudo pacman -S python-opencv python-numpy python-pillow ffmpeg
"""
from __future__ import annotations

import argparse
import html as _html
import json
import math
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import time
import tty
from contextlib import contextmanager
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

VERSAO = "1.2.2"

# ---------------------------------------------------------------------------
# Constantes e paletas
# ---------------------------------------------------------------------------
EXT_IMAGEM = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
EXT_IMAGEM_SAIDA = set(EXT_IMAGEM)
EXT_VIDEO = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".gif"}
EXT_VIDEO_SAIDA = {".mp4", ".mkv", ".webm", ".mov", ".gif"}
EXT_MIDIA = EXT_IMAGEM | EXT_VIDEO

FORMATOS_FOTO = ["terminal", "imagem", "txt", "html"]
FORMATOS_VIDEO = ["terminal", "video", "gif"]
EXT_PADRAO = {"imagem": ".png", "txt": ".txt", "html": ".html", "video": ".mp4", "gif": ".gif"}

# do mais escuro ao mais claro (para fundo preto / texto claro)
CHARS_PADRAO = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
CHARS_CURTO = " .:-=+*#%@"
CHARS_BLOCOS = " ░▒▓█"
CHARSETS = {"detalhado": CHARS_PADRAO, "curto": CHARS_CURTO, "blocos": CHARS_BLOCOS}

DITHERS = ["nenhum", "bayer", "floyd"]
LABEL_DITHER = {"nenhum": "nenhum", "bayer": "Bayer 4×4 (ordenado)", "floyd": "Floyd–Steinberg (erro)"}

VELOCIDADE_MIN = 0.25
VELOCIDADE_MAX = 4.0
VELOCIDADE_PASSO = 0.25

NOMES_COR = {
    "preto": (0, 0, 0), "branco": (255, 255, 255),
    "verde": (51, 255, 102), "ambar": (255, 176, 0), "âmbar": (255, 176, 0),
    "ciano": (0, 229, 255), "rosa": (255, 102, 204),
    "azul": (80, 140, 255), "amarelo": (255, 230, 80), "laranja": (255, 140, 40),
    "vermelho": (255, 80, 80),
}
FUNDOS_CICLO = ["#000000", "#ffffff", "transparente"]
CORES_TEXTO_CICLO = ["automatica", "#ffffff", "#000000", "#33ff66", "#ffb000", "#00e5ff", "#ff66cc"]
LABEL_COR_TEXTO = {
    "automatica": "automática", "#ffffff": "branco", "#000000": "preto",
    "#33ff66": "verde", "#ffb000": "âmbar", "#00e5ff": "ciano", "#ff66cc": "rosa",
}

BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32)

FONTES_CANDIDATAS = [
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/liberation-mono/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/noto/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/TTF/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/TTF/JetBrainsMono-Regular.ttf",
    "/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Regular.ttf",
    "/usr/share/fonts/TTF/FiraCode-Regular.ttf",
    "/usr/share/fonts/TTF/Hack-Regular.ttf",
    "/usr/share/fonts/TTF/UbuntuMono-R.ttf",
    "/usr/share/fonts/TTF/FreeMono.ttf",
    "/usr/share/fonts/gnu-free/FreeMono.otf",
    "/usr/share/fonts/gnu-free/FreeMono.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    "/usr/share/fonts/Adwaita/AdwaitaMono-Regular.ttf",
    "/usr/share/fonts/TTF/AdwaitaMono-Regular.ttf",
    "/usr/local/share/fonts/Monocraft/Monocraft.ttf",
    "~/.local/share/fonts/Monocraft.ttf",
]


class ErroTermascii(Exception):
    """Erro com mensagem amigável para mostrar ao usuário."""


class ExportacaoCancelada(Exception):
    """Levantada quando o usuário cancela uma exportação."""


# ---------------------------------------------------------------------------
# Cores
# ---------------------------------------------------------------------------
def cor_hex_para_rgb(texto):
    """Aceita '#rrggbb', '#rgb' ou nome de cor. Devolve (r,g,b) ou None."""
    if not texto or not isinstance(texto, str):
        return None
    s = texto.strip().lower()
    if s in NOMES_COR:
        return NOMES_COR[s]
    if not s.startswith("#"):
        s = "#" + s
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", s)
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb_para_hex(rgb):
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


@lru_cache(maxsize=8192)
def rgb_para_256(r, g, b):
    """Converte uma cor RGB para o índice mais próximo da paleta xterm 256."""
    niveis = (0, 95, 135, 175, 215, 255)

    def perto(v):
        melhor, dist = 0, 10 ** 9
        for i, n in enumerate(niveis):
            d = abs(n - v)
            if d < dist:
                dist, melhor = d, i
        return melhor

    ir, ig, ib = perto(r), perto(g), perto(b)
    cr, cg, cb = niveis[ir], niveis[ig], niveis[ib]
    idx_cubo = 16 + 36 * ir + 6 * ig + ib
    dist_cubo = (cr - r) ** 2 + (cg - g) ** 2 + (cb - b) ** 2

    media = (r + g + b) / 3.0
    igray = max(0, min(23, int(round((media - 8) / 10.0))))
    vg = 8 + igray * 10
    idx_cinza = 232 + igray
    dist_cinza = (vg - r) ** 2 + (vg - g) ** 2 + (vg - b) ** 2
    return idx_cinza if dist_cinza < dist_cubo else idx_cubo


def suporta_truecolor():
    ct = os.environ.get("COLORTERM", "").lower()
    if ct in ("truecolor", "24bit"):
        return True
    term = os.environ.get("TERM", "").lower()
    return any(t in term for t in ("kitty", "wezterm", "ghostty", "alacritty", "contour", "direct"))


def formatar_tempo(seg):
    seg = max(0, int(round(seg)))
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def formatar_velocidade(v):
    """Formata o multiplicador de velocidade: 0.5 -> '0.5×', 1.0 -> '1×'."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = 1.0
    txt = f"{v:.2f}".rstrip("0").rstrip(".")
    return f"{txt or '0'}×"


def normalizar_velocidade(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(v):
        return 1.0
    return round(max(VELOCIDADE_MIN, min(VELOCIDADE_MAX, v)), 2)


def tamanho_legivel(n):
    n = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{int(n)} B" if u == "B" else f"{n:.1f} {u}"
        n /= 1024.0
    return f"{n:.1f} TB"


# ---------------------------------------------------------------------------
# Opções e preferências
# ---------------------------------------------------------------------------
@dataclass
class Opcoes:
    largura: int = 100
    charset: str = "detalhado"
    chars_personalizado: str = CHARS_PADRAO
    cores: str = "mono"            # mono | original | 256
    inverter: bool = False
    auto_contraste: bool = True
    dither: str = "nenhum"         # nenhum | bayer | floyd
    brilho: int = 0                # -100..100
    contraste: float = 1.0         # 0.5..2.5
    gamma: float = 1.0             # 0.3..3.0
    proporcao: float = 0.5         # largura/altura da célula no terminal
    fonte: int = 14                # px (saída em imagem/vídeo)
    fonte_arquivo: str = ""        # vazio = automática
    fundo: str = "#000000"         # #rrggbb ou "transparente"
    cor_texto: str = "automatica"  # "automatica" ou #rrggbb
    repetir: bool = False          # repetir vídeo no terminal
    velocidade: float = 1.0        # 0.25..4.0 (1 = normal)
    crf: int = 18                  # qualidade x264 (menor = melhor)

    def chars(self):
        if self.charset == "personalizado":
            return self.chars_personalizado or CHARS_CURTO
        return CHARSETS.get(self.charset, CHARS_PADRAO)

    def fundo_rgb(self):
        if self.fundo == "transparente":
            return None
        return cor_hex_para_rgb(self.fundo) or (0, 0, 0)

    def texto_rgb(self):
        if self.cor_texto != "automatica":
            return cor_hex_para_rgb(self.cor_texto) or (255, 255, 255)
        bg = self.fundo_rgb()
        if bg is None:
            return (255, 255, 255)
        lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        return (0, 0, 0) if lum > 140 else (255, 255, 255)


def opcoes_de_dict(d):
    """Cria Opcoes aplicando apenas campos conhecidos e válidos de um dicionário."""
    op = Opcoes()
    if not isinstance(d, dict):
        return op
    for f in fields(Opcoes):
        nome = f.name
        if nome not in d:
            continue
        v = d[nome]
        try:
            if nome in ("inverter", "auto_contraste", "repetir"):
                if isinstance(v, bool):
                    setattr(op, nome, v)
            elif nome == "largura":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.largura = max(8, min(400, int(v)))
            elif nome == "charset":
                if v in ("detalhado", "curto", "blocos", "personalizado"):
                    op.charset = v
            elif nome == "chars_personalizado":
                if isinstance(v, str) and v:
                    op.chars_personalizado = v[:200]
            elif nome == "cores":
                if v in ("mono", "original", "256"):
                    op.cores = v
            elif nome == "dither":
                if v in DITHERS:
                    op.dither = v
            elif nome == "brilho":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.brilho = max(-100, min(100, int(round(v))))
            elif nome == "contraste":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.contraste = max(0.5, min(2.5, float(v)))
            elif nome == "gamma":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.gamma = max(0.3, min(3.0, float(v)))
            elif nome == "proporcao":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.proporcao = max(0.2, min(1.5, float(v)))
            elif nome == "velocidade":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.velocidade = normalizar_velocidade(v)
            elif nome == "fonte":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.fonte = max(6, min(72, int(round(v))))
            elif nome == "fonte_arquivo":
                if isinstance(v, str) and (v == "" or os.path.exists(v)):
                    op.fonte_arquivo = v
            elif nome == "fundo":
                if v == "transparente":
                    op.fundo = "transparente"
                elif isinstance(v, str) and cor_hex_para_rgb(v):
                    op.fundo = rgb_para_hex(cor_hex_para_rgb(v))
            elif nome == "cor_texto":
                if v == "automatica":
                    op.cor_texto = "automatica"
                elif isinstance(v, str) and cor_hex_para_rgb(v):
                    op.cor_texto = rgb_para_hex(cor_hex_para_rgb(v))
            elif nome == "crf":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    op.crf = max(0, min(51, int(v)))
        except Exception:
            pass
    return op


def caminho_config():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "termascii" / "config.json"


def carregar_config():
    try:
        with open(caminho_config(), "r", encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, dict):
            return dados
    except (OSError, ValueError):
        pass
    return {}


def salvar_config(dados):
    try:
        p = caminho_config()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Mídia
# ---------------------------------------------------------------------------
@dataclass
class Midia:
    caminho: str
    tipo: str            # "foto" | "video"
    largura: int
    altura: int
    fps: float = 0.0
    duracao: float = 0.0
    total_frames: int = 0

    @property
    def nome(self):
        return os.path.basename(self.caminho)

    @property
    def stem(self):
        return Path(self.caminho).stem

    def resumo(self):
        if self.tipo == "foto":
            return f"foto {self.largura}×{self.altura}"
        partes = [f"vídeo {self.largura}×{self.altura}"]
        if self.fps > 0:
            partes.append(f"{self.fps:.1f} fps")
        if self.duracao > 0:
            partes.append(formatar_tempo(self.duracao))
        return " · ".join(partes)


def tipo_midia(caminho):
    ext = os.path.splitext(caminho)[1].lower()
    if ext in EXT_IMAGEM:
        return "foto"
    if ext in EXT_VIDEO:
        return "video"
    return None


def inspecionar_midia(caminho):
    caminho = os.path.abspath(os.path.expanduser(str(caminho)))
    if not os.path.exists(caminho):
        raise ErroTermascii(f"Arquivo não encontrado: {caminho}")
    if os.path.isdir(caminho):
        raise ErroTermascii(f"Isso é uma pasta, não um arquivo: {caminho}")
    tipo = tipo_midia(caminho)
    if tipo is None:
        ext = os.path.splitext(caminho)[1]
        raise ErroTermascii(
            f"Extensão não reconhecida: {ext or '(sem extensão)'}\n"
            "Use fotos (jpg, png, webp, bmp, tif) ou vídeos (mp4, mkv, mov, webm, avi, gif)."
        )
    if tipo == "foto":
        img = cv2.imread(caminho, cv2.IMREAD_COLOR)
        if img is None:
            raise ErroTermascii(f"Não consegui abrir a imagem: {caminho}")
        h, w = img.shape[:2]
        return Midia(caminho, "foto", w, h)
    cap = cv2.VideoCapture(caminho)
    if not cap.isOpened():
        raise ErroTermascii(f"Não consegui abrir o vídeo: {caminho}")
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    if w <= 0 or h <= 0:
        raise ErroTermascii(f"Não consegui ler as dimensões do vídeo: {caminho}")
    if fps <= 0 or not math.isfinite(fps):
        fps = 30.0
    duracao = total / fps if total > 0 else 0.0
    return Midia(caminho, "video", w, h, fps, duracao, total)


def carregar_frame_rgb(caminho, fundo_rgb=(0, 0, 0)):
    """Lê uma foto como RGB. Se houver transparência (PNG/WebP), compõe sobre fundo_rgb."""
    img = cv2.imread(caminho, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ErroTermascii(f"Não consegui abrir a imagem: {caminho}")
    if img.dtype == np.uint16:
        img = (img.astype(np.float32) / 257.0 + 0.5).astype(np.uint8)
    elif img.dtype != np.uint8:
        img = np.clip(img, 0, 255).astype(np.uint8)
    fundo_bgr = np.asarray([fundo_rgb[2], fundo_rgb[1], fundo_rgb[0]], dtype=np.float32)

    def compor(canais, alpha):
        a = alpha.astype(np.float32) / 255.0
        if a.ndim == 2:
            a = a[:, :, None]
        c = canais.astype(np.float32)
        return np.clip(c * a + fundo_bgr * (1.0 - a) + 0.5, 0, 255).astype(np.uint8)

    if img.ndim == 2:
        bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        bgr = compor(img[:, :, :3], img[:, :, 3])
    elif img.shape[2] == 2:
        cinza = cv2.cvtColor(img[:, :, 0], cv2.COLOR_GRAY2BGR)
        a = (img[:, :, 1].astype(np.float32) / 255.0)[:, :, None]
        bgr = np.clip(cinza.astype(np.float32) * a + fundo_bgr * (1.0 - a) + 0.5, 0, 255).astype(np.uint8)
    else:
        bgr = img[:, :, :3]
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def carregar_frame_video(caminho, posicao=0.4):
    """Lê um quadro do vídeo (para prévias)."""
    cap = cv2.VideoCapture(caminho)
    if not cap.isOpened():
        raise ErroTermascii(f"Não consegui abrir o vídeo: {caminho}")
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame = None
        if total > 1:
            alvo = max(0, min(total - 1, int(total * posicao)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, alvo)
            ok, frame = cap.read()
            if not ok:
                frame = None
        if frame is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if frame is None:
            raise ErroTermascii(f"Não consegui ler um quadro do vídeo: {caminho}")
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        cap.release()


# ---------------------------------------------------------------------------
# Conversão pixel -> caractere
# ---------------------------------------------------------------------------
def _aplicar_ajustes(g, opcoes):
    if opcoes.auto_contraste:
        lo, hi = np.percentile(g, (2, 98))
        if hi - lo > 1e-4:
            g = (g - lo) / (hi - lo)
    g = (g - 0.5) * opcoes.contraste + 0.5
    g = g + (opcoes.brilho / 100.0) * 0.5
    g = np.clip(g, 0.0, 1.0)
    if opcoes.gamma != 1.0:
        g = np.power(g, np.float32(1.0 / opcoes.gamma))
    return g


def _mapear_indices(g, n, inverter, dither):
    if inverter:
        g = 1.0 - g
    if n <= 1:
        return np.zeros(g.shape, dtype=np.int32)
    v = g * (n - 1)
    if dither == "bayer":
        linhas, colunas = v.shape
        lim = np.tile(BAYER4, ((linhas + 3) // 4, (colunas + 3) // 4))[:linhas, :colunas]
        lim = (lim + 0.5) / 16.0
        base = np.floor(v)
        frac = v - base
        idx = base + (frac > lim)
        return np.clip(idx, 0, n - 1).astype(np.int32)
    if dither == "floyd":
        vals = v.astype(np.float64).tolist()
        linhas = len(vals)
        colunas = len(vals[0]) if linhas else 0
        saida = [[0] * colunas for _ in range(linhas)]
        for y in range(linhas):
            linha = vals[y]
            prox = vals[y + 1] if y + 1 < linhas else None
            for x in range(colunas):
                old = linha[x]
                new = math.floor(old + 0.5)
                if new < 0:
                    new = 0
                elif new > n - 1:
                    new = n - 1
                saida[y][x] = new
                err = old - new
                if err:
                    if x + 1 < colunas:
                        linha[x + 1] += err * 7.0 / 16.0
                    if prox is not None:
                        if x > 0:
                            prox[x - 1] += err * 3.0 / 16.0
                        prox[x] += err * 5.0 / 16.0
                        if x + 1 < colunas:
                            prox[x + 1] += err * 1.0 / 16.0
        return np.array(saida, dtype=np.int32)
    return np.clip(np.rint(v), 0, n - 1).astype(np.int32)


def para_ascii(frame_rgb, opcoes, chars=None, largura=None, proporcao=None):
    """Devolve (indices[linhas, colunas], cores_rgb[linhas, colunas, 3])."""
    h, w = frame_rgb.shape[:2]
    cols = max(1, int(largura if largura is not None else opcoes.largura))
    prop = opcoes.proporcao if proporcao is None else proporcao
    linhas = max(1, int(round(h / w * cols * prop)))
    pequeno = cv2.resize(frame_rgb, (cols, linhas), interpolation=cv2.INTER_AREA)
    rgb = pequeno.astype(np.float32)
    g = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
    g = _aplicar_ajustes(g, opcoes)
    chars = chars or opcoes.chars()
    idx = _mapear_indices(g, len(chars), opcoes.inverter, opcoes.dither)
    return idx, pequeno


def para_texto(idx, chars):
    return "\n".join("".join(chars[i] for i in linha) for linha in idx)


# ---------------------------------------------------------------------------
# Saída ANSI e HTML
# ---------------------------------------------------------------------------
def _esc_cor(rgb, fundo, usar_256):
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    if usar_256:
        return f"\x1b[{48 if fundo else 38};5;{rgb_para_256(r, g, b)}m"
    return f"\x1b[{48 if fundo else 38};2;{r};{g};{b}m"


def linhas_ansi(idx, cores, chars, modo="mono", fundo_rgb=None, texto_rgb=None,
                forcar_256=False, pintar_fundo=True):
    """Retorna uma lista de linhas com códigos ANSI. modo: mono | original | 256."""
    usar_256_celulas = (modo == "256") or forcar_256
    prefixo_fundo = ""
    if fundo_rgb is not None and pintar_fundo:
        prefixo_fundo = _esc_cor(fundo_rgb, True, usar_256_celulas)
    fim = "\x1b[0m"
    if modo == "mono":
        fg = texto_rgb if texto_rgb is not None else (255, 255, 255)
        prefixo = prefixo_fundo + _esc_cor(fg, False, usar_256_celulas)
        return [prefixo + "".join(chars[i] for i in linha) + fim for linha in idx]
    linhas = []
    cache = {}
    for lin, cl in zip(idx, cores):
        partes = [prefixo_fundo]
        cor_atual = None
        for ci, rgb in zip(lin, cl):
            t = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
            if t != cor_atual:
                esc = cache.get(t)
                if esc is None:
                    esc = _esc_cor(t, False, usar_256_celulas)
                    cache[t] = esc
                partes.append(esc)
                cor_atual = t
            partes.append(chars[int(ci)])
        partes.append(fim)
        linhas.append("".join(partes))
    return linhas


def para_html(idx, chars, cores=None, fundo_rgb=None, texto_rgb=None, titulo="ASCII art"):
    if fundo_rgb is not None:
        fundo_css = rgb_para_hex(fundo_rgb)
    else:
        fundo_css = "transparent"
    fg_css = rgb_para_hex(texto_rgb if texto_rgb is not None else (255, 255, 255))
    if cores is None:
        corpo = _html.escape(para_texto(idx, chars))
    else:
        linhas_html = []
        for lin, cl in zip(idx, cores):
            partes = []
            cor_atual = None
            cor_css = ""
            run = []
            for ci, rgb in zip(lin, cl):
                t = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
                if t != cor_atual:
                    if run:
                        partes.append(f'<span style="color:{cor_css}">' + _html.escape("".join(run)) + "</span>")
                    run = []
                    cor_atual = t
                    cor_css = rgb_para_hex(t)
                run.append(chars[int(ci)])
            if run:
                partes.append(f'<span style="color:{cor_css}">' + _html.escape("".join(run)) + "</span>")
            linhas_html.append("".join(partes))
        corpo = "\n".join(linhas_html)
    titulo_esc = _html.escape(str(titulo))
    return f"""<!DOCTYPE html>
<html lang="pt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo_esc} — termascii</title>
<style>
  html, body {{ margin: 0; padding: 0; background: #0b0d12; }}
  body {{ padding: 24px; display: flex; justify-content: center; }}
  pre {{
    margin: 0; padding: 20px; display: inline-block;
    background: {fundo_css}; color: {fg_css};
    font-family: "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", Consolas, monospace;
    font-size: 14px; line-height: 1.0; letter-spacing: 0; white-space: pre;
    border-radius: 8px;
  }}
</style>
</head>
<body>
<pre>{corpo}</pre>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Fontes, atlas de glifos e renderização em imagem
# ---------------------------------------------------------------------------
_NOMES_FONTES = {
    "DejaVuSansMono": "DejaVu Sans Mono",
    "LiberationMono": "Liberation Mono",
    "NotoSansMono": "Noto Sans Mono",
    "JetBrainsMono": "JetBrains Mono",
    "JetBrainsMonoNerdFont": "JetBrainsMono Nerd Font",
    "FiraCode": "Fira Code",
    "Hack": "Hack",
    "UbuntuMono": "Ubuntu Mono",
    "FreeMono": "FreeMono",
    "AdwaitaMono": "Adwaita Mono",
    "Monocraft": "Monocraft",
}


def fontes_disponiveis():
    """Lista de (nome, caminho) de fontes monoespaçadas encontradas no sistema."""
    vistas, nomes, saida = set(), set(), []
    for bruto in FONTES_CANDIDATAS:
        caminho = os.path.expanduser(bruto)
        if os.path.exists(caminho) and caminho not in vistas:
            base = Path(caminho).stem
            base = re.sub(r"-(Regular|Book|Normal)$", "", base)
            if base in _NOMES_FONTES:
                nome = _NOMES_FONTES[base]
            else:
                nome = re.sub(r"NerdFont", " Nerd Font", base)
                nome = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", nome).strip()
            if nome in nomes:
                continue
            vistas.add(caminho)
            nomes.add(nome)
            saida.append((nome, caminho))
    return saida


def nome_fonte(caminho):
    for nome, cam in fontes_disponiveis():
        if cam == caminho:
            return nome
    return os.path.basename(caminho) if caminho else "automática"


@dataclass
class Atlas:
    dados: np.ndarray   # (n, ch, cw) float32
    cw: int
    ch: int
    caminho: str


_CACHE_ATLAS = {}


def _carregar_fonte(tamanho, caminho_fonte=None):
    if caminho_fonte and os.path.exists(caminho_fonte):
        return ImageFont.truetype(caminho_fonte, tamanho), caminho_fonte
    for caminho in FONTES_CANDIDATAS:
        if os.path.exists(caminho):
            return ImageFont.truetype(caminho, tamanho), caminho
    try:
        return ImageFont.load_default(size=tamanho), "<padrão>"
    except TypeError:
        return ImageFont.load_default(), "<padrão>"


def criar_atlas(chars, tamanho, caminho_fonte=None):
    fonte, usado = _carregar_fonte(tamanho, caminho_fonte)
    try:
        ascent, descent = fonte.getmetrics()
    except Exception:
        ascent, descent = tamanho, max(2, tamanho // 4)
    try:
        avancos = [float(fonte.getlength(c)) for c in chars]
        cw = max(1, int(round(max(avancos) if avancos else tamanho * 0.6)))
    except Exception:
        cw = max(1, int(round(tamanho * 0.6)))
    ch = max(1, int(ascent + descent))
    dados = np.zeros((len(chars), ch, cw), dtype=np.float32)
    for i, c in enumerate(chars):
        img = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(img).text((0, 0), c, fill=255, font=fonte)
        dados[i] = np.asarray(img, dtype=np.float32) / 255.0
    return Atlas(dados, cw, ch, usado)


def obter_atlas(chars, tamanho, caminho_fonte=""):
    chave = (chars, int(tamanho), caminho_fonte or "")
    at = _CACHE_ATLAS.get(chave)
    if at is None:
        at = criar_atlas(chars, tamanho, caminho_fonte or None)
        if len(_CACHE_ATLAS) > 24:
            _CACHE_ATLAS.clear()
        _CACHE_ATLAS[chave] = at
    return at


def renderizar(idx, cores_rgb, atlas, colorido, fundo_rgb=None, texto_rgb=(255, 255, 255), transparente=False):
    """Renderiza o ASCII em uma imagem RGB (ou RGBA se transparente=True)."""
    linhas, colunas = idx.shape
    ch, cw = atlas.ch, atlas.cw
    m = atlas.dados[idx]  # (L, C, ch, cw)
    if transparente:
        alpha = np.clip(m * 255.0 + 0.5, 0, 255).astype(np.uint8)
        if colorido:
            rgb = cores_rgb.astype(np.uint8)[:, :, None, None, :]
        else:
            rgb = np.asarray(texto_rgb, dtype=np.uint8).reshape(1, 1, 1, 1, 3)
        rgb = np.broadcast_to(rgb, (linhas, colunas, ch, cw, 3))
        rgb = np.ascontiguousarray(rgb.transpose(0, 2, 1, 3, 4).reshape(linhas * ch, colunas * cw, 3))
        a = alpha.transpose(0, 2, 1, 3).reshape(linhas * ch, colunas * cw)
        return np.dstack([rgb, a])
    bg = np.asarray(fundo_rgb if fundo_rgb is not None else (0, 0, 0), dtype=np.float32)
    if colorido:
        fg = cores_rgb.astype(np.float32)  # (L, C, 3)
        out = m[..., None] * (fg[:, :, None, None, :] - bg)
    else:
        fg = np.asarray(texto_rgb, dtype=np.float32)
        out = m[..., None] * (fg - bg)
    out += bg
    out = out.transpose(0, 2, 1, 3, 4).reshape(linhas * ch, colunas * cw, 3)
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def salvar_imagem(caminho, img):
    ext = os.path.splitext(caminho)[1].lower()
    pasta = os.path.dirname(os.path.abspath(caminho))
    if not os.path.isdir(pasta):
        raise ErroTermascii(f"A pasta de destino não existe: {pasta}")
    try:
        im = Image.fromarray(img)
        if ext in (".jpg", ".jpeg"):
            if im.mode == "RGBA":
                raise ErroTermascii("Fundo transparente não funciona com JPG — use PNG ou WebP.")
            im.save(caminho, quality=95, subsampling=0)
        elif ext == ".png":
            im.save(caminho, optimize=True)
        else:
            im.save(caminho)
    except ErroTermascii:
        raise
    except Exception as e:
        raise ErroTermascii(f"Não consegui salvar a imagem: {e}")


def validar_caminho_saida(caminho, tipo, entrada=None):
    ext = os.path.splitext(caminho)[1].lower()
    if tipo == "foto":
        permitidas = EXT_IMAGEM_SAIDA | {".txt", ".html", ".htm"}
    else:
        permitidas = EXT_VIDEO_SAIDA
    if ext not in permitidas:
        raise ErroTermascii(
            f"Extensão de saída não suportada para {tipo}: {ext or '(sem extensão)'}\n"
            f"Use: {', '.join(sorted(permitidas))}"
        )
    pasta = os.path.dirname(os.path.abspath(caminho))
    if not os.path.isdir(pasta):
        raise ErroTermascii(f"A pasta de destino não existe: {pasta}")
    if os.path.isdir(caminho):
        raise ErroTermascii(f"O destino é uma pasta: {caminho}")
    if entrada is not None and os.path.realpath(caminho) == os.path.realpath(entrada):
        raise ErroTermascii("O arquivo de saída não pode ser o mesmo da entrada.")
    return ext


def foto_para_saida(entrada, saida, opcoes):
    """Gera a saída de uma foto (.txt, .html ou imagem) e devolve uma mensagem."""
    ext = validar_caminho_saida(saida, "foto", entrada)
    frame = carregar_frame_rgb(entrada, opcoes.fundo_rgb() or (0, 0, 0))
    chars = opcoes.chars()
    if ext == ".txt":
        idx, _ = para_ascii(frame, opcoes, chars)
        try:
            Path(saida).write_text(para_texto(idx, chars) + "\n", encoding="utf-8")
        except OSError as e:
            raise ErroTermascii(f"Não consegui salvar o texto: {e}")
        return f"Salvo em {saida}\n{idx.shape[1]}×{idx.shape[0]} caracteres"
    if ext in (".html", ".htm"):
        colorido = opcoes.cores != "mono"
        idx, cores = para_ascii(frame, opcoes, chars)
        fundo = opcoes.fundo_rgb() if opcoes.fundo != "transparente" else None
        html = para_html(idx, chars, cores if colorido else None, fundo_rgb=fundo,
                         texto_rgb=opcoes.texto_rgb(), titulo=Path(entrada).name)
        try:
            Path(saida).write_text(html, encoding="utf-8")
        except OSError as e:
            raise ErroTermascii(f"Não consegui salvar o HTML: {e}")
        return f"Salvo em {saida}\n{idx.shape[1]}×{idx.shape[0]} caracteres"
    transparencia = opcoes.fundo == "transparente"
    if transparencia and ext not in (".png", ".webp", ".tif", ".tiff"):
        raise ErroTermascii("Fundo transparente exige saída .png ou .webp.")
    atlas = obter_atlas(chars, opcoes.fonte, opcoes.fonte_arquivo)
    prop = atlas.cw / atlas.ch
    idx, cores = para_ascii(frame, opcoes, chars, proporcao=prop)
    colorido = opcoes.cores != "mono"
    img = renderizar(idx, cores, atlas, colorido, opcoes.fundo_rgb(), opcoes.texto_rgb(), transparencia)
    salvar_imagem(saida, img)
    return f"Salvo em {saida}\n{img.shape[1]}×{img.shape[0]} px"


# ---------------------------------------------------------------------------
# Exportação de vídeo / GIF (ffmpeg com fallback OpenCV)
# ---------------------------------------------------------------------------
def _tem_audio(caminho):
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=index", "-of", "csv=p=0", caminho],
            capture_output=True, text=True, timeout=15,
        )
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:
        return False


def _cadeia_atempo(velocidade):
    """Fatores do filtro atempo (cada um entre 0,5 e 2,0) cujo produto é velocidade."""
    fatores = []
    v = float(velocidade)
    while v < 0.5 - 1e-9:
        fatores.append(0.5)
        v /= 0.5
    while v > 2.0 + 1e-9:
        fatores.append(2.0)
        v /= 2.0
    if abs(v - 1.0) > 1e-6:
        fatores.append(round(v, 6))
    return fatores


def _comando_ffmpeg(ffmpeg, ext, w, h, fps, entrada, saida, crf, velocidade=1.0, com_audio=False):
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
        "-r", f"{fps:.6f}", "-i", "-",
    ]
    if ext == ".gif":
        filtro = ("split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
                  "[s1][p]paletteuse=dither=bayer:bayer_scale=4")
        return cmd + ["-an", "-vf", filtro, "-loop", "0", saida]
    cmd += ["-i", entrada, "-map", "0:v:0", "-map", "1:a:0?"]
    if com_audio and abs(velocidade - 1.0) > 1e-6:
        fatores = _cadeia_atempo(velocidade)
        if fatores:
            cmd += ["-filter:a", ",".join(f"atempo={f:g}" for f in fatores)]
    if ext in (".mp4", ".mov"):
        cmd += [
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", saida,
        ]
    elif ext == ".mkv":
        cmd += [
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", saida,
        ]
    elif ext == ".webm":
        cmd += [
            "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(min(63, crf + 14)),
            "-deadline", "good", "-cpu-used", "3", "-row-mt", "1", "-pix_fmt", "yuv420p",
            "-c:a", "libopus", "-b:a", "128k", "-shortest", saida,
        ]
    return cmd


def exportar_video(entrada, saida, opcoes, progresso=None, cancelar=None):
    """Gera vídeo/GIF em ASCII. Devolve um dicionário com informações da saída."""
    info_in = inspecionar_midia(entrada)
    if info_in.tipo != "video":
        raise ErroTermascii("A entrada não é um vídeo.")
    ext = validar_caminho_saida(saida, "video", entrada)
    chars = opcoes.chars()
    atlas = obter_atlas(chars, opcoes.fonte, opcoes.fonte_arquivo)
    prop = atlas.cw / atlas.ch
    cols = max(1, int(opcoes.largura))
    linhas = max(1, int(round(info_in.altura / info_in.largura * cols * prop)))
    largura_px = cols * atlas.cw
    altura_px = linhas * atlas.ch

    cap = cv2.VideoCapture(entrada)
    if not cap.isOpened():
        raise ErroTermascii(f"Não consegui abrir o vídeo: {entrada}")
    velocidade = normalizar_velocidade(opcoes.velocidade)
    fps = info_in.fps if info_in.fps and info_in.fps > 0 else 30.0
    fps_saida = fps * velocidade
    total = info_in.total_frames
    colorido = opcoes.cores != "mono"
    fundo_rgb = opcoes.fundo_rgb()
    texto_rgb = opcoes.texto_rgb()
    ffmpeg = shutil.which("ffmpeg")
    usar_ffmpeg = bool(ffmpeg)
    eh_gif = ext == ".gif"
    com_audio = usar_ffmpeg and not eh_gif and _tem_audio(entrada)
    if not usar_ffmpeg and ext not in (".mp4", ".avi"):
        cap.release()
        raise ErroTermascii(
            "ffmpeg não encontrado — ele é necessário para gerar .webm/.mkv/.mov/.gif.\n"
            "Instale com: sudo pacman -S ffmpeg"
        )

    proc = None
    errtmp = None
    writer = None
    if usar_ffmpeg:
        largura_enc, altura_enc = largura_px, altura_px
        if not eh_gif:
            largura_enc -= largura_enc % 2
            altura_enc -= altura_enc % 2
        if largura_enc < 2 or altura_enc < 2:
            cap.release()
            raise ErroTermascii("Imagem pequena demais para gerar vídeo (aumente a largura ou a fonte).")
        cmd = _comando_ffmpeg(ffmpeg, ext, largura_enc, altura_enc, fps_saida, entrada, saida,
                              opcoes.crf, velocidade=velocidade, com_audio=com_audio)
        errtmp = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errtmp)
        except OSError as e:
            errtmp.close()
            cap.release()
            raise ErroTermascii(f"Não consegui executar o ffmpeg: {e}")
    else:
        largura_enc = largura_px - largura_px % 2
        altura_enc = altura_px - altura_px % 2
        fourcc = "mp4v" if ext == ".mp4" else "XVID"
        writer = cv2.VideoWriter(saida, cv2.VideoWriter_fourcc(*fourcc), fps_saida, (largura_enc, altura_enc))
        if not writer.isOpened():
            cap.release()
            writer.release()
            raise ErroTermascii("Não consegui iniciar a gravação do vídeo.")

    feitos = 0
    sucesso = False
    erro_ffmpeg = None
    inicio = time.time()
    try:
        while True:
            if cancelar is not None and cancelar():
                raise ExportacaoCancelada()
            ok, frame = cap.read()
            if not ok:
                break
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            idx, cores = para_ascii(frame_rgb, opcoes, chars, largura=cols, proporcao=prop)
            img = renderizar(idx, cores, atlas, colorido, fundo_rgb, texto_rgb, False)
            if usar_ffmpeg:
                if not eh_gif:
                    img = img[:altura_enc, :largura_enc]
                dados = np.ascontiguousarray(img).tobytes()
                try:
                    proc.stdin.write(dados)
                except (BrokenPipeError, OSError):
                    break
            else:
                img = img[:altura_enc, :largura_enc]
                writer.write(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            feitos += 1
            if progresso is not None:
                progresso(feitos, total, time.time() - inicio)
        sucesso = True
    finally:
        cap.release()
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            if not sucesso:
                try:
                    proc.kill()
                except OSError:
                    pass
            try:
                proc.wait()
            except Exception:
                pass
        if writer is not None:
            writer.release()
        if errtmp is not None:
            if proc is not None and proc.returncode not in (0, None):
                errtmp.seek(0)
                erro_ffmpeg = errtmp.read().decode("utf-8", "replace").strip()
            errtmp.close()
        if (not sucesso) or (erro_ffmpeg is not None):
            if os.path.exists(saida):
                try:
                    os.unlink(saida)
                except OSError:
                    pass
    if erro_ffmpeg is not None:
        raise ErroTermascii("O ffmpeg falhou ao gerar o vídeo:\n" + (erro_ffmpeg[-600:] or "erro desconhecido"))
    if feitos == 0:
        if os.path.exists(saida):
            try:
                os.unlink(saida)
            except OSError:
                pass
        raise ErroTermascii("Nenhum quadro foi lido do vídeo.")
    return {
        "largura": largura_enc, "altura": altura_enc, "frames": feitos,
        "duracao": feitos / fps_saida, "fps": fps_saida, "fps_origem": fps,
        "velocidade": velocidade, "saida": saida,
        "com_audio": com_audio, "ffmpeg": usar_ffmpeg, "gif": eh_gif, "ext": ext,
    }


# ---------------------------------------------------------------------------
# Utilidades de terminal e teclado
# ---------------------------------------------------------------------------
def tam_terminal():
    ts = shutil.get_terminal_size(fallback=(80, 24))
    return ts.columns, ts.lines


def truncar(texto, n):
    if n <= 0:
        return ""
    if len(texto) <= n:
        return texto
    if n == 1:
        return "…"
    return texto[: n - 1] + "…"


def truncar_inicio(texto, n):
    if n <= 0:
        return ""
    if len(texto) <= n:
        return texto
    if n == 1:
        return "…"
    return "…" + texto[-(n - 1):]


_RE_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def largura_visivel(s):
    return len(_RE_ANSI.sub("", s))


@contextmanager
def modo_cbreak():
    if not sys.stdin.isatty():
        yield False
        return
    try:
        fd = sys.stdin.fileno()
        orig = termios.tcgetattr(fd)
    except (termios.error, OSError, ValueError):
        yield False
        return
    try:
        tty.setcbreak(fd)
        yield True
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, orig)
        except (termios.error, OSError):
            pass


def ler_tecla(timeout=None):
    """Lê uma tecla em modo cbreak. Devolve (tipo, dado).
    Tipos: up, down, left, right, enter, esc, backspace, tab, char, ctrl-c, timeout, eof, outro."""
    try:
        fd = sys.stdin.fileno()
    except (OSError, ValueError):
        return ("eof", None)
    try:
        r, _, _ = select.select([fd], [], [], timeout)
    except (OSError, ValueError):
        return ("eof", None)
    if not r:
        return ("timeout", None)
    try:
        b = os.read(fd, 1)
    except OSError:
        return ("eof", None)
    if not b:
        return ("eof", None)
    if b == b"\x1b":
        seq = b""
        while len(seq) < 8:
            try:
                r2, _, _ = select.select([fd], [], [], 0.02)
            except (OSError, ValueError):
                break
            if not r2:
                break
            try:
                nb = os.read(fd, 1)
            except OSError:
                break
            if not nb:
                break
            seq += nb
            if seq[:1] not in (b"[", b"O"):
                break
            if len(seq) >= 2 and (seq[-1:].isalpha() or seq[-1:] == b"~"):
                break
        if seq in (b"[A", b"OA"):
            return ("up", None)
        if seq in (b"[B", b"OB"):
            return ("down", None)
        if seq in (b"[C", b"OC"):
            return ("right", None)
        if seq in (b"[D", b"OD"):
            return ("left", None)
        if seq in (b"[H", b"OH", b"[1~", b"[7~"):
            return ("home", None)
        if seq in (b"[F", b"OF", b"[4~", b"[8~"):
            return ("end", None)
        if seq == b"[3~":
            return ("delete", None)
        if seq == b"":
            return ("esc", None)
        return ("outro", seq)
    if b == b"\x15":  # Ctrl+U
        return ("ctrl-u", None)
    if b == b"\x01":  # Ctrl+A
        return ("home", None)
    if b == b"\x05":  # Ctrl+E
        return ("end", None)
    if b == b"\x0b":  # Ctrl+K
        return ("ctrl-k", None)
    if b == b"\x17":  # Ctrl+W
        return ("ctrl-w", None)
    if b in (b"\r", b"\n"):
        return ("enter", None)
    if b in (b"\x7f", b"\x08"):
        return ("backspace", None)
    if b == b"\t":
        return ("tab", None)
    if b == b"\x03":
        return ("ctrl-c", None)
    primeiro = b[0]
    if primeiro < 0x80:
        return ("char", b.decode("ascii"))
    if 0xC0 <= primeiro <= 0xDF:
        faltam = 1
    elif 0xE0 <= primeiro <= 0xEF:
        faltam = 2
    elif 0xF0 <= primeiro <= 0xF7:
        faltam = 3
    else:
        return ("outro", b)
    dados = b
    for _ in range(faltam):
        try:
            r3, _, _ = select.select([fd], [], [], 0.05)
            if not r3:
                break
            nb = os.read(fd, 1)
        except (OSError, ValueError):
            break
        if not nb:
            break
        dados += nb
    try:
        return ("char", dados.decode("utf-8"))
    except UnicodeDecodeError:
        return ("outro", dados)


# ---------------------------------------------------------------------------
# Exibição/reprodução no terminal
# ---------------------------------------------------------------------------
def ajustar_largura(largura_desejada, largura_frame, altura_frame, prop, max_cols, max_rows):
    """Calcula (colunas, linhas) que cabem em max_cols x max_rows mantendo a proporção."""
    max_cols = max(1, int(max_cols))
    max_rows = max(1, int(max_rows))
    if largura_frame <= 0 or altura_frame <= 0:
        return 1, 1
    aspecto = (altura_frame / largura_frame) * prop
    fit = max_cols
    while fit > 1 and max(1, int(round(fit * aspecto))) > max_rows:
        fit -= 1
    if fit < 1:
        fit = 1
    cols = fit if not largura_desejada else min(int(largura_desejada), fit)
    cols = max(1, cols)
    linhas = max(1, int(round(cols * aspecto)))
    if linhas > max_rows:
        linhas = max_rows
    return cols, linhas


def precisa_ansi(opcoes):
    if opcoes.cores != "mono":
        return True
    if opcoes.fundo not in ("#000000", "transparente"):
        return True
    if opcoes.texto_rgb() != (255, 255, 255):
        return True
    return False


def _escrever_ascii_terminal(idx, cores, chars, opcoes):
    if opcoes.cores == "mono" and not precisa_ansi(opcoes):
        sys.stdout.write(para_texto(idx, chars) + "\n")
        return
    fundo = None if opcoes.fundo == "transparente" else opcoes.fundo_rgb()
    if opcoes.cores == "mono":
        linhas = linhas_ansi(idx, cores, chars, "mono", fundo_rgb=fundo, texto_rgb=opcoes.texto_rgb())
    else:
        modo = "256" if opcoes.cores == "256" else "original"
        linhas = linhas_ansi(idx, cores, chars, modo, fundo_rgb=fundo)
    sys.stdout.write("\n".join(linhas) + "\n")


def exibir_foto_cli(caminho, opcoes, largura=None):
    frame = carregar_frame_rgb(caminho, opcoes.fundo_rgb() or (0, 0, 0))
    h, w = frame.shape[:2]
    chars = opcoes.chars()
    if sys.stdout.isatty():
        tc_cols, tc_rows = tam_terminal()
        cols, _ = ajustar_largura(largura, w, h, opcoes.proporcao, max(8, tc_cols), max(1, tc_rows - 1))
    else:
        cols = int(largura) if largura else 100
    idx, cores = para_ascii(frame, opcoes, chars, largura=cols, proporcao=opcoes.proporcao)
    _escrever_ascii_terminal(idx, cores, chars, opcoes)


def tocar_video_terminal(entrada, opcoes, tela_alternativa=True, largura=None, usar_teclas=True):
    """Toca o vídeo no terminal. Devolve 'fim' ou 'cancelado'."""
    cap = cv2.VideoCapture(entrada)
    if not cap.isOpened():
        raise ErroTermascii(f"Não consegui abrir o vídeo: {entrada}")
    chars = opcoes.chars()
    velocidade = normalizar_velocidade(opcoes.velocidade)
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
    except Exception:
        fps = 0.0
    if fps <= 0 or not math.isfinite(fps):
        fps = 30.0
    fps = max(1.0, min(fps, 240.0))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    usar_chaves = usar_teclas and sys.stdin.isatty()
    fundo_rgb = None if opcoes.fundo == "transparente" else opcoes.fundo_rgb()
    texto_rgb = opcoes.texto_rgb()
    mono_simples = (opcoes.cores == "mono" and fundo_rgb in (None, (0, 0, 0)) and texto_rgb == (255, 255, 255))
    out = sys.stdout

    def escrever(s):
        out.write(s)
        out.flush()

    def calcular_cols(tc_cols, tc_rows):
        max_cols = max(8, tc_cols - 1)
        max_rows = max(3, tc_rows - 1)
        if w > 0 and h > 0:
            c, _ = ajustar_largura(largura, w, h, opcoes.proporcao, max_cols, max_rows)
            return c
        return max(8, min(largura or opcoes.largura, max_cols))

    def linha_rodape(pausado, tc_cols, tc_rows):
        txt = (f" termascii · [espaço] pausar · [-/+] velocidade {formatar_velocidade(velocidade)}"
               " · [q] sair" + (" · PAUSADO" if pausado else ""))
        return f"\x1b[{tc_rows};1H\x1b[2m{truncar(txt, tc_cols)}\x1b[0m\x1b[K"

    with modo_cbreak() as tem_cbreak:
        if tela_alternativa:
            escrever("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        else:
            escrever("\x1b[?25l\x1b[2J\x1b[H")
        pausado = False
        ultimo_tam = None
        cols = 80
        tc_cols, tc_rows = tam_terminal()
        try:
            while True:
                inicio_quadro = time.monotonic()
                ok, frame = cap.read()
                if not ok:
                    if opcoes.repetir:
                        try:
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        except Exception:
                            pass
                        ok, frame = cap.read()
                        if not ok:
                            break
                    else:
                        break
                tc_cols, tc_rows = tam_terminal()
                redimensionou = (tc_cols, tc_rows) != ultimo_tam
                if redimensionou:
                    ultimo_tam = (tc_cols, tc_rows)
                    cols = calcular_cols(tc_cols, tc_rows)
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                idx, cores = para_ascii(frame_rgb, opcoes, chars, largura=cols, proporcao=opcoes.proporcao)
                if mono_simples:
                    linhas = para_texto(idx, chars).split("\n")
                elif opcoes.cores == "mono":
                    linhas = linhas_ansi(idx, cores, chars, "mono", fundo_rgb=fundo_rgb, texto_rgb=texto_rgb)
                else:
                    modo = "256" if opcoes.cores == "256" else "original"
                    linhas = linhas_ansi(idx, cores, chars, modo, fundo_rgb=fundo_rgb)
                buf = [f"\x1b[{i + 1};1H{l}\x1b[0m" for i, l in enumerate(linhas)]
                buf.append(linha_rodape(pausado, tc_cols, tc_rows))
                prefixo = "\x1b[2J\x1b[H" if redimensionou else "\x1b[H"
                escrever(prefixo + "".join(buf))
                deadline = inicio_quadro + 1.0 / max(0.01, fps * velocidade)
                while True:
                    if not (usar_chaves and tem_cbreak):
                        restante = deadline - time.monotonic()
                        if restante > 0:
                            time.sleep(restante)
                        break
                    if not pausado:
                        restante = deadline - time.monotonic()
                        if restante <= 0:
                            # Mesmo sem tempo sobrando, lê teclas pendentes sem bloquear.
                            tecla = ler_tecla(timeout=0)
                            if tecla[0] == "timeout":
                                break
                        else:
                            tecla = ler_tecla(timeout=min(0.05, restante))
                    else:
                        tecla = ler_tecla(timeout=0.1)
                    tipo, dado = tecla
                    if tipo == "timeout":
                        continue
                    if tipo == "eof":
                        usar_chaves = False
                        continue
                    if tipo == "ctrl-c":
                        raise KeyboardInterrupt
                    if tipo == "esc" or (tipo == "char" and dado in ("q", "Q")):
                        return "cancelado"
                    if tipo == "char" and dado in ("-", "_", "[", "+", "=", "]", "0"):
                        if dado == "0":
                            nova = 1.0
                        elif dado in ("-", "_", "["):
                            nova = round(velocidade - VELOCIDADE_PASSO, 2)
                        else:
                            nova = round(velocidade + VELOCIDADE_PASSO, 2)
                        nova = normalizar_velocidade(nova)
                        if nova != velocidade:
                            velocidade = nova
                            opcoes.velocidade = velocidade
                            tc_cols, tc_rows = tam_terminal()
                            escrever(linha_rodape(pausado, tc_cols, tc_rows))
                            deadline = inicio_quadro + 1.0 / max(0.01, fps * velocidade)
                        continue
                    if tipo == "char" and dado in (" ", "p", "P"):
                        pausado = not pausado
                        tc_cols, tc_rows = tam_terminal()
                        escrever(linha_rodape(pausado, tc_cols, tc_rows))
                        if not pausado:
                            deadline = time.monotonic() + 1.0 / max(0.01, fps * velocidade)
            return "fim"
        except KeyboardInterrupt:
            return "cancelado"
        finally:
            try:
                if tela_alternativa:
                    escrever("\x1b[0m\x1b[?25h\x1b[?1049l")
                else:
                    escrever("\x1b[0m\x1b[?25h\x1b[2J\x1b[H")
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Interface: utilitários visuais
# ---------------------------------------------------------------------------
# Tema neon: verde e roxo fortes como cores principais; todo o resto é branco
# (textos secundários usam branco com o atributo "fraco"/dimmer do terminal).
_VERDE_NEON = (57, 255, 20)
_ROXO_NEON = (176, 38, 255)
_BRANCO = (255, 255, 255)


class _BrancoFraco(tuple):
    """Marcador de cor: branco com o atributo dim do terminal."""


_BRANCO_FRACO = _BrancoFraco(_BRANCO)

PALETA = {
    "acento": _VERDE_NEON,
    "acento2": _ROXO_NEON,
    "ok": _VERDE_NEON,
    "aviso": _ROXO_NEON,
    "erro": _BRANCO,
    "texto": _BRANCO,
    "texto2": _BRANCO,
    "valor": _VERDE_NEON,
    "fraco": _BRANCO_FRACO,
    "borda": _ROXO_NEON,
    "borda_fraca": (110, 30, 160),
    "selecao_bg": (48, 18, 74),
    "titulo_bg": _ROXO_NEON,
    "titulo_fg": _BRANCO,
    "campo_bg": (16, 48, 28),
    "transparente_prev": (10, 10, 12),
}


def _esc_ansi(rgb, fundo, tc):
    if rgb is None:
        return ""
    if tc:
        r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
        return f"\x1b[{48 if fundo else 38};2;{r};{g};{b}m"
    idx = rgb_para_256(int(rgb[0]), int(rgb[1]), int(rgb[2]))
    return f"\x1b[{48 if fundo else 38};5;{idx}m"


def estilizar(texto, fg=None, bg=None, negrito=False, fraco=False, sublinhado=False, tc=True):
    if not texto:
        return ""
    # A cor "fraco" é branco esmaecido: aplica o atributo dim do terminal.
    if fg is PALETA["fraco"]:
        fraco = True
        fg = _BRANCO
    codes = []
    if negrito:
        codes.append("\x1b[1m")
    if fraco:
        codes.append("\x1b[2m")
    if sublinhado:
        codes.append("\x1b[4m")
    if fg is not None:
        codes.append(_esc_ansi(fg, False, tc))
    if bg is not None:
        codes.append(_esc_ansi(bg, True, tc))
    if not codes:
        return texto
    return "".join(codes) + texto + "\x1b[0m"


class Linha:
    """Construtor de uma linha estilizada, controlando a largura visível."""

    def __init__(self, tc=True):
        self.tc = tc
        self.partes = []
        self.n = 0

    def txt(self, texto, fg=None, bg=None, negrito=False, fraco=False, sublinhado=False):
        if not texto:
            return self
        self.partes.append(estilizar(texto, fg, bg, negrito, fraco, sublinhado, self.tc))
        self.n += len(texto)
        return self

    def espacos(self, qtd, bg=None):
        if qtd > 0:
            self.partes.append(estilizar(" " * qtd, None, bg, False, False, False, self.tc))
            self.n += qtd
        return self

    def preencher(self, alvo, bg=None):
        if self.n < alvo:
            self.espacos(alvo - self.n, bg)
        return self

    def render(self):
        return "".join(self.partes)


# ---------------------------------------------------------------------------
# Marca: logo em pixel art (alien do Space Invaders + TERMASCII)
# ---------------------------------------------------------------------------
# Alien caranguejo clássico do Space Invaders (11×8 pixels).
_INVADER = (
    "..X.....X..",
    "...X...X...",
    "..XXXXXXX..",
    ".XX.XXX.XX.",
    "XXXXXXXXXXX",
    "X.XXXXXXX.X",
    "X.X.....X.X",
    "...XX.XX...",
)

# Fonte pixelada 5×7 (o I tem 3 colunas) usada no logotipo.
_FONTE_PIXEL = {
    "T": ("XXXXX", "..X..", "..X..", "..X..", "..X..", "..X..", "..X.."),
    "E": ("XXXXX", "X....", "X....", "XXXX.", "X....", "X....", "XXXXX"),
    "R": ("XXXX.", "X...X", "X...X", "XXXX.", "X.X..", "X..X.", "X...X"),
    "M": ("X...X", "XX.XX", "X.X.X", "X.X.X", "X...X", "X...X", "X...X"),
    "A": (".XXX.", "X...X", "X...X", "XXXXX", "X...X", "X...X", "X...X"),
    "S": (".XXXX", "X....", "X....", ".XXX.", "....X", "....X", "XXXX."),
    "C": (".XXXX", "X....", "X....", "X....", "X....", "X....", ".XXXX"),
    "I": ("XXX", ".X.", ".X.", ".X.", ".X.", ".X.", "XXX"),
}

_GRADIENTE_MARCA = (_VERDE_NEON, _VERDE_NEON, _BRANCO, _ROXO_NEON, _ROXO_NEON)
_ESPACO_LOGO = 3
_LARGURA_LOGO = 11 + _ESPACO_LOGO + 49
_TAGLINE_MARCA = f"ASCII art para fotos e vídeos · v{VERSAO}"


def _misturar_cores(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _cor_gradiente(t, paradas=_GRADIENTE_MARCA):
    t = max(0.0, min(1.0, t))
    pos = t * (len(paradas) - 1)
    i = min(len(paradas) - 2, int(pos))
    return _misturar_cores(paradas[i], paradas[i + 1], pos - i)


def _meias_blocos(pix):
    """Converte pixels ('X' aceso) em meias blocos: 2 linhas de pixels por linha de terminal."""
    largura = max((len(l) for l in pix), default=0)
    linhas = []
    for r in range(0, len(pix), 2):
        topo = pix[r].ljust(largura, ".")
        base = (pix[r + 1] if r + 1 < len(pix) else "").ljust(largura, ".")
        linha = []
        for a, b in zip(topo, base):
            ta, tb = a == "X", b == "X"
            if ta and tb:
                linha.append("█")
            elif ta:
                linha.append("▀")
            elif tb:
                linha.append("▄")
            else:
                linha.append(" ")
        linhas.append("".join(linha))
    return linhas


def _grade_palavra(texto, espaco=1):
    linhas = [""] * 7
    for i, ch in enumerate(texto.upper()):
        g = _FONTE_PIXEL.get(ch)
        if g is None:
            continue
        if i:
            for r in range(7):
                linhas[r] += "." * espaco
        for r in range(7):
            linhas[r] += g[r]
    return linhas


def _linha_gradiente(texto, tc, paradas=_GRADIENTE_MARCA, passos=28):
    """Estiliza texto com gradiente horizontal, agrupando colunas vizinhas de mesma cor."""
    n = len(texto)
    if n == 0:
        return ""
    partes = []
    i = 0
    while i < n:
        faixa = int((i / max(1, n - 1)) * passos)
        j = i + 1
        while j < n and int((j / max(1, n - 1)) * passos) == faixa:
            j += 1
        cor = _cor_gradiente((faixa + 0.5) / passos, paradas)
        partes.append(estilizar(texto[i:j], fg=cor, tc=tc))
        i = j
    return "".join(partes)


def _linhas_logo(tc):
    """As 4 linhas do logotipo: alien do Space Invaders todo verde neon à
    esquerda e TERMASCII com gradiente verde → branco → roxo à direita."""
    alien = _meias_blocos(_INVADER)
    palavra = _meias_blocos(_grade_palavra("TERMASCII"))
    saida = []
    for la, lp in zip(alien, palavra):
        saida.append(
            estilizar(la, fg=_VERDE_NEON, negrito=True, tc=tc)
            + " " * _ESPACO_LOGO
            + _linha_gradiente(lp, tc)
        )
    return saida


def centralizar_linhas(linhas, largura):
    saida = []
    for l in linhas:
        lv = largura_visivel(l)
        margem = max(0, (largura - lv) // 2)
        saida.append(" " * margem + l + " " * max(0, largura - margem - lv))
    return saida


def montar_barra_info(largura, texto_esq, texto_dir, tc, versoes_curtas=()):
    """Barra de uma linha: '» informação' à esquerda e detalhe discreto à direita.

    Se o texto da direita não couber sem cortar a informação da esquerda, tenta as
    versões mais curtas (ex.: só a versão) antes de truncar."""
    prefixo = " » "
    disp = largura - len(prefixo) - 1
    esq = str(texto_esq or "")
    candidatos = [str(texto_dir)] if texto_dir else []
    candidatos += [str(v) for v in versoes_curtas if v]
    dir_ = ""
    for cand in candidatos:
        if len(esq) + 2 + len(cand) <= disp:
            dir_ = cand
            break
    if not dir_ and candidatos:
        menor = min(candidatos, key=len)
        if disp - 2 - len(menor) >= 16:
            dir_ = menor
            esq = truncar(esq, disp - 2 - len(menor))
    esq = truncar(esq, max(0, disp - (len(dir_) + 2 if dir_ else 0)))
    ln = Linha(tc)
    ln.txt(prefixo, fg=PALETA["acento"], negrito=True)
    ln.txt(esq, fg=PALETA["texto"], negrito=True)
    if dir_:
        ln.espacos(max(2, largura - 1 - ln.n - len(dir_)))
        ln.txt(dir_, fg=PALETA["fraco"])
    ln.preencher(largura)
    return ln.render()


def montar_cabecalho_marca(tc, cols, texto_esq, texto_dir=_TAGLINE_MARCA):
    topo = centralizar_linhas(_linhas_logo(tc), cols)
    topo.append(montar_barra_info(cols, texto_esq, texto_dir, tc, (f"v{VERSAO}",)))
    return topo


def banner_cabe(cols, linhas):
    return cols >= _LARGURA_LOGO + 4 and linhas >= 18


def _largura_atalhos(atalhos):
    if not atalhos:
        return 0
    return 1 + sum(len(t) + 1 + len(d) for t, d in atalhos) + 3 * (len(atalhos) - 1)


def _linha_de_atalhos(cols, atalhos, tc):
    ln = Linha(tc)
    ln.txt(" ")
    for i, (tecla, desc) in enumerate(atalhos):
        if i:
            ln.txt(" · ", fg=PALETA["borda"])
        ln.txt(tecla, fg=PALETA["texto2"], negrito=True)
        ln.txt(" " + desc, fg=PALETA["fraco"])
    ln.preencher(cols)
    return ln.render()


def linha_atalhos(cols, atalhos, tc, alternativos=None):
    """Atalhos com as teclas destacadas. Se não couberem, tenta a lista
    alternativa (mais curta) e depois omite itens do meio, preservando
    sempre o último (ex.: 'Esc sair')."""
    atalhos = list(atalhos)
    if _largura_atalhos(atalhos) <= cols:
        return _linha_de_atalhos(cols, atalhos, tc)
    if alternativos:
        alt = list(alternativos)
        if _largura_atalhos(alt) <= cols:
            return _linha_de_atalhos(cols, alt, tc)
        atalhos = alt
    if not atalhos:
        return _linha_de_atalhos(cols, [], tc)
    ultimo = [atalhos[-1]]
    escolhidos = []
    for item in atalhos[:-1]:
        if _largura_atalhos(escolhidos + [item] + ultimo) <= cols:
            escolhidos.append(item)
    return _linha_de_atalhos(cols, escolhidos + ultimo, tc)


def montar_caixa(titulo, conteudo, largura, altura, tc, cor_borda, cor_titulo=None):
    """Monta uma caixa arredondada com exatamente largura x altura visíveis.
    conteudo: lista de strings já estilizadas (largura visível <= largura-2)."""
    largura = max(4, int(largura))
    altura = max(2, int(altura))
    inner_w = largura - 2
    inner_h = altura - 2

    def borda(s):
        return estilizar(s, fg=cor_borda, tc=tc)

    if titulo:
        max_t = max(0, largura - 5)
        t = truncar(str(titulo), max_t)
        if t:
            fill = max(0, largura - 5 - len(t))
            topo = borda("╭─") + estilizar(" " + t + " ", fg=cor_titulo or cor_borda, negrito=True, tc=tc) + borda("─" * fill + "╮")
        else:
            topo = borda("╭" + "─" * inner_w + "╮")
    else:
        topo = borda("╭" + "─" * inner_w + "╮")
    linhas = [topo]
    for i in range(inner_h):
        linha = conteudo[i] if i < len(conteudo) else ""
        lv = largura_visivel(linha)
        if lv > inner_w:
            linha = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", linha)[:inner_w]
            lv = len(linha)
        linhas.append(borda("│") + linha + " " * max(0, inner_w - lv) + borda("│"))
    linhas.append(borda("╰" + "─" * inner_w + "╯"))
    return linhas


def desenhar_tela(tela, linhas):
    partes = ["\x1b[?25l\x1b[H"]
    for i, linha in enumerate(linhas):
        partes.append(f"\x1b[{i + 1};1H{linha}\x1b[0m")
    partes.append("\x1b[J")
    tela.escrever("".join(partes))


def quebrar_texto(texto, largura):
    if largura <= 0:
        return [""]
    saida = []
    for paragrafo in str(texto).split("\n"):
        if not paragrafo:
            saida.append("")
            continue
        palavras = paragrafo.split(" ")
        atual = ""
        for p in palavras:
            if len(p) > largura:
                if atual:
                    saida.append(atual)
                    atual = ""
                while len(p) > largura:
                    saida.append(p[:largura])
                    p = p[largura:]
                atual = p
                continue
            if not atual:
                atual = p
            elif len(atual) + 1 + len(p) <= largura:
                atual += " " + p
            else:
                saida.append(atual)
                atual = p
        saida.append(atual)
    return saida or [""]


class TelaTerminal:
    """Tela alternativa + modo cbreak; restaura o terminal ao sair."""

    def __init__(self):
        self.fd = None
        self.orig = None
        self.ativo = False

    def escrever(self, s):
        sys.stdout.write(s)
        sys.stdout.flush()

    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.orig = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        self.ativo = True
        self.escrever("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.ativo:
            try:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.orig)
            except Exception:
                pass
            try:
                self.escrever("\x1b[0m\x1b[?25h\x1b[?1049l")
            except Exception:
                pass
            self.ativo = False
        return False


def _aviso_tamanho_pequeno(tela, cols, linhas):
    rows = [" " * cols for _ in range(linhas)]
    msgs = [
        " termascii",
        f" Terminal muito pequeno ({cols}×{linhas})",
        " Mínimo: 44×12",
        " Aumente a janela ou use a linha de comando (--help)",
    ]
    for i, m in enumerate(msgs):
        if i < linhas:
            rows[i] = truncar(m, cols).ljust(cols)
    desenhar_tela(tela, rows)


def _render_overlay(tela, cols, linhas, caixa, box_w, box_h, tc):
    """Desenha uma caixa centralizada sobre uma tela limpa."""
    x = max(0, (cols - box_w) // 2)
    y = max(0, (linhas - box_h) // 2)
    rows = [" " * cols for _ in range(linhas)]
    for i, l in enumerate(caixa):
        yy = y + i
        if 0 <= yy < linhas:
            rows[yy] = " " * x + l + " " * max(0, cols - x - box_w)
    desenhar_tela(tela, rows)


def pedir_texto(tela, tc, titulo, valor_inicial="", dica="", largura_max=58):
    """Overlay de entrada de texto. Devolve o texto ou None se cancelar."""
    texto = list(str(valor_inicial))
    cursor = len(texto)
    while True:
        cols, linhas = tam_terminal()
        box_w = max(28, min(cols - 4, max(largura_max, len(titulo) + 8)))
        box_w = min(box_w, max(8, cols - 2))
        inner_w = box_w - 2
        campo_w = max(1, inner_w - 2)
        dica_linhas = quebrar_texto(dica, max(1, inner_w - 2)) if dica else []
        inicio = 0
        if cursor - inicio > campo_w - 1:
            inicio = cursor - (campo_w - 1)
        vis = texto[inicio:inicio + campo_w]
        pos = cursor - inicio
        antes = "".join(vis[:pos])
        if pos < len(vis):
            char_cur = vis[pos]
            depois = "".join(vis[pos + 1:])
        else:
            char_cur = " "
            depois = ""
        pad = max(0, campo_w - (len(antes) + 1 + len(depois)))
        bg_campo = PALETA["campo_bg"]
        campo = (
            estilizar(" ", bg=bg_campo, tc=tc)
            + estilizar(antes, fg=PALETA["texto"], bg=bg_campo, tc=tc)
            + estilizar(char_cur, fg=PALETA["titulo_fg"], bg=PALETA["acento2"], negrito=True, tc=tc)
            + estilizar(depois + " " * pad, fg=PALETA["texto"], bg=bg_campo, tc=tc)
            + estilizar(" ", bg=bg_campo, tc=tc)
        )
        conteudo = []
        for dl in dica_linhas:
            conteudo.append(" " + estilizar(truncar(dl, inner_w - 2), fg=PALETA["fraco"], tc=tc))
        if dica_linhas:
            conteudo.append(" " * inner_w)
        conteudo.append(campo)
        conteudo.append(" " * inner_w)
        conteudo.append(" " + estilizar(truncar("Enter confirmar · Esc cancelar · Ctrl+U limpar · ←→ Home End Del",
                                                  inner_w - 2),
                                         fg=PALETA["fraco"], tc=tc))
        box_h = len(conteudo) + 2
        if linhas < box_h:
            linhas = box_h
        caixa = montar_caixa(titulo, conteudo, box_w, box_h, tc, PALETA["acento"], cor_titulo=PALETA["acento"])
        _render_overlay(tela, cols, linhas, caixa, box_w, box_h, tc)
        tecla = ler_tecla(timeout=0.3)
        tipo, dado = tecla
        if tipo == "timeout":
            continue
        if tipo == "enter":
            return "".join(texto)
        if tipo == "esc":
            return None
        if tipo == "ctrl-c":
            raise KeyboardInterrupt
        if tipo == "backspace":
            if cursor > 0:
                del texto[cursor - 1]
                cursor -= 1
        elif tipo == "delete":
            if cursor < len(texto):
                del texto[cursor]
        elif tipo == "left":
            cursor = max(0, cursor - 1)
        elif tipo == "right":
            cursor = min(len(texto), cursor + 1)
        elif tipo == "home":
            cursor = 0
        elif tipo == "end":
            cursor = len(texto)
        elif tipo == "ctrl-u":
            del texto[:cursor]
            cursor = 0
        elif tipo == "ctrl-k":
            del texto[cursor:]
        elif tipo == "ctrl-w":
            ini = cursor
            while ini > 0 and texto[ini - 1] == " ":
                ini -= 1
            while ini > 0 and texto[ini - 1] != " ":
                ini -= 1
            del texto[ini:cursor]
            cursor = ini
        elif tipo == "char":
            if dado.isprintable() and len(texto) < 240:
                texto.insert(cursor, dado)
                cursor += 1


def mostrar_mensagem(tela, tc, titulo, texto, cor_titulo=None, esperar=True,
                     rodape="Pressione qualquer tecla para continuar", largura_max=66):
    cor = cor_titulo or PALETA["acento"]
    while True:
        cols, linhas = tam_terminal()
        box_w = min(cols - 2, max(30, min(largura_max, cols - 4)))
        if box_w < 12:
            box_w = max(8, cols)
        inner_w = box_w - 2
        conteudo = []
        for par in str(texto).split("\n"):
            for sub in quebrar_texto(par, max(1, inner_w - 3)):
                conteudo.append(" " + estilizar(sub, fg=PALETA["texto"], tc=tc))
        max_linhas = max(1, linhas - 6)
        if len(conteudo) > max_linhas:
            conteudo = conteudo[:max_linhas]
            conteudo[-1] = " " + estilizar("…", fg=PALETA["fraco"], tc=tc)
        if rodape and esperar:
            conteudo.append(" " * inner_w)
            conteudo.append(" " + estilizar(truncar(rodape, inner_w - 3), fg=PALETA["fraco"], tc=tc))
        box_h = len(conteudo) + 2
        caixa = montar_caixa(titulo, conteudo, box_w, box_h, tc, cor, cor_titulo=cor)
        _render_overlay(tela, cols, max(linhas, box_h), caixa, box_w, box_h, tc)
        if not esperar:
            return
        tecla = ler_tecla(timeout=0.3)
        if tecla[0] == "timeout":
            continue
        if tecla[0] == "ctrl-c":
            raise KeyboardInterrupt
        return


def confirmar(tela, tc, titulo, texto, padrao_sim=False, cor_titulo=None, largura_max=60):
    """Overlay de confirmação sim/não. Devolve True (sim) ou False (não/cancelar)."""
    cor = cor_titulo or PALETA["aviso"]
    while True:
        cols, linhas = tam_terminal()
        box_w = min(cols - 2, max(30, min(largura_max, cols - 4)))
        if box_w < 12:
            box_w = max(8, cols)
        inner_w = box_w - 2
        conteudo = []
        for par in str(texto).split("\n"):
            for sub in quebrar_texto(par, max(1, inner_w - 3)):
                conteudo.append(" " + estilizar(sub, fg=PALETA["texto"], tc=tc))
        conteudo.append(" " * inner_w)
        dica = "[S] Sim · [N] Não" + (" · Enter = Sim" if padrao_sim else " · Enter = Não")
        conteudo.append(" " + estilizar(truncar(dica, max(1, inner_w - 3)), fg=PALETA["fraco"], tc=tc))
        max_linhas = max(1, linhas - 5)
        if len(conteudo) > max_linhas:
            conteudo = conteudo[:max_linhas]
        box_h = len(conteudo) + 2
        caixa = montar_caixa(titulo, conteudo, box_w, box_h, tc, cor, cor_titulo=cor)
        _render_overlay(tela, cols, max(linhas, box_h), caixa, box_w, box_h, tc)
        tecla = ler_tecla(timeout=0.3)
        tipo, dado = tecla
        if tipo == "timeout":
            continue
        if tipo == "ctrl-c":
            raise KeyboardInterrupt
        if tipo == "esc":
            return False
        if tipo == "enter":
            return padrao_sim
        if tipo == "char" and dado.lower() == "s":
            return True
        if tipo == "char" and dado.lower() == "n":
            return False


# ---------------------------------------------------------------------------
# Seletor de arquivos (tela cheia)
# ---------------------------------------------------------------------------
class SeletorArquivos:
    def __init__(self, tela, tc, diretorio):
        self.tela = tela
        self.tc = tc
        d = os.path.abspath(os.path.expanduser(diretorio or os.getcwd()))
        self.dir = d if os.path.isdir(d) else os.getcwd()
        self.itens = []
        self.indice = 0
        self.scroll = 0
        self.ultimo_tam = None
        self._carregar(self.dir)

    def _carregar(self, diretorio, selecionar=None):
        self.dir = os.path.abspath(diretorio)
        itens = []
        pai = os.path.dirname(self.dir)
        if pai and pai != self.dir:
            itens.append(("..", pai, True))
        dirs, arqs = [], []
        try:
            with os.scandir(self.dir) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    try:
                        if e.is_dir():
                            dirs.append((e.name, e.path, True))
                        elif e.is_file() and os.path.splitext(e.name)[1].lower() in EXT_MIDIA:
                            arqs.append((e.name, e.path, False))
                    except OSError:
                        continue
        except OSError:
            pass
        dirs.sort(key=lambda x: x[0].lower())
        arqs.sort(key=lambda x: x[0].lower())
        self.itens = itens + dirs + arqs
        idx = 0
        if selecionar is not None:
            alvo = os.path.abspath(selecionar)
            for i, (_, cam, _) in enumerate(self.itens):
                if os.path.abspath(cam) == alvo:
                    idx = i
                    break
        elif self.itens and self.itens[0][0] == "..":
            idx = 1 if len(self.itens) > 1 else 0
        self.indice = idx
        self.scroll = 0

    def _header(self, cols):
        ln = Linha(self.tc)
        ln.txt(" termascii ", fg=PALETA["titulo_fg"], bg=PALETA["titulo_bg"], negrito=True)
        ln.txt("  Escolha um arquivo", fg=PALETA["texto"], negrito=True)
        ln.preencher(cols)
        return ln.render()

    def _desenhar(self):
        cols, linhas = tam_terminal()
        self.ultimo_tam = (cols, linhas)
        if cols < 44 or linhas < 12:
            _aviso_tamanho_pequeno(self.tela, cols, linhas)
            return
        if banner_cabe(cols, linhas):
            topo = montar_cabecalho_marca(self.tc, cols, "Escolha um arquivo")
            painel_h = linhas - len(topo) - 2
        else:
            topo = [self._header(cols)]
            painel_h = linhas - 3
        inner_h = painel_h - 2
        inner_w = cols - 2
        if self.indice < self.scroll:
            self.scroll = self.indice
        if self.indice >= self.scroll + inner_h:
            self.scroll = self.indice - inner_h + 1
        self.scroll = max(0, min(self.scroll, max(0, len(self.itens) - inner_h)))
        conteudo = []
        for pos in range(self.scroll, min(len(self.itens), self.scroll + inner_h)):
            nome, caminho, eh_dir = self.itens[pos]
            selecionado = pos == self.indice
            bg = PALETA["selecao_bg"] if selecionado else None
            info = ""
            if not eh_dir:
                try:
                    info = tamanho_legivel(os.path.getsize(caminho))
                except OSError:
                    info = ""
            eh_pai = (nome == "..")
            nome_vis = ("../" if eh_pai else nome + ("/" if eh_dir else ""))
            espaco = inner_w - 2 - len(info) - 1
            nome_vis = truncar(nome_vis, max(1, espaco))
            ln = Linha(self.tc)
            if selecionado:
                ln.txt("> ", fg=PALETA["acento"], bg=bg, negrito=True)
                ln.txt(nome_vis, fg=(255, 255, 255), bg=bg, negrito=True)
                ln.preencher(inner_w - len(info) - 1, bg=bg)
                ln.txt(" ", bg=bg)
                ln.txt(info, fg=PALETA["valor"], bg=bg)
                ln.preencher(inner_w, bg=bg)
            else:
                ln.txt("  ")
                if eh_dir:
                    ln.txt(nome_vis, fg=PALETA["acento2"], negrito=not eh_pai)
                else:
                    ln.txt(nome_vis, fg=PALETA["texto"])
                ln.preencher(inner_w - len(info) - 1)
                ln.txt(" ")
                ln.txt(info, fg=PALETA["fraco"])
                ln.preencher(inner_w)
            conteudo.append(ln.render())
        if not self.itens:
            conteudo.append(" " + estilizar("Nenhuma mídia nesta pasta. Use p para digitar um caminho.", fg=PALETA["fraco"], tc=self.tc))
        while len(conteudo) < inner_h:
            conteudo.append(" " * inner_w)
        caixa = montar_caixa(truncar_inicio(self.dir, cols - 8), conteudo[:inner_h], cols, painel_h, self.tc,
                             PALETA["acento"], cor_titulo=PALETA["acento"])
        r1 = Linha(self.tc)
        if 0 <= self.indice < len(self.itens):
            nome, caminho, eh_dir = self.itens[self.indice]
            desc = caminho + ("/ (pasta)" if eh_dir else f" · {tipo_midia(caminho) or 'arquivo'}")
        else:
            desc = "Use p para digitar um caminho manualmente."
        r1.txt(" » ", fg=PALETA["acento"])
        r1.txt(truncar(desc, cols - 3), fg=PALETA["fraco"])
        r1.preencher(cols)
        r2 = linha_atalhos(cols, [
            ("↑↓", "navegar"),
            ("Enter", "abrir/escolher"),
            ("Backspace", "subir"),
            ("p", "digitar caminho"),
            ("Esc", "sair"),
        ], self.tc, alternativos=[
            ("↑↓", "navegar"),
            ("Enter", "abrir/escolher"),
            ("p", "digitar caminho"),
            ("Esc", "sair"),
        ])
        rows = topo + caixa + [r1.render(), r2]
        while len(rows) < linhas:
            rows.append(" " * cols)
        norm = []
        for l in rows[:linhas]:
            lv = largura_visivel(l)
            norm.append(l + " " * max(0, cols - lv))
        desenhar_tela(self.tela, norm)

    def escolher(self):
        desenhar = True
        while True:
            if desenhar:
                self._desenhar()
                desenhar = False
            tecla = ler_tecla(timeout=0.3)
            tipo, dado = tecla
            if tipo == "timeout":
                if tam_terminal() != self.ultimo_tam:
                    desenhar = True
                continue
            if tipo == "ctrl-c":
                return None
            if tipo == "esc":
                return None
            if tipo == "up":
                if self.itens:
                    self.indice = (self.indice - 1) % len(self.itens)
                desenhar = True
            elif tipo in ("down", "tab"):
                if self.itens:
                    self.indice = (self.indice + 1) % len(self.itens)
                desenhar = True
            elif tipo in ("backspace", "left"):
                pai = os.path.dirname(self.dir)
                if pai and pai != self.dir:
                    filho = self.dir
                    self._carregar(pai, selecionar=filho)
                desenhar = True
            elif tipo == "enter":
                if not self.itens:
                    continue
                nome, caminho, eh_dir = self.itens[self.indice]
                if eh_dir:
                    self._carregar(caminho)
                    desenhar = True
                else:
                    return caminho
            elif tipo == "char" and dado in ("p", "P", "/", "~"):
                inicial = self.dir + os.sep if dado in ("p", "P") else dado
                res = pedir_texto(self.tela, self.tc, "Abrir caminho", inicial,
                                  dica="Caminho de uma foto, vídeo ou pasta (use ~ para a sua pasta pessoal).", largura_max=64)
                desenhar = True
                if res is None:
                    continue
                alvo = os.path.abspath(os.path.expanduser(res.strip()))
                if os.path.isdir(alvo):
                    self._carregar(alvo)
                elif os.path.isfile(alvo):
                    if tipo_midia(alvo) is None:
                        mostrar_mensagem(self.tela, self.tc, "Tipo não suportado",
                                         "Esse arquivo não é uma foto nem um vídeo reconhecido.", cor_titulo=PALETA["erro"])
                    else:
                        return alvo
                elif res.strip():
                    mostrar_mensagem(self.tela, self.tc, "Não encontrado",
                                     f"Caminho não encontrado:\n{alvo}", cor_titulo=PALETA["erro"])


# ---------------------------------------------------------------------------
# Menu principal
# ---------------------------------------------------------------------------
@dataclass
class ItemMenu:
    chave: str
    rotulo: str
    valor: str = ""
    dica: str = ""
    editavel: bool = True
    separador: bool = False


LABEL_FORMATO = {
    "terminal": "Terminal (tela)",
    "imagem": "Imagem (.png .jpg .webp…)",
    "txt": "Texto (.txt)",
    "html": "HTML (.html)",
    "video": "Vídeo (.mp4 .mkv .webm .mov)",
    "gif": "GIF animado (.gif)",
}
LABEL_CORES = {"mono": "monocromático", "original": "originais (24 bits)", "256": "originais (256 cores)"}


class Menu:
    def __init__(self, tela, tc, midia, config=None):
        self.tela = tela
        self.tc = tc
        self.midia = midia
        cfg = config if isinstance(config, dict) else {}
        self.cfg_original = dict(cfg)
        self.opcoes = opcoes_de_dict(cfg.get("opcoes", {}))
        self.formato = "terminal"
        self.saida_auto = True
        self.saida = ""
        self.sel_chave = "formato"
        self.scroll = 0
        self.ultimo_tam = None
        self.frame_previa = None
        self._cache_prev = (None, None)
        self.fontes = fontes_disponiveis()
        self._carregar_frame_previa()
        chave_fmt = "formato_foto" if midia.tipo == "foto" else "formato_video"
        fmt_salvo = cfg.get(chave_fmt)
        if fmt_salvo in self._formatos():
            self.formato = fmt_salvo
        if self.formato == "terminal" and not self.tc and self.opcoes.cores == "original":
            self.opcoes.cores = "256"
        self._ajustar_cores_ao_formato()
        self._atualizar_saida(forcar=True)

    # ----- estado / utilidades -----
    def _formatos(self):
        return FORMATOS_FOTO if self.midia.tipo == "foto" else FORMATOS_VIDEO

    def _caminho_auto(self, formato=None):
        fmt = formato or self.formato
        ext = EXT_PADRAO.get(fmt, ".png")
        return os.path.join(os.path.dirname(self.midia.caminho), self.midia.stem + "_ascii" + ext)

    def _atualizar_saida(self, forcar=False, novo_formato=None):
        if self.formato == "terminal":
            self.saida = ""
            return
        if forcar or self.saida_auto or not self.saida:
            self.saida = self._caminho_auto()
        elif novo_formato is not None:
            base = os.path.splitext(self.saida)[0]
            self.saida = base + EXT_PADRAO.get(self.formato, ".png")

    def _carregar_frame_previa(self):
        try:
            if self.midia.tipo == "foto":
                frame = carregar_frame_rgb(self.midia.caminho, self.opcoes.fundo_rgb() or (0, 0, 0))
            else:
                frame = carregar_frame_video(self.midia.caminho, 0.4)
        except ErroTermascii:
            frame = np.zeros((max(1, self.midia.altura), max(1, self.midia.largura), 3), dtype=np.uint8)
        h, w = frame.shape[:2]
        if w > 480:
            nh = max(1, int(round(h * 480.0 / w)))
            frame = cv2.resize(frame, (480, nh), interpolation=cv2.INTER_AREA)
        self.frame_previa = frame

    def _opcoes_cores(self):
        if self.formato == "txt":
            return ["mono"]
        if self.formato == "terminal":
            return ["mono", "original", "256"] if self.tc else ["mono", "256", "original"]
        return ["mono", "original"]

    def _ajustar_cores_ao_formato(self):
        permitidas = self._opcoes_cores()
        if self.opcoes.cores not in permitidas:
            if self.opcoes.cores != "mono" and "original" in permitidas:
                self.opcoes.cores = "original"
            elif self.opcoes.cores != "mono" and "256" in permitidas:
                self.opcoes.cores = "256"
            else:
                self.opcoes.cores = permitidas[0]

    def _preview_lateral_disponivel(self):
        cols, linhas = tam_terminal()
        return cols >= 96 and linhas >= 20 and (linhas - 5) >= 8

    def _label_formato(self):
        return LABEL_FORMATO.get(self.formato, self.formato)

    def _label_charset(self):
        op = self.opcoes
        chars = op.chars()
        if op.charset == "personalizado":
            vis = "".join("␣" if c == " " else c for c in chars)
            return f'personalizado ({len(chars)}: "{truncar(vis, 14)}")'
        return f"{op.charset} ({len(chars)} níveis)"

    def _label_cores(self):
        return LABEL_CORES.get(self.opcoes.cores, self.opcoes.cores)

    def _label_fundo(self):
        op = self.opcoes
        if op.fundo == "transparente":
            return "transparente (PNG/WebP)"
        hexv = rgb_para_hex(cor_hex_para_rgb(op.fundo))
        nomes = {"#000000": "preto", "#ffffff": "branco"}
        if hexv in nomes:
            return f"{nomes[hexv]} ({hexv})"
        return hexv

    def _label_cor_texto(self):
        op = self.opcoes
        if op.cor_texto == "automatica":
            hexv = rgb_para_hex(op.texto_rgb())
            nome = {"#ffffff": "branco", "#000000": "preto"}.get(hexv, hexv)
            return f"automática ({nome})"
        hexv = rgb_para_hex(cor_hex_para_rgb(op.cor_texto))
        nome = LABEL_COR_TEXTO.get(hexv)
        return f"{nome} ({hexv})" if nome else hexv

    def _label_fonte(self):
        if not self.opcoes.fonte_arquivo:
            return "automática"
        return nome_fonte(self.opcoes.fonte_arquivo)

    def _label_velocidade(self):
        return formatar_velocidade(self.opcoes.velocidade)

    def _label_acao(self):
        if self.formato == "terminal":
            return "Tocar no terminal" if self.midia.tipo == "video" else "Mostrar no terminal"
        return {
            "imagem": "Gerar imagem",
            "txt": "Salvar texto",
            "html": "Gerar HTML",
            "video": "Gerar vídeo",
            "gif": "Gerar GIF",
        }.get(self.formato, "Gerar")

    def _dica_acao(self):
        if self.formato == "terminal":
            if self.midia.tipo == "video":
                return "Enter para tocar o vídeo no terminal (espaço pausa, -/+ velocidade, q sai)."
            return "Enter para mostrar a foto em ASCII no terminal."
        return f"Enter para gerar e salvar em: {self.saida}"

    def _itens(self):
        op = self.opcoes
        itens = []

        def add(chave, rotulo, valor="", dica="", editavel=True, sep=False):
            itens.append(ItemMenu(chave, rotulo, valor, dica, editavel, sep))

        add("formato", "Formato de saída", self._label_formato(),
            "Para onde vai o resultado: terminal, imagem, texto, HTML, vídeo ou GIF.")
        if self.formato != "terminal":
            add("saida", "Salvar como", self.saida,
                "Caminho do arquivo de saída. Enter para editar (a extensão define o formato).")
        add("largura", "Largura", f"{op.largura} colunas",
            "←→ ajusta de 5 em 5 (8 a 400). No terminal, o tamanho é limitado ao espaço da tela.")
        add("charset", "Caracteres", self._label_charset(),
            "Conjunto de caracteres, do mais escuro ao mais claro. Enter para editar/criar um personalizado.")
        if len(self._opcoes_cores()) > 1:
            add("cores", "Cores", self._label_cores(),
                "Monocromático ou usando as cores originais da mídia.")
        add("inverter", "Inverter", "sim" if op.inverter else "não",
            "Troca claro/escuro no mapa de caracteres. Use junto com fundo branco para texto escuro.")
        add("auto_contraste", "Contraste automático", "sim" if op.auto_contraste else "não",
            "Estica os níveis automaticamente para aproveitar toda a escala de caracteres.")
        add("dither", "Dithering", LABEL_DITHER.get(op.dither, op.dither),
            "Suaviza gradientes: Bayer (ordenado) ou Floyd–Steinberg (difusão de erro).")
        add("brilho", "Brilho", f"{op.brilho:+d}%" if op.brilho else "0%",
            "←→ ajusta de 5 em 5 (-100% a +100%).")
        add("contraste", "Contraste", f"{int(round(op.contraste * 100))}%",
            "←→ ajusta de 5 em 5 (50% a 250%).")
        add("gamma", "Gama", f"{op.gamma:.1f}",
            "←→ ajusta de 0,1 em 0,1 (0,3 a 3,0). Valores maiores clareiam os tons médios.")
        if self.formato != "txt":
            add("fundo", "Fundo", self._label_fundo(),
                "Cor de fundo. ←→ alterna preto/branco/transparente; Enter aceita hexadecimal (#rrggbb).")
        if self.formato != "txt" and op.cores == "mono":
            add("cor_texto", "Cor do texto", self._label_cor_texto(),
                "Cor dos caracteres no modo monocromático. Enter aceita hexadecimal ou nome.")
        if self.formato in ("imagem", "video", "gif"):
            add("fonte", "Tamanho da fonte", f"{op.fonte} px",
                "←→ ajusta de 1 em 1 (6 a 72). Define o tamanho em pixels do arquivo gerado.")
            add("fonte_arquivo", "Fonte", self._label_fonte(),
                "←→ alterna entre as fontes monoespaçadas encontradas no sistema.")
        if self.midia.tipo == "video":
            add("velocidade", "Velocidade", self._label_velocidade(),
                "←→ ajusta de 0,25 em 0,25 (0,25× a 4×). Enter digita um valor. "
                "No terminal, use - e + durante a reprodução.")
            if self.formato == "terminal":
                add("repetir", "Repetir vídeo", "sim" if op.repetir else "não",
                    "Se sim, o vídeo recomeça quando chega ao fim.")
        add("", "", "", dica="", sep=True)
        add("acao", self._label_acao(), "", self._dica_acao())
        if not self._preview_lateral_disponivel():
            add("previa", "Ver prévia em tela cheia", "",
                "Mostra a prévia usando a tela inteira (útil em terminais pequenos).")
        add("restaurar", "Restaurar padrões", "",
            "Volta todas as opções visuais aos valores padrão (mantém arquivo e formato).")
        add("sair", "Sair", "", "Fecha o menu.")
        return itens

    def _idx_selecionado(self, itens):
        for i, it in enumerate(itens):
            if not it.separador and it.chave == self.sel_chave:
                return i
        for i, it in enumerate(itens):
            if not it.separador:
                self.sel_chave = it.chave
                return i
        return 0

    def _mover(self, direcao):
        itens = self._itens()
        selecionaveis = [i for i, it in enumerate(itens) if not it.separador]
        if not selecionaveis:
            return
        atual = self._idx_selecionado(itens)
        try:
            pos = selecionaveis.index(atual)
        except ValueError:
            pos = 0
        pos = (pos + direcao) % len(selecionaveis)
        self.sel_chave = itens[selecionaveis[pos]].chave

    # ----- prévia -----
    def _modo_visual_previa(self):
        if self.formato == "txt":
            return "texto"
        if self.opcoes.cores == "mono":
            return "mono"
        if self.opcoes.cores == "256" or not self.tc:
            return "256"
        return "original"

    def _linhas_previa(self, max_cols, max_rows):
        op = self.opcoes
        chars = op.chars()
        frame = self.frame_previa
        fh, fw = frame.shape[:2]
        prop = 0.5
        cols, _ = ajustar_largura(op.largura, fw, fh, prop, max_cols, max_rows)
        chave = (cols, self.formato, op.charset, chars, op.cores, op.inverter, op.auto_contraste,
                 op.dither, op.brilho, op.contraste, op.gamma, op.fundo, op.cor_texto)
        if self._cache_prev[0] == chave and self._cache_prev[1] is not None:
            return self._cache_prev[1]
        idx, cores = para_ascii(frame, op, chars, largura=cols, proporcao=prop)
        modo_vis = self._modo_visual_previa()
        if modo_vis == "texto":
            linhas = para_texto(idx, chars).split("\n")
        elif modo_vis == "mono":
            if op.fundo == "transparente":
                fundo = PALETA["transparente_prev"] if self.formato != "terminal" else None
            else:
                fundo = op.fundo_rgb()
            linhas = linhas_ansi(idx, cores, chars, "mono", fundo_rgb=fundo, texto_rgb=op.texto_rgb(),
                                 forcar_256=not self.tc)
        else:
            fundo = PALETA["transparente_prev"] if op.fundo == "transparente" else op.fundo_rgb()
            linhas = linhas_ansi(idx, cores, chars, "original" if modo_vis == "original" else "256",
                                 fundo_rgb=fundo, forcar_256=(modo_vis != "original" or not self.tc))
        res = (linhas, cols, int(idx.shape[0]))
        self._cache_prev = (chave, res)
        return res

    # ----- desenho -----
    def _cabecalho(self, cols):
        ln = Linha(self.tc)
        ln.txt(" termascii ", fg=PALETA["titulo_fg"], bg=PALETA["titulo_bg"], negrito=True)
        ln.txt("  ")
        info = f"{self.midia.nome}  ·  {self.midia.resumo()}"
        ln.txt(truncar(info, max(0, cols - ln.n - 1)), fg=PALETA["texto"], negrito=True)
        ln.preencher(cols)
        return ln.render()

    def _info_midia(self):
        return f"{self.midia.nome}  ·  {self.midia.resumo()}"

    def _rodape(self, cols, item):
        ln1 = Linha(self.tc)
        ln1.txt(" » ", fg=PALETA["acento"])
        ln1.txt(truncar(item.dica if item else "", max(0, cols - 3)), fg=PALETA["fraco"])
        ln1.preencher(cols)
        r2 = linha_atalhos(cols, [
            ("↑↓", "navegar"),
            ("←→", "alterar"),
            ("Enter", "editar/confirmar"),
            ("Esc", "sair"),
        ], self.tc, alternativos=[
            ("↑↓", "navegar"),
            ("←→", "alterar"),
            ("Enter", "editar"),
            ("Esc", "sair"),
        ])
        return ln1.render(), r2

    def _desenhar(self):
        cols, linhas = tam_terminal()
        self.ultimo_tam = (cols, linhas)
        if cols < 44 or linhas < 12:
            _aviso_tamanho_pequeno(self.tela, cols, linhas)
            return
        itens = self._itens()
        sel_idx = self._idx_selecionado(itens)
        if banner_cabe(cols, linhas):
            topo = montar_cabecalho_marca(self.tc, cols, self._info_midia())
            painel_h = linhas - len(topo) - 2
        else:
            topo = [self._cabecalho(cols)]
            painel_h = linhas - 3
        inner_h = painel_h - 2
        preview_lateral = cols >= 96 and linhas >= 20 and inner_h >= 8
        if preview_lateral:
            esq_w = min(52, max(42, cols * 40 // 100))
            if cols - esq_w < 46:
                esq_w = cols - 46
            esq_w = max(36, esq_w)
            dir_w = cols - esq_w
        else:
            esq_w = min(cols, 66)
            dir_w = 0
        inner_esq = esq_w - 2
        # rolagem
        if sel_idx < self.scroll:
            self.scroll = sel_idx
        if sel_idx >= self.scroll + inner_h:
            self.scroll = sel_idx - inner_h + 1
        self.scroll = max(0, min(self.scroll, max(0, len(itens) - inner_h)))
        conteudo = []
        for pos in range(self.scroll, min(len(itens), self.scroll + inner_h)):
            item = itens[pos]
            if item.separador:
                ln = Linha(self.tc)
                ln.txt(" " + "─" * max(0, inner_esq - 2), fg=PALETA["borda"])
                ln.preencher(inner_esq)
                conteudo.append(ln.render())
                continue
            selecionado = pos == sel_idx
            bg = PALETA["selecao_bg"] if selecionado else None
            if item.chave in ("acao", "previa", "restaurar", "sair"):
                ln = Linha(self.tc)
                if selecionado:
                    ln.txt("> ", fg=PALETA["acento"], bg=bg, negrito=True)
                    ln.txt(truncar(item.rotulo, inner_esq - 2), fg=(255, 255, 255), bg=bg, negrito=True)
                    ln.preencher(inner_esq, bg=bg)
                else:
                    cor_rot = PALETA["ok"] if item.chave == "acao" else PALETA["texto"]
                    ln.txt("  ")
                    ln.txt(truncar(item.rotulo, inner_esq - 2), fg=cor_rot, negrito=(item.chave == "acao"))
                    ln.preencher(inner_esq)
                conteudo.append(ln.render())
                continue
            label_w = 20 if inner_esq >= 40 else max(12, inner_esq // 2)
            valor_w = max(1, inner_esq - 2 - label_w - 1)
            valor = item.valor
            if item.chave == "saida":
                valor = truncar_inicio(valor, valor_w)
            else:
                valor = truncar(valor, valor_w)
            ln = Linha(self.tc)
            if selecionado:
                ln.txt("> ", fg=PALETA["acento"], bg=bg, negrito=True)
                ln.txt(truncar(item.rotulo, label_w).ljust(label_w), fg=(255, 255, 255), bg=bg, negrito=True)
                ln.txt(" ", bg=bg)
                ln.txt(valor, fg=PALETA["acento"], bg=bg)
                ln.preencher(inner_esq, bg=bg)
            else:
                ln.txt("  ")
                ln.txt(truncar(item.rotulo, label_w).ljust(label_w), fg=PALETA["texto"])
                ln.txt(" ")
                ln.txt(valor, fg=PALETA["valor"])
                ln.preencher(inner_esq)
            conteudo.append(ln.render())
        while len(conteudo) < inner_h:
            conteudo.append(" " * inner_esq)
        titulo_esq = f"Opções · {self.midia.nome}" if esq_w >= 40 else "Opções"
        caixa_esq = montar_caixa(titulo_esq, conteudo, esq_w, painel_h, self.tc,
                                 PALETA["acento"], cor_titulo=PALETA["acento"])
        if preview_lateral:
            inner_dir = dir_w - 2
            linhas_prev, pcols, plinhas = self._linhas_previa(inner_dir, inner_h)
            pad_top = max(0, (inner_h - plinhas) // 2)
            pad_left = max(0, (inner_dir - pcols) // 2)
            conteudo_dir = [" " * inner_dir for _ in range(pad_top)]
            for l in linhas_prev:
                lv = largura_visivel(l)
                conteudo_dir.append(" " * pad_left + l + " " * max(0, inner_dir - pad_left - lv))
            while len(conteudo_dir) < inner_h:
                conteudo_dir.append(" " * inner_dir)
            conteudo_dir = conteudo_dir[:inner_h]
            titulo_dir = f"Prévia ao vivo · {pcols}×{plinhas} col"
            caixa_dir = montar_caixa(titulo_dir, conteudo_dir, dir_w, painel_h, self.tc,
                                     PALETA["borda"], cor_titulo=PALETA["texto2"])
            corpo = [a + b for a, b in zip(caixa_esq, caixa_dir)]
        else:
            margem = max(0, (cols - esq_w) // 2)
            corpo = [" " * margem + l + " " * max(0, cols - margem - esq_w) for l in caixa_esq]
        item_sel = itens[sel_idx] if 0 <= sel_idx < len(itens) else None
        r1, r2 = self._rodape(cols, item_sel)
        rows = topo + corpo + [r1, r2]
        while len(rows) < linhas:
            rows.append(" " * cols)
        norm = []
        for l in rows[:linhas]:
            lv = largura_visivel(l)
            norm.append(l + " " * max(0, cols - lv))
        desenhar_tela(self.tela, norm)

    # ----- edição de opções -----
    def _aviso(self, titulo, texto, cor=None):
        mostrar_mensagem(self.tela, self.tc, titulo, texto, cor_titulo=cor or PALETA["aviso"])

    def _ciclar_formato(self, direcao):
        formatos = self._formatos()
        try:
            pos = formatos.index(self.formato)
        except ValueError:
            pos = 0
        novo = formatos[(pos + direcao) % len(formatos)]
        if novo == self.formato:
            return
        self.formato = novo
        self._ajustar_cores_ao_formato()
        self._atualizar_saida(novo_formato=novo)
        self._cache_prev = (None, None)

    def _editar_saida(self):
        res = pedir_texto(
            self.tela, self.tc, "Salvar como", self.saida,
            dica="Caminho do arquivo. A extensão define o formato (.png .jpg .webp .txt .html .mp4 .mkv .webm .gif …)",
            largura_max=64,
        )
        if res is None:
            return
        texto = res.strip()
        if not texto:
            self.saida_auto = True
            self._atualizar_saida(forcar=True)
            return
        caminho = os.path.abspath(os.path.expanduser(texto))
        ext = os.path.splitext(caminho)[1].lower()
        if self.midia.tipo == "foto":
            if ext == ".txt":
                self.formato = "txt"
            elif ext in (".html", ".htm"):
                self.formato = "html"
            elif ext in EXT_IMAGEM_SAIDA:
                self.formato = "imagem"
            else:
                fmt = self.formato if self.formato in ("imagem", "txt", "html") else "imagem"
                caminho += EXT_PADRAO[fmt]
                self.formato = fmt
        else:
            if ext == ".gif":
                self.formato = "gif"
            elif ext in (EXT_VIDEO_SAIDA - {".gif"}):
                self.formato = "video"
            else:
                fmt = self.formato if self.formato in ("video", "gif") else "video"
                caminho += EXT_PADRAO[fmt]
                self.formato = fmt
        self.saida = caminho
        self.saida_auto = False
        self._ajustar_cores_ao_formato()

    def _editar_charset(self):
        res = pedir_texto(
            self.tela, self.tc, "Conjunto de caracteres", self.opcoes.chars(),
            dica="Do mais escuro ao mais claro: o primeiro caractere representa o preto e o último, o branco.",
            largura_max=68,
        )
        if res is None:
            return False
        if res == "":
            self._aviso("Conjunto vazio", "Informe pelo menos um caractere. O conjunto anterior foi mantido.")
            return False
        self.opcoes.charset = "personalizado"
        self.opcoes.chars_personalizado = res[:200]
        return True

    def _editar_numero(self, titulo, atributo, dica, conversor, minimo, maximo):
        atual = getattr(self.opcoes, atributo)
        res = pedir_texto(self.tela, self.tc, titulo, str(atual), dica=dica, largura_max=48)
        if res is None:
            return
        try:
            valor = conversor(res.strip().replace(",", "."))
        except ValueError:
            self._aviso("Valor inválido", f"“{res}” não é um número válido.\nUse um valor entre {minimo} e {maximo}.")
            return
        valor = max(minimo, min(maximo, valor))
        setattr(self.opcoes, atributo, valor)

    def _editar_largura(self):
        self._editar_numero("Largura", "largura",
                            "Número de colunas de caracteres (8 a 400).", int, 8, 400)

    def _editar_contraste(self):
        atual = int(round(self.opcoes.contraste * 100))
        res = pedir_texto(self.tela, self.tc, "Contraste", str(atual),
                          dica="Porcentagem de 50 a 250 (100 = normal).", largura_max=48)
        if res is None:
            return
        try:
            valor = int(res.strip())
        except ValueError:
            self._aviso("Valor inválido", f"“{res}” não é um número inteiro.")
            return
        valor = max(50, min(250, valor))
        self.opcoes.contraste = valor / 100.0

    def _editar_gamma(self):
        res = pedir_texto(self.tela, self.tc, "Gama", f"{self.opcoes.gamma:.1f}",
                          dica="Valor de 0,3 a 3,0. Valores maiores clareiam os tons médios.", largura_max=48)
        if res is None:
            return
        try:
            valor = float(res.strip().replace(",", "."))
        except ValueError:
            self._aviso("Valor inválido", f"“{res}” não é um número válido.")
            return
        self.opcoes.gamma = round(max(0.3, min(3.0, valor)), 1)

    def _editar_velocidade(self):
        atual = formatar_velocidade(self.opcoes.velocidade).rstrip("×").replace(".", ",")
        res = pedir_texto(
            self.tela, self.tc, "Velocidade do vídeo", atual,
            dica="Multiplicador de 0,25 a 4 (1 = normal; 2 = duas vezes mais rápido; 0,5 = metade).",
            largura_max=48,
        )
        if res is None:
            return
        try:
            valor = float(res.strip().replace(",", ".").rstrip("xX×"))
        except ValueError:
            self._aviso("Valor inválido", f"“{res}” não é um número válido.\nUse um valor entre 0,25 e 4.")
            return
        self.opcoes.velocidade = normalizar_velocidade(valor)

    def _editar_fundo(self):
        inicial = self.opcoes.fundo
        res = pedir_texto(
            self.tela, self.tc, "Cor de fundo", inicial,
            dica="Use 'transparente' (PNG/WebP) ou uma cor: preto, branco, verde, laranja, #rrggbb …",
            largura_max=56,
        )
        if res is None:
            return
        s = res.strip().lower()
        if not s:
            return
        if s in ("transparente", "transparent", "none", "nenhum"):
            self.opcoes.fundo = "transparente"
            return
        rgb = cor_hex_para_rgb(s)
        if rgb is None:
            self._aviso("Cor inválida", f"Não entendi a cor “{res}”.\nUse 'transparente' ou algo como #1e1e2e.")
            return
        self.opcoes.fundo = rgb_para_hex(rgb)

    def _editar_cor_texto(self):
        res = pedir_texto(
            self.tela, self.tc, "Cor do texto", self.opcoes.cor_texto,
            dica="'automatica' ou uma cor: branco, preto, verde, âmbar, ciano, rosa, #rrggbb …",
            largura_max=56,
        )
        if res is None:
            return
        s = res.strip().lower()
        if s in ("", "automatica", "automática", "auto"):
            self.opcoes.cor_texto = "automatica"
            return
        rgb = cor_hex_para_rgb(s)
        if rgb is None:
            self._aviso("Cor inválida", f"Não entendi a cor “{res}”.\nUse 'automatica' ou algo como #00e5ff.")
            return
        self.opcoes.cor_texto = rgb_para_hex(rgb)

    def _alterar(self, item, direcao):
        op = self.opcoes
        ch = item.chave
        if ch == "formato":
            self._ciclar_formato(direcao)
        elif ch == "saida":
            pass
        elif ch == "largura":
            op.largura = max(8, min(400, op.largura + 5 * direcao))
        elif ch == "charset":
            ordem = ["detalhado", "curto", "blocos", "personalizado"]
            pos = ordem.index(op.charset) if op.charset in ordem else 0
            novo = ordem[(pos + direcao) % len(ordem)]
            if novo == "personalizado":
                if self._editar_charset():
                    op.charset = "personalizado"
            else:
                op.charset = novo
        elif ch == "cores":
            permitidas = self._opcoes_cores()
            if len(permitidas) > 1:
                pos = permitidas.index(op.cores) if op.cores in permitidas else 0
                op.cores = permitidas[(pos + direcao) % len(permitidas)]
        elif ch in ("inverter", "auto_contraste", "repetir"):
            setattr(op, ch, not getattr(op, ch))
        elif ch == "dither":
            pos = DITHERS.index(op.dither) if op.dither in DITHERS else 0
            op.dither = DITHERS[(pos + direcao) % len(DITHERS)]
        elif ch == "brilho":
            op.brilho = max(-100, min(100, op.brilho + 5 * direcao))
        elif ch == "contraste":
            op.contraste = round(max(0.5, min(2.5, op.contraste + 0.05 * direcao)), 2)
        elif ch == "gamma":
            op.gamma = round(max(0.3, min(3.0, op.gamma + 0.1 * direcao)), 1)
        elif ch == "velocidade":
            op.velocidade = normalizar_velocidade(
                round(op.velocidade + VELOCIDADE_PASSO * direcao, 2))
        elif ch == "fundo":
            if op.fundo in FUNDOS_CICLO:
                pos = FUNDOS_CICLO.index(op.fundo)
            else:
                pos = len(FUNDOS_CICLO) - 1 if direcao > 0 else 0
            op.fundo = FUNDOS_CICLO[(pos + direcao) % len(FUNDOS_CICLO)]
        elif ch == "cor_texto":
            pos = CORES_TEXTO_CICLO.index(op.cor_texto) if op.cor_texto in CORES_TEXTO_CICLO else 0
            op.cor_texto = CORES_TEXTO_CICLO[(pos + direcao) % len(CORES_TEXTO_CICLO)]
        elif ch == "fonte":
            op.fonte = max(6, min(72, op.fonte + direcao))
        elif ch == "fonte_arquivo":
            caminhos = [""] + [c for _, c in self.fontes]
            atual = op.fonte_arquivo if op.fonte_arquivo in caminhos else ""
            pos = caminhos.index(atual)
            op.fonte_arquivo = caminhos[(pos + direcao) % len(caminhos)]

    def _ativar(self, item):
        op = self.opcoes
        ch = item.chave
        if ch == "formato":
            self._ciclar_formato(1)
        elif ch == "saida":
            self._editar_saida()
        elif ch == "largura":
            self._editar_largura()
        elif ch == "charset":
            self._editar_charset()
        elif ch == "cores":
            permitidas = self._opcoes_cores()
            if len(permitidas) > 1:
                pos = permitidas.index(op.cores) if op.cores in permitidas else 0
                op.cores = permitidas[(pos + 1) % len(permitidas)]
        elif ch in ("inverter", "auto_contraste", "repetir"):
            setattr(op, ch, not getattr(op, ch))
        elif ch == "dither":
            pos = DITHERS.index(op.dither) if op.dither in DITHERS else 0
            op.dither = DITHERS[(pos + 1) % len(DITHERS)]
        elif ch == "brilho":
            self._editar_numero("Brilho", "brilho", "Número inteiro de -100 a 100.", int, -100, 100)
        elif ch == "contraste":
            self._editar_contraste()
        elif ch == "gamma":
            self._editar_gamma()
        elif ch == "velocidade":
            self._editar_velocidade()
        elif ch == "fundo":
            self._editar_fundo()
        elif ch == "cor_texto":
            self._editar_cor_texto()
        elif ch == "fonte":
            self._editar_numero("Tamanho da fonte", "fonte", "Tamanho em pixels, de 6 a 72.", int, 6, 72)
        elif ch == "fonte_arquivo":
            self._alterar(item, 1)
        elif ch == "acao":
            self._executar()
        elif ch == "previa":
            self._mostrar_previa_tela_cheia()
        elif ch == "restaurar":
            if confirmar(self.tela, self.tc, "Restaurar padrões",
                         "Voltar todas as opções visuais aos padrões?\nO arquivo e o formato de saída serão mantidos.",
                         padrao_sim=False, cor_titulo=PALETA["aviso"]):
                self.opcoes = Opcoes()
                self._ajustar_cores_ao_formato()
                if self.formato == "terminal" and not self.tc and self.opcoes.cores == "original":
                    self.opcoes.cores = "256"
                self._cache_prev = (None, None)
        elif ch == "sair":
            return "sair"
        return None

    # ----- prévia em tela cheia e ações -----
    def _mostrar_previa_tela_cheia(self):
        op = self.opcoes
        chars = op.chars()
        frame = self.frame_previa
        cols, linhas = tam_terminal()
        max_cols = max(8, cols)
        max_rows = max(3, linhas - 1)
        fh, fw = frame.shape[:2]
        prop = 0.5
        pcols, plinhas = ajustar_largura(op.largura, fw, fh, prop, max_cols, max_rows)
        idx, cores = para_ascii(frame, op, chars, largura=pcols, proporcao=prop)
        modo_vis = self._modo_visual_previa()
        if modo_vis == "texto":
            linhas_prev = para_texto(idx, chars).split("\n")
        elif modo_vis == "mono":
            if op.fundo == "transparente":
                fundo = None if self.formato == "terminal" else PALETA["transparente_prev"]
            else:
                fundo = op.fundo_rgb()
            linhas_prev = linhas_ansi(idx, cores, chars, "mono", fundo_rgb=fundo,
                                      texto_rgb=op.texto_rgb(), forcar_256=not self.tc)
        else:
            fundo = PALETA["transparente_prev"] if op.fundo == "transparente" else op.fundo_rgb()
            linhas_prev = linhas_ansi(idx, cores, chars, "original" if modo_vis == "original" else "256",
                                      fundo_rgb=fundo, forcar_256=(modo_vis != "original" or not self.tc))
        out = ["\x1b[?25l\x1b[2J\x1b[H"]
        for i, l in enumerate(linhas_prev):
            out.append(f"\x1b[{i + 1};1H{l}\x1b[0m")
        rod = f" prévia · {pcols}×{plinhas} col · qualquer tecla para voltar"
        out.append(f"\x1b[{linhas};1H\x1b[2m\x1b[0m\x1b[K\x1b[{linhas};1H"
                   + estilizar(truncar(rod, cols), fg=PALETA["fraco"], tc=self.tc) + "\x1b[0m\x1b[K")
        self.tela.escrever("".join(out))
        while True:
            t = ler_tecla(timeout=0.3)
            if t[0] == "timeout":
                if tam_terminal() != (cols, linhas):
                    return self._mostrar_previa_tela_cheia()
                continue
            if t[0] == "ctrl-c":
                raise KeyboardInterrupt
            return

    def _mostrar_foto_terminal(self):
        frame = carregar_frame_rgb(self.midia.caminho, self.opcoes.fundo_rgb() or (0, 0, 0))
        op = self.opcoes
        chars = op.chars()
        cols_t, linhas_t = tam_terminal()
        max_cols = max(8, cols_t)
        max_rows = max(3, linhas_t - 1)
        h, w = frame.shape[:2]
        alvo_cols, _ = ajustar_largura(op.largura, w, h, op.proporcao, max_cols, max_rows)
        idx, cores = para_ascii(frame, op, chars, largura=alvo_cols, proporcao=op.proporcao)
        fundo = None if op.fundo == "transparente" else op.fundo_rgb()
        if op.cores == "mono" and not precisa_ansi(op):
            linhas = para_texto(idx, chars).split("\n")
        elif op.cores == "mono":
            linhas = linhas_ansi(idx, cores, chars, "mono", fundo_rgb=fundo, texto_rgb=op.texto_rgb())
        else:
            linhas = linhas_ansi(idx, cores, chars, "256" if op.cores == "256" else "original", fundo_rgb=fundo)
        out = ["\x1b[?25l\x1b[2J\x1b[H"]
        for i, l in enumerate(linhas):
            out.append(f"\x1b[{i + 1};1H{l}\x1b[0m")
        rod = " termascii · qualquer tecla para voltar ao menu"
        out.append(f"\x1b[{linhas_t};1H\x1b[2m\x1b[0m\x1b[K\x1b[{linhas_t};1H"
                   + estilizar(truncar(rod, cols_t), fg=PALETA["fraco"], tc=self.tc) + "\x1b[0m\x1b[K")
        self.tela.escrever("".join(out))
        while True:
            t = ler_tecla(timeout=0.3)
            if t[0] == "timeout":
                if tam_terminal() != (cols_t, linhas_t):
                    break
                continue
            if t[0] == "ctrl-c":
                raise KeyboardInterrupt
            break

    def _tocar_video(self):
        tocar_video_terminal(self.midia.caminho, self.opcoes, tela_alternativa=False,
                             largura=self.opcoes.largura, usar_teclas=True)

    def _desenhar_progresso(self, titulo, feitos, total, decorrido, saida, fps_medio=None):
        cols, linhas = tam_terminal()
        box_w = max(24, min(cols - 2, 72))
        if box_w > cols:
            box_w = max(8, cols)
        inner_w = box_w - 2
        barra_w = max(6, inner_w - 12)
        frac = min(1.0, max(0.0, feitos / total)) if (total and total > 0) else 0.0
        cheio = int(round(frac * barra_w))
        pct = f"{int(round(frac * 100)):3d}%"
        ln = Linha(self.tc)
        ln.txt(" ")
        ln.txt("█" * cheio, fg=PALETA["acento"])
        ln.txt("░" * (barra_w - cheio), fg=PALETA["borda"])
        ln.txt("  " + pct + " ", fg=PALETA["texto"], negrito=True)
        ln.preencher(inner_w)
        if total and total > 0:
            stats = f"quadro {feitos}/{total} · {formatar_tempo(decorrido)} decorrido"
        else:
            stats = f"quadro {feitos} · {formatar_tempo(decorrido)} decorrido"
        if fps_medio:
            stats += f" · {fps_medio:.1f} fps"
        if total and total > 0 and feitos > 0 and feitos < total:
            restante = decorrido * (total - feitos) / feitos
            stats += f" · faltam ~{formatar_tempo(restante)}"
        conteudo = [
            " " * inner_w,
            ln.render(),
            " " + estilizar(truncar(stats, inner_w - 2), fg=PALETA["fraco"], tc=self.tc),
            " " * inner_w,
            " " + estilizar(truncar("destino: " + truncar_inicio(saida, max(5, inner_w - 12)), inner_w - 2),
                            fg=PALETA["texto2"], tc=self.tc),
            " " + estilizar(truncar("pressione q para cancelar", inner_w - 2), fg=PALETA["fraco"], tc=self.tc),
        ]
        box_h = len(conteudo) + 2
        caixa = montar_caixa(titulo, conteudo, box_w, box_h, self.tc, PALETA["acento"], cor_titulo=PALETA["acento"])
        _render_overlay(self.tela, cols, max(linhas, box_h), caixa, box_w, box_h, self.tc)

    def _exportar_video_com_progresso(self, saida):
        titulo = "Gerando GIF…" if os.path.splitext(saida)[1].lower() == ".gif" else "Gerando vídeo…"
        estado = {"ultimo": 0.0}
        self._desenhar_progresso(titulo, 0, self.midia.total_frames, 0.0, saida)

        def progresso(feitos, total, decorrido):
            agora = time.time()
            if agora - estado["ultimo"] < 0.08 and not (total and feitos >= total):
                return
            estado["ultimo"] = agora
            fps_medio = feitos / decorrido if decorrido > 0.2 else None
            self._desenhar_progresso(titulo, feitos, total, decorrido, saida, fps_medio)

        def cancelar():
            if not sys.stdin.isatty():
                return False
            try:
                r, _, _ = select.select([sys.stdin.fileno()], [], [], 0)
            except (OSError, ValueError):
                return False
            if not r:
                return False
            try:
                t = ler_tecla(timeout=0)
            except Exception:
                return False
            return t[0] == "esc" or (t[0] == "char" and t[1] in ("q", "Q"))

        try:
            info = exportar_video(self.midia.caminho, saida, self.opcoes, progresso=progresso, cancelar=cancelar)
        except ExportacaoCancelada:
            mostrar_mensagem(self.tela, self.tc, "Cancelado",
                             "Exportação cancelada.\nNenhum arquivo foi salvo.", cor_titulo=PALETA["aviso"])
            return
        except KeyboardInterrupt:
            mostrar_mensagem(self.tela, self.tc, "Cancelado",
                             "Exportação interrompida.\nNenhum arquivo foi salvo.", cor_titulo=PALETA["aviso"])
            return
        linhas_msg = [
            f"Salvo em {info['saida']}",
            f"{info['largura']}×{info['altura']} px · {info['frames']} quadros · {formatar_tempo(info['duracao'])} a {info['fps']:.1f} fps",
        ]
        if info.get("velocidade", 1.0) != 1.0:
            extra = " (áudio ajustado junto)" if info["com_audio"] else ""
            linhas_msg.append(f"Velocidade: {formatar_velocidade(info['velocidade'])}{extra}.")
        if info["gif"]:
            linhas_msg.append("GIF animado (sem áudio).")
        elif info["com_audio"]:
            linhas_msg.append("Áudio original incluído.")
        elif info["ffmpeg"]:
            linhas_msg.append("O vídeo original não tem faixa de áudio.")
        else:
            linhas_msg.append("Gravado sem áudio (ffmpeg não encontrado — instale ffmpeg para manter o áudio).")
        mostrar_mensagem(self.tela, self.tc, "Vídeo pronto!", "\n".join(linhas_msg), cor_titulo=PALETA["ok"])

    def _executar(self):
        op = self.opcoes
        formato = self.formato
        try:
            if formato == "terminal":
                if self.midia.tipo == "foto":
                    self._mostrar_foto_terminal()
                else:
                    self._tocar_video()
                salvar_config(self._config_dict())
                return
            saida = os.path.abspath(os.path.expanduser(self.saida or self._caminho_auto(formato)))
            ext = os.path.splitext(saida)[1].lower()
            if not ext:
                saida += EXT_PADRAO[formato]
                ext = os.path.splitext(saida)[1].lower()
            pasta = os.path.dirname(saida)
            if not os.path.isdir(pasta):
                self._aviso("Erro", f"A pasta de destino não existe:\n{pasta}", cor=PALETA["erro"])
                return
            if self.midia.tipo == "video":
                if ext not in EXT_VIDEO_SAIDA:
                    saida += EXT_PADRAO.get(formato, ".mp4")
                    ext = os.path.splitext(saida)[1].lower()
                if ext == ".gif" and self.formato != "gif":
                    self.formato = "gif"
                    self._ajustar_cores_ao_formato()
                elif ext != ".gif" and self.formato == "gif":
                    self.formato = "video"
                    self._ajustar_cores_ao_formato()
                self.saida = saida
            if os.path.realpath(saida) == os.path.realpath(self.midia.caminho):
                self._aviso("Erro", "O arquivo de saída não pode ser o mesmo da entrada.\nEscolha outro nome em “Salvar como”.",
                            cor=PALETA["erro"])
                return
            if self.midia.tipo == "foto" and formato == "imagem":
                if op.fundo == "transparente" and ext not in (".png", ".webp", ".tif", ".tiff"):
                    self._aviso("Fundo transparente",
                                "Fundo transparente exige uma saída .png ou .webp.\nTroque a extensão em “Salvar como” ou o fundo.",
                                cor=PALETA["erro"])
                    return
            if os.path.exists(saida):
                if not confirmar(self.tela, self.tc, "Substituir arquivo?",
                                 f"O arquivo já existe:\n{saida}\n\nDeseja substituí-lo?",
                                 padrao_sim=False, cor_titulo=PALETA["aviso"]):
                    return
            if self.midia.tipo == "foto":
                msg = foto_para_saida(self.midia.caminho, saida, op)
                salvar_config(self._config_dict())
                titulo = {"imagem": "Imagem pronta!", "txt": "Texto salvo!", "html": "HTML gerado!"}.get(formato, "Pronto!")
                mostrar_mensagem(self.tela, self.tc, titulo, msg, cor_titulo=PALETA["ok"])
                return
            # vídeo
            self._exportar_video_com_progresso(saida)
            salvar_config(self._config_dict())
        except ErroTermascii as e:
            self._aviso("Erro", str(e), cor=PALETA["erro"])
        except KeyboardInterrupt:
            pass
        except Exception as e:
            self._aviso("Erro inesperado", f"{type(e).__name__}: {e}", cor=PALETA["erro"])

    # ----- configuração / loop principal -----
    def _config_dict(self):
        cfg = dict(self.cfg_original)
        cfg["versao"] = 1
        cfg["opcoes"] = {f.name: getattr(self.opcoes, f.name) for f in fields(Opcoes)}
        chave_fmt = "formato_foto" if self.midia.tipo == "foto" else "formato_video"
        cfg[chave_fmt] = self.formato
        return cfg

    def executar(self):
        self.sel_chave = "formato"
        self.scroll = 0
        precisa = True
        while True:
            if precisa:
                self._desenhar()
                self.ultimo_tam = tam_terminal()
                precisa = False
            tecla = ler_tecla(timeout=0.3)
            tipo, dado = tecla
            if tipo == "timeout":
                if tam_terminal() != self.ultimo_tam:
                    precisa = True
                continue
            if tipo == "ctrl-c":
                break
            if tipo == "up":
                self._mover(-1)
            elif tipo in ("down", "tab"):
                self._mover(1)
            elif tipo == "esc":
                break
            elif tipo in ("left", "right"):
                itens = self._itens()
                idx = self._idx_selecionado(itens)
                if 0 <= idx < len(itens):
                    self._alterar(itens[idx], -1 if tipo == "left" else 1)
            elif tipo == "enter":
                itens = self._itens()
                idx = self._idx_selecionado(itens)
                if 0 <= idx < len(itens):
                    r = self._ativar(itens[idx])
                    if r == "sair":
                        break
            elif tipo == "char" and dado == " ":
                itens = self._itens()
                idx = self._idx_selecionado(itens)
                if 0 <= idx < len(itens) and itens[idx].chave in ("inverter", "auto_contraste", "repetir"):
                    self._alterar(itens[idx], 1)
            precisa = True
        salvar_config(self._config_dict())


def rodar_menu(caminho_inicial=None, diretorio_inicial=None):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("O menu interativo precisa de um terminal. Use os argumentos da linha de comando (veja: termascii --help).",
              file=sys.stderr)
        return 2
    tc = suporta_truecolor()
    menu = None
    with TelaTerminal() as tela:
        try:
            caminho = None
            midia = None
            if caminho_inicial is not None:
                if os.path.isdir(os.path.expanduser(str(caminho_inicial))):
                    diretorio_inicial = os.path.abspath(os.path.expanduser(str(caminho_inicial)))
                else:
                    try:
                        midia = inspecionar_midia(caminho_inicial)
                        caminho = midia.caminho
                    except ErroTermascii as e:
                        mostrar_mensagem(tela, tc, "Erro", str(e), cor_titulo=PALETA["erro"])
            if caminho is None:
                pasta_inicial = diretorio_inicial or os.getcwd()
                while caminho is None:
                    sel = SeletorArquivos(tela, tc, pasta_inicial)
                    escolhido = sel.escolher()
                    if escolhido is None:
                        return 0
                    try:
                        midia = inspecionar_midia(escolhido)
                        caminho = midia.caminho
                    except ErroTermascii as e:
                        mostrar_mensagem(tela, tc, "Erro", str(e), cor_titulo=PALETA["erro"])
            cfg = carregar_config()
            menu = Menu(tela, tc, midia, cfg)
            menu.executar()
            return 0
        except KeyboardInterrupt:
            if menu is not None:
                try:
                    salvar_config(menu._config_dict())
                except Exception:
                    pass
            return 130


# ---------------------------------------------------------------------------
# Linha de comando
# ---------------------------------------------------------------------------
_OPCOES_DIRETAS = {
    "-o", "--saida", "-w", "--largura", "--color", "--cores", "--inverter", "--invert",
    "--charset", "--chars", "--curto", "--blocos", "--sem-contraste", "--dither",
    "--brilho", "--contraste", "--gamma", "--proporcao", "--fonte", "--fonte-arquivo",
    "--fundo", "--cor-texto", "--crf", "--loop", "--repetir", "--velocidade",
}

EPILOGO = """\
Exemplos:
  termascii                         abre o menu interativo com prévia ao vivo
  termascii foto.jpg                abre o menu já com a foto carregada
  termascii foto.jpg --color        mostra colorido no terminal (modo direto)
  termascii foto.jpg -o arte.png --color --blocos --dither bayer
  termascii foto.jpg -o arte.html --color --fundo "#101820"
  termascii foto.jpg -o arte.txt --curto -w 80
  termascii video.mp4 -o saida.mp4 --color -w 120   gera vídeo com áudio
  termascii video.mp4 -o saida.gif --blocos --dither bayer
  termascii video.mp4               toca no terminal (espaço pausa, -/+ velocidade, q sai)
  termascii video.mp4 --velocidade 2                toca em 2× no terminal
  termascii video.mp4 -o saida.mp4 --velocidade 0.5 gera em câmera lenta (0,25 a 4)

Sem opções além do arquivo, o menu interativo abre quando há um terminal.
Com qualquer opção (-o, -w, --color, …) o modo direto é usado.
"""


def _numero_inteiro(valor):
    try:
        return int(valor)
    except ValueError:
        raise argparse.ArgumentTypeError(f"“{valor}” não é um número inteiro.")


def _numero_decimal(valor):
    try:
        return float(valor.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"“{valor}” não é um número válido.")


_numero_inteiro.__name__ = "inteiro"
_numero_decimal.__name__ = "número"

_TRADUCOES_ARGPARSE = {
    "usage: ": "uso: ",
    "positional arguments": "argumentos",
    "options": "opções",
    "show this help message and exit": "mostra esta ajuda e sai",
    "show program's version number and exit": "mostra a versão e sai",
    "expected one argument": "esperava um valor",
    "expected at least one argument": "esperava pelo menos um valor",
    "expected at most one argument": "esperava no máximo um valor",
    "invalid %(type)s value: %(value)r": "valor inválido para %(type)s: %(value)r",
    "invalid choice: %(value)r (choose from %(choices)s)": "escolha inválida: %(value)r (opções: %(choices)s)",
    "argument %(argument_name)s: %(message)s": "argumento %(argument_name)s: %(message)s",
    "unrecognized arguments: %s": "argumentos não reconhecidos: %s",
    "%(prog)s: error: %(message)s\n": "%(prog)s: erro: %(message)s\n",
    "%(prog)s: warning: %(message)s\n": "%(prog)s: aviso: %(message)s\n",
    "the following arguments are required: %s": "os seguintes argumentos são obrigatórios: %s",
    "ambiguous option: %(option)s could match %(matches)s": "opção ambígua: %(option)s pode ser %(matches)s",
    "not allowed with argument %s": "não permitido com o argumento %s",
    "one of the arguments %s is required": "um destes argumentos é obrigatório: %s",
}


@contextmanager
def _argparse_em_portugues():
    original = getattr(argparse, "_", None)
    argparse._ = lambda s: _TRADUCOES_ARGPARSE.get(s, s)
    try:
        yield
    finally:
        if original is not None:
            argparse._ = original


def _construir_parser():
    p = argparse.ArgumentParser(
        prog="termascii",
        description="Converte fotos e vídeos em ASCII art — com menu interativo e prévia ao vivo.",
        epilog=EPILOGO,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=False,
    )
    p.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")
    p.add_argument("arquivo", nargs="?", help="foto ou vídeo de entrada; sem argumento abre o menu interativo")
    p.add_argument("-m", "--menu", action="store_true", help="abre o menu interativo (mesmo com outras opções)")
    p.add_argument("--sem-menu", action="store_true", help="não abre o menu; usa as opções/padrões direto")
    p.add_argument("-V", "--version", action="version", version=f"termascii {VERSAO}",
                   help="mostra a versão e sai")
    p.add_argument("-o", "--saida", help="arquivo de saída: .txt, .html, imagem (.png .jpg .webp …) ou vídeo (.mp4 .mkv .webm .mov .gif)")
    p.add_argument("-w", "--largura", type=_numero_inteiro, metavar="N",
                   help="colunas de caracteres (padrão: 100; no terminal ajusta à tela)")
    p.add_argument("--color", dest="cores", action="store_const", const="original",
                   help="usa as cores originais (igual a --cores original)")
    p.add_argument("--cores", dest="cores", choices=["mono", "original", "256"],
                   help="modo de cor: mono, original (24 bits) ou 256 (xterm)")
    p.add_argument("--inverter", "--invert", dest="inverter", action="store_true",
                   help="inverte o mapa de brilho (use com fundo branco)")
    p.add_argument("--charset", choices=["detalhado", "curto", "blocos", "personalizado"],
                   help="conjunto de caracteres (padrão: detalhado)")
    p.add_argument("--chars", metavar="TEXTO", help="conjunto personalizado, do mais escuro ao mais claro")
    p.add_argument("--curto", dest="charset", action="store_const", const="curto", help="atalho para --charset curto")
    p.add_argument("--blocos", dest="charset", action="store_const", const="blocos", help="atalho para --charset blocos")
    p.add_argument("--sem-contraste", action="store_true", help="desliga o esticamento automático de níveis")
    p.add_argument("--dither", choices=DITHERS, default="nenhum", help="dithering: nenhum (padrão), bayer ou floyd")
    p.add_argument("--brilho", type=_numero_inteiro, default=0, metavar="N", help="brilho de -100 a 100 (padrão: 0)")
    p.add_argument("--contraste", type=_numero_decimal, default=1.0, metavar="N", help="contraste de 0.5 a 2.5 (padrão: 1.0)")
    p.add_argument("--gamma", type=_numero_decimal, default=1.0, metavar="N", help="gama de 0.3 a 3.0 (padrão: 1.0)")
    p.add_argument("--proporcao", type=_numero_decimal, default=0.5, metavar="N",
                   help="proporção largura/altura da célula no terminal (padrão: 0.5)")
    p.add_argument("--fonte", type=_numero_inteiro, default=14, metavar="PX",
                   help="tamanho da fonte em pixels para imagem/vídeo (padrão: 14)")
    p.add_argument("--fonte-arquivo", metavar="CAMINHO",
                   help="arquivo .ttf/.otf monoespaçado para renderização em imagem/vídeo")
    p.add_argument("--fundo", metavar="COR",
                   help="cor de fundo: preto, branco, transparente (PNG/WebP) ou #rrggbb (padrão: preto)")
    p.add_argument("--cor-texto", metavar="COR",
                   help="cor do texto no modo mono: automatica, branco, preto, verde, … ou #rrggbb")
    p.add_argument("--crf", type=_numero_inteiro, default=18, metavar="N",
                   help="qualidade do vídeo H.264/VP9, 0-51 (padrão: 18, menor = melhor)")
    p.add_argument("--velocidade", type=_numero_decimal, default=1.0, metavar="N",
                   help="velocidade do vídeo: 0.25 a 4.0 (padrão: 1.0; 2 = duas vezes mais rápido)")
    p.add_argument("--loop", "--repetir", dest="repetir", action="store_true",
                   help="repete o vídeo no terminal")
    return p


def _tem_opcao_direta(argv):
    for a in argv:
        if a == "--":
            break
        nome = a.split("=", 1)[0]
        if nome in _OPCOES_DIRETAS:
            return True
        if nome.startswith("-") and not nome.startswith("--") and len(nome) > 2:
            if nome[:2] in ("-o", "-w"):
                return True
    return False


def _opcoes_de_args(args, parser):
    op = Opcoes()
    if args.largura is not None:
        if not (8 <= args.largura <= 400):
            parser.error("--largura deve estar entre 8 e 400.")
        op.largura = args.largura
    if args.chars is not None:
        if args.chars == "":
            parser.error("--chars não pode ser vazio.")
        op.charset = "personalizado"
        op.chars_personalizado = args.chars[:200]
    elif args.charset is not None:
        if args.charset == "personalizado":
            parser.error("--charset personalizado exige --chars TEXTO.")
        op.charset = args.charset
    if args.cores:
        op.cores = args.cores
    op.inverter = bool(args.inverter)
    op.auto_contraste = not args.sem_contraste
    op.dither = args.dither
    if not (-100 <= args.brilho <= 100):
        parser.error("--brilho deve estar entre -100 e 100.")
    op.brilho = args.brilho
    if not (0.5 <= args.contraste <= 2.5):
        parser.error("--contraste deve estar entre 0.5 e 2.5.")
    op.contraste = args.contraste
    if not (0.3 <= args.gamma <= 3.0):
        parser.error("--gamma deve estar entre 0.3 e 3.0.")
    op.gamma = args.gamma
    if not (0.2 <= args.proporcao <= 1.5):
        parser.error("--proporcao deve estar entre 0.2 e 1.5.")
    op.proporcao = args.proporcao
    if args.fonte is not None:
        if not (6 <= args.fonte <= 72):
            parser.error("--fonte deve estar entre 6 e 72.")
        op.fonte = args.fonte
    if args.fonte_arquivo:
        fa = os.path.abspath(os.path.expanduser(args.fonte_arquivo))
        if not os.path.isfile(fa):
            parser.error(f"fonte não encontrada: {args.fonte_arquivo}")
        op.fonte_arquivo = fa
    if args.fundo:
        s = args.fundo.strip().lower()
        if s in ("transparente", "transparent", "none"):
            op.fundo = "transparente"
        else:
            rgb = cor_hex_para_rgb(s)
            if rgb is None:
                parser.error(f"--fundo inválido: {args.fundo!r} (use preto, branco, transparente ou #rrggbb)")
            op.fundo = rgb_para_hex(rgb)
    if args.cor_texto:
        s = args.cor_texto.strip().lower()
        if s in ("automatica", "automática", "auto"):
            op.cor_texto = "automatica"
        else:
            rgb = cor_hex_para_rgb(s)
            if rgb is None:
                parser.error(f"--cor-texto inválido: {args.cor_texto!r}")
            op.cor_texto = rgb_para_hex(rgb)
    if not (0 <= args.crf <= 51):
        parser.error("--crf deve estar entre 0 e 51.")
    op.crf = args.crf
    if not (VELOCIDADE_MIN <= args.velocidade <= VELOCIDADE_MAX):
        parser.error(f"--velocidade deve estar entre {VELOCIDADE_MIN:g} e {VELOCIDADE_MAX:g}.")
    op.velocidade = normalizar_velocidade(args.velocidade)
    op.repetir = bool(args.repetir)
    return op


def executar_direto(args, op):
    midia = inspecionar_midia(args.arquivo)
    if not args.saida:
        if midia.tipo == "foto":
            exibir_foto_cli(midia.caminho, op, largura=args.largura)
        else:
            if not sys.stdout.isatty():
                raise ErroTermascii(
                    "Para tocar vídeo no terminal é preciso um terminal interativo.\n"
                    "Use -o ARQUIVO para gerar um vídeo ou GIF."
                )
            tocar_video_terminal(midia.caminho, op, tela_alternativa=True, largura=args.largura)
        return 0
    saida = os.path.abspath(os.path.expanduser(args.saida))
    if midia.tipo == "foto":
        print(foto_para_saida(midia.caminho, saida, op))
        return 0
    estado = {"ultimo": 0.0}

    def progresso(feitos, total, decorrido):
        if not sys.stderr.isatty():
            return
        agora = time.time()
        if agora - estado["ultimo"] < 0.08 and not (total and feitos >= total):
            return
        estado["ultimo"] = agora
        if total and total > 0:
            sys.stderr.write(f"\rquadro {feitos}/{total} ({feitos * 100 // total}%)")
        else:
            sys.stderr.write(f"\rquadro {feitos}")
        sys.stderr.flush()

    try:
        info = exportar_video(midia.caminho, saida, op, progresso=progresso)
    finally:
        if sys.stderr.isatty():
            sys.stderr.write("\r\x1b[K")
            sys.stderr.flush()
    print(f"Salvo em {info['saida']} ({info['largura']}×{info['altura']} px, {info['frames']} quadros)")
    if info.get("velocidade", 1.0) != 1.0:
        print(f"Velocidade: {formatar_velocidade(info['velocidade'])}.")
    if info["gif"]:
        print("GIF animado (sem áudio).")
    elif info["com_audio"]:
        print("Áudio original incluído.")
    elif info["ffmpeg"]:
        print("O vídeo original não tem faixa de áudio.")
    else:
        print("Gravado sem áudio (ffmpeg não encontrado).")
    return 0


def _main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _construir_parser()
    args = parser.parse_args(argv)
    if args.menu and args.sem_menu:
        parser.error("--menu e --sem-menu não podem ser usados juntos.")

    eh_terminal = sys.stdin.isatty() and sys.stdout.isatty()
    modo_menu = False
    caminho_menu = None
    dir_menu = None
    if args.menu:
        modo_menu = True
        caminho_menu = args.arquivo
    elif args.sem_menu:
        modo_menu = False
    elif args.arquivo is None:
        modo_menu = True
    elif os.path.isdir(os.path.expanduser(args.arquivo)):
        modo_menu = True
        dir_menu = args.arquivo
    elif _tem_opcao_direta(argv):
        modo_menu = False
    elif eh_terminal:
        modo_menu = True
        caminho_menu = args.arquivo
    else:
        modo_menu = False

    if modo_menu:
        try:
            return rodar_menu(caminho_inicial=caminho_menu, diretorio_inicial=dir_menu)
        except BrokenPipeError:
            return 0
    if args.sem_menu and args.arquivo is None:
        parser.error("--sem-menu exige um arquivo de entrada.")
    if args.arquivo is None:
        parser.error("informe um arquivo de entrada (ou rode sem argumentos para abrir o menu).")
    op = _opcoes_de_args(args, parser)
    try:
        codigo = executar_direto(args, op)
        try:
            sys.stdout.flush()
        except BrokenPipeError:
            raise
        return codigo
    except ErroTermascii as e:
        print(f"termascii: erro: {e}", file=sys.stderr)
        return 1
    except ExportacaoCancelada:
        print("Exportação cancelada.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
            try:
                sys.stdout.flush()
            except Exception:
                pass
        except Exception:
            pass
        return 0
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130


def main(argv=None):
    with _argparse_em_portugues():
        return _main(argv)


if __name__ == "__main__":
    sys.exit(main())
