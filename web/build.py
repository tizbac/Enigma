#!/usr/bin/env python3
"""Build Enigma for the web with Emscripten and package a deployable zip."""

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
BUILD = Path(os.environ.get("ENIGMA_WEB_BUILD", WEB / ".build"))
DIST_DIR = Path(os.environ.get("ENIGMA_WEB_DIST", WEB / "dist" / "enigma"))
ZIP_PATH = Path(os.environ.get("ENIGMA_WEB_ZIP", ROOT / "dist" / "enigma-web.zip"))
OBJ_DIR = BUILD / "obj"
GEN_DIR = BUILD / "gen"

XERCES_VERSION = "3.2.5"
XERCES_URL = f"https://archive.apache.org/dist/xerces/c/3/sources/xerces-c-{XERCES_VERSION}.tar.gz"
XERCES_SRC = BUILD / "src" / f"xerces-c-{XERCES_VERSION}"
XERCES_BUILD = BUILD / "xerces-build"
XERCES_LIB = XERCES_BUILD / "src" / ".libs" / "libxerces-c.a"

EMXX = "em++"
EMCC = "emcc"
EMCONFIGURE = "emconfigure"
EMMAKE = "emmake"

CXX_BASE = [
    "-std=c++17",
    "-O2",
    "-fexceptions",
    "-include",
    "iterator",
    "-Wno-deprecated-declarations",
    "-Wno-unused-result",
    "-Wno-format-security",
]

DEFS = [
    '-DPACKAGE_VERSION="1.30"',
    '-DSYSTEM_DATA_DIR="/data"',
    '-DDOCDIR="/data/doc"',
    '-DLOCALEDIR="/data/locale"',
    "-DENABLE_NLS",
    "-DCXXLUA",
]

SDL_FLAGS = [
    "-sUSE_SDL=2",
    "-sUSE_SDL_IMAGE=2",
    "-sSDL2_IMAGE_FORMATS=png,jpg",
    "-sUSE_SDL_TTF=2",
    "-sUSE_SDL_MIXER=2",
    "-sSDL2_MIXER_FORMATS=ogg",
]


def run(cmd, cwd=None, env=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, check=True)


def check_tools():
    for tool in (EMXX, EMCC, EMCONFIGURE, EMMAKE):
        if shutil.which(tool) is None:
            sys.exit(f"Required tool '{tool}' not found. Run web/build.sh or source emsdk_env.sh first.")


def build_xerces():
    if XERCES_LIB.exists():
        return
    BUILD.mkdir(parents=True, exist_ok=True)
    if not XERCES_SRC.exists():
        archive = BUILD / f"xerces-c-{XERCES_VERSION}.tar.gz"
        if not archive.exists():
            print(f"Downloading {XERCES_URL} ...", flush=True)
            urllib.request.urlretrieve(XERCES_URL, archive)
        print(f"Extracting {archive.name} ...", flush=True)
        with tarfile.open(archive) as tf:
            tf.extractall(BUILD / "src")
    XERCES_BUILD.mkdir(parents=True, exist_ok=True)
    run(
        [
            EMCONFIGURE,
            XERCES_SRC / "configure",
            "--host=wasm32-unknown-emscripten",
            "--build=x86_64-pc-linux-gnu",
            "--disable-shared",
            "--enable-static",
            "--disable-threads",
            "--disable-network",
            "--enable-msgloader-inmemory",
            "--enable-transcoder-gnuiconv",
            f"--prefix={BUILD / 'xerces-install'}",
            'CFLAGS=-O2 -fexceptions',
            'CXXFLAGS=-O2 -fexceptions',
        ],
        cwd=XERCES_BUILD,
    )
    jobs = max(1, os.cpu_count() or 1)
    run([EMMAKE, "make", f"-j{jobs}"], cwd=XERCES_BUILD)


def write_config_header():
    GEN_DIR.mkdir(parents=True, exist_ok=True)
    (GEN_DIR / "config.h").write_text(
        '#define PACKAGE_VERSION "1.30"\n#define HAVE_DIRENT_H\n'
    )


def includes():
    return [
        f"-I{GEN_DIR}",
        f"-I{ROOT / 'src'}",
        f"-I{ROOT / 'src' / 'gui'}",
        f"-I{ROOT / 'src' / 'lev'}",
        f"-I{ROOT / 'lib-src'}",
        f"-I{ROOT / 'lib-src' / 'lua'}",
        f"-I{ROOT / 'lib-src' / 'tinygettext'}",
        f"-I{ROOT / 'lib-src' / 'tinygettext' / 'include'}",
        f"-I{ROOT / 'lib-src' / 'enigma-core'}",
        f"-I{ROOT / 'lib-src' / 'enet' / 'include'}",
        f"-I{XERCES_BUILD / 'src'}",
        f"-I{XERCES_SRC / 'src'}",
    ]


def objname(path: Path, prefix: str) -> Path:
    h = hashlib.md5(str(path).encode()).hexdigest()[:10]
    return OBJ_DIR / f"{prefix}_{path.name}_{h}.o"


def collect_jobs():
    inc = includes()
    jobs = []

    # Main Enigma sources (includes generated lua-*.cc files in src/).
    for path in sorted((ROOT / "src").rglob("*.cc")):
        jobs.append(
            (
                EMXX,
                CXX_BASE
                + DEFS
                + inc
                + SDL_FLAGS
                + ["-c", str(path), "-o", str(objname(path, "src"))],
            )
        )

    # enigma-core
    ec = ROOT / "lib-src" / "enigma-core"
    ecl_sources = [
        "ecl_argp.cc",
        "ecl_buffer.cc",
        "ecl_dict.cc",
        "ecl_font.cc",
        "ecl_geom.cc",
        "ecl_math.cc",
        "ecl_sdl.cc",
        "ecl_sys_localename.cc",
        "ecl_system.cc",
        "ecl_utf.cc",
        "ecl_util.cc",
        "ecl_video.cc",
    ]
    for fn in ecl_sources:
        path = ec / fn
        jobs.append(
            (
                EMXX,
                CXX_BASE
                + DEFS
                + inc
                + SDL_FLAGS
                + ["-c", str(path), "-o", str(objname(path, "ecl"))],
            )
        )
    gfx = ec / "SDL_gfxPrimitives.c"
    jobs.append(
        (
            EMCC,
            ["-O2", "-Wno-deprecated-declarations", f"-I{ec}"]
            + SDL_FLAGS
            + ["-c", str(gfx), "-o", str(objname(gfx, "ecl"))],
        )
    )

    # Bundled Lua, compiled as C++ so Lua errors use C++ exceptions (CXXLUA).
    lua_dir = ROOT / "lib-src" / "lua"
    lua_sources = """
        lapi.c lauxlib.c lbaselib.c lcode.c ldblib.c ldebug.c ldo.c ldump.c
        lfunc.c lgc.c linit.c liolib.c llex.c lmathlib.c lmem.c loadlib.c
        lobject.c lopcodes.c loslib.c lparser.c lstate.c lstring.c lstrlib.c
        ltable.c ltablib.c ltm.c lundump.c lvm.c lzio.c
        tolua_event.c tolua_is.c tolua_map.c tolua_push.c tolua_to.c
    """.split()
    for fn in lua_sources:
        path = lua_dir / fn
        jobs.append(
            (
                EMXX,
                ["-x", "c++"]
                + CXX_BASE
                + [
                    "-Wno-write-strings",
                    "-DCXXLUA",
                    f"-I{lua_dir}",
                    "-c",
                    str(path),
                    "-o",
                    str(objname(path, "lua")),
                ],
            )
        )

    # oxydlib
    ox = ROOT / "lib-src" / "oxydlib"
    for fn in ("Bitmap.cpp", "DatFile.cpp", "FileUtils.cpp", "Level.cpp", "VecUtils.cpp"):
        path = ox / fn
        jobs.append(
            (
                EMXX,
                CXX_BASE + [f"-I{ox}", "-c", str(path), "-o", str(objname(path, "oxyd"))],
            )
        )

    # tinygettext uses SDL's built-in iconv under Emscripten.
    tg = ROOT / "lib-src" / "tinygettext"
    for path in sorted((tg / "src").glob("*.cpp")):
        jobs.append(
            (
                EMXX,
                CXX_BASE
                + [
                    "-DHAVE_SDL",
                    "-DVERSION=0.1",
                    f"-I{tg / 'include'}",
                    f"-I{tg}",
                    f"-I{tg / 'CMake'}",
                ]
                + SDL_FLAGS
                + ["-c", str(path), "-o", str(objname(path, "tg"))],
            )
        )

    # enet
    enet = ROOT / "lib-src" / "enet"
    for fn in ("callbacks.c", "host.c", "list.c", "packet.c", "peer.c", "protocol.c", "unix.c"):
        path = enet / fn
        jobs.append(
            (
                EMCC,
                [
                    "-O2",
                    "-DHAS_SOCKLEN_T",
                    f"-I{enet / 'include'}",
                    "-c",
                    str(path),
                    "-o",
                    str(objname(path, "enet")),
                ],
            )
        )

    # Browser shim
    shim = WEB / "web_shim.cc"
    jobs.append(
        (
            EMXX,
            CXX_BASE + SDL_FLAGS + ["-c", str(shim), "-o", str(objname(shim, "web"))],
        )
    )
    return jobs


def compile_all():
    OBJ_DIR.mkdir(parents=True, exist_ok=True)

    def compile_one(job):
        exe, args = job
        out = Path(args[-1])
        src = Path(args[args.index("-c") + 1])
        if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
            return None
        r = subprocess.run([exe] + args, capture_output=True, text=True)
        if r.returncode != 0:
            return f"FAILED: {src}\n{r.stdout}{r.stderr}"
        return None

    jobs = collect_jobs()
    print(f"Compiling {len(jobs)} objects with {os.cpu_count()} workers ...", flush=True)
    failures = []
    with ThreadPoolExecutor(max_workers=max(1, os.cpu_count() or 1)) as pool:
        for res in pool.map(compile_one, jobs):
            if res:
                failures.append(res)
                print(res, flush=True)
    if failures:
        sys.exit(f"{len(failures)} compilation(s) failed")


def link():
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    objs = sorted(str(p) for p in OBJ_DIR.glob("*.o"))
    if not objs:
        sys.exit("No object files found")
    cmd = (
        [EMXX]
        + objs
        + [
            str(XERCES_LIB),
            "-o",
            str(DIST_DIR / "index.html"),
            "--shell-file",
            str(WEB / "shell.html"),
            "--preload-file",
            f"{ROOT / 'data'}@/data",
            "-std=c++17",
            "-O2",
            "-fexceptions",
        ]
        + SDL_FLAGS
        + [
            "-sASYNCIFY",
            "-sASYNCIFY_STACK_SIZE=65536",
            "-Wl,--wrap=SDL_Delay",
            "-sALLOW_MEMORY_GROWTH=1",
            "-sINITIAL_MEMORY=67108864",
            "-sSTACK_SIZE=2097152",
            "-sFORCE_FILESYSTEM=1",
            "-sEXPORTED_RUNTIME_METHODS=FS,IDBFS",
            "-lidbfs.js",
        ]
    )
    run(cmd)
    shutil.copy2(ROOT / "src" / "enigma.ico", DIST_DIR / "favicon.ico")


def package_zip():
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(DIST_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(DIST_DIR))
    print(f"Created {ZIP_PATH} ({ZIP_PATH.stat().st_size / (1024 * 1024):.1f} MiB)")


def main():
    check_tools()
    write_config_header()
    build_xerces()
    compile_all()
    link()
    package_zip()


if __name__ == "__main__":
    main()
