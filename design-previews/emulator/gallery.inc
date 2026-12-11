// Script the official SDL keyboard. All images are read from the presented
// native window and sampled at the center of each logical LCD pixel.
struct GalleryView {
    std::string name;
    std::vector<SDL_Keycode> keys;
};
std::string galleryName;
std::vector<GalleryView> galleryViews() {
    if (getenv("DS5_KEY_CHECK")) {
        auto taps = [](size_t count) { return std::vector<SDL_Keycode>(count, SDLK_TAB); };
        return {
            {"keys-home-closed-five", taps(5)}, {"keys-home-open-five", {SDLK_ESCAPE}},
            {"keys-home-closed-again", {SDLK_ESCAPE}}, {"keys-home-closed-twelve", taps(12)},
            {"keys-home-open-twelve", {SDLK_ESCAPE}}, {"keys-home-open-drawer", taps(12)},
            {"keys-test-closed-start", {SDLK_DOWN, SDLK_DOWN, SDLK_ESCAPE}},
            {"keys-test-closed-ten", taps(10)}, {"keys-feedback-closed-eleven", {SDLK_TAB}},
            {"keys-test-closed-hold", {SDLK_F15}}, {"keys-test-closed-release", {SDLK_F16}},
            {"keys-gyro-closed-start", {SDLK_m}}, {"keys-gyro-closed-twelve", taps(12)},
            {"keys-test-closed-escape", {SDLK_ESCAPE}}, {"keys-feedback-closed-start", {SDLK_TAB}},
            {"keys-feedback-closed-ten", taps(10)}, {"keys-feedback-open-finish", {SDLK_ESCAPE}},
        };
    }
    std::vector<GalleryView> views{
        {"home", {}}, {"menu-open", {SDLK_ESCAPE}}, {"menu-pad", {SDLK_DOWN}},
        {"menu-test", {SDLK_DOWN}}, {"menu-close", {SDLK_ESCAPE}},
        {"management", {SDLK_HOME, SDLK_UP, SDLK_HOME}}, {"drawer", {SDLK_HOME}},
    };
    bool first = true;
    for (const std::string model : {"ds5", "edge", "joycon", "pro"}) {
        views.push_back({model + "-2d", first ? std::vector<SDL_Keycode>{SDLK_DOWN, SDLK_HOME}
                                             : std::vector<SDL_Keycode>{SDLK_ESCAPE, SDLK_RIGHT}});
        first = false;
        views.push_back({model + "-front", {SDLK_m}});
        views.push_back({model + "-oblique", {SDLK_RIGHT, SDLK_RIGHT, SDLK_RIGHT, SDLK_RIGHT, SDLK_UP, SDLK_UP}});
        std::vector<SDL_Keycode> side(9, SDLK_RIGHT);
        side.insert(side.begin(), SDLK_RETURN); // reset pitch and yaw before the true side view
        views.push_back({model + "-side", side});
        views.push_back({model + "-back", std::vector<SDL_Keycode>(9, SDLK_RIGHT)});
    }
    views.push_back({"feedback", {SDLK_ESCAPE, SDLK_RIGHT, SDLK_TAB}});
    views.push_back({"diagnostics", {SDLK_HOME, SDLK_DOWN, SDLK_HOME}});
    return views;
}

bool readGalleryLCD(std::vector<unsigned char> &lcd, const std::string &shell = {}) {
    int w = 0, h = 0;
    std::vector<unsigned char> window;
    lcd.resize(width * height * 4);
    if (!readWindow(window, w, h))
        return false;
    if (!shell.empty() && !writePNG(shell, window, w, h))
        return false;
    for (int y = 0; y < height; ++y) {
        const int sy = (60 + 2 * y + 1) * h / 840;
        for (int x = 0; x < width; ++x) {
            const int sx = (323 + 2 * x + 1) * w / 1280;
            std::memcpy(&lcd[(y * width + x) * 4], &window[(sy * w + sx) * 4], 4);
        }
    }
    return true;
}

// The tape stores only changes that actually reached the SDL renderer, with
// their native timestamps. Sampling the window never requests a browser frame.
void recordMenu(const std::string &dir, const std::string &scene, Uint32 now, bool finish = false) {
    static FILE *tape = nullptr;
    static std::vector<unsigned char> previous;
    if (!tape) {
        tape = std::fopen((dir + "/.menu.rgba").c_str(), "wb");
        if (!tape) { fail("Cannot open the LCD animation recording"); return; }
    }
    if (finish) {
        std::fwrite(&now, sizeof now, 1, tape);
        std::fclose(tape);
        tape = nullptr;
        return;
    }
    std::vector<unsigned char> frame;
    if (!readGalleryLCD(frame) || frame == previous) return;
    const uint32_t size = static_cast<uint32_t>(frame.size());
    std::fwrite(&now, sizeof now, 1, tape);
    std::fwrite(&size, sizeof size, 1, tape);
    std::fwrite(frame.data(), size, 1, tape);
    std::fprintf(stderr, "[LCD] %s %u ms\n", scene.c_str(), now);
    previous.swap(frame);

}
void captureGallery(lv_timer_t *) {
    static const auto views = galleryViews();
    static const std::string dir = getenv("DS5_GALLERY_DIR");
    static size_t index = 0;
    static Uint32 started = SDL_GetTicks(), settled = 0;
    const Uint32 now = SDL_GetTicks();
    if (index >= views.size())
        return;
    const auto &view = views[index];
    const bool menu = view.name.rfind("menu-", 0) == 0;
    const bool keyCheck = getenv("DS5_KEY_CHECK") != nullptr;
    if (menu) recordMenu(dir, view.name, now);
    if (now - started > 18000) {
        std::fprintf(stderr, "[DS5] Gallery timed out at %s\n", view.name.c_str());
        fail("The expected gallery frame did not reach SDL");
        return;
    }
    if (!frameCount)
        return;
    if (galleryName != view.name) {
        galleryName = view.name;
        for (auto key : view.keys) {
            // The cap marked ESC/HOME in the top-left of the official skin.
            if (keyCheck && (key == SDLK_TAB || key == SDLK_F15 || key == SDLK_F16)) {
                if (key != SDLK_F16) pushShellKey(1201, 385, true);
                if (key != SDLK_F15) pushShellKey(1201, 385, false);
                continue;
            }
            if ((menu || keyCheck) && key == SDLK_ESCAPE) {
                pushShellKey(85, 385, true);
                pushShellKey(85, 385, false);
                continue;
            }
            pushKeyboardKey(key, true);
            pushKeyboardKey(key, false);
        }
        pushKeyboardKey(SDLK_F13, true);
        pushKeyboardKey(SDLK_F13, false);
        return;
    }
    const std::string marker = dir + "/." + view.name + ".ready";
    FILE *file = std::fopen(marker.c_str(), "r");
    if (!file)
        return;
    unsigned expected = 0;
    const bool valid = std::fscanf(file, "%u", &expected) == 1;
    std::fclose(file);
    uint32_t actual = 2166136261u;
    for (const auto byte : pixels)
        actual = (actual ^ byte) * 16777619u;
    if (!valid || actual != expected) {
        settled = 0;
        return;
    }
    if (!settled) {
        const bool held = view.name == "keys-test-closed-hold";
        settled = now + (held ? 1400 : (menu || view.name == "home" ? 450 : 100));
        if (view.name == "home") recordMenu(dir, view.name, now);
        return;
    }
    if (now < settled)
        return;
    if (view.name == "menu-close") recordMenu(dir, view.name, now, true);
    std::vector<unsigned char> lcd;
    const std::string shell = view.name == "ds5-oblique" ? dir + "/emulator.png" : "";
    if (!menu && (!readGalleryLCD(lcd, shell) || !writePNG(dir + "/" + view.name + ".png", lcd, width, height))) {
        fail("Could not capture the native window");
        return;
    }
    ++index;
    settled = 0;
    started = now;
    if (index == views.size())
        quit();
}
