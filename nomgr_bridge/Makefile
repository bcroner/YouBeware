# Builds the bridge against NOMGR's own sources.
# Point NOMGR_DIR at another checkout to test a NOMGR change.
CXX       ?= g++
CXXFLAGS  ?= -std=c++17 -O2 -Wall
NOMGR_DIR ?= ../third_party/NOMGR

NOMGR_SRC = $(addprefix $(NOMGR_DIR)/,NOMGR.cpp sat2.cpp structural_check.cpp vault_check.cpp triggerable.cpp)

nomgr_bridge: bridge.cpp $(NOMGR_SRC)
	$(CXX) $(CXXFLAGS) -pthread -I$(NOMGR_DIR) -o $@ $^

clean:
	rm -f nomgr_bridge
.PHONY: clean
