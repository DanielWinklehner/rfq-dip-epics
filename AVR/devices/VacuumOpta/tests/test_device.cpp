// R2 of task T33: VacuumOpta through libcom1 and the fake board, as a conversation of lines in
// and lines out. Every test names the decision (D) or the part of the channel map it checks.

#include <initializer_list>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "check.hpp"
#include "box.hpp"

using namespace vacuum_opta;
using box::g_board;

static uint32_t g_now = 0;
static const uint32_t PASS_MS = 2;     // time of one pass of loop() in these tests

// One pass with a received line; returns the first reply or "" if none.
static const char* say(const char* line)
{
  g_now += PASS_MS;
  int n = box::step(g_now, line);
  return n == 0 ? "" : box::g_replies[0];
}

// Time passes in passes of PASS_MS, no line received
static void wait_ms(uint32_t ms)
{
  for (uint32_t t = 0; t < ms; t += PASS_MS) {
    g_now += PASS_MS;
    box::step(g_now, nullptr);
  }
}

static void start(uint32_t ioc_timeout_ms = IOC_TIMEOUT_MS)
{
  g_now += 10000;
  box::power_on(g_now, ioc_timeout_ms);
}

// The "A" reply for the given state of the channels
static const char* expected_all(uint8_t s, uint8_t r, uint8_t i, uint16_t xy, bool e1)
{
  static char text[128];
  size_t pos = 0;
  text[pos++] = 'o';
  for (int k = 0; k < 8; ++k) { text[pos++] = (s >> k) & 1 ? '1' : '0'; text[pos++] = ':'; }
  for (int k = 0; k < 4; ++k) { text[pos++] = (r >> k) & 1 ? '1' : '0'; text[pos++] = ':'; }
  for (int k = 0; k < 8; ++k) { text[pos++] = (i >> k) & 1 ? '1' : '0'; text[pos++] = ':'; }
  for (int k = 0; k < 16; ++k) { text[pos++] = (xy >> k) & 1 ? '1' : '0'; text[pos++] = ':'; }
  text[pos++] = e1 ? '1' : '0';
  text[pos] = '\0';
  return text;
}

static uint8_t opta_relays_now()
{
  uint8_t bits = 0;
  for (int k = 0; k < 4; ++k)
    if (g_board.relay[k]) bits |= (uint8_t)(1u << k);
  return bits;
}

// ---- The channel map -------------------------------------------------------------------------

static void test_identity_and_channel_list()
{
  start();
  CHECK(strcmp(say("I"),
               "oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=s1,s2,s3,s4,s5,s6,s7,s8,r1,r2,r3,r4,"
               "i1,i2,i3,i4,i5,i6,i7,i8,x1,x2,x3,x4,x5,x6,x7,x8,y1,y2,y3,y4,y5,y6,y7,y8,e1") == 0);
  printf("  I -> %s (%zu characters)\n", box::g_replies[0], strlen(box::g_replies[0]));
}

static void test_query_all_order()
{
  start();
  CHECK(strcmp(say("A"), expected_all(0, 0, 0, 0, true)) == 0);
  // every channel in its place: a different pattern in each group
  g_board.inputs = 0xA5;                  // I1, I3, I6, I8
  g_board.module.inputs = 0x8143;         // x1, x2, x7, y1, y8
  CHECK(strcmp(say("Ss21"), "ok") == 0);
  CHECK(strcmp(say("Ss81"), "ok") == 0);
  CHECK(strcmp(say("Sr31"), "ok") == 0);
  wait_ms(4);                              // the inputs are read in the next pass
  const char* all = say("A");
  CHECK(strcmp(all, expected_all(0x82, 0x04, 0xA5, 0x8143, true)) == 0);
  printf("  A -> %s (%zu characters)\n", all, strlen(all));
  // 37 values
  int colons = 0;
  for (const char* c = all; *c; ++c) colons += (*c == ':');
  CHECK(colons == 36);
}

// ---- Sets and reads ----------------------------------------------------------------------------

static void test_expansion_relays()
{
  start();
  char line[16];
  for (int k = 0; k < 8; ++k) {
    const uint8_t bit = (uint8_t)(1u << k);
    snprintf(line, sizeof(line), "Ss%d1", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(g_board.module.relays == bit);
    snprintf(line, sizeof(line), "gs%d", k + 1);
    CHECK(strcmp(say(line), "o1") == 0);
    snprintf(line, sizeof(line), "Ss%d2", k + 1);          // anything but exactly 1 is off
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(g_board.module.relays == 0);
    snprintf(line, sizeof(line), "Ss%d1.000000", k + 1);   // as the IOC sends a float
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(g_board.module.relays == bit);
    snprintf(line, sizeof(line), "Ss%d0.999", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(g_board.module.relays == 0);
    snprintf(line, sizeof(line), "ss%d1", k + 1);          // unacknowledged: no reply
    CHECK(strcmp(say(line), "") == 0);
    CHECK(g_board.module.relays == bit);
    snprintf(line, sizeof(line), "Ss%d-1", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(g_board.module.relays == 0);
    CHECK(opta_relays_now() == 0);                          // the Opta's relays untouched
  }
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(strcmp(say("Ss41"), "ok") == 0);
  CHECK(strcmp(say("Ss71"), "ok") == 0);
  CHECK(g_board.module.relays == 0x49);
  CHECK(strcmp(say("A"), expected_all(0x49, 0, 0, 0, true)) == 0);
}

static void test_opta_relays()
{
  start();
  char line[16];
  for (int k = 0; k < 4; ++k) {
    const uint8_t bit = (uint8_t)(1u << k);
    snprintf(line, sizeof(line), "Sr%d1", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(opta_relays_now() == bit);
    snprintf(line, sizeof(line), "gr%d", k + 1);
    CHECK(strcmp(say(line), "o1") == 0);
    snprintf(line, sizeof(line), "Sr%d2", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(opta_relays_now() == 0);
    snprintf(line, sizeof(line), "sr%d1", k + 1);
    CHECK(strcmp(say(line), "") == 0);
    CHECK(opta_relays_now() == bit);
    snprintf(line, sizeof(line), "Sr%d0", k + 1);
    CHECK(strcmp(say(line), "ok") == 0);
    CHECK(opta_relays_now() == 0);
    CHECK(g_board.module.relays == 0);
  }
  // the Opta's relays work without the expansion
  start();
  g_board.module.plugged = false;
  wait_ms(EXPANSION_LOST_MS + 10);
  CHECK(strcmp(say("ge1"), "o0") == 0);
  CHECK(strcmp(say("Sr11"), "ok") == 0);
  CHECK(g_board.relay[0]);
}

static void test_inputs()
{
  start();
  char line[16];
  for (int k = 0; k < 8; ++k) {
    g_board.inputs = (uint8_t)(1u << k);
    g_board.module.inputs = 0;
    snprintf(line, sizeof(line), "gi%d", k + 1);
    CHECK(strcmp(say(line), "o1") == 0);                 // read in the same pass (D6)
    CHECK(strcmp(say("A"), expected_all(0, 0, (uint8_t)(1u << k), 0, true)) == 0);
  }
  g_board.inputs = 0;
  for (int k = 0; k < 16; ++k) {
    g_board.module.inputs = (uint16_t)(1u << k);
    snprintf(line, sizeof(line), "g%c%d", k < 8 ? 'x' : 'y', k % 8 + 1);
    CHECK(strcmp(say(line), "o1") == 0);
    CHECK(strcmp(say("A"), expected_all(0, 0, 0, (uint16_t)(1u << k), true)) == 0);
  }
  // no latch, no hold (D6): an input that drops reads 0 in the next pass
  g_board.module.inputs = 0x0001;
  CHECK(strcmp(say("gx1"), "o1") == 0);
  g_board.module.inputs = 0;
  CHECK(strcmp(say("gx1"), "o0") == 0);
  g_board.inputs = 0x01;
  CHECK(strcmp(say("gi1"), "o1") == 0);
  g_board.inputs = 0;
  CHECK(strcmp(say("gi1"), "o0") == 0);
}

// ---- Refusals ----------------------------------------------------------------------------------

static void test_read_only_channels_refused()
{
  start();
  g_board.inputs = 0x01;
  g_board.module.inputs = 0x0101;
  wait_ms(4);
  const char* before = expected_all(0, 0, 0x01, 0x0101, true);
  CHECK(strcmp(say("A"), before) == 0);
  const char* names[] = { "i1", "i8", "x1", "x8", "y1", "y8", "e1" };
  char line[16];
  for (const char* name : names) {
    for (const char* value : { "0", "1" }) {
      snprintf(line, sizeof(line), "S%s%s", name, value);
      CHECK_MSG(strcmp(say(line), "ERR7") == 0, "%s -> %s", line, box::g_replies[0]);
      snprintf(line, sizeof(line), "s%s%s", name, value);
      CHECK_MSG(strcmp(say(line), "ERR7") == 0, "%s -> %s", line, box::g_replies[0]);
    }
  }
  CHECK(strcmp(say("A"), expected_all(0, 0, 0x01, 0x0101, true)) == 0);
  CHECK(g_board.module.relays == 0 && opta_relays_now() == 0);
}

static void test_errors()
{
  start();
  CHECK(strcmp(say("gz1"), "ERR4") == 0);
  CHECK(strcmp(say("Ss9" "1"), "ERR4") == 0);           // s9 does not exist
  CHECK(strcmp(say("Sr51"), "ERR4") == 0);
  CHECK(strcmp(say("Ss1abc"), "ERR5") == 0);
  CHECK(strcmp(say("Ss1"), "ERR5") == 0);
  CHECK(strcmp(say("x"), "ERR0") == 0);
  CHECK(strncmp(say("q01s10"), "os1", 3) == 0);          // the legacy query still answers
  CHECK(g_board.module.relays == 0);
}

// ---- The expansion: found, missing, wrong, lost (D5) ----------------------------------------------

static void expect_no_expansion(const char* what)
{
  CHECK_MSG(strcmp(say("ge1"), "o0") == 0, "%s: e1", what);
  CHECK_MSG(!g_board.lamp_in_use, "%s: lamp", what);
  const uint8_t relays_before = g_board.module.relays;
  CHECK_MSG(strcmp(say("Ss11"), "ERR7") == 0, "%s: Ss11 -> %s", what, box::g_replies[0]);
  CHECK_MSG(strcmp(say("ss21"), "ERR7") == 0, "%s: ss21 -> %s", what, box::g_replies[0]);
  CHECK_MSG(strcmp(say("Ss30"), "ERR7") == 0, "%s: Ss30", what);
  CHECK_MSG(g_board.module.relays == relays_before, "%s: relays changed", what);
  g_board.module.inputs = 0xFFFF;
  wait_ms(4);
  CHECK_MSG(strcmp(say("A"), expected_all(0, 0, 0, 0, false)) == 0, "%s: A -> %s", what,
            box::g_replies[0]);
  CHECK_MSG(strcmp(say("gs1"), "o0") == 0 && strcmp(say("gx1"), "o0") == 0 &&
            strcmp(say("gy8"), "o0") == 0, "%s: reads", what);
  g_board.module.inputs = 0;
}

static void test_expansion_found()
{
  start();
  CHECK(strcmp(say("ge1"), "o1") == 0);
  CHECK(g_board.lamp_in_use);
}

static void test_expansion_missing()
{
  g_now += 10000;
  g_board = box::FakeBoard();
  g_board.module.plugged = false;
  box::restart(g_now);
  expect_no_expansion("missing");
  CHECK(g_board.discovers == 1);
}

static void test_expansion_wrong()
{
  const Kind kinds[] = { Kind::SOLID_STATE, Kind::DIGITAL_UNKNOWN, Kind::OTHER };
  for (Kind kind : kinds) {
    g_now += 10000;
    g_board = box::FakeBoard();
    g_board.module.kind = kind;
    g_board.module.relays = 0x03;     // whatever it has, the firmware does not touch it
    box::restart(g_now);
    expect_no_expansion(kind == Kind::SOLID_STATE ? "solid state"
                        : kind == Kind::DIGITAL_UNKNOWN ? "digital, unknown kind" : "analog");
  }
  // two digital expansions: not exactly one
  for (Kind extra : { Kind::RELAYS, Kind::SOLID_STATE, Kind::DIGITAL_UNKNOWN }) {
    g_now += 10000;
    g_board = box::FakeBoard();
    g_board.extra_count = 1;
    g_board.extra_kind[0] = extra;
    box::restart(g_now);
    expect_no_expansion("two digital expansions");
  }
  // the relay expansion with an analog one, either side: it is used, at its own index
  for (bool first : { true, false }) {
    g_now += 10000;
    g_board = box::FakeBoard();
    g_board.extra_count = 1;
    g_board.extra_kind[0] = Kind::OTHER;
    g_board.module_first = first;
    box::restart(g_now);
    CHECK(strcmp(say("ge1"), "o1") == 0);
    CHECK(strcmp(say("Ss51"), "ok") == 0);
    CHECK(g_board.module.relays == 0x10);
  }
}

// Whenever s<k> reads 1, the relay is on at the module: the read-back never claims a relay the
// expansion has released.
static void check_read_back_true(const char* what)
{
  for (uint8_t k = 0; k < 8; ++k) {
    if (get_exp_relay(k) == 1.0f)
      CHECK_MSG((g_board.module.relays >> k) & 1, "%s: s%d reads 1, the relay is off at %u ms",
                what, k + 1, g_now);
  }
}

static void test_expansion_lost_and_back()
{
  start();
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(strcmp(say("Ss31"), "ok") == 0);
  CHECK(strcmp(say("Sr11"), "ok") == 0);
  g_board.module.inputs = 0x0003;
  wait_ms(10);
  CHECK(strcmp(say("A"), expected_all(0x05, 0x01, 0, 0x0003, true)) == 0);

  // the plug between the modules is pulled; the module keeps its power
  g_board.module.plugged = false;
  const uint32_t pulled = g_now;
  uint32_t seen_lost = 0;
  for (int n = 0; n < 2000 && seen_lost == 0; ++n) {
    say("A");
    check_read_back_true("pulled");
    if (get_in_use(0) == 0.0f)
      seen_lost = g_now;
  }
  CHECK(seen_lost != 0);
  CHECK_MSG(seen_lost - pulled <= EXPANSION_LOST_MS + PASS_MS, "lost after %u ms",
            seen_lost - pulled);
  printf("  plug pulled: e1 = 0 after %u ms\n", seen_lost - pulled);
  CHECK(strcmp(say("A"), expected_all(0, 0x01, 0, 0, false)) == 0);   // r1 stays on
  CHECK(strcmp(say("Ss11"), "ERR7") == 0);
  // the module releases by its own timeout
  wait_ms(EXPANSION_TIMEOUT_MS);
  CHECK(g_board.module.relays == 0);

  // plugged in again, without a restart of the module (it keeps its address)
  g_board.module.inputs = 0x0002;
  g_board.module.plugged = true;
  const uint32_t back = g_now;
  uint32_t seen_back = 0;
  for (int n = 0; n < 2000 && seen_back == 0; ++n) {
    say("A");
    if (get_in_use(0) == 1.0f)
      seen_back = g_now;
  }
  CHECK(seen_back != 0 && seen_back - back <= EXPANSION_RETRY_MS + PASS_MS);
  printf("  plug back: e1 = 1 after %u ms\n", seen_back - back);
  CHECK(strcmp(say("A"), expected_all(0, 0x01, 0, 0x0002, true)) == 0);
  // its relays stay off until set again
  wait_ms(30000);
  CHECK(g_board.module.relays == 0);
  CHECK(strcmp(say("Ss31"), "ok") == 0);
  CHECK(g_board.module.relays == 0x04);

  // the same while the module's relays had not yet been released: pulled for a moment
  g_board.module.plugged = false;
  wait_ms(EXPANSION_LOST_MS + 10);
  CHECK(get_in_use(0) == 0.0f);
  g_board.module.plugged = true;
  CHECK(g_board.module.relays == 0x04);   // not yet released by the module
  wait_ms(EXPANSION_RETRY_MS + 10);
  CHECK(get_in_use(0) == 1.0f);
  CHECK(g_board.module.relays == 0);      // the firmware switched it off on the way back
}

static void test_expansion_restarts()
{
  start();
  CHECK(strcmp(say("Ss21"), "ok") == 0);
  CHECK(strcmp(say("Ss61"), "ok") == 0);
  CHECK(g_board.module.relays == 0x22);
  // power of the module off and on between two passes: relays off, it asks for an address
  g_board.power_cycle_module();
  const int discovers = g_board.discovers;
  say(nullptr);
  CHECK(g_board.discovers == discovers + 1);
  CHECK(get_in_use(0) == 0.0f);
  // the library's start-up after the assignment sent "all off": no relay on even for a moment
  CHECK(g_board.module.relays == 0);
  check_read_back_true("module restarted");
  say(nullptr);
  CHECK(get_in_use(0) == 1.0f);
  // the library sent its last outputs after the assignment: the firmware made them "all off"
  CHECK(g_board.module.relays == 0);
  CHECK(g_board.module.timeout_ms == EXPANSION_TIMEOUT_MS);
  CHECK(strcmp(say("A"), expected_all(0, 0, 0, 0, true)) == 0);
  wait_ms(10000);
  CHECK(g_board.module.relays == 0);
}

static void test_set_not_acknowledged()
{
  start();
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  // the module carries it out, its answer is lost: refused, and put back in the next pass
  g_board.lose_acks = 1;
  CHECK(strcmp(say("Ss21"), "ERR7") == 0);
  CHECK(g_board.module.relays == 0x03);
  CHECK(get_exp_relay(1) == 0.0f);
  CHECK(get_exp_relay(0) == 1.0f);
  say(nullptr);
  CHECK(g_board.module.relays == 0x01);
  CHECK(strcmp(say("gs2"), "o0") == 0);
  // the module does not get it at all
  g_board.fail_writes = 1;
  CHECK(strcmp(say("Ss21"), "ERR7") == 0);
  CHECK(g_board.module.relays == 0x01);
  CHECK(strcmp(say("gs1"), "o1") == 0);                   // the pass re-sends the old state
  g_board.fail_writes = 1;
  CHECK(strcmp(say("ss11.5"), "ERR7") == 0);                // unacknowledged set, refused
  CHECK(g_board.module.relays == 0x01);
  say(nullptr);
  CHECK(strcmp(say("gs1"), "o1") == 0);
  CHECK(get_in_use(0) == 1.0f);
}

static void test_short_faults_and_stall()
{
  start();
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  g_board.module.inputs = 0x0004;
  wait_ms(4);
  // a few failed reads shorter than EXPANSION_LOST_MS: still in use, inputs keep their value
  g_board.fail_reads = 20;
  wait_ms(40);
  CHECK(get_in_use(0) == 1.0f);
  CHECK(strcmp(say("gx3"), "o1") == 0);
  CHECK(g_board.module.relays == 0x01);
  // loop() stands still for EXPANSION_LOST_MS: the module may be about to release by itself
  g_now += EXPANSION_LOST_MS;
  box::step(g_now, nullptr);
  CHECK(get_in_use(0) == 0.0f);
  CHECK(g_board.module.relays == 0);
  check_read_back_true("stall");
  wait_ms(EXPANSION_RETRY_MS + 10);
  CHECK(get_in_use(0) == 1.0f);
  CHECK(g_board.module.relays == 0);
}

// ---- D1: restart and power-on ----------------------------------------------------------------------

static void test_restart_switches_everything_off()
{
  start();
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(strcmp(say("Ss81"), "ok") == 0);
  CHECK(strcmp(say("Sr11"), "ok") == 0);
  CHECK(strcmp(say("Sr41"), "ok") == 0);
  CHECK(g_board.module.relays == 0x81 && opta_relays_now() == 0x09);
  // the Opta restarts (watchdog, reset button), the module keeps its power and its relays.
  // Even if the library's start-up messages do not reach it, the firmware's own write does.
  g_board.startup_restores = false;
  g_now += 100;
  box::restart(g_now);
  CHECK(g_board.module.relays == 0);
  CHECK(opta_relays_now() == 0);
  CHECK(strcmp(say("A"), expected_all(0, 0, 0, 0, true)) == 0);
  // and with the start-up messages
  CHECK(strcmp(say("Ss31"), "ok") == 0);
  g_board.startup_restores = true;
  g_now += 100;
  box::restart(g_now);
  CHECK(g_board.module.relays == 0);
  // power-on of both
  start();
  CHECK(g_board.module.relays == 0 && opta_relays_now() == 0);
  CHECK(strcmp(say("A"), expected_all(0, 0, 0, 0, true)) == 0);
}

// ---- D2: the communication timeout towards the IOC ---------------------------------------------

static void test_ioc_timeout()
{
  CHECK(IOC_TIMEOUT_MS == 0);       // as built (D2)
  // off: ten minutes of silence change nothing
  start(0);
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(strcmp(say("Sr11"), "ok") == 0);
  wait_ms(600000);
  CHECK(g_board.module.relays == 0x01 && g_board.relay[0]);
  CHECK(strcmp(say("A"), expected_all(0x01, 0x01, 0, 0, true)) == 0);

  // on: 5 s of silence switch every relay off
  start(5000);
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(strcmp(say("Sr21"), "ok") == 0);
  wait_ms(2000);
  CHECK(strcmp(say("A"), expected_all(0x01, 0x02, 0, 0, true)) == 0);   // a poll is a sign of life
  wait_ms(4900);
  CHECK(g_board.module.relays == 0x01 && g_board.relay[1]);
  CHECK(strcmp(say("hello"), "ERR0") == 0);                    // not a sign of life
  wait_ms(200);
  CHECK(g_board.module.relays == 0 && opta_relays_now() == 0);
  CHECK(strcmp(say("A"), expected_all(0, 0, 0, 0, true)) == 0);
  wait_ms(1000);
  CHECK(g_board.module.relays == 0 && opta_relays_now() == 0);   // nothing comes back by itself
  CHECK(strcmp(say("Ss11"), "ok") == 0);
  CHECK(g_board.module.relays == 0x01);
}

// ---- Random and overlong lines ------------------------------------------------------------------

// No line that is not a set changes a relay; no line crashes (address and UB sanitizers).
static void test_random_lines()
{
  start();
  CHECK(strcmp(say("Ss21"), "ok") == 0);
  CHECK(strcmp(say("Sr31"), "ok") == 0);
  char line[300];
  uint32_t x = 4711u;
  int lines = 0;
  for (int n = 0; n < 30000; ++n) {
    x = x * 1103515245u + 12345u;
    size_t len = 1 + (x >> 16) % 280;     // up to 280 characters: overlong for the 128 buffer
    for (size_t k = 0; k < len; ++k) {
      x = x * 1103515245u + 12345u;
      char c = (char)(1 + (x >> 16) % 255);
      line[k] = (c == '\n') ? 'n' : c;
    }
    line[len] = '\0';
    if (line[0] == 's' || line[0] == 'S')
      line[0] = 'g';                          // keep sets out; they are tested above
    if (line[0] == 'P')
      line[0] = 'p';                          // and streaming
    const uint8_t mod = g_board.module.relays;
    const uint8_t opt = opta_relays_now();
    const int replies = box::step(g_now += PASS_MS, line);
    ++lines;
    CHECK_MSG(g_board.module.relays == mod && opta_relays_now() == opt,
              "line %d changed a relay", n);
    CHECK_MSG(replies <= 1, "line %d: %d replies", n, replies);
    size_t kept = 0;                          // LineBuffer drops carriage returns
    for (size_t k = 0; k < len; ++k)
      kept += (line[k] != '\r');
    if (kept > IN_BUFFER - 1)
      CHECK_MSG(replies == 1 && strcmp(box::g_replies[0], "ERR0") == 0, "overlong line %d", n);
  }
  CHECK(strcmp(say("A"), expected_all(0x02, 0x04, 0, 0, true)) == 0);
  printf("  %d random lines, none changed a relay\n", lines);
}

// ---- Everything at once, at random --------------------------------------------------------------

// Random sets, faults, pulled plugs, restarts of the module and stalls of loop(). After every
// pass: the read-back of s1..s8 never claims a relay the module has released; while the
// expansion is in use and nothing is pending, the module's relays are what the firmware says;
// a relay of the module is on only if a set switched it on since it was last given up.
static void test_random_scenario()
{
  start();
  uint32_t x = 99u;
  uint8_t allowed = 0;      // relays a set has switched on since the last loss
  int lost_count = 0, back_count = 0;
  bool was_in_use = true;
  for (int n = 0; n < 200000; ++n) {
    x = x * 1103515245u + 12345u;
    const uint32_t r = (x >> 8) % 1000;
    char line[16];
    const char* send = nullptr;
    if (r < 200) {
      const int k = (int)((x >> 20) % 8);
      const int v = (int)((x >> 24) % 2);
      snprintf(line, sizeof(line), "%cs%d%d", (x & 1) ? 'S' : 's', k + 1, v);
      send = line;
    } else if (r < 260) {
      send = "A";
    } else if (r < 262) {
      g_board.module.plugged = !g_board.module.plugged;
    } else if (r < 263) {
      g_board.power_cycle_module();
    } else if (r < 270) {
      // faults of single transfers only while there is traffic (in use); while the expansion is
      // not in use the firmware tries once a second, and pending faults would pile up
      if (get_in_use(0) == 1.0f) g_board.fail_writes = 1;
    } else if (r < 277) {
      if (get_in_use(0) == 1.0f) g_board.lose_acks = 1;
    } else if (r < 278) {
      g_board.fail_reads = (int)((x >> 12) % 20);
    } else if (r < 280) {
      g_now += (x >> 12) % 3000;             // loop() stands still
    }
    g_now += PASS_MS;
    box::step(g_now, send);
    const bool in_use = get_in_use(0) == 1.0f;
    // a set of 1 carried out while the expansion is in use (it is processed after the
    // expansion's part of the pass) may switch that relay on, also when the module's answer is
    // lost and the set is refused: the next pass takes it back
    if (!in_use)
      allowed = 0;
    else if (send != nullptr && send[1] == 's' && send[3] == '1')
      allowed |= (uint8_t)(1u << (send[2] - '1'));
    if (was_in_use && !in_use) ++lost_count;
    if (!was_in_use && in_use) ++back_count;
    was_in_use = in_use;
    check_read_back_true("random");
    if (in_use && !g.exp_dirty)
      CHECK_MSG(g_board.module.relays == expansion_relays(),
                "pass %d: module %02x, firmware %02x", n, g_board.module.relays,
                expansion_relays());
    CHECK_MSG((g_board.module.relays & ~allowed) == 0 || !in_use,
              "pass %d: module %02x has a relay on that no set switched on (%02x)", n,
              g_board.module.relays, allowed);
    if (g_failures > 20)
      break;
  }
  printf("  random scenario: expansion lost %d times, back %d times\n", lost_count, back_count);
  CHECK(lost_count > 10 && back_count > 10);
}

int main()
{
  test_identity_and_channel_list();
  test_query_all_order();
  test_expansion_relays();
  test_opta_relays();
  test_inputs();
  test_read_only_channels_refused();
  test_errors();
  test_expansion_found();
  test_expansion_missing();
  test_expansion_wrong();
  test_expansion_lost_and_back();
  test_expansion_restarts();
  test_set_not_acknowledged();
  test_short_faults_and_stall();
  test_restart_switches_everything_off();
  test_ioc_timeout();
  test_random_lines();
  test_random_scenario();
  return finish("device");
}
