# Unified single-shared-apt-layer image for REAL srsRAN Project (gNB) + srsRAN_4G (srsUE ZMQ)
# + Open5GS 5G Core (precompiled via ppa:open5gs/latest — avoids 20-min Core source build!).
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

# Shared apt layer (1 download for gNB + srsUE + Open5GS + net tools!)
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg software-properties-common \
      cmake make ninja-build git pkg-config gcc g++ \
      libfftw3-dev libmbedtls-dev libboost-dev libboost-program-options-dev libboost-system-dev \
      libboost-thread-dev libconfig++-dev libsctp-dev libzmq3-dev libczmq-dev \
      libyaml-cpp-dev libpcsclite-dev libdw-dev libbfd-dev libnghttp2-dev \
      iproute2 iputils-ping iperf3 iptables procps python3-minimal \
    && add-apt-repository -y ppa:open5gs/latest \
    && apt-get update && apt-get install -y --no-install-recommends open5gs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
ARG BUILD_JOBS=4

# 1. Build ONLY srsRAN Project gNB (release_24_10, ZMQ enabled, zero tests/benchmarks)
# Keep gtest install in this layer so the large shared apt layer above stays 100% cached.
RUN apt-get update && apt-get install -y --no-install-recommends libgtest-dev && rm -rf /var/lib/apt/lists/* \
    && git clone --depth 1 --branch release_24_10 https://github.com/srsran/srsRAN_Project.git \
    && mkdir -p srsRAN_Project/build && cd srsRAN_Project/build \
    && cmake -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_EXPORT=OFF -DENABLE_ZEROMQ=ON \
         -DBUILD_TESTING=OFF -DBUILD_TESTS=OFF .. \
    && cmake --build . --target gnb -j ${BUILD_JOBS} \
    && cp apps/gnb/gnb /usr/local/bin/gnb \
    && cd /src && rm -rf srsRAN_Project

# 2. Build ONLY srsUE from srsRAN_4G (release_23_11, ZMQ enabled)
RUN git clone --depth 1 --branch release_23_11 https://github.com/srsran/srsRAN_4G.git \
    && mkdir -p srsRAN_4G/build && cd srsRAN_4G/build \
    && cmake -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_ZEROMQ=ON \
         -DENABLE_GUI=OFF -DENABLE_UHD=OFF -DBUILD_TESTING=OFF \
         -DCMAKE_CXX_FLAGS="-Wno-error=array-bounds -Wno-error=stringop-overread -Wno-error=dangling-reference" \
         -DCMAKE_C_FLAGS="-Wno-error=array-bounds" .. \
    && cmake --build . --target srsue srsran_rf_zmq -j ${BUILD_JOBS} \
    && cp srsue/src/srsue /usr/local/bin/srsue \
    && find . -name '*.so*' -exec cp -a {} /usr/local/lib/ \; \
    && ldconfig \
    && ls -la /usr/local/lib/libsrsran_rf_zmq.so* \
    && cd /src && rm -rf srsRAN_4G

COPY gnb_zmq.yml ue_zmq.conf run_srsran_e2e.sh /opt/oran5g/
RUN chmod +x /opt/oran5g/run_srsran_e2e.sh

WORKDIR /opt/oran5g
ENTRYPOINT ["/opt/oran5g/run_srsran_e2e.sh"]
