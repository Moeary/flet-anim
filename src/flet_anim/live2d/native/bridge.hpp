#pragma once

#include <Live2DCubismCore.hpp>

#include <string>

namespace flet {
typedef void* (*Resolver)(const char* name);
bool open_core(Resolver resolve, std::string& missing);
}  // namespace flet
