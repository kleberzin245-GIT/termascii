# Changelog

Todas as mudanças relevantes do **termascii** são registradas neste arquivo.
O projeto segue o [versionamento semântico](https://semver.org/lang/pt-BR/) e o
formato inspirado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [1.2.2] — 2026-12-20

### Alterado

- O alien do Space Invaders no logotipo agora é todo **verde neon** (`#39ff14`);
  o wordmark **TERMASCII** mantém o degradê verde → branco → roxo.

## [1.2.1] — 2026-12-20

### Adicionado

- Tema neon com **verde** (`#39ff14`) e **roxo** (`#b026ff`) como cores
  principais e **branco** para todo o restante, aplicado ao menu, seletor de
  arquivos, diálogos, edição de texto, progresso e reprodução.
- Logotipo em pixel art com degradê verde → branco → roxo no wordmark.

### Corrigido

- Textos brancos comuns deixaram de herdar o atributo *dim* (esmaecido) do
  terminal; apenas dicas e textos secundários usam branco esmaecido.

## [1.2.0] — 2026-12-20

### Adicionado

- Cabeçalho de marca com logotipo em pixel art (alien do Space Invaders em
  meios blocos + wordmark **TERMASCII** em fonte 5×7) no menu e no seletor de
  arquivos.
- Barra de informações com o arquivo atual à esquerda e assinatura/versão à
  direita.
- Rodapé com teclas de atalho destacadas e adaptação a terminais estreitos.
- Cabeçalho compacto para terminais menores que 67 colunas ou 18 linhas.

## [1.1.0] — 2026-12-20

### Adicionado

- Controle de velocidade de vídeo de **0,25× a 4×** (`--velocidade`, item
  **Velocidade** no menu e teclas `-`/`+`/`0` durante a reprodução).
- Exportação de vídeo e áudio acelerados ou desacelerados juntos (filtro
  `atempo` do ffmpeg; fps ajustado em GIF e no fallback OpenCV).
- Repetição de vídeo com `--loop`/`--repetir` e opção **Repetir vídeo** no menu.

## [1.0.0] — 2026-12-20

### Adicionado

- Versão inicial baseada no `ascii.py`: fotos e vídeos em ASCII art com
  conjuntos de caracteres, cores (mono, 24 bits e 256), dithering, ajustes de
  brilho/contraste/gama e fundo configurável.
- Menu interativo com prévia ao vivo, seletor de arquivos e diálogos em
  português.
- Exportação para imagens (PNG, JPEG, WebP, BMP, TIFF), texto, HTML, vídeo
  (MP4, MOV, MKV, WebM) com áudio original e GIF animado.
- Reprodução no terminal com pausa, aceleração/desaceleração, repetição e
  detecção de truecolor.
- Preferências salvas em `~/.config/termascii/config.json`.

[1.2.2]: #122--2026-12-20
[1.2.1]: #121--2026-12-20
[1.2.0]: #120--2026-12-20
[1.1.0]: #110--2026-12-20
[1.0.0]: #100--2026-12-20
