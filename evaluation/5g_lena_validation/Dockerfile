# Multi-stage Docker build for REAL 5G-LENA (ns-3.42 + nr v3.1) 5G NR gNB validation.
# Compiles ONLY the minimal required modules (no tests/examples) to keep build fast & small.
FROM ubuntu:24.04 AS builder

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      g++ cmake ninja-build git python3 pkg-config ca-certificates \
      libsqlite3-dev libxml2-dev libeigen3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN git clone --depth 1 --branch ns-3.42 https://gitlab.com/nsnam/ns-3-dev.git ns3 \
    && git clone --depth 1 --branch 5g-lena-v3.1.y https://gitlab.com/cttc-lena/nr.git ns3/contrib/nr

WORKDIR /src/ns3
ARG BUILD_JOBS=4
RUN ./ns3 configure --build-profile=release --disable-examples --disable-tests \
      --enable-modules=nr,lte,flow-monitor,internet,point-to-point,applications,mobility,antenna,buildings,traffic-control,config-store \
      -- -G Ninja \
    && cmake --build cmake-cache -j ${BUILD_JOBS}

COPY oran_nr_gnb_sim.cc /src/ns3/scratch/oran_nr_gnb_sim.cc
RUN ./ns3 configure --build-profile=release --disable-examples --disable-tests \
      --enable-modules=nr,lte,flow-monitor,internet,point-to-point,applications,mobility,antenna,buildings,traffic-control,config-store \
      -- -G Ninja \
    && cmake --build cmake-cache --target scratch_oran_nr_gnb_sim -j ${BUILD_JOBS} \
    && mkdir -p /out/lib \
    && cp build/scratch/ns3.42-oran_nr_gnb_sim /out/oran_nr_gnb_sim \
    && cp -a build/lib/libns3*.so* /out/lib/

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      libstdc++6 libgcc-s1 libsqlite3-0 libxml2 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /out/oran_nr_gnb_sim /sim/oran_nr_gnb_sim
COPY --from=builder /out/lib/ /usr/local/lib/
RUN ldconfig
ENTRYPOINT ["/sim/oran_nr_gnb_sim"]
