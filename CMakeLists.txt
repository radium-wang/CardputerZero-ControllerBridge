cmake_minimum_required(VERSION 3.16)
project(cardputerzero_controllerbridge VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(ALSA REQUIRED)
find_package(Threads REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(OPUS REQUIRED IMPORTED_TARGET opus)

add_executable(controllerbridge
    src/main.cpp
    src/USBGadget.cpp
    src/USBHID.cpp
    src/BTHID.cpp
    src/ALSARecord.cpp
)
target_compile_options(controllerbridge PRIVATE -fsigned-char -Wall -Wextra)
target_link_libraries(controllerbridge PRIVATE ALSA::ALSA PkgConfig::OPUS Threads::Threads)

install(TARGETS controllerbridge RUNTIME DESTINATION lib/cardputerzero-controllerbridge)

add_library(render SHARED device/render.c)
set_target_properties(render PROPERTIES PREFIX "")
target_link_libraries(render PRIVATE m)

include(CTest)
if(BUILD_TESTING)
    add_executable(test_audio_frames tests/audio_frames.cpp)
    add_test(NAME audio_frames COMMAND test_audio_frames)
endif()
