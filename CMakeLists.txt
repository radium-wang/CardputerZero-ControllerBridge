cmake_minimum_required(VERSION 3.16)
project(cardputerzero_ds5bridge VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(ALSA REQUIRED)
find_package(Threads REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(OPUS REQUIRED IMPORTED_TARGET opus)

add_executable(ds5bridge
    src/main.cpp
    src/USBGadget.cpp
    src/USBHID.cpp
    src/BTHID.cpp
    src/ALSARecord.cpp
)
target_compile_options(ds5bridge PRIVATE -fsigned-char -Wall -Wextra)
target_link_libraries(ds5bridge PRIVATE ALSA::ALSA PkgConfig::OPUS Threads::Threads)

install(TARGETS ds5bridge RUNTIME DESTINATION lib/cardputerzero-ds5bridge)

include(CTest)
if(BUILD_TESTING)
    add_executable(test_audio_frames tests/audio_frames.cpp)
    add_test(NAME audio_frames COMMAND test_audio_frames)
endif()
