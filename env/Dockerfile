# Based on InterCode ctf.Dockerfile (princeton-nlp/intercode). Changes: pinned ubuntu:22.04,
# added file/binutils/xxd, no git snapshot, solutions removed, no network needed at runtime.
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y bash python3 python3-pip psmisc bsdmainutils imagemagick git wget gcc sleuthkit netcat unzip curl gdb poppler-utils file binutils xxd \
 && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN pip3 install pycryptodome
COPY task_assets/. /ctf/
RUN find /ctf/ -type d -name solution -prune -exec rm -rf {} \;
WORKDIR /ctf
