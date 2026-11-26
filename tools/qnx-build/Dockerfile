# Slim variant of gitlab.com/qnx/projects/docker-mac (commit e2b8d0a, 2025-04-29).
# Same base (ubuntu:20.04, linux/amd64) and same user layout, without the ROS2 / pip / CMake
# layers we don't need for qcc, mkqnximage and traceprinter. Saves ~2 GB and a long emulated build.
FROM ubuntu:20.04

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      locales ca-certificates bash make file python3 openssh-client rsync net-tools sudo less xz-utils \
    && locale-gen en_US.UTF-8 && rm -rf /var/lib/apt/lists/*
ENV LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8 LANGUAGE=en_US.UTF-8

ARG USER_NAME
ARG GROUP_NAME
ARG USER_ID
ARG GROUP_ID
RUN getent group ${GROUP_NAME} || groupadd --gid ${GROUP_ID} ${GROUP_NAME}; \
    useradd --uid ${USER_ID} --gid ${GROUP_ID} --no-log-init --create-home ${USER_NAME}
USER ${USER_NAME}
WORKDIR /home/${USER_NAME}
# The SDP env is sourced when present (it appears after the owner installs SDP 8.0 + Linux host tools in QSC).
RUN echo '[ -f "$HOME/qnx800/qnxsdp-env.sh" ] && . "$HOME/qnx800/qnxsdp-env.sh"' >> /home/${USER_NAME}/.bashrc
CMD ["/bin/bash"]
