#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes automatizados do termascii.

Execute na raiz do repositório:

    python3 -m unittest discover -s tests -v

Os testes não tocam na configuração real (~/.config): usam diretórios
temporários e imagens/vídeos sintéticos.
"""
from __future__ import annotations

import json
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import fields
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "termascii.py"
sys.path.insert(0, str(RAIZ))

import termascii as t  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ANSI_FG_TC = re.compile(r"38;2;(\d+);(\d+);(\d+)m")
ANSI_BG_TC = re.compile(r"48;2;(\d+);(\d+);(\d+)m")


def criar_imagem_teste(caminho, largura=96, altura=64):
    """Gera um PNG RGB com degradê e formas para os testes de renderização."""
    x = np.linspace(0, 255, largura, dtype=np.float32)
    y = np.linspace(0, 255, altura, dtype=np.float32)
    gx, gy = np.meshgrid(x, y)
    arr = np.zeros((altura, largura, 3), dtype=np.uint8)
    arr[:, :, 0] = gx.astype(np.uint8)
    arr[:, :, 1] = gy.astype(np.uint8)
    arr[:, :, 2] = ((gx + gy) / 2).astype(np.uint8)
    arr[altura // 4: 3 * altura // 4, largura // 4: 3 * largura // 4] = (255, 255, 255)
    Image.fromarray(arr, "RGB").save(caminho)


def criar_video_teste(caminho, quadros=6, fps=10.0, largura=64, altura=48):
    """Gera um MP4 pequeno (sem áudio) com OpenCV."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(caminho), fourcc, fps, (largura, altura))
    for i in range(quadros):
        frame = np.zeros((altura, largura, 3), dtype=np.uint8)
        frame[:, :, 1] = int(255 * i / max(1, quadros - 1))
        frame[8:altura - 8, 8:largura - 8, 2] = 180
        vw.write(frame)
    vw.release()


class TelaFalsa:
    """Coleta o último payload escrito por desenhar_tela."""

    def __init__(self):
        self.ultimo = ""

    def escrever(self, texto):
        self.ultimo = texto


def capturar_linhas(draw_fn, cols, linhas):
    tam_original = t.tam_terminal
    t.tam_terminal = lambda: (cols, linhas)
    try:
        tela = TelaFalsa()
        draw_fn(tela)
        partes = re.split(r"\x1b\[\d+;1H", tela.ultimo)[1:]
    finally:
        t.tam_terminal = tam_original
    out = []
    for p in partes:
        if p.endswith("\x1b[0m\x1b[J"):
            p = p[:-7]
        elif p.endswith("\x1b[0m"):
            p = p[:-4]
        out.append(p)
    return out


def pertence_ao_gradiente(cor):
    verde = t._VERDE_NEON
    roxo = t._ROXO_NEON
    branco = t._BRANCO
    if cor in (verde, roxo, branco):
        return True
    paradas = [verde, verde, branco, roxo, roxo]
    for a, b in zip(paradas, paradas[1:]):
        if a == b:
            continue
        ok = True
        for i in range(3):
            if a[i] == b[i]:
                if cor[i] != a[i]:
                    ok = False
                    break
            else:
                f = (cor[i] - a[i]) / (b[i] - a[i])
                if not (-0.02 <= f <= 1.02):
                    ok = False
                    break
        if ok:
            for f in np.linspace(0.0, 1.0, 101):
                mist = tuple(round(x + (y - x) * f) for x, y in zip(a, b))
                if all(abs(mist[j] - cor[j]) <= 2 for j in range(3)):
                    return True
    return False


# ---------------------------------------------------------------------------
# Marca, tema e componentes visuais
# ---------------------------------------------------------------------------
class TestMarcaEEstilo(unittest.TestCase):
    def test_versao_e_formato(self):
        self.assertRegex(t.VERSAO, r"^\d+\.\d+\.\d+$")
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, str(SCRIPT), "--version"],
                               capture_output=True, text=True, env=env_cli(tmp))
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout.strip(), f"termascii {t.VERSAO}")

    def test_logo_quatro_linhas_com_63_colunas(self):
        for tc in (True, False):
            linhas = t._linhas_logo(tc)
            self.assertEqual(len(linhas), 4)
            self.assertTrue(all(t.largura_visivel(l) == 63 for l in linhas))
            plano = "\n".join(ANSI_RE.sub("", l) for l in linhas)
            self.assertNotIn("\x1b", plano)
            self.assertIn("▀▄   ▄▀", plano)
            self.assertIn("█▀███████▀█", plano)

    def test_alien_todo_verde_e_wordmark_com_gradiente(self):
        linhas = t._linhas_logo(True)
        for l in linhas:
            self.assertTrue(l.startswith("\x1b[1m\x1b[38;2;57;255;20m"))
        cores = []
        for l in linhas:
            cores += [tuple(map(int, m)) for m in ANSI_FG_TC.findall(l)]
        self.assertTrue(all(pertence_ao_gradiente(c) for c in cores))
        # O wordmark tem tons claros (perto do branco) e roxos no final.
        self.assertTrue(any(min(c) >= 230 for c in cores))
        self.assertTrue(any(c[0] >= 150 and c[2] >= 240 and c[1] <= 60 for c in cores))

    def test_paleta_verde_roxo_branco(self):
        verde, roxo, branco = t._VERDE_NEON, t._ROXO_NEON, t._BRANCO
        p = t.PALETA
        for chave in ("acento", "ok", "valor"):
            self.assertEqual(p[chave], verde)
        for chave in ("acento2", "aviso", "borda", "titulo_bg"):
            self.assertEqual(p[chave], roxo)
        for chave in ("erro", "texto", "texto2", "fraco", "titulo_fg"):
            self.assertEqual(tuple(p[chave]), branco)
        self.assertEqual(tuple(p["fraco"]), branco)

    def test_estilizar_fraco_usa_dim_so_quando_marcado(self):
        fraco = t.estilizar("oi", fg=t.PALETA["fraco"], tc=True)
        self.assertTrue(fraco.startswith("\x1b[2m\x1b[38;2;255;255;255m"))
        normal = t.estilizar("oi", fg=t.PALETA["texto"], tc=True)
        self.assertNotIn("\x1b[2m", normal)
        self.assertIn("38;2;255;255;255m", normal)
        verde = t.estilizar("oi", fg=t.PALETA["valor"], tc=True)
        self.assertIn("38;2;57;255;20m", verde)
        self.assertNotIn("\x1b[2m", verde)
        fraco256 = t.estilizar("oi", fg=t.PALETA["fraco"], tc=False)
        self.assertIn("\x1b[2m", fraco256)
        self.assertIn("38;5;", fraco256)

    def test_barra_info_largura_exata(self):
        for w in (44, 60, 67, 68, 80, 100, 120):
            linha = ANSI_RE.sub("", t.montar_barra_info(
                w, "x" * 300, t._TAGLINE_MARCA, True, (f"v{t.VERSAO}",)))
            self.assertEqual(len(linha), w)
            self.assertIn(f"v{t.VERSAO}", linha)

    def test_atalhos_preservam_esc_sair(self):
        menu = [("↑↓", "navegar"), ("←→", "alterar"),
                ("Enter", "editar/confirmar"), ("Esc", "sair")]
        menu_alt = [("↑↓", "navegar"), ("←→", "alterar"),
                    ("Enter", "editar"), ("Esc", "sair")]
        picker = [("↑↓", "navegar"), ("Enter", "abrir/escolher"),
                  ("Backspace", "subir"), ("p", "digitar caminho"), ("Esc", "sair")]
        picker_alt = [("↑↓", "navegar"), ("Enter", "abrir/escolher"),
                      ("p", "digitar caminho"), ("Esc", "sair")]
        for w in (44, 48, 50, 60, 72, 80, 120):
            for atalhos, alt in ((menu, menu_alt), (picker, picker_alt)):
                linha = ANSI_RE.sub("", t.linha_atalhos(w, atalhos, True, alternativos=alt))
                self.assertEqual(len(linha), w)
                self.assertTrue(linha.startswith(" "))
                self.assertTrue(linha.rstrip().endswith("sair"))

    def test_banner_cabe_limites(self):
        self.assertFalse(t.banner_cabe(66, 18))
        self.assertTrue(t.banner_cabe(67, 18))
        self.assertFalse(t.banner_cabe(200, 17))
        self.assertTrue(t.banner_cabe(67, 40))


# ---------------------------------------------------------------------------
# Configuração e utilidades
# ---------------------------------------------------------------------------
class TestConfiguracao(unittest.TestCase):
    def test_roundtrip_de_opcoes(self):
        op = t.Opcoes(charset="blocos", dither="floyd", largura=40, cores="original",
                      fundo="#102030", brilho=10, contraste=1.1, gamma=1.2,
                      inverter=True, velocidade=1.75)
        d = {f.name: getattr(op, f.name) for f in fields(t.Opcoes)}
        op2 = t.opcoes_de_dict(d)
        for f in fields(t.Opcoes):
            self.assertEqual(getattr(op, f.name), getattr(op2, f.name), f.name)

    def test_config_invalida_e_saneada(self):
        op = t.opcoes_de_dict({
            "largura": "abc", "cores": "neon", "dither": 42, "brilho": True,
            "fundo": "#zzz", "crf": -10, "fonte": 999, "velocidade": 99,
            "repetir": "sim",
        })
        self.assertEqual(op.largura, 100)
        self.assertEqual(op.cores, "mono")
        self.assertEqual(op.dither, "nenhum")
        self.assertEqual(op.brilho, 0)
        self.assertEqual(op.fundo, "#000000")
        self.assertEqual(op.crf, 0)
        self.assertEqual(op.fonte, 72)
        self.assertEqual(op.velocidade, 4.0)
        self.assertFalse(op.repetir)

    def test_config_antiga_sem_velocidade(self):
        self.assertEqual(t.opcoes_de_dict({"largura": 80}).velocidade, 1.0)
        self.assertEqual(t.normalizar_velocidade(0.1), 0.25)
        self.assertEqual(t.normalizar_velocidade(9), 4.0)
        self.assertEqual(t.normalizar_velocidade("x"), 1.0)

    def test_salvar_e_carregar_config(self):
        antigo = os.environ.get("XDG_CONFIG_HOME")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertEqual(t.carregar_config(), {})
                t.salvar_config({"opcoes": {"largura": 77}, "formato_foto": "txt"})
                self.assertEqual(t.carregar_config()["opcoes"]["largura"], 77)
                self.assertTrue((Path(tmp) / "termascii" / "config.json").exists())
            finally:
                if antigo is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = antigo


# ---------------------------------------------------------------------------
# Organização do repositório
# ---------------------------------------------------------------------------
class TestRepositorio(unittest.TestCase):
    def test_readme_e_changelog_em_dia(self):
        readme = (RAIZ / "README.md").read_text(encoding="utf-8")
        changelog = (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(t.VERSAO, readme)
        self.assertIn(f"## [{t.VERSAO}]", changelog)
        self.assertEqual(len(re.findall(r"^```", readme, flags=re.M)) % 2, 0)
        self.assertNotIn("/home/kaleb", readme)

    def test_imagens_do_readme_existem_e_sao_usadas(self):
        readme = (RAIZ / "README.md").read_text(encoding="utf-8")
        referenciadas = set(re.findall(r'(?:src="|!\[[^\]]*\]\()((?:assets|docs)/[^")]+)', readme))
        self.assertTrue(referenciadas)
        for rel in referenciadas:
            self.assertTrue((RAIZ / rel).is_file(), rel)
        for arq in (RAIZ / "assets").glob("*.png"):
            self.assertIn(f"assets/{arq.name}", referenciadas, arq.name)


# ---------------------------------------------------------------------------
# Renderização e linha de comando
# ---------------------------------------------------------------------------
def env_cli(tmp):
    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = str(tmp)
    env.pop("COLORTERM", None)
    return env


class TestMidiaECLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="termascii_testes_")
        cls.dir = Path(cls.tmp.name)
        cls.img = cls.dir / "foto.png"
        cls.vid = cls.dir / "video.mp4"
        criar_imagem_teste(cls.img)
        criar_video_teste(cls.vid)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rodar(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            capture_output=True, text=True, env=env_cli(self.dir),
            cwd=str(cwd or self.dir), timeout=90,
        )

    def test_inspecionar_midia(self):
        foto = t.inspecionar_midia(str(self.img))
        self.assertEqual(foto.tipo, "foto")
        self.assertIn("96×64", foto.resumo())
        video = t.inspecionar_midia(str(self.vid))
        self.assertEqual(video.tipo, "video")
        self.assertEqual(t.tipo_midia("x.gif"), "video")
        self.assertEqual(t.tipo_midia("x.xyz"), None)

    def test_help_em_portugues(self):
        r = self.rodar("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("uso: termascii", r.stdout)
        self.assertIn("--velocidade", r.stdout)
        self.assertNotIn("usage:", r.stdout)

    def test_foto_para_txt(self):
        saida = self.dir / "saida.txt"
        r = self.rodar(self.img, "-o", saida, "--curto", "-w", "30")
        self.assertEqual(r.returncode, 0, r.stderr)
        linhas = saida.read_text(encoding="utf-8").splitlines()
        self.assertTrue(linhas)
        self.assertTrue(all(len(l) == 30 for l in linhas[:3]))
        self.assertTrue(any(ch in "".join(linhas) for ch in "#@%*+="))

    def test_foto_para_png_e_transparente(self):
        saida = self.dir / "saida.png"
        r = self.rodar(self.img, "-o", saida, "-w", "20", "--fonte", "10")
        self.assertEqual(r.returncode, 0, r.stderr)
        with Image.open(saida) as im:
            self.assertEqual(im.mode, "RGB")
            self.assertGreater(im.size[0], 50)
            self.assertGreater(im.size[1], 30)
        alfa = self.dir / "saida_transp.png"
        r = self.rodar(self.img, "-o", alfa, "-w", "20", "--fonte", "10",
                       "--fundo", "transparente")
        self.assertEqual(r.returncode, 0, r.stderr)
        with Image.open(alfa) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertIn(0, im.getchannel("A").getextrema())

    def test_foto_para_html(self):
        saida = self.dir / "saida.html"
        r = self.rodar(self.img, "-o", saida, "--color", "-w", "20")
        self.assertEqual(r.returncode, 0, r.stderr)
        html = saida.read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("<pre", html)
        self.assertIn("termascii", html)

    def test_erros_de_cli(self):
        r = self.rodar(self.img, "-o", self.img)
        self.assertEqual(r.returncode, 1)
        self.assertIn("mesmo", r.stderr)
        for valor in ("0.2", "4.5", "abc", "nan"):
            r = self.rodar(self.vid, "--velocidade", valor)
            self.assertEqual(r.returncode, 2, valor)
            self.assertIn("--velocidade", r.stderr)
        r = subprocess.run([sys.executable, str(SCRIPT)], input="",
                           capture_output=True, text=True, env=env_cli(self.dir))
        self.assertEqual(r.returncode, 2)
        self.assertIn("precisa de um terminal", r.stderr)

    def test_exportar_video_com_velocidade(self):
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not (ffmpeg and ffprobe):
            self.skipTest("ffmpeg/ffprobe indisponíveis")
        for vel, minimo, maximo in ((1, 0.4, 0.9), (2, 0.15, 0.5)):
            saida = self.dir / f"video_{vel}x.mp4"
            r = self.rodar(self.vid, "-o", saida, "--color", "-w", "20",
                           "--fonte", "8", "--velocidade", str(vel))
            self.assertEqual(r.returncode, 0, r.stderr)
            if vel != 1:
                self.assertIn(f"Velocidade: {vel}×", r.stdout)
            self.assertTrue(saida.exists() and saida.stat().st_size > 500)
            info = json.loads(subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "json", str(saida)],
                capture_output=True, text=True).stdout)
            dur = float(info["format"]["duration"])
            self.assertGreaterEqual(dur, minimo, f"{vel}x: {dur:.2f}s")
            self.assertLessEqual(dur, maximo, f"{vel}x: {dur:.2f}s")


# ---------------------------------------------------------------------------
# Layout do menu e do seletor (terminal simulado)
# ---------------------------------------------------------------------------
class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="termascii_layout_")
        cls.foto = Path(cls.tmp.name) / "foto.png"
        cls.video = Path(cls.tmp.name) / "video.mp4"
        criar_imagem_teste(cls.foto)
        criar_video_teste(cls.video, quadros=3)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_menu_responsivo(self):
        tamanhos = [(44, 12), (60, 17), (67, 18), (80, 24), (100, 24), (120, 32)]
        for tc in (True, False):
            for caminho in (self.foto, self.video):
                midia = t.inspecionar_midia(str(caminho))
                formatos = ["terminal"] if midia.tipo == "foto" else ["terminal", "video", "gif"]
                for cols, linhas in tamanhos:
                    for fmt in formatos:
                        cfg = {"opcoes": {"cores": "mono"}, "formato_foto": "terminal",
                               "formato_video": fmt}
                        m = t.Menu(TelaFalsa(), tc, midia, cfg)
                        rows = capturar_linhas(
                            lambda tela, m=m: (setattr(m, "tela", tela), m._desenhar()),
                            cols, linhas)
                        tag = f"{midia.nome} tc={tc} {cols}x{linhas} {fmt}"
                        self.assertEqual(len(rows), linhas, tag)
                        self.assertTrue(all(t.largura_visivel(r) == cols for r in rows), tag)
                        plano = "\n".join(ANSI_RE.sub("", r) for r in rows)
                        self.assertNotIn("\x1b", plano, tag)
                        self.assertEqual("▀▄   ▄▀" in plano, t.banner_cabe(cols, linhas), tag)
                        self.assertIn("navegar", plano, tag)
                        self.assertIn("Esc sair", plano, tag)
                        self.assertIn(" » ", plano, tag)

    def test_seletor_responsivo(self):
        for cols, linhas in [(44, 12), (60, 17), (67, 18), (80, 24), (102, 32)]:
            sel = t.SeletorArquivos(TelaFalsa(), True, str(self.foto.parent))
            rows = capturar_linhas(
                lambda tela, sel=sel: (setattr(sel, "tela", tela), sel._desenhar()),
                cols, linhas)
            plano = "\n".join(ANSI_RE.sub("", r) for r in rows)
            self.assertEqual(len(rows), linhas, f"{cols}x{linhas}")
            self.assertTrue(all(t.largura_visivel(r) == cols for r in rows), f"{cols}x{linhas}")
            self.assertEqual("▀▄   ▄▀" in plano, t.banner_cabe(cols, linhas), f"{cols}x{linhas}")
            self.assertIn("navegar", plano)
            self.assertIn("Esc sair", plano)

    def test_cores_do_menu_e_do_seletor(self):
        midia = t.inspecionar_midia(str(self.foto))
        m = t.Menu(TelaFalsa(), True, midia,
                   {"opcoes": {"cores": "mono"}, "formato_foto": "txt"})
        linhas = capturar_linhas(
            lambda tela: (setattr(m, "tela", tela), m._desenhar()), 100, 24)
        sel = t.SeletorArquivos(TelaFalsa(), True, str(self.foto.parent))
        linhas_sel = capturar_linhas(
            lambda tela: (setattr(sel, "tela", tela), sel._desenhar()), 100, 24)
        for rows in (linhas, linhas_sel):
            payload = "".join(rows)
            fgs = {tuple(map(int, x)) for x in ANSI_FG_TC.findall(payload)}
            self.assertTrue(fgs)
            self.assertTrue(all(pertence_ao_gradiente(c) for c in fgs), fgs)
            self.assertIn(t._VERDE_NEON, fgs)
            self.assertIn(t._ROXO_NEON, fgs)


# ---------------------------------------------------------------------------
# Teste interativo real (PTY)
# ---------------------------------------------------------------------------
@unittest.skipUnless(hasattr(os, "openpty"), "requer PTY (POSIX)")
class TestInterativoPTY(unittest.TestCase):
    def _ler_ate(self, master, proc, agulha, timeout=10.0):
        buf = b""
        fim = time.monotonic() + timeout
        alvo = agulha.encode("utf-8")
        while time.monotonic() < fim:
            r, _, _ = select.select([master], [], [], 0.1)
            if r:
                try:
                    dados = os.read(master, 65536)
                except OSError:
                    break
                if not dados:
                    break
                buf += dados
                if alvo in ANSI_RE.sub("", buf.decode("utf-8", "replace")).encode("utf-8"):
                    return buf
            elif proc.poll() is not None:
                break
        return buf

    def test_menu_abre_com_banner_e_sai_com_esc(self):
        import fcntl
        import termios

        with tempfile.TemporaryDirectory(prefix="termascii_pty_") as tmp:
            img = Path(tmp) / "foto.png"
            criar_imagem_teste(img)
            master, slave = os.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 28, 100, 0, 0))
            env = dict(os.environ)
            env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor",
                        "XDG_CONFIG_HOME": tmp})

            def preparar_filho():
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

            proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), str(img)],
                stdin=slave, stdout=slave, stderr=slave, env=env,
                cwd=str(RAIZ), preexec_fn=preparar_filho, close_fds=True,
            )
            os.close(slave)
            try:
                buf = self._ler_ate(master, proc, "Prévia ao vivo")
                plano = ANSI_RE.sub("", buf.decode("utf-8", "replace"))
                self.assertIn("Prévia ao vivo", plano)
                self.assertIn("▀▄   ▄▀", plano)
                self.assertIn(f"v{t.VERSAO}", plano)
                os.write(master, b"\x1b")
                fim = time.monotonic() + 5.0
                while time.monotonic() < fim and proc.poll() is None:
                    r, _, _ = select.select([master], [], [], 0.05)
                    if r:
                        try:
                            os.read(master, 65536)
                        except OSError:
                            break
                self.assertEqual(proc.wait(timeout=2), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)
                try:
                    os.close(master)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
