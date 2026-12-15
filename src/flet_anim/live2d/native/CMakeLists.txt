cmake_minimum_required(VERSION 3.20)
project(flet_cubism LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT EXISTS "${CUBISM_FRAMEWORK}/src/CubismFramework.cpp")
  message(FATAL_ERROR "CUBISM_FRAMEWORK must contain the Cubism Native Framework")
endif()
if(NOT EXISTS "${CUBISM_CORE}/include/Live2DCubismCore.h")
  message(FATAL_ERROR "CUBISM_CORE must be the Core folder of a Cubism SDK for Native")
endif()
set(framework "${CUBISM_FRAMEWORK}/src")
file(GLOB sources CONFIGURE_DEPENDS "${framework}/*.cpp" "${framework}/Effect/*.cpp"
  "${framework}/Id/*.cpp" "${framework}/Math/*.cpp" "${framework}/Model/*.cpp"
  "${framework}/Motion/*.cpp" "${framework}/Physics/*.cpp" "${framework}/Rendering/*.cpp"
  "${framework}/Rendering/OpenGL/*.cpp" "${framework}/Type/*.cpp" "${framework}/Utils/*.cpp")

# Embed the GLSL 1.20 shaders. The bridge then needs no files at run time.
file(GLOB shaders CONFIGURE_DEPENDS "${framework}/Rendering/OpenGL/Shaders/Standard/*")
set(embedded "")
foreach(shader IN LISTS shaders)
  get_filename_component(name "${shader}" NAME)
  file(READ "${shader}" text)
  string(APPEND embedded "{\"${name}\", R\"GLSL(${text})GLSL\"},\n")
endforeach()
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/shaders.inc" "${embedded}")

add_library(flet_cubism SHARED bridge.cpp core.cpp ${sources})
# Our GL/ headers come first and replace GLEW, for which the Linux branch is
# the one without further platform code. It is used on every system.
target_include_directories(flet_cubism PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}"
  "${CMAKE_CURRENT_BINARY_DIR}" "${framework}" "${CUBISM_CORE}/include")
target_compile_definitions(flet_cubism PRIVATE CSM_TARGET_LINUX_GL)
set_target_properties(flet_cubism PROPERTIES PREFIX "" CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN ON)
include(CheckCXXCompilerFlag)
check_cxx_compiler_flag("-ffile-prefix-map=a=b" FLET_HAS_PREFIX_MAP)
if(FLET_HAS_PREFIX_MAP)
  target_compile_options(flet_cubism PRIVATE
    "-ffile-prefix-map=${CUBISM_FRAMEWORK}=CubismNativeFramework"
    "-ffile-prefix-map=${CUBISM_CORE}=Core"
    "-ffile-prefix-map=${CMAKE_CURRENT_SOURCE_DIR}=flet_anim/live2d/native")
endif()
if(MINGW)
  target_link_options(flet_cubism PRIVATE -static -static-libgcc -static-libstdc++)
  include(CheckLinkerFlag)
  check_linker_flag(CXX "LINKER:--no-insert-timestamp" FLET_NO_TIMESTAMP)
  if(FLET_NO_TIMESTAMP)
    target_link_options(flet_cubism PRIVATE "LINKER:--no-insert-timestamp")
  endif()
endif()
if(MSVC)
  target_compile_options(flet_cubism PRIVATE /utf-8)
endif()
install(TARGETS flet_cubism RUNTIME DESTINATION . LIBRARY DESTINATION .)
