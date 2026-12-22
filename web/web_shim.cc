/*
 * Emscripten glue for Enigma.
 *
 * Enigma uses blocking SDL_Delay() calls in its main menu and game loops.
 * In the browser those calls have to yield to the event loop so that input
 * and rendering can proceed.  Intercept SDL_Delay with --wrap=SDL_Delay and
 * turn it into emscripten_sleep(), which cooperates with Asyncify.
 */
#ifdef __EMSCRIPTEN__
#include <SDL.h>
#include <emscripten.h>

extern "C" void __wrap_SDL_Delay(Uint32 ms) {
    if (ms > 0)
        emscripten_sleep(ms);
}
#endif
