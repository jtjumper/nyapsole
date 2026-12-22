# Nyapsole

A Linux terminal in the Konsole tradition, with **Mochi** — a catgirl who sits in her own tab and actually helps.

She can see the recent scrollback (and any text you select), explain a failure, and hand you the next command. The model behind her is a **GGUF you choose**. Nyapsole loads it with llama.cpp on the **CPU only** — no LM Studio, no API server, no GPU offload.

The path stays in `~/.config/nyapsole/config.json` (mode `0600`). Nothing is sent until you ask her, and then it stays on the machine.

## Install the AppImage

Grab the latest `Nyapsole-x86_64.AppImage` from [Releases](https://github.com/jtjumper/nyapsole/releases).

```bash
chmod +x Nyapsole-x86_64.AppImage
./Nyapsole-x86_64.AppImage
```

If your distro has no FUSE:

```bash
./Nyapsole-x86_64.AppImage --appimage-extract-and-run
```

A normal desktop already has the graphics libraries Qt needs. On a very minimal box, install `libxcb-cursor0`, `libxkbcommon-x11-0`, and `libegl1`.

## Run from source

Python 3.10+ on Linux. The CPU runtime builds llama.cpp, so you need a C compiler and CMake.

```bash
pip install -r requirements.txt
python -m nyapsole
```

## What you get

- Real tabs, real PTY, your real shell (`$SHELL`, bash and zsh get exit-status integration)
- 256-color and truecolor, alternate screen (vim, less, htop)
- Scrollback, search, selection, copy-on-select, bracketed paste, zoom
- Ctrl-click a URL to open it
- Themes: Neko Night, Sakura Paper, Matcha Night
- A failure toast: when a command exits non-zero, Mochi offers to look
- Streaming chat from a GGUF you pick, run on the CPU

### Keys

| Shortcut | Action |
| --- | --- |
| Ctrl+Shift+T | New terminal |
| Ctrl+Shift+W | Close tab |
| Ctrl+Shift+C / V | Copy / paste |
| Ctrl+Shift+F | Search scrollback |
| Ctrl+Shift+A | Ask Mochi about the selection |
| Ctrl+Shift+N | Open Mochi's tab |
| Ctrl+Plus / Minus / 0 | Zoom |
| Ctrl+Tab | Next tab |

Double-click a tab to rename it. Mochi's tab stays put.

## Point Mochi at a model

Open **File → Settings** and choose a `.gguf` file. Q4_K_M or Q5_K_M is a comfortable place to start, as long as the file fits in RAM.

- **Context** is how many tokens she can read at once.
- **CPU threads** `0` uses every core except one, so the terminal stays responsive.
- **Load model** checks the GGUF header and loads the weights. The first chat after a new file does the same load if you skip it.

She will not roleplay explicit scenes. She will warn you before a destructive command.

## Build the AppImage yourself

On Ubuntu 22.04 or newer:

```bash
sudo apt install libegl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 \
  libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libfuse2
pip install -r requirements.txt pyinstaller
./packaging/build-appimage.sh
```

The image lands in `dist/Nyapsole-x86_64.AppImage`. GitHub Actions builds the same thing on version tags.

## License

MIT. Mochi's portraits ship with the app so it runs offline.
