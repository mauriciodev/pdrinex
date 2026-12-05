cmake_minimum_required(VERSION 3.20)
project(pdrinex LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# pybind11 comes from build-system.requires (pyproject.toml), so builds need no network.
# For a plain CMake build, pass -Dpybind11_DIR="$(python -m pybind11 --cmakedir)".
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(_core MODULE cpp/rinex_reader.cpp)

install(TARGETS _core LIBRARY DESTINATION pdrinex)
