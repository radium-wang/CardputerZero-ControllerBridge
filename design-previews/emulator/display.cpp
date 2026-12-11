// macOS dynamic app for the official CardputerZero SDL2/LVGL emulator.
#include <CoreFoundation/CoreFoundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <SDL2/SDL.h>
#include <array>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <string>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

extern char **environ;
// This is the small LVGL 9.5 C ABI exported by the pinned emulator.
// Opaque declarations avoid building a second copy of LVGL in the plugin.
struct lv_obj_t;
struct lv_timer_t;
extern "C" lv_obj_t *lv_screen_active();
extern "C" lv_obj_t *lv_canvas_create(lv_obj_t *);
extern "C" void lv_canvas_set_buffer(lv_obj_t *, void *, int32_t, int32_t, int);
extern "C" void lv_obj_invalidate(lv_obj_t *);
extern "C" lv_timer_t *lv_timer_create(void (*)(lv_timer_t *), uint32_t, void *);

namespace {
constexpr int width = 320, height = 170;
constexpr unsigned bytes = width * height * 2;
alignas(8) std::array<unsigned char, bytes> pixels{};
std::array<unsigned char, bytes + 4> message{};
size_t received = 0;
lv_obj_t *screen = nullptr;
int commands = -1, frames = -1;
pid_t renderer = -1;
unsigned frameCount = 0;
SDL_Keycode lastKeyDown = SDLK_UNKNOWN;

struct PadKey {
    SDL_Keycode key;
    const char *id;
};
constexpr PadKey padKeys[] = {
    {SDLK_a, "cross"}, {SDLK_s, "circle"}, {SDLK_d, "square"}, {SDLK_e, "triangle"},
    {SDLK_1, "up"},    {SDLK_2, "down"},   {SDLK_3, "left"},   {SDLK_4, "right"},
    {SDLK_q, "L1"},    {SDLK_l, "L2"},     {SDLK_o, "R1"},     {SDLK_p, "R2"},
    {SDLK_v, "L3"},    {SDLK_b, "R3"},     {SDLK_5, "create"}, {SDLK_6, "options"},
    {SDLK_7, "ps"},    {SDLK_8, "touch"},  {SDLK_9, "mute"}};

struct StickKeys {
    char stick;
    std::array<SDL_Keycode, 4> keys; // up, down, left, right
    std::array<bool, 4> held{};
};
StickKeys sticks[] = {{'L', {SDLK_t, SDLK_g, SDLK_r, SDLK_y}},
                      {'R', {SDLK_u, SDLK_n, SDLK_h, SDLK_j}}};

void quit() {
    SDL_Event event{};
    event.type = SDL_QUIT;
    SDL_PushEvent(&event);
}
[[noreturn]] void fail(const char *message) {
    std::fprintf(stderr, "[DS5] %s\n", message);
    std::exit(EXIT_FAILURE);
}
void stopRenderer() {
    if (commands >= 0) {
        close(commands);
        commands = -1;
    }
    if (frames >= 0) {
        close(frames);
        frames = -1;
    }
    if (renderer > 0) {
        // The child receives stdin EOF, closes its own Chrome process and exits.
        for (int i = 0; i < 50 && waitpid(renderer, nullptr, WNOHANG) == 0; i++)
            usleep(20000);
        if (waitpid(renderer, nullptr, WNOHANG) == 0) {
            kill(renderer, SIGTERM);
            waitpid(renderer, nullptr, 0);
        }
        renderer = -1;
    }
}
void send(const char *line) {
    if (commands < 0)
        return;
    const size_t n = std::strlen(line);
    if (write(commands, line, n) != static_cast<ssize_t>(n))
        fail("renderer input pipe closed");
}
bool updateStick(SDL_Keycode key, bool down) {
    for (auto &stick : sticks) {
        for (size_t i = 0; i < stick.keys.size(); ++i) {
            if (key != stick.keys[i])
                continue;
            if (stick.held[i] == down)
                return true;
            stick.held[i] = down;
            int x = int(stick.held[3]) - int(stick.held[2]);
            int y = int(stick.held[1]) - int(stick.held[0]);
            // Integer coordinates on the same unit circle at 45° and 90°.
            int magnitude = x && y ? 71 : 100;
            char line[32];
            std::snprintf(line, sizeof line, "STICK %c %d %d\n", stick.stick, x * magnitude,
                          y * magnitude);
            send(line);
            return true;
        }
    }
    return false;
}
void startRenderer() {
    const char *node = getenv("DS5_NODE"), *script = getenv("DS5_RENDERER"),
               *page = getenv("DS5_PROTOTYPE");
    if (!node || !script || !page) {
        fail("Use the companion Run.command launcher");
    }
    int input[2], output[2];
    if (pipe(input) < 0) {
        fail(std::strerror(errno));
    }
    if (pipe(output) < 0) {
        close(input[0]);
        close(input[1]);
        fail(std::strerror(errno));
    }
    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_adddup2(&actions, input[0], STDIN_FILENO);
    posix_spawn_file_actions_adddup2(&actions, output[1], STDOUT_FILENO);
    for (int fd : {input[0], input[1], output[0], output[1]})
        posix_spawn_file_actions_addclose(&actions, fd);
    char *argv[] = {const_cast<char *>(node), const_cast<char *>(script), const_cast<char *>(page),
                    nullptr};
    int result = posix_spawn(&renderer, node, &actions, nullptr, argv, environ);
    posix_spawn_file_actions_destroy(&actions);
    close(input[0]);
    close(output[1]);
    if (result != 0) {
        close(input[1]);
        close(output[0]);
        fail(std::strerror(result));
    }
    commands = input[1];
    frames = output[0];
    fcntl(commands, F_SETNOSIGPIPE, 1);
    fcntl(frames, F_SETFL, fcntl(frames, F_GETFL) | O_NONBLOCK);
}
void readFrames(lv_timer_t *) {
    while (frames >= 0) {
        ssize_t n = read(frames, message.data() + received, message.size() - received);
        if (n < 0) {
            if (errno == EINTR)
                continue;
            if (errno != EAGAIN && errno != EWOULDBLOCK)
                fail(std::strerror(errno));
            return;
        }
        if (n == 0) {
            close(frames);
            frames = -1;
            fail("renderer ended");
        }
        received += static_cast<size_t>(n);
        if (received >= 4) {
            uint32_t payload = 0;
            std::memcpy(&payload, message.data(), 4);
            if (payload != bytes) {
                fail("Unexpected LCD frame dimensions");
            }
        }
        if (received == message.size()) {
            std::memcpy(pixels.data(), message.data() + 4, bytes);
            received = 0;
            ++frameCount;
            lv_obj_invalidate(screen);
        }
    }
}
void pushShellKey(int skinX, int skinY, bool down) {
    SDL_Window *window = SDL_GetWindowFromID(1);
    int w, h;
    SDL_GetWindowSize(window, &w, &h);
    SDL_Event event{};
    event.type = down ? SDL_MOUSEBUTTONDOWN : SDL_MOUSEBUTTONUP;
    event.button.windowID = SDL_GetWindowID(window);
    event.button.button = SDL_BUTTON_LEFT;
    event.button.state = down ? SDL_PRESSED : SDL_RELEASED;
    // Native skin hit rectangles have a fixed 1280 × 840 coordinate space.
    event.button.x = skinX * w / 1280;
    event.button.y = skinY * h / 840;
    SDL_PushEvent(&event);
}
void pushKeyboardKey(SDL_Keycode key, bool down) {
    SDL_Event event{};
    event.type = down ? SDL_KEYDOWN : SDL_KEYUP;
    event.key.windowID = SDL_GetWindowID(SDL_GetWindowFromID(1));
    event.key.keysym.sym = key;
    event.key.keysym.scancode = SDL_GetScancodeFromKey(key);
    event.key.state = down ? SDL_PRESSED : SDL_RELEASED;
    SDL_PushEvent(&event);
}
void demoInputs(bool down) {
    for (SDL_Keycode key : {SDLK_t, SDLK_r, SDLK_n, SDLK_j, SDLK_1})
        pushKeyboardKey(key, down);
    pushShellKey(307, 676, down); // S, the simulated circle button
}
bool writePNG(const std::string &path, std::vector<unsigned char> &rgba, int w, int h) {
    CFURLRef url = CFURLCreateFromFileSystemRepresentation(
        nullptr, reinterpret_cast<const UInt8 *>(path.data()), path.size(), false);
    CGColorSpaceRef color = CGColorSpaceCreateDeviceRGB();
    CGContextRef ctx =
        CGBitmapContextCreate(rgba.data(), w, h, 8, w * 4, color, kCGImageAlphaNoneSkipLast);
    CGImageRef image = ctx ? CGBitmapContextCreateImage(ctx) : nullptr;
    CGImageDestinationRef dest =
        url ? CGImageDestinationCreateWithURL(url, CFSTR("public.png"), 1, nullptr) : nullptr;
    bool ok = false;
    if (dest && image) {
        CGImageDestinationAddImage(dest, image, nullptr);
        ok = CGImageDestinationFinalize(dest);
    }
    if (dest)
        CFRelease(dest);
    if (image)
        CGImageRelease(image);
    if (ctx)
        CGContextRelease(ctx);
    CGColorSpaceRelease(color);
    if (url)
        CFRelease(url);
    return ok;
}
bool readWindow(std::vector<unsigned char> &rgba, int &w, int &h) {
    // Read only the official SDL window's renderer, never the desktop.
    SDL_Renderer *r = SDL_GetRenderer(SDL_GetWindowFromID(1));
    if (!r || SDL_GetRendererOutputSize(r, &w, &h) < 0 || w <= 0 || h <= 0)
        return false;
    rgba.resize(static_cast<size_t>(w) * h * 4);
    return SDL_RenderReadPixels(r, nullptr, SDL_PIXELFORMAT_RGBA32, rgba.data(), w * 4) == 0;
}
bool capture(const char *name, int tile) {
    int w = 0, h = 0;
    std::vector<unsigned char> rgba;
    if (!readWindow(rgba, w, h))
        return false;
    const std::string dir = getenv("DS5_CAPTURE_DIR");
    if (!writePNG(dir + "/" + name, rgba, w, h))
        return false;
    if (tile < 0)
        return true;

    // Crop the actual LCD from each native window frame at its current DPI.
    // These skin coordinates match the LCD destination rectangle in the official emulator.
    const int x = w * 323 / 1280, y = h * 60 / 840;
    const int lcdW = w * 962 / 1280 - x, lcdH = h * 399 / 840 - y;
    const int gap = 10 * w / 1280;
    const int sheetW = lcdW * 2 + gap, sheetH = lcdH * 2 + gap;
    static std::vector<unsigned char> sheet;
    const size_t size = static_cast<size_t>(sheetW) * sheetH * 4;
    if (tile == 0)
        sheet.assign(size, 40);
    if (sheet.size() != size)
        return false;
    const int destX = tile % 2 * (lcdW + gap), destY = tile / 2 * (lcdH + gap);
    for (int row = 0; row < lcdH; ++row) {
        const auto *src = rgba.data() + ((y + row) * w + x) * 4;
        auto *dest = sheet.data() + ((destY + row) * sheetW + destX) * 4;
        std::memcpy(dest, src, lcdW * 4);
    }
    return tile != 3 || writePNG(dir + "/models.png", sheet, sheetW, sheetH);
}
#include "gallery.inc"

void captureDemo(lv_timer_t *) {
    // Input follows the same SDL keyboard and skin callbacks used during interaction.
    struct CaptureStep {
        SDL_Keycode expected;
        const char *name;
        int nextX, nextY, tile;
        bool expectNoNavigation = false;
    };
    constexpr int simulatePad = -1, computerHome = -2;
    // Official 1280×840 skin: ESC is x=49..123, HOME x=158..232 at y=365..409.
    static constexpr CaptureStep sequence[] = {
        {SDLK_UNKNOWN, "home.png", 531, 774, -1},  // Down while the drawer is closed
        {SDLK_x, nullptr, 85, 385, -1, true},      // left black ESC/HOME cap opens
        {SDLK_ESCAPE, nullptr, 85, 385, -1},       // same black cap closes
        {SDLK_ESCAPE, nullptr, computerHome, 0, -1}, // computer Home opens
        {SDLK_HOME, nullptr, computerHome, 0, -1}, // computer Home closes
        {SDLK_HOME, nullptr, 195, 385, -1},        // physical HOME opens again
        {SDLK_HOME, nullptr, 531, 774, -1},        // Down focuses gamepad management
        {SDLK_x, nullptr, 531, 774, -1},           // Down focuses the input self-test
        {SDLK_x, nullptr, 195, 385, -1},           // HOME closes the drawer on the self-test
        {SDLK_HOME, nullptr, simulatePad, 0, -1},  // hold the buttons and sticks
        {SDLK_s, "selftest.png", 195, 385, 0},     // HOME reopens the self-test tab
        {SDLK_HOME, "pages.png", 195, 385, -1},    // HOME closes
        {SDLK_HOME, nullptr, 643, 774, -1},        // C: next model
        {SDLK_c, "edge.png", 643, 774, 1},
        {SDLK_c, "joycon.png", 643, 774, 2},
        {SDLK_c, "pro.png", 1201, 385, 3},            // NEXT / Tab opens feedback
        {SDLK_TAB, nullptr, 1201, 676, -1},           // Enter previews the selected handle
        {SDLK_RETURN, "feedback.png", 1201, 385, -1}, // Tab: self-test
        {SDLK_TAB, nullptr, 1089, 774, -1},           // M: gyro page
        {SDLK_m, nullptr, 643, 774, -1},              // C: yaw right
        {SDLK_c, nullptr, 643, 774, -1},
        {SDLK_c, nullptr, 643, 774, -1},
        {SDLK_c, nullptr, 643, 774, -1},
        {SDLK_c, nullptr, 531, 676, -1}, // F twice: pitch up
        {SDLK_f, nullptr, 531, 676, -1},
        {SDLK_f, nullptr, 195, 578, -1},       // Q: roll
        {SDLK_q, "gyro.png", 1201, 676, -1},   // Enter recenters
        {SDLK_RETURN, nullptr, 87, 385, -1},   // Esc returns to the self-test
        {SDLK_ESCAPE, nullptr, 1089, 774, -1}, // M reopens 3D
        {SDLK_m, nullptr, 1089, 774, -1},      // M also exits
        {SDLK_m, nullptr, 0, 0, -1}};
    static int step = 0;
    static Uint32 deadline = 0, start = SDL_GetTicks();
    static unsigned atInput = 0;
    const Uint32 now = SDL_GetTicks();
    if (now - start > 45000) {
        std::fprintf(stderr, "[DS5] Capture step %d, last key %s, %u LCD frames\n", step,
                     SDL_GetKeyName(lastKeyDown), frameCount);
        fail("Screenshot run timed out");
    }
    if (!frameCount || now < deadline)
        return;
    const auto &action = sequence[step];
    if (lastKeyDown != action.expected || (!action.expectNoNavigation && frameCount <= atInput))
        return;
    if (action.expectNoNavigation) {
        const std::string ready = std::string(getenv("DS5_CAPTURE_DIR")) + "/.closed-nav-ready";
        if (access(ready.c_str(), F_OK) != 0)
            return;
    }
    if (step == 0 && !deadline) {
        deadline = now + 250; // Let the first LVGL frame reach SDL before capturing Home.
        return;
    }
    const bool selfTest = action.name && std::strcmp(action.name, "selftest.png") == 0;
    if (selfTest) {
        const std::string ready = std::string(getenv("DS5_CAPTURE_DIR")) + "/.input-ready";
        if (access(ready.c_str(), F_OK) != 0)
            return;
    }
    if (action.name && !capture(action.name, action.tile))
        fail("Could not capture the simulator window");
    if (!action.nextX) {
        quit();
        return;
    }
    if (selfTest)
        demoInputs(false);
    if (action.nextX == computerHome) {
        pushKeyboardKey(SDLK_HOME, true);
        pushKeyboardKey(SDLK_HOME, false);
    } else if (action.nextX == simulatePad) {
        demoInputs(true);
    } else {
        pushShellKey(action.nextX, action.nextY, true);
        pushShellKey(action.nextX, action.nextY, false);
    }
    atInput = frameCount;
    deadline = now + 600;
    ++step;
}
} // namespace

extern "C" void *lv_sdl_keyboard_create() { return nullptr; }
extern "C" void lv_sdl_keyboard_handler(SDL_Event *event) {
    if (event->type != SDL_KEYDOWN && event->type != SDL_KEYUP)
        return;
    const bool down = event->type == SDL_KEYDOWN;
    const auto key = event->key.keysym.sym;
    if (down)
        lastKeyDown = key;
    if (updateStick(key, down))
        return;
    for (const auto &pad : padKeys) {
        if (key != pad.key)
            continue;
        if (!event->key.repeat) {
            char line[40];
            std::snprintf(line, sizeof line, "PAD %s %d\n", pad.id, down ? 1 : 0);
            send(line);
        }
        return;
    }
    if (!down)
        return;
    switch (key) {
    case SDLK_UP:
    case SDLK_f:
        send("UP\n");
        break;
    case SDLK_DOWN:
    case SDLK_x:
        send("DOWN\n");
        break;
    case SDLK_LEFT:
    case SDLK_z:
        send("LEFT\n");
        break;
    case SDLK_RIGHT:
    case SDLK_c:
        send("RIGHT\n");
        break;
    case SDLK_RETURN:
    case SDLK_KP_ENTER:
        if (!event->key.repeat)
            send("ENTER\n");
        break;
    case SDLK_HOME:
        if (!event->key.repeat)
            send("HOME\n");
        break;
    case SDLK_ESCAPE:
        if (!event->key.repeat)
            send("ESC\n");
        break;
    case SDLK_TAB:
        if (!event->key.repeat)
            send("TAB\n");
        break;
    case SDLK_m:
        if (!event->key.repeat)
            send("M\n");
        break;
    case SDLK_F13:
        if (getenv("DS5_GALLERY_DIR"))
            send(("GALLERY " + galleryName + "\n").c_str());
        break;
    case SDLK_SPACE:
        if (!event->key.repeat)
            send("SPACE\n");
        break;
    }
}
extern "C" void ui_init() {
    if (screen) {
        // When the simulator's power switch requests a reset, start the
        // prototype again. Existing LVGL timers still drive this canvas.
        stopRenderer();
        received = 0;
        frameCount = 0;
        for (auto &stick : sticks)
            stick.held.fill(false);
        pixels.fill(0);
        lv_obj_invalidate(screen);
        startRenderer();
        return;
    }
    screen = lv_canvas_create(lv_screen_active());
    lv_canvas_set_buffer(screen, pixels.data(), width, height, 0x12); // LV_COLOR_FORMAT_RGB565
    std::atexit(stopRenderer);
    startRenderer();
    lv_timer_create(readFrames, 16, nullptr);
    if (getenv("DS5_GALLERY_DIR"))
        lv_timer_create(captureGallery, 12, nullptr);
    else if (getenv("DS5_CAPTURE_DIR"))
        lv_timer_create(captureDemo, 50, nullptr);
}
