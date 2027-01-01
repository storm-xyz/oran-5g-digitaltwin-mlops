FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      g++ \
      libns3-dev \
      pkg-config \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /sim
COPY oran_security_xapp_sim.cc oran_mid_sim_closedloop.cc /sim/

# Link dynamically against Ubuntu 24.04 precompiled ns-3.41 libraries (zero full ns-3 rebuild!)
RUN LIBS="$(ls /usr/lib/x86_64-linux-gnu/libns3*.so | sed 's|.*/lib||; s|\.so$||' | sed 's|^|-l|' | tr '\n' ' ')" \
    && g++ -O2 -std=c++20 oran_security_xapp_sim.cc -Wl,--no-as-needed $LIBS -o /sim/oran_security_xapp_sim \
    && g++ -O2 -std=c++20 oran_mid_sim_closedloop.cc -Wl,--no-as-needed $LIBS -o /sim/oran_mid_sim_closedloop

ENTRYPOINT ["/sim/oran_security_xapp_sim"]
