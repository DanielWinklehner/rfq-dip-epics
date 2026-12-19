#ifndef vacuum_opta_tests_box_hpp
#define vacuum_opta_tests_box_hpp

// The PC build of VacuumOpta: vacuum_device.hpp with
//  - the transport of the sketch replaced by a line in memory (a received line goes through
//    LineBuffer as on the board, character by character, with its line feed; every reply is
//    kept), and
//  - the Board replaced by FakeBoard: the Opta's pins, and a model of the expansion and of the
//    library as their sources (Arduino_Opta_Blueprint 0.2.9) describe them:
//      * the library keeps the last outputs it tried to send (DigitalExpansion::msg_set_di()
//        stores them before the transfer, last_expansion_output) and sends them again after
//        every address assignment (DigitalExpansion::startUp()), together with the default
//        state and the timeout;
//      * the module sets its relays to the default state (all off) when it has received no
//        message for its timeout (OptaDigital::timer_callback()), and has no timeout after its
//        own power-on (OPTA_DIGITAL_WATCHTDOG_TIME_ms = 0xFFFF) until the library sends one;
//      * a module that powers up has all relays off (OptaDigital::begin()) and pulls DETECT
//        low until it has an address (Module::reset()).
// The loop of the sketch is step(): vacuum_opta::step() once, at a given time.

#include <new>
#include <stdint.h>
#include <string.h>
#include "../vacuum_device.hpp"

namespace box {

using namespace vacuum_opta;

static const char* FIRMWARE = "Dec  8 2026";   // stands for __DATE__

// ---- The fake hardware ----------------------------------------------------------------------

struct Module {
  bool plugged = true;        // on the bus (the plug between the modules is in)
  bool powered = true;
  Kind kind = Kind::RELAYS;
  uint8_t relays = 0;         // the contacts as they are
  uint16_t inputs = 0;        // the terminals I1..I16, bit k = I(k+1)
  uint16_t timeout_ms = 0xFFFF;
  uint32_t last_message = 0;
  bool wants_address = false; // DETECT low
};

class FakeBoard : public Board {
public:
  uint32_t now = 0;

  // The Opta
  uint8_t inputs = 0;
  bool relay[OPTA_RELAYS] = { false, false, false, false };
  bool lamp_in_use = false;

  // The modules on the bus. module[0] is the relay expansion the tests are about; further
  // entries only make up the list the library reports.
  Module module;
  uint8_t extra_count = 0;            // more modules after it in the library's list
  Kind extra_kind[4] = { Kind::OTHER, Kind::OTHER, Kind::OTHER, Kind::OTHER };
  bool module_first = true;           // module[0] first in the list, else after the extras

  // The library
  uint8_t listed = 0;                 // modules found by the last address assignment
  bool module_in_list = false;        // module[0] among them
  uint8_t last_sent = 0;              // last_expansion_output of the library
  bool startup_restores = true;       // DigitalExpansion::startUp() reaches the module
  uint16_t timeout_to_send = EXPANSION_TIMEOUT_MS;   // what setDefault() stored

  // Faults to inject
  int fail_writes = 0;                // the next n writes get no answer (the module ignores them)
  int lose_acks = 0;                  // the next n writes are carried out, their answer is lost
  int fail_reads = 0;

  // Counters
  int writes = 0, reads = 0, discovers = 0;

  bool reachable() const { return module.plugged && module.powered; }

  // The module's own timeout, run by the tests before each pass
  void tick(uint32_t t)
  {
    now = t;
    if (module.powered && module.timeout_ms != 0xFFFF &&
        static_cast<uint32_t>(t - module.last_message) >= module.timeout_ms) {
      module.relays = 0;
      module.last_message = t;       // the module's counter starts again
    }
  }

  void power_cycle_module()
  {
    module.relays = 0;
    module.timeout_ms = 0xFFFF;
    module.wants_address = true;
    module.last_message = now;
  }

  // ---- Board -------------------------------------------------------------------------------

  uint8_t opta_inputs() override { return inputs; }

  void opta_relay(uint8_t r, bool on) override
  {
    if (r < OPTA_RELAYS)
      relay[r] = on;
  }

  void expansion_lamp(bool in_use) override { lamp_in_use = in_use; }

  bool expansion_restarted() override { return module.plugged && module.wants_address; }

  void expansion_discover() override
  {
    ++discovers;
    module_in_list = reachable();
    listed = static_cast<uint8_t>((module_in_list ? 1 : 0) + extra_count);
    if (reachable()) {
      module.wants_address = false;
      if (startup_restores) {
        module.timeout_ms = timeout_to_send;
        module.relays = last_sent;
        module.last_message = now;
      }
    }
  }

  uint8_t expansion_count() override { return listed; }

  uint8_t module_index() const
  {
    return module_first ? 0 : extra_count;
  }

  bool module_listed() const { return module_in_list; }

  Kind expansion_kind(uint8_t index) override
  {
    if (index >= listed)
      return Kind::OTHER;
    if (module_listed() && index == module_index())
      return module.kind;
    const uint8_t extra = (module_listed() && module_first) ? index - 1 : index;
    return extra < 4 ? extra_kind[extra] : Kind::OTHER;
  }

  bool expansion_write(uint8_t index, uint8_t relays) override
  {
    ++writes;
    // The library writes to any digital expansion (DigitalExpansion); which kind may be used
    // is the firmware's choice, not the fake's.
    if (index >= listed || !module_listed() || index != module_index() ||
        module.kind == Kind::OTHER)
      return false;
    last_sent = relays;                 // stored before the transfer, as msg_set_di()
    if (!reachable())
      return false;
    if (fail_writes > 0) {
      --fail_writes;
      return false;
    }
    module.relays = relays;
    module.last_message = now;
    if (lose_acks > 0) {
      --lose_acks;
      return false;
    }
    return true;
  }

  bool expansion_read(uint8_t index, uint16_t& in) override
  {
    ++reads;
    if (index >= listed || !module_listed() || index != module_index() || !reachable() ||
        module.kind == Kind::OTHER)
      return false;
    if (fail_reads > 0) {
      --fail_reads;
      return false;
    }
    module.last_message = now;
    in = module.inputs;
    return true;
  }
};

static FakeBoard g_board;

// ---- The line ---------------------------------------------------------------------------------

static mist1::com1::LineBuffer<IN_BUFFER> g_rx;
static const char* g_pending = nullptr;        // line to deliver (without its line feed)
static size_t g_pending_pos = 0;

static char g_replies[8][OUT_BUFFER + 1];
static int g_reply_count = 0;

static char* transport_read()
{
  while (g_pending != nullptr) {
    char c;
    if (g_pending[g_pending_pos] != '\0') {
      c = g_pending[g_pending_pos++];
    } else {
      c = '\n';
      g_pending = nullptr;
    }
    if (g_rx.feed(c))
      return g_rx.take();
  }
  return g_rx.none();
}

static void transport_write(char* line)
{
  if (g_reply_count < 8) {
    strncpy(g_replies[g_reply_count], line, OUT_BUFFER);
    g_replies[g_reply_count][OUT_BUFFER] = '\0';
  }
  ++g_reply_count;
}

// A fresh SerialDevice, as after a restart of the board (its clock, stream and timeout state)
static void renew_device()
{
  device.~SerialDevice();
  new (&device) mist1::com1::SerialDevice<OUT_BUFFER, CHANNELS>(io, channels);
}

// Restart of the Opta at time now_ms: what the sketch's setup() does after the library's
// begin() (which is the address assignment, with the library's last outputs at 0 after the
// restart). The module keeps whatever its relays were unless the assignment reaches it.
// `read` and `write`: the transport (T35: the lines of net_lines.hpp instead of the line here).
static void restart(uint32_t now_ms, uint32_t ioc_timeout_ms = IOC_TIMEOUT_MS,
                    ReadFunc read = &transport_read, WriteFunc write = &transport_write)
{
  g_rx.reset();
  g_pending = nullptr;
  g_reply_count = 0;
  for (uint8_t r = 0; r < OPTA_RELAYS; ++r)
    g_board.relay[r] = false;          // setup() writes the relay pins low first
  g_board.last_sent = 0;               // a static of the library, zero after a restart
  g_board.tick(now_ms);
  g_board.expansion_discover();        // OptaController.begin()
  renew_device();
  vacuum_opta::begin(g_board, read, write, FIRMWARE, ioc_timeout_ms, now_ms);
}

// A board as new: one D1608E, plugged and powered, all off, no faults.
static void power_on(uint32_t now_ms, uint32_t ioc_timeout_ms = IOC_TIMEOUT_MS,
                     ReadFunc read = &transport_read, WriteFunc write = &transport_write)
{
  g_board = FakeBoard();
  g_board.module.wants_address = true;
  g_board.module.last_message = now_ms;
  restart(now_ms, ioc_timeout_ms, read, write);
}

// One pass of loop() at time now_ms with, optionally, a received line (nullptr: nothing).
// Returns the number of replies; they are in g_replies.
static int step(uint32_t now_ms, const char* line)
{
  g_reply_count = 0;
  g_pending = line;
  g_pending_pos = 0;
  g_board.tick(now_ms);
  vacuum_opta::step(now_ms);
  return g_reply_count;
}

} // namespace box

#endif
