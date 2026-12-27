<p align="center"><img src="turkerai/static/icon.svg" width="88" alt=""></p>
<h1 align="center">Türker AI</h1>
<p align="center">Run open AI models on your own computer. Free, private, no account.<br><a href="README.md">Türkçe</a></p>

![Chat with a running HTML preview beside it](docs/gorseller/sohbet.png)

Türker AI checks your computer, tells you which models will run and roughly how fast, downloads the one you choose from Hugging Face, and gives you a ChatGPT-like window to use it. No terminal, Python or config files needed. The interface is in English and Turkish.

## Download

Get the file for your system from the [**latest release**](https://github.com/turkerkirgin/turker-ai/releases/latest): `windows-x64-setup.exe` (or the portable zip), `macos-arm64.zip`, or `linux-x64.tar.gz`.

The builds are not signed with a paid certificate yet:
- **Windows** may show "Windows protected your PC". Choose *More info*, then *Run anyway*.
- **macOS** blocks the first start. Open *System Settings > Privacy & Security* and choose *Open Anyway*.

`SHA256SUMS.txt` in the release lets you check your download.

## Features

- **Finds a model that fits.** Looks at graphics card, memory and disk; rates every model and estimates its speed.
- **Downloads any GGUF model.** 13 selected models plus everything on Hugging Face. Downloads resume and are verified with SHA-256.
- **Chat.** Streaming, reasoning mode, editing, retry with branches, search, pins, export, formulas, code highlighting.
- **Pictures and documents.** Reads PDF, Word, Excel, PowerPoint, text and code. Answers in projects cite the passage they used.
- **Code preview.** HTML and SVG written by the model run in a sandbox beside the chat.
- **Tools.** Calculator, web search, page reading, weather, lasting memory.
- **Creates pictures** on your computer with Z-Image Turbo.
- **Assistants and projects** with their own instructions and files.
- **Connects** to Ollama, LM Studio or any OpenAI-compatible server.
- **Local OpenAI-compatible API** for other programs (off by default).

## Privacy

Chats, files and settings stay on your disk. There is no telemetry. The app connects to huggingface.co (models), github.com (engines, update check on request), search sites, web pages and open-meteo.com (only with the Web switch on), and servers you add yourself. *Offline mode* turns all of it off.

## Good to know

- Small models can state wrong facts with confidence. Check what matters.
- Web search without an account is sometimes refused by search sites. A Brave or Tavily key, or your own SearXNG, is more reliable.
- Development and manual testing happened on Windows with an NVIDIA card. macOS and Linux builds pass the automated tests but were not tried by hand with real graphics cards.
- Voice input and access from a phone are not available yet.

## Run from source

Needs Python 3.11 or newer. Clone the repository, then run `baslat.cmd` on Windows or `./start.sh` on macOS and Linux.

More detailed documents in [docs/](docs) are in Turkish. Contributions are welcome, in English or Turkish: [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Third-party projects: [THIRD_PARTY.md](THIRD_PARTY.md). Models have their own licenses, shown before you download.
