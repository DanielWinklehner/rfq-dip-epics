#ifndef vacuum_opta_vacuum_device_hpp
#define vacuum_opta_vacuum_device_hpp

// The device VacuumOpta as the IOC sees it, without pins, without Serial and without the
// expansion's library: an Arduino Opta Lite (AFX00003) with one relay expansion Opta Ext D1608E
// (AFX00005). The sketch (VacuumOpta.ino) and the PC tests (tests/) include this header once
// each; it holds the state of the device in variables of that one translation unit. What touches
// the hardware goes through the interface Board below: the sketch implements it with the Opta's
// pins and the library Arduino_Opta_Blueprint, the tests with a fake.
//
// Plain channels (D9 of task T33): the firmware knows nothing of valves or pumps. Which relay is
// a valve and which input a switch is the IOC database's business.
//
// Channels, in this order (the order of the "A" reply; the contract with the IOC side, T34):
//   index  0.. 7  s1..s8  read, set  relays 1 to 8 of the D1608E    1 = on (contact closed)
//   index  8..11  r1..r4  read, set  relays 1 to 4 of the Opta      1 = on
//   index 12..19  i1..i8  read       inputs I1 to I8 of the Opta    1 = high
//   index 20..27  x1..x8  read       inputs I1 to I8 of the D1608E  1 = high
//   index 28..35  y1..y8  read       inputs I9 to I16 of the D1608E 1 = high
//   index 36      e1      read       1 while exactly one digital expansion is found, it is the
//                                    kind with electromechanical relays, and it answers
//
// A set of a relay channel: exactly 1 switches on, any other number off (as the old valve box).
// "S" is answered "ok" only after it was carried out: for s1..s8 after the expansion has
// acknowledged the new state of its outputs. A set of s1..s8 while e1 is 0, a set the expansion
// did not acknowledge, and a set of a read-only channel are answered ERR7 (libcom1: "not
// writable"), for "s" as for "S", and change nothing.
//
// What a relay channel reads: the state the firmware last commanded and (for s1..s8) the
// expansion acknowledged. The expansion's protocol has no message that reads its outputs back
// (OptaDigitalProtocol.h of the library 0.2.9), so nothing else can be read. After a write the
// expansion did not acknowledge, a relay that the write would have changed reads 0 until a
// write is acknowledged again (the module may or may not have carried it out): s<k> reads 1
// only when the relay is on at the module whichever way it went.

#include <stdint.h>
#include <string.h>
#include <libcom1.hpp>

namespace vacuum_opta {

// ---- Constants ----------------------------------------------------------------------------------

// Identity reported by "I" (the firmware version is __DATE__, given by the sketch)
constexpr const char* IDENTITY = "VacuumOpta";

// D2: communication timeout towards the IOC in ms, 0 = off (as built: the relays keep their
// state when the IOC stops or the USB cable is pulled). Any other value: when no valid command
// has arrived for that long, every relay of the Opta and of the expansion is switched off
// (libcom1's set_comm_timeout()). Question 30 c to the owner.
constexpr uint32_t IOC_TIMEOUT_MS = 0;

// D3: the expansion's own timeout, sent to it at every start-up of the expansion
// (DigitalExpansion::setDefault() and DigitalExpansion::startUp() of the library). The
// expansion's firmware counts milliseconds since the last message it received and, when the
// count reaches this value, sets its eight relays to their default state, which is "all off"
// here (OptaDigital.cpp of the library 0.2.9: timer_callback, _resetOutputs). 0xFFFF = never.
// So when the Opta hangs or the plug between the two modules is pulled, the expansion releases
// its relays after this time. While the Opta runs it talks to the expansion on every pass of
// loop() (a few ms), far more often.
constexpr uint16_t EXPANSION_TIMEOUT_MS = 2000;

// D5: the Opta counts the expansion as lost (e1 = 0, s1..s8 off) when it has had no answer from
// it for this long. Half the expansion's own timeout, so that the Opta has always given the
// relays up before the expansion may have released them by itself: the read-back never says
// "on" for a relay the expansion has released. Also when loop() itself stood still this long.
constexpr uint32_t EXPANSION_LOST_MS = EXPANSION_TIMEOUT_MS / 2;

// D5: while no expansion is in use, look for it again this often.
constexpr uint32_t EXPANSION_RETRY_MS = 1000;

static_assert(EXPANSION_TIMEOUT_MS != 0xFFFF, "the expansion's timeout is meant to be on (D3)");
static_assert(EXPANSION_LOST_MS < EXPANSION_TIMEOUT_MS,
              "the Opta must give the relays up before the expansion releases them");

constexpr uint8_t OPTA_RELAYS = 4;
constexpr uint8_t OPTA_INPUTS = 8;
constexpr uint8_t EXP_RELAYS = 8;
constexpr uint8_t EXP_INPUTS = 16;

constexpr size_t CHANNELS = 37;

// Output buffer of IOHandler / SerialDevice. libcom1 needs 14 bytes per channel plus 2 for the
// worst case of the "A" reply (min_out_buffer_size(37) = 520) and 17 more for a stream frame
// (min_stream_buffer_size(37) = 537); the values here are only 0 and 1, so the real "A" reply
// is 74 characters, and the "I" reply about 160.
constexpr size_t OUT_BUFFER = mist1::com1::min_stream_buffer_size(CHANNELS);
constexpr size_t IN_BUFFER = 128;            // LineBuffer: lines up to 127 characters

// The reply to a refused set (see the top of this file)
constexpr const char* REFUSED = "ERR7";

// ---- What the firmware needs of the hardware ----------------------------------------------------

// The kind of an expansion module as the library reports it (its type code), reduced to what
// matters here.
enum class Kind : uint8_t {
  RELAYS,           // digital expansion with electromechanical relays (D1608E, AFX00005)
  SOLID_STATE,      // digital expansion with solid state relays (D1608S, AFX00006)
  DIGITAL_UNKNOWN,  // a digital expansion whose kind is not written in its flash
  OTHER,            // anything else (analog expansion, unknown)
};

class Board {
public:
  virtual ~Board() {}
  // Inputs I1 to I8 of the Opta: bit k = input I(k+1) reads high.
  virtual uint8_t opta_inputs() = 0;
  // Relay `relay` (0..3 = relays 1 to 4) of the Opta, and its STATUS lamp.
  virtual void opta_relay(uint8_t relay, bool on) = 0;
  // The lamp that shows whether the expansion is in use (e1).
  virtual void expansion_lamp(bool in_use) = 0;
  // True when an expansion asks for an address: it was plugged in, powered up or has restarted.
  virtual bool expansion_restarted() = 0;
  // Gives all expansions their addresses (blocks for seconds).
  virtual void expansion_discover() = 0;
  // Number of expansions found by the last address assignment, and the kind of each.
  virtual uint8_t expansion_count() = 0;
  virtual Kind expansion_kind(uint8_t index) = 0;
  // Sends the state of all eight relays (bit k = relay k+1 on). True only when the expansion
  // acknowledged it.
  virtual bool expansion_write(uint8_t index, uint8_t relays) = 0;
  // Reads the sixteen inputs (bit k = input I(k+1) high). True only when the expansion answered.
  virtual bool expansion_read(uint8_t index, uint16_t& inputs) = 0;
};

// ---- State --------------------------------------------------------------------------------------

struct State {
  Board* board;
  uint32_t now;            // time of the current pass of loop()
  uint8_t opta_in;         // inputs I1..I8 of the Opta, bit k = I(k+1)
  bool opta_relay[OPTA_RELAYS];
  bool in_use;             // e1
  uint8_t index;           // the expansion's index in the library's list
  uint8_t exp_relays;      // relays of the expansion as commanded and acknowledged
  bool exp_dirty;          // exp_relays still to be sent (a set or a switch-off not acknowledged)
  uint8_t exp_unsure;      // relays a write without acknowledgement may have changed
  uint16_t exp_in;         // inputs I1..I16 of the expansion, bit k = I(k+1)
  uint32_t last_answer;    // last time the expansion answered
  uint32_t last_try;       // last time the Opta looked for the expansion
  bool try_at_once;        // look for it in the next pass (after an address assignment)
  bool set_refused;        // the set of this pass is refused (reply ERR7)
  bool reply_replaced;
};

static State g;

// ---- The expansion ------------------------------------------------------------------------------

// The index of the one digital expansion, if there is exactly one and it has electromechanical
// relays. Analog expansions do not count.
inline bool find_expansion(uint8_t& index)
{
  uint8_t digital = 0;
  bool relays = false;
  const uint8_t n = g.board->expansion_count();
  for (uint8_t i = 0; i < n; ++i) {
    const Kind kind = g.board->expansion_kind(i);
    if (kind == Kind::OTHER)
      continue;
    ++digital;
    if (kind == Kind::RELAYS) {
      relays = true;
      index = i;
    }
  }
  return digital == 1 && relays;
}

// The expansion is no longer in use: every relay of it off, here and (if it still listens) on
// the module. The write also leaves "all off" as the last state in the library, which sends it
// again after an address assignment (DigitalExpansion::startUp()), so a module that comes back
// does not switch on what was on before.
inline void lose_expansion()
{
  g.in_use = false;
  g.exp_relays = 0;
  g.exp_unsure = 0;
  g.exp_in = 0;
  g.exp_dirty = true;
  g.last_try = g.now;
  g.board->expansion_write(g.index, 0);
}

// Look for the expansion; take it into use with all its relays off.
inline void try_expansion()
{
  g.last_try = g.now;
  g.try_at_once = false;
  uint8_t index = 0;
  if (!find_expansion(index))
    return;
  g.index = index;
  g.exp_relays = 0;
  if (!g.board->expansion_write(index, 0))
    return;
  uint16_t inputs = 0;
  if (!g.board->expansion_read(index, inputs))
    return;
  g.exp_dirty = false;
  g.exp_unsure = 0;
  g.exp_in = inputs;
  g.last_answer = g.now;
  g.in_use = true;
}

// One pass of the expansion's part of loop()
inline void service_expansion()
{
  if (g.board->expansion_restarted()) {
    // A module restarted or was plugged in: whatever it did with its relays, they are counted
    // as off and are switched on again only by a set.
    if (g.in_use)
      lose_expansion();
    g.board->expansion_discover();
    g.try_at_once = true;   // in the next pass, with the time after the assignment
    return;
  }
  if (!g.in_use) {
    if (g.try_at_once || static_cast<uint32_t>(g.now - g.last_try) >= EXPANSION_RETRY_MS)
      try_expansion();
    return;
  }
  // Without an answer for EXPANSION_LOST_MS the expansion may be about to release its relays
  // by its own timeout: give them up first.
  if (static_cast<uint32_t>(g.now - g.last_answer) >= EXPANSION_LOST_MS) {
    lose_expansion();
    return;
  }
  if (g.exp_dirty && g.board->expansion_write(g.index, g.exp_relays)) {
    g.exp_dirty = false;
    g.exp_unsure = 0;
    g.last_answer = g.now;
  }
  uint16_t inputs = 0;
  if (g.board->expansion_read(g.index, inputs)) {
    g.exp_in = inputs;
    g.last_answer = g.now;
  }
}

// ---- Channel callbacks --------------------------------------------------------------------------

inline float bit_value(bool b) { return b ? 1.0f : 0.0f; }

inline float get_exp_relay(uint8_t k)
{
  const uint8_t sure_on = static_cast<uint8_t>(g.exp_relays & ~g.exp_unsure);
  return bit_value(g.in_use && k < EXP_RELAYS && (sure_on & (1u << k)) != 0);
}

inline void set_exp_relay(uint8_t k, float value)
{
  if (!g.in_use || k >= EXP_RELAYS) {
    g.set_refused = true;
    return;
  }
  const uint8_t bit = static_cast<uint8_t>(1u << k);
  const uint8_t relays = (value == 1.0f) ? static_cast<uint8_t>(g.exp_relays | bit)
                                         : static_cast<uint8_t>(g.exp_relays & ~bit);
  if (g.board->expansion_write(g.index, relays)) {
    g.exp_relays = relays;
    g.exp_dirty = false;
    g.exp_unsure = 0;
    g.last_answer = g.now;
  } else {
    // Not acknowledged: not known what the module did. The commanded state stays as it was and
    // is sent again in the next passes; until then the relay this set was about reads 0.
    g.exp_unsure = static_cast<uint8_t>(g.exp_unsure | (relays ^ g.exp_relays));
    g.exp_dirty = true;
    g.set_refused = true;
  }
}

inline float get_opta_relay(uint8_t k)
{
  return bit_value(k < OPTA_RELAYS && g.opta_relay[k]);
}

inline void set_opta_relay(uint8_t k, float value)
{
  if (k >= OPTA_RELAYS)
    return;
  g.opta_relay[k] = (value == 1.0f);
  g.board->opta_relay(k, g.opta_relay[k]);
}

inline float get_opta_input(uint8_t k)
{
  return bit_value(k < OPTA_INPUTS && (g.opta_in & (1u << k)) != 0);
}

// k = 0..15 for the expansion's inputs I1..I16
inline float get_exp_input(uint8_t k)
{
  return bit_value(g.in_use && k < EXP_INPUTS && (g.exp_in & (1u << k)) != 0);
}

inline float get_in_use(uint8_t)
{
  return bit_value(g.in_use);
}

using mist1::com1::IndexedChannel;
MakeChannelMap(channels, 37, ({
    IndexedChannel('s', 1, &get_exp_relay, &set_exp_relay, 0),
    IndexedChannel('s', 2, &get_exp_relay, &set_exp_relay, 1),
    IndexedChannel('s', 3, &get_exp_relay, &set_exp_relay, 2),
    IndexedChannel('s', 4, &get_exp_relay, &set_exp_relay, 3),
    IndexedChannel('s', 5, &get_exp_relay, &set_exp_relay, 4),
    IndexedChannel('s', 6, &get_exp_relay, &set_exp_relay, 5),
    IndexedChannel('s', 7, &get_exp_relay, &set_exp_relay, 6),
    IndexedChannel('s', 8, &get_exp_relay, &set_exp_relay, 7),
    IndexedChannel('r', 1, &get_opta_relay, &set_opta_relay, 0),
    IndexedChannel('r', 2, &get_opta_relay, &set_opta_relay, 1),
    IndexedChannel('r', 3, &get_opta_relay, &set_opta_relay, 2),
    IndexedChannel('r', 4, &get_opta_relay, &set_opta_relay, 3),
    IndexedChannel('i', 1, &get_opta_input, nullptr, 0),
    IndexedChannel('i', 2, &get_opta_input, nullptr, 1),
    IndexedChannel('i', 3, &get_opta_input, nullptr, 2),
    IndexedChannel('i', 4, &get_opta_input, nullptr, 3),
    IndexedChannel('i', 5, &get_opta_input, nullptr, 4),
    IndexedChannel('i', 6, &get_opta_input, nullptr, 5),
    IndexedChannel('i', 7, &get_opta_input, nullptr, 6),
    IndexedChannel('i', 8, &get_opta_input, nullptr, 7),
    IndexedChannel('x', 1, &get_exp_input, nullptr, 0),
    IndexedChannel('x', 2, &get_exp_input, nullptr, 1),
    IndexedChannel('x', 3, &get_exp_input, nullptr, 2),
    IndexedChannel('x', 4, &get_exp_input, nullptr, 3),
    IndexedChannel('x', 5, &get_exp_input, nullptr, 4),
    IndexedChannel('x', 6, &get_exp_input, nullptr, 5),
    IndexedChannel('x', 7, &get_exp_input, nullptr, 6),
    IndexedChannel('x', 8, &get_exp_input, nullptr, 7),
    IndexedChannel('y', 1, &get_exp_input, nullptr, 8),
    IndexedChannel('y', 2, &get_exp_input, nullptr, 9),
    IndexedChannel('y', 3, &get_exp_input, nullptr, 10),
    IndexedChannel('y', 4, &get_exp_input, nullptr, 11),
    IndexedChannel('y', 5, &get_exp_input, nullptr, 12),
    IndexedChannel('y', 6, &get_exp_input, nullptr, 13),
    IndexedChannel('y', 7, &get_exp_input, nullptr, 14),
    IndexedChannel('y', 8, &get_exp_input, nullptr, 15),
    IndexedChannel('e', 1, &get_in_use, nullptr, 0),
  })
);
static_assert(sizeof(channels.m_channels) / sizeof(channels.m_channels[0]) == CHANNELS,
              "CHANNELS and the channel map disagree");

// ---- The line: libcom1 between the transport of the sketch and the channels ---------------------

// The transport (D8): the sketch gives two functions, today for USB serial. `read` returns one
// complete line or "" and never waits; `write` sends one reply line.
using ReadFunc = char* (*)();
using WriteFunc = void (*)(char*);

static ReadFunc g_transport_read = nullptr;
static WriteFunc g_transport_write = nullptr;
static char g_refused_text[8];

inline char* line_in()
{
  static char none[1] = { '\0' };
  return g_transport_read != nullptr ? g_transport_read() : none;
}

// Every reply of libcom1 passes here. The "ok" of a refused acknowledged set becomes ERR7.
inline void line_out(char* text)
{
  if (g.set_refused && !g.reply_replaced && strcmp(text, "ok") == 0) {
    g.reply_replaced = true;
    strncpy(g_refused_text, REFUSED, sizeof(g_refused_text) - 1);
    g_refused_text[sizeof(g_refused_text) - 1] = '\0';
    text = g_refused_text;
  }
  if (g_transport_write != nullptr)
    g_transport_write(text);
}

static mist1::com1::IOHandler<OUT_BUFFER> io(&line_in, &line_out);
static mist1::com1::SerialDevice<OUT_BUFFER, CHANNELS> device(io, channels);

// ---- What the sketch calls ----------------------------------------------------------------------

// D2: called by libcom1 when the IOC has been silent for IOC_TIMEOUT_MS (only if that is not 0).
inline void all_off()
{
  for (uint8_t k = 0; k < OPTA_RELAYS; ++k) {
    g.opta_relay[k] = false;
    g.board->opta_relay(k, false);
  }
  g.exp_relays = 0;
  g.exp_dirty = true;
  if (g.in_use && g.board->expansion_write(g.index, 0)) {
    g.exp_dirty = false;
    g.exp_unsure = 0;
    g.last_answer = g.now;
  }
}

// After power-on or a restart, once the library has given the expansion its address (D1):
// every relay off, on the Opta and on the expansion, before the first command is read.
// `ioc_timeout_ms` is IOC_TIMEOUT_MS in the sketch; the tests try other values.
inline void begin(Board& board, ReadFunc read, WriteFunc write, const char* version,
                  uint32_t ioc_timeout_ms, uint32_t now_ms)
{
  g = State();
  g.board = &board;
  g.now = now_ms;
  g_transport_read = read;
  g_transport_write = write;
  for (uint8_t k = 0; k < OPTA_RELAYS; ++k) {
    g.opta_relay[k] = false;
    board.opta_relay(k, false);
  }
  g.exp_dirty = true;
  try_expansion();
  g.opta_in = board.opta_inputs();
  board.expansion_lamp(g.in_use);
  device.set_identity(IDENTITY, version);
  device.set_comm_timeout(ioc_timeout_ms, ioc_timeout_ms != 0 ? &all_off : nullptr);
}

// One pass of loop() at time now_ms (millis()): read the inputs (D6), keep the expansion in
// step (D5), then at most one command. Returns libcom1's result code of the command.
inline uint8_t step(uint32_t now_ms)
{
  g.now = now_ms;
  g.opta_in = g.board->opta_inputs();
  service_expansion();
  g.board->expansion_lamp(g.in_use);

  g.set_refused = false;
  g.reply_replaced = false;
  const uint8_t result = device.service(now_ms);
  if (g.set_refused && result == mist1::com1::PRC_SET) {
    // "s" has no reply when it is carried out; a refused one is answered, as libcom1 answers
    // every error.
    strncpy(g_refused_text, REFUSED, sizeof(g_refused_text) - 1);
    g_refused_text[sizeof(g_refused_text) - 1] = '\0';
    if (g_transport_write != nullptr)
      g_transport_write(g_refused_text);
  }
  g.board->expansion_lamp(g.in_use);
  return result;
}

// For the sketch's lamps and the tests
inline bool expansion_in_use() { return g.in_use; }
inline uint8_t expansion_relays() { return g.exp_relays; }
inline bool opta_relay_on(uint8_t k) { return k < OPTA_RELAYS && g.opta_relay[k]; }

} // namespace vacuum_opta

#endif // vacuum_opta_vacuum_device_hpp
