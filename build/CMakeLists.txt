# Optional CMake front-end for the target-side drivers (see build_plan.md).
# The authoritative build is the QNX recursive Makefiles under drivers/.
cmake_minimum_required(VERSION 3.20)
project(pathfuzz_targets C)

# Clean twin.
add_executable(sensor_rm ${CMAKE_SOURCE_DIR}/../drivers/sensor_rm/sensor_rm.c)
target_include_directories(sensor_rm PRIVATE ${CMAKE_SOURCE_DIR}/../drivers/sensor_rm)

# One target per planted case.
foreach(n RANGE 1 10)
  add_executable(sensor_rm_p${n} ${CMAKE_SOURCE_DIR}/../drivers/sensor_rm/sensor_rm.c)
  target_compile_definitions(sensor_rm_p${n} PRIVATE PLANT_${n})
  target_include_directories(sensor_rm_p${n} PRIVATE ${CMAKE_SOURCE_DIR}/../drivers/sensor_rm)
endforeach()
