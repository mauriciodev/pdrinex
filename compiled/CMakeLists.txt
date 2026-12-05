cmake_minimum_required(VERSION 3.20)
project(pdrinex_compiled LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(PDRINEX_SANITIZE "Build with AddressSanitizer + UndefinedBehaviorSanitizer (GCC/Clang)" OFF)
option(PDRINEX_HARDEN "Enable standard-library bounds checks (_GLIBCXX_ASSERTIONS / libc++ hardening)" OFF)

# pybind11 comes from build-system.requires (pyproject.toml), so builds need no network.
# For a plain CMake build, pass -Dpybind11_DIR="$(python -m pybind11 --cmakedir)".
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(_core MODULE cpp/rinex_reader.cpp cpp/crinex.cpp)

if(MSVC)
    target_compile_options(_core PRIVATE /W4)
else()
    target_compile_options(_core PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow)
endif()

if(PDRINEX_HARDEN)
    target_compile_definitions(_core PRIVATE
        _GLIBCXX_ASSERTIONS
        _LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_EXTENSIVE)
endif()

if(PDRINEX_SANITIZE AND NOT MSVC)
    target_compile_options(_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer
                                         -fno-sanitize-recover=undefined)
    target_link_options(_core PRIVATE -fsanitize=address,undefined)
endif()

install(TARGETS _core LIBRARY DESTINATION pdrinex_compiled)
