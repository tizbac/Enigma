# Enigma for the Web

This directory contains an Emscripten/WebAssembly port of Enigma. It builds
the real C++ game engine (including Lua, Xerces-C, SDL2 and the full game data)
into a static web bundle that can be served from any web server.

## Build

```bash
./web/build.sh
```

If `emcc` is not already on your `PATH`, the script installs the Emscripten SDK
into `web/.emsdk`. Xerces-C is downloaded and compiled for WebAssembly on the
first build. The build is incremental, so subsequent builds are fast.

Outputs:

- `web/dist/enigma/` — unpacked static site (`index.html`, `index.js`,
  `index.wasm`, `index.data`, `favicon.ico`)
- `dist/enigma-web.zip` — the same files zipped at archive root, ready to deploy

To test locally:

```bash
cd web/dist/enigma && python3 -m http.server 8000
# open http://localhost:8000/
```

The game must be served over HTTP(S). Opening `index.html` directly from
`file://` will not load the preloaded data and WebAssembly.

## Web-specific implementation notes

- `web_shim.cc` wraps `SDL_Delay` to `emscripten_sleep`; Enigma's blocking
  menu/game loops then run in the browser via Emscripten Asyncify.
- `shell.html` keeps a 4:3 game viewport, handles focus, and mounts the
  player's home directory in IndexedDB so preferences, scores and screenshots
  persist across page reloads.
- `src/file.cc` stubs out libcurl under `__EMSCRIPTEN__`; external downloads
  are rejected with an error message while all bundled levels work normally.
- `src/SoundEngine.cc` only requires OGG support from SDL_mixer in the web
  build (the Emscripten mixer port does not ship the MOD decoder).
- `src/client.cc` handles `SDL_WINDOWEVENT_RESIZED` so resizing the browser
  window updates the game's scaler.
