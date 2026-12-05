cmake_minimum_required(VERSION 3.20)
project(rinex_reader LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

include(FetchContent)

FetchContent_Declare(
    pybind11
    GIT_REPOSITORY https://github.com/pybind/pybind11.git
    GIT_TAG v2.12.0
)
FetchContent_MakeAvailable(pybind11)

# Core library
add_library(rinex_reader_lib STATIC
    src/rinex_reader.cpp
)
target_include_directories(rinex_reader_lib PUBLIC src)

# Python extension
pybind11_add_module(rinex_reader MODULE
    src/rinex_reader.cpp
)

target_link_libraries(rinex_reader
    PRIVATE
        pybind11::pybind11       # <-- FIX HERE
        rinex_reader_lib
)

install(TARGETS rinex_reader LIBRARY DESTINATION .)
