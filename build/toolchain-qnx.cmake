# CMake toolchain file for QNX 8.0 via qcc (secondary build front-end).
# Use: cmake -S . -B out -DCMAKE_TOOLCHAIN_FILE=build/toolchain-qnx.cmake
# Requires ~/qnx800/qnxsdp-env.sh to be sourced so qcc is on PATH.
set(CMAKE_SYSTEM_NAME QNX)
set(PATHFUZZ_QNX_ARCH gcc_ntox86_64 CACHE STRING "qcc variant")
set(CMAKE_C_COMPILER qcc)
set(CMAKE_C_COMPILER_TARGET ${PATHFUZZ_QNX_ARCH})
set(CMAKE_C_FLAGS_INIT "-V${PATHFUZZ_QNX_ARCH} -Wall -Wextra")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
