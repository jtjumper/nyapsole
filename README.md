# Nyapsole

A Linux terminal in the Konsole tradition, with **Mochi** — a catgirl who sits in her own tab and actually helps.

She can see the recent scrollback (and any text you select), explain a failure, and hand you the next command. The model behind her is yours:

- **LM Studio** — local server, default `http://127.0.0.1:1234/v1`
- **OpenAI-compatible** — OpenAI, Ollama (`http://127.0.0.1:11434/v1`), llama.cpp, vLLM, OpenRouter, anything that speaks `/v1/chat/completions`

Keys stay in `~/.config/nyapsole/config.json` (mode `0600`). Nothing is sent until you ask her.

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

Python 3.10+ on Linux.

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
- Streaming chat, model list, and a connection test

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

Open **File → Settings**.

**LM Studio.** Start the local server (Developer → start server) with a model loaded. Base URL `http://127.0.0.1:1234/v1`. Leave the model blank to use the first one the server reports. An API key is optional.

**OpenAI-compatible.** Set the base URL, key, and model id. Presets fill the URL for OpenAI, Ollama, and llama.cpp. Use **Test connection** or **List models** before saving.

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
