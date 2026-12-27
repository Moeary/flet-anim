cmake_minimum_required(VERSION 3.22)
project(flet_anim_wallpaper LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)
if(NOT ANDROID)
    message(FATAL_ERROR "Use scripts/tools/build_android_wallpaper.py with the Android NDK")
endif()

# These are the same ABI 2 bridges and pinned runtime sources as the desktop wheels.
set(library "${CMAKE_CURRENT_SOURCE_DIR}/../../src/flet_anim")
foreach(family IN ITEMS 38 40 41 42 43)
    set(runtime "${DEPS}/spine${family}")
    file(GLOB sources CONFIGURE_DEPENDS "${runtime}/src/spine/*.cpp")
    add_library(fletspine${family} SHARED "${library}/spine/native/bridge.cpp" ${sources})
    target_include_directories(fletspine${family} PRIVATE "${runtime}/include")
    target_compile_definitions(fletspine${family} PRIVATE FAMILY=${family})
    target_compile_options(fletspine${family} PRIVATE "-ffile-prefix-map=${runtime}=spine-cpp")
endforeach()

# Use the SDK's GLES shaders and the system GLES entry points. The desktop
# bridge uses the same header name to supply a dynamically resolved GL table.
set(framework "${DEPS}/framework/src")
file(GLOB shaders CONFIGURE_DEPENDS "${framework}/Rendering/OpenGL/Shaders/StandardES/*")
set(embedded "")
foreach(shader IN LISTS shaders)
    get_filename_component(name "${shader}" NAME)
    file(READ "${shader}" text)
    string(APPEND embedded "{\"${name}\", R\"GLSL(${text})GLSL\"},\n")
endforeach()
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/shaders.inc" CONTENT "${embedded}")
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/GL/glew.h"
    CONTENT "#pragma once\n#include <GLES2/gl2.h>\n#define FLET_GL(X)\n")
file(GLOB framework_sources CONFIGURE_DEPENDS
    "${framework}/*.cpp" "${framework}/Effect/*.cpp" "${framework}/Id/*.cpp"
    "${framework}/Math/*.cpp" "${framework}/Model/*.cpp" "${framework}/Motion/*.cpp"
    "${framework}/Physics/*.cpp" "${framework}/Rendering/*.cpp"
    "${framework}/Rendering/OpenGL/*.cpp" "${framework}/Type/*.cpp" "${framework}/Utils/*.cpp")
add_library(fletwall SHARED
    "${library}/live2d/native/bridge.cpp" "${library}/live2d/native/core.cpp"
    ${framework_sources} wallpaper.cpp)
target_include_directories(fletwall PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${framework}" "${DEPS}/core/include")
target_compile_definitions(fletwall PRIVATE CSM_TARGET_ANDROID_ES2)
target_compile_options(fletwall PRIVATE "-ffile-prefix-map=${DEPS}=runtime")
target_link_libraries(fletwall GLESv2 log dl)
