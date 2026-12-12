# Tests of VacuumOpta on a PC (R2 of task T33). No board needed.
#
#   make          a) the device through libcom1 against a fake Opta and a fake expansion
#                    (test_device.cpp)
#                    and (T35) the lines of net_lines.hpp: USB and TCP clients at once against
#                    a fake network (test_lines.cpp, wire.hpp)
#                 b) conversation.txt replayed: each received line and the replies the file
#                    expects, compared line by line (replay_device.cpp), over T33's transport,
#                    over USB and over a TCP client through net_lines.hpp
#                 c) the read-only probe ../vacuum_opta_probe.py against a fake device on a
#                    pseudo terminal (test_probe.py; Linux, python3)
#   make clean
#
# In a container, from the repository's root:
#   docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/repo" -w /repo/AVR/devices/VacuumOpta/tests \
#       mist2-tools:dev make
#
# Flags as AVR/devices/InterlockOpta/tests: -Wall -Wextra -Werror, address and UB sanitizers,
# gnu++11 and c++17; plus gnu++14 with -funsigned-char, what the Opta's core compiles sketches
# with (variants/OPTA/cxxflags.txt). LIBCOM1_USE_DTOSTRE is left to the library: 0 on a PC as on
# the Opta (%g).

CXX      ?= g++

ROOT     := ../../../..
LIB      := $(ROOT)/AVR/libcom1
UTIL     := $(ROOT)/AVR/libutil

INCLUDES := -I$(LIB) -I$(UTIL)
WARNINGS := -Wall -Wextra -Wno-unused-function -Wno-missing-field-initializers
SANITIZE := -fsanitize=address,undefined -fno-sanitize-recover=all
HEADERS  := ../vacuum_device.hpp ../net_lines.hpp box.hpp wire.hpp check.hpp \
            $(wildcard $(LIB)/*.hpp) $(wildcard $(UTIL)/*.hpp)

CONFIGS  := gnu++11 gnu++14u c++17
BUILD    := build

flags_gnu++11  := -std=gnu++11
flags_gnu++14u := -std=gnu++14 -funsigned-char
flags_c++17    := -std=c++17

TESTS   := test_device test_lines
BINS    := $(foreach c,$(CONFIGS),$(foreach t,$(TESTS),$(BUILD)/$(t)_$(c)))
REPLAYS := $(foreach c,$(CONFIGS),$(BUILD)/replay_device_$(c))

.PHONY: all test replay probe clean
all: test replay probe

PYTHON ?= python3
probe: test_probe.py ../vacuum_opta_probe.py
	$(PYTHON) -I test_probe.py

test: $(BINS)
	@for t in $(BINS); do echo "== $$t"; ./$$t || exit 1; done
	@echo "a) all configurations passed."

replay: $(REPLAYS) conversation.txt
	@for t in $(REPLAYS); do for v in direct usb tcp; do echo "== $$t conversation.txt $$v"; ./$$t conversation.txt $$v > $$t.$$v.txt || { cat $$t.$$v.txt; exit 1; }; tail -n 1 $$t.$$v.txt; done; done
	@echo "b) conversation.txt: every reply as expected, all configurations, all transports."

define build_rule
$(BUILD)/$(1)_$(2): $(1).cpp $(HEADERS) | $(BUILD)
	$$(CXX) $$(flags_$(2)) -O1 -g $$(WARNINGS) -Werror $$(SANITIZE) $$(INCLUDES) $$< -o $$@
endef
$(foreach c,$(CONFIGS),$(foreach t,$(TESTS) replay_device,$(eval $(call build_rule,$(t),$(c)))))

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD)
