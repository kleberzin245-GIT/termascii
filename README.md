<p align="center">
  <img src="assets/logo.png" alt="termascii — ASCII art para fotos e vídeos" width="720">
</p>

<p align="center">
  <strong>Transforma fotos e vídeos em ASCII art, direto no terminal.</strong><br>
  Menu interativo, prévia ao vivo e exportação de imagens, HTML e vídeo com áudio.
</p>

<p align="center">
  <a href="https://github.com/kleberzin245-GIT/termascii/actions/workflows/testes.yml"><img alt="Testes" src="https://github.com/kleberzin245-GIT/termascii/actions/workflows/testes.yml/badge.svg"></a>
  <img alt="Licença: MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-39ff14?style=flat-square">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-b026ff?style=flat-square&logo=python&logoColor=white">
  <img alt="Versão 1.2.2" src="https://img.shields.io/badge/vers%C3%A3o-1.2.2-39ff14?style=flat-square">
  <img alt="Arquivo único" src="https://img.shields.io/badge/arquivo%20%C3%BAnico-Python-b026ff?style=flat-square">
</p>

---

O **termascii** é uma evolução do `ascii.py`: mantém a mesma linha de comando
básica, mas com muito mais controle sobre o resultado, interface interativa,
tema neon próprio e exportação de vídeo com áudio.

## Capturas de tela

![Menu principal do termascii](assets/menu.png)

<p align="center">
  <img src="assets/seletor.png" alt="Seletor de arquivos com pastas em roxo e mídias reconhecidas" width="72%">
</p>

<p align="center">
  <img src="assets/edicao.png" alt="Diálogo de edição de largura" width="45%">
  <img src="assets/dialogo.png" alt="Diálogo de confirmação para restaurar padrões" width="50%">
</p>

## O que dá para fazer

| Recurso | Opções |
|---|---|
| Conjuntos de caracteres | `detalhado`, `curto`, `blocos` (` ░▒▓█`) ou personalizado |
| Cores | monocromático, originais 24 bits ou originais em 256 cores (xterm) |
| Ajustes de imagem | brilho, contraste, gama, inverter e contraste automático |
| Dithering | nenhum, Bayer 4×4 (ordenado) ou Floyd–Steinberg (difusão de erro) |
| Fundo | preto, branco, transparente (PNG/WebP) ou qualquer `#rrggbb` |
| Cor do texto | automática (conforme o fundo) ou qualquer cor |
| Saídas de foto | terminal, `.png .jpg .jpeg .webp .bmp .tif .tiff`, `.txt`, `.html` |
| Saídas de vídeo | terminal, `.mp4 .mkv .webm .mov .gif` |
| Renderização em imagem | tamanho da fonte (6–72 px) e fonte monoespaçada do sistema ou `.ttf`/`.otf` própria |
| Vídeo | mantém o **áudio original** em MP4/MOV/MKV/WebM; GIF animado com paleta otimizada |
| Velocidade do vídeo | 0,25× a 4× no terminal (ajuste ao vivo com `-`/`+`, `0` volta a 1×) e na exportação (vídeo e áudio juntos) |
| Menu interativo | tema neon verde, roxo e branco; logo em pixel art (alien verde do Space Invaders + TERMASCII em degradê), prévia ao vivo, seletor de arquivos, diálogos e progresso com cancelamento |
| Preferências | salvas em `~/.config/termascii/config.json` (respeita `XDG_CONFIG_HOME`) |

## Dependências

- Python 3.10+ (testado no 3.14)
- `opencv-python` (cv2), `numpy`, `Pillow`
- `ffmpeg` — necessário para MP4/MOV/MKV/WebM/GIF com áudio e codecs modernos.
  Sem ele, o termascii ainda grava `.mp4` (codec mp4v, sem áudio) via OpenCV.

No Arch Linux:

```bash
sudo pacman -S python-opencv python-numpy python-pillow ffmpeg
```

Em outras distribuições, instale o `ffmpeg` pelo gerenciador de pacotes e as
bibliotecas Python com `pip install opencv-python numpy pillow`.

## Instalação

O programa é um único arquivo executável — não precisa de build nem de
instalação via `pip`. Para usá-lo como `termascii` em qualquer terminal:

```bash
chmod +x termascii.py
mkdir -p ~/.local/bin
ln -sf "$(pwd)/termascii.py" ~/.local/bin/termascii
```

Certifique-se de que `~/.local/bin` está no seu `PATH`. O `Makefile` tem os
mesmos atalhos:

```bash
make instalar      # cria o link em ~/.local/bin/termascii
make desinstalar   # remove o link
```

Também dá para rodar direto, sem instalar:

```bash
./termascii.py
python3 termascii.py --version
```

## Uso rápido

```bash
termascii                              # abre o seletor de arquivos e o menu
termascii foto.jpg                     # abre o menu já com a foto carregada
termascii video.mp4                    # toca o vídeo no terminal (espaço pausa, q sai)
termascii ~/Imagens                    # abre o seletor de arquivos na pasta indicada

termascii foto.jpg --color             # modo direto: mostra colorido no terminal
termascii foto.jpg -o arte.png --color --blocos --dither bayer
termascii foto.jpg -o arte.html --color --fundo "#101820"
termascii foto.jpg -o arte.txt --curto -w 80
termascii foto.jpg -o logo.webp --fundo transparente --cor-texto ciano

termascii video.mp4 -o saida.mp4 --color -w 120      # vídeo H.264 + AAC (áudio original)
termascii video.mp4 -o saida.webm --color -w 100     # VP9 + Opus
termascii video.mp4 -o saida.gif --blocos --dither bayer

termascii video.mp4 --velocidade 2                   # toca em 2× no terminal
termascii video.mp4 --velocidade 0.5 --loop          # câmera lenta, repetindo
termascii video.mp4 -o rapido.mp4 --velocidade 2     # exporta em 2× (vídeo e áudio)
termascii video.mp4 -o lento.gif --velocidade 0.5    # GIF em câmera lenta
```

### Quando o menu abre?

| Situação | Comportamento |
|---|---|
| Sem argumentos, em um terminal | Abre o seletor de arquivos → menu |
| `termascii arquivo` em um terminal, sem outras opções | Abre o menu com o arquivo carregado |
| `termascii pasta/` em um terminal | Abre o seletor de arquivos na pasta |
| Qualquer opção (`-o`, `-w`, `--color`, …) | Modo direto, sem menu |
| `--sem-menu` | Força o modo direto |
| `--menu` (`-m`) | Força o menu (as opções visuais são ajustadas dentro dele) |
| Saída redirecionada (pipe/arquivo) | Modo direto; sem cores explícitas, texto puro |

No modo direto, as opções padrão são sempre os padrões de fábrica (o arquivo de
configuração é usado apenas pelo menu). Quando a saída é um terminal, `-w` limita
a largura e o restante se ajusta ao tamanho da janela; quando é um arquivo ou
pipe, o padrão é 100 colunas. Com `--color`/`--cores 256`, os códigos ANSI são
emitidos mesmo em pipe (útil com `less -R`).

## Menu interativo

- O tema usa **verde neon** (`#39ff14`) e **roxo neon** (`#b026ff`) como cores
  principais — verde para foco, seleção, valores e ações; roxo para bordas,
  separadores, pastas e avisos. Todo o restante é **branco** (com branco
  esmaecido para dicas e textos secundários).
- O topo traz o logotipo em pixel art — o alien do Space Invaders desenhado
  com meios blocos (`▀` `▄` `█`) em verde neon, ao lado de **TERMASCII** em
  fonte pixelada com degradê verde neon → branco → roxo neon — seguido de uma
  barra com o arquivo atual e a versão. Em terminais menores (menos de 67
  colunas ou 18 linhas) o cabeçalho compacto é usado no lugar.
- `↑` `↓` (ou `Tab`) navegam; `←` `→` alteram o valor; `Enter` edita/confirma;
  `Espaço` alterna opções de sim/não; `Esc` sai (salvando as preferências).
- A **prévia ao vivo** aparece ao lado quando a janela tem pelo menos 96×20.
  Em janelas menores, use o item **Ver prévia em tela cheia**.
- Alterar o **formato de saída** ajusta automaticamente o nome do arquivo
  (`foto_ascii.png` ao lado da foto original). Editar **Salvar como** também
  troca o formato conforme a extensão digitada.
- Em vídeos, o item **Velocidade** ajusta o multiplicador de 0,25× a 4×
  (`←` `→` de 0,25 em 0,25 ou `Enter` para digitar, aceitando vírgula). O valor
  vale tanto para tocar no terminal quanto para exportar.
- Se o arquivo de destino já existir, o menu pergunta antes de substituí-lo; o
  arquivo de saída nunca pode ser o mesmo arquivo da entrada.
- **Restaurar padrões** pede confirmação e mantém o arquivo e o formato atuais.
- Durante a exportação de vídeo/GIF, uma barra de progresso mostra quadros,
  tempo decorrido, FPS e estimativa restante; `q` ou `Esc` cancela e remove o
  arquivo parcial.

### Seletor de arquivos

`↑` `↓` navegam, `Enter` abre pastas ou escolhe um arquivo, `Backspace`/`←`
sobem um nível, `p` permite digitar um caminho (aceita `~`), `Esc` sai. São
listadas pastas e arquivos de mídia reconhecidos (fotos e vídeos).

### Diálogos de texto

`Enter` confirma, `Esc` cancela, `←` `→` movem o cursor, `Home`/`End` (ou
`Ctrl+A`/`Ctrl+E`) vão ao início/fim, `Del` apaga à frente, `Backspace` apaga
atrás, `Ctrl+U` limpa a linha, `Ctrl+K` apaga até o fim e `Ctrl+W` apaga a
palavra anterior.

## Reprodução no terminal

- **Fotos:** aparecem ajustadas ao tamanho da janela (ou limitadas por `-w`).
  No menu, qualquer tecla volta; no modo direto, o programa encerra ao final.
- **Vídeos:** tocam em tela alternativa com as teclas `Espaço`/`p` para
  pausar/continuar, `-`/`[` para desacelerar, `+`/`=`/`]` para acelerar
  (0,25× a 4×, de 0,25 em 0,25), `0` para voltar a 1× e `q`/`Esc` para sair.
  A velocidade atual aparece no rodapé. `--loop`/`--repetir` (ou a opção
  **Repetir vídeo** no menu) faz o vídeo recomeçar ao chegar ao fim, até você
  sair. `--velocidade N` define a velocidade inicial.
- A reprodução usa `--proporcao` (padrão `0.5`, pois caracteres são cerca de
  duas vezes mais altos que largos) para manter a geometria da imagem.

## Formatos de saída

- **Imagens** (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff`):
  renderizadas com atlas de glifos (rápido), com fundo configurável e
  transparência em PNG/WebP/TIFF (`--fundo transparente`; JPG não aceita).
  Fotos de entrada com canal alfa (PNG/WebP) são compostas sobre a cor de fundo
  escolhida antes da conversão.
- **`.txt`**: apenas os caracteres, sem cores.
- **`.html`**: página pronta, com `<pre>` estilizado; usa as cores originais
  quando o modo não é monocromático.
- **Vídeos**:
  - `.mp4` / `.mov`: H.264 (`libx264`, `yuv420p`) + AAC 192k, `+faststart` no MP4.
  - `.mkv`: H.264 + AAC.
  - `.webm`: VP9 (`libvpx-vp9`) + Opus 128k.
  - `.gif`: paleta gerada por quadro com `palettegen`/`paletteuse` e dithering
    Bayer (sem áudio). A velocidade altera o intervalo entre quadros (o GIF
    tem resolução de 1/100 s, então velocidades muito altas ficam limitadas a
    100 fps).
  - `--velocidade` muda a taxa de quadros da saída (`fps × velocidade`) e, nos
    formatos com áudio, acelera/desacelera o áudio junto com `atempo` — a
    duração do vídeo e do áudio continua sincronizada. Funciona também no
    fallback OpenCV (`.mp4` sem áudio).
  - `--crf` controla a qualidade (0–51, padrão 18; menor = melhor/maior).
  - O áudio original é mapeado automaticamente quando existe (`-map 1:a:0?`) e
    cortado junto com o vídeo (`-shortest`).
  - Sem `ffmpeg`, apenas `.mp4` é gravado (OpenCV `mp4v`, sem áudio).

## Linha de comando

```
termascii [-h] [-m] [--sem-menu] [-V] [-o SAIDA] [-w N]
          [--color] [--cores {mono,original,256}]
          [--inverter] [--charset {detalhado,curto,blocos,personalizado}]
          [--chars TEXTO] [--curto] [--blocos] [--sem-contraste]
          [--dither {nenhum,bayer,floyd}] [--brilho N] [--contraste N]
          [--gamma N] [--proporcao N] [--fonte PX] [--fonte-arquivo CAMINHO]
          [--fundo COR] [--cor-texto COR] [--crf N] [--velocidade N]
          [--loop] [arquivo]
```

| Opção | Descrição |
|---|---|
| `arquivo` | Foto ou vídeo de entrada (ou pasta, para abrir o seletor nela) |
| `-m`, `--menu` | Abre o menu interativo |
| `--sem-menu` | Não abre o menu; usa as opções/padrões direto |
| `-V`, `--version` | Mostra a versão |
| `-o`, `--saida ARQ` | Arquivo de saída; a extensão define o formato |
| `-w`, `--largura N` | Colunas de caracteres, 8–400 (padrão: 100; terminal ajusta à tela) |
| `--color` | Atalho para `--cores original` (24 bits) |
| `--cores MODO` | `mono`, `original` ou `256` |
| `--inverter`, `--invert` | Inverte o mapa de brilho (combine com fundo branco) |
| `--charset NOME` | `detalhado`, `curto`, `blocos` ou `personalizado` |
| `--chars TEXTO` | Conjunto personalizado, do mais escuro ao mais claro |
| `--curto` / `--blocos` | Atalhos para os conjuntos correspondentes |
| `--sem-contraste` | Desliga o esticamento automático de níveis (percentis 2–98) |
| `--dither MODO` | `nenhum`, `bayer` ou `floyd` |
| `--brilho N` | Brilho de -100 a 100 (padrão: 0) |
| `--contraste N` | Contraste de 0.5 a 2.5 (padrão: 1.0) |
| `--gamma N` | Gama de 0.3 a 3.0 (padrão: 1.0; maior clareia tons médios) |
| `--proporcao N` | Proporção largura/altura da célula, 0.2–1.5 (padrão: 0.5) |
| `--fonte PX` | Tamanho da fonte em pixels para imagem/vídeo, 6–72 (padrão: 14) |
| `--fonte-arquivo CAMINHO` | Fonte `.ttf`/`.otf` monoespaçada própria |
| `--fundo COR` | `preto`, `branco`, `transparente`, nome de cor ou `#rrggbb` (padrão: preto) |
| `--cor-texto COR` | `automatica`, nome de cor ou `#rrggbb` (modo mono) |
| `--crf N` | Qualidade do vídeo, 0–51 (padrão: 18) |
| `--velocidade N` | Velocidade do vídeo, 0.25–4.0 (padrão: 1.0; 2 = duas vezes mais rápido; vale para terminal e exportação) |
| `--loop`, `--repetir` | Repete o vídeo no terminal |

Cores aceitas por nome: `preto`, `branco`, `verde`, `ambar`/`âmbar`, `ciano`,
`rosa`, `azul`, `amarelo`, `laranja`, `vermelho`; ou qualquer `#rgb`/`#rrggbb`.

## Fontes

Para imagens e vídeos, o termascii procura fontes monoespaçadas conhecidas em
`/usr/share/fonts` (DejaVu Sans Mono, Liberation Mono, Noto Sans Mono, Hack,
Ubuntu Mono, FreeMono, Adwaita Mono, JetBrains Mono, Fira Code, Monocraft,
entre outras). No menu, o item **Fonte** alterna entre as encontradas; para usar
um arquivo específico, use `--fonte-arquivo`.

A altura da célula usa `ascent + descent` da fonte, evitando cortar cedilhas,
parênteses e outros descendentes — e a largura é o maior avanço entre os
caracteres do conjunto.

## Solução de problemas

- **Cores erradas no menu:** o termascii detecta truecolor por `COLORTERM`
  (`truecolor`/`24bit`) ou `TERM` (kitty, wezterm, ghostty, alacritty…). Sem
  isso, a interface usa a paleta de 256 cores. Se o seu terminal suporta 24
  bits, exporte `COLORTERM=truecolor`.
- **Vídeo sem áudio:** instale o `ffmpeg`; sem ele, apenas o fallback OpenCV
  (sem áudio) está disponível.
- **Terminal pequeno:** o menu exige pelo menos 44×12; abaixo disso mostra um
  aviso. A prévia lateral aparece a partir de 96×20.
- **`ffmpeg` reclamando de dimensões:** o termascii já ajusta largura e altura
  para números pares em codecs de vídeo.

## Desenvolvimento

O código fica concentrado em `termascii.py`, sem etapa de build. A suíte de
testes usa apenas `unittest` (além das dependências do programa) e cobre marca,
tema, configuração, linha de comando, fotos, exportação de vídeo com
velocidade, layout responsivo e uma sessão interativa real via PTY.

```bash
make test        # ou: python3 -m unittest discover -s tests -v
make compilar    # verifica a sintaxe do script e dos testes
make run         # abre o menu
make instalar    # cria o link em ~/.local/bin/termascii
```

Os testes de vídeo são pulados automaticamente se `ffmpeg`/`ffprobe` não
estiverem instalados, e o teste de PTY é pulado em plataformas sem `openpty`.
Nenhum teste toca na configuração real do usuário.

### Estrutura do projeto

```
termascii/
├── termascii.py            # programa completo (executável, Python 3.10+)
├── tests/
│   └── test_termascii.py   # suíte de testes (unittest)
├── assets/                 # imagens usadas neste README
├── CHANGELOG.md            # histórico de versões
├── Makefile                # atalhos: run, test, compilar, instalar, desinstalar
├── LICENSE                 # MIT
├── README.md
└── .gitignore
```

## Licença

MIT — veja [`LICENSE`](LICENSE). O histórico de versões está em
[`CHANGELOG.md`](CHANGELOG.md).
