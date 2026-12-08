// R2 of task T35: the lines of net_lines.hpp with the device of vacuum_device.hpp, on a PC,
// against FakeWire (wire.hpp): USB and TCP clients at the same time.
//
// Every pass checks the bounds of E3 (wire.hpp, pass()); every write checks where it went and
// that a reply and its LF are one write (wire.hpp, lines_write()).

#include <stdio.h>
#include <string>
#include <vector>
#include "wire.hpp"

using namespace vacuum_opta;
using net::g_wire;
using net::g_lines;
using net::ask;
using net::USB;

static uint8_t opta_relays_now()
{
  uint8_t bits = 0;
  for (uint8_t r = 0; r < OPTA_RELAYS; ++r) {
    if (box::g_board.relay[r])
      bits |= (uint8_t)(1u << r);
  }
  return bits;
}

static const std::string ALL_OFF_E1 =
    "o0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:1";
static const std::string IDENT =
    "oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=s1,s2,s3,s4,s5,s6,s7,s8,r1,r2,r3,r4,i1,i2,i3,i4,"
    "i5,i6,i7,i8,x1,x2,x3,x4,x5,x6,x7,x8,y1,y2,y3,y4,y5,y6,y7,y8,e1";

// ---- E1: each line answered on its own transport and client -------------------------------------

static void test_usb_alone()
{
  net::start();
  CHECK(ask(USB, "I") == IDENT);
  CHECK(ask(USB, "A") == ALL_OFF_E1);
  CHECK(ask(USB, "Ss11") == "ok");
  CHECK(box::g_board.module.relays == 0x01);
  CHECK(g_wire.conns.empty());
}

static void test_tcp_identity_one_write()
{
  net::start();
  const int a = net::connect_now();
  CHECK(g_lines.open(0));
  CHECK(ask(a, "I") == IDENT);
  // E6: one write, the reply and its LF
  CHECK(g_wire.conns[a].write_sizes.size() == 1 && g_wire.conns[a].write_sizes[0] == IDENT.size() + 1);
  CHECK(g_wire.conns[a].written == IDENT + "\n");
  CHECK(g_wire.usb_out.empty());
}

// E6: CR before LF ignored; a line split over many reads (one byte per pass)
static void test_cr_and_split_lines()
{
  net::start();
  const int a = net::connect_now();
  CHECK(ask(a, "I", "\r\n") == IDENT);
  CHECK(ask(USB, "I", "\r\n") == IDENT);
  const std::string line = "Sr21\r\n";
  for (size_t k = 0; k < line.size(); ++k) {
    g_wire.conns[a].arrived += line[k];
    net::g_now += 2;
    net::pass();
    if (k + 1 < line.size())
      CHECK_MSG(net::received(a).size() == 1, "reply before the line ended (byte %d)", (int)k);
  }
  CHECK(net::received(a).size() == 2 && net::last_received(a) == "ok");
  CHECK(net::g_delivered == "Sr21");      // the line libcom1 got: without the CR
  CHECK(box::g_board.relay[1]);
}

// Two clients and USB, their lines interleaved byte by byte, each gets its own reply
static void test_interleaved_byte_by_byte()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  const std::string la = "Ss11\n", lb = "Sr21\n", lu = "Sr31\n";
  for (size_t k = 0; k < la.size(); ++k) {
    g_wire.conns[a].arrived += la[k];
    g_wire.conns[b].arrived += lb[k];
    g_wire.usb_in += lu[k];
    net::g_now += 2;
    net::pass();
  }
  net::run_ms(20);
  CHECK(net::received(a) == std::vector<std::string>(1, "ok"));
  CHECK(net::received(b) == std::vector<std::string>(1, "ok"));
  CHECK(g_wire.usb_out == std::vector<std::string>(1, "ok"));
  CHECK(box::g_board.module.relays == 0x01 && opta_relays_now() == 0x06);
  // Lines with different replies: each gets its own value
  g_wire.conns[a].arrived += "gs1\n";
  g_wire.conns[b].arrived += "gr4\n";
  g_wire.usb_in += "gr2\n";
  net::run_ms(20);
  CHECK(net::last_received(a) == "o1");
  CHECK(net::last_received(b) == "o0");
  CHECK(net::last_usb() == "o1");
}

// One line per pass, the sources in turn: none starves another
static void test_sources_take_turns()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  for (int k = 0; k < 40; ++k) {
    g_wire.conns[a].arrived += "I\n";
    g_wire.conns[b].arrived += "I\n";
    g_wire.usb_in += "I\n";
  }
  for (int k = 0; k < 30; ++k) {
    net::g_now += 2;
    net::pass();
  }
  CHECK_MSG(net::received(a).size() == 10 && net::received(b).size() == 10 &&
                g_wire.usb_out.size() == 10,
            "%d %d %d", (int)net::received(a).size(), (int)net::received(b).size(),
            (int)g_wire.usb_out.size());
}

// The ERR7 of a refused "s" (sent by step() after libcom1) goes to the line's source
static void test_refusal_to_source()
{
  net::start();
  const int a = net::connect_now();
  g_wire.conns[a].arrived += "si11\n";
  net::run_ms(10);
  CHECK(net::received(a) == std::vector<std::string>(1, "ERR7"));
  CHECK(ask(a, "Si11") == "ERR7");
  CHECK(g_wire.usb_out.empty());
  // overlong line on TCP: ERR0 to that client
  CHECK(ask(a, std::string(200, 'g')) == "ERR0");
  CHECK(ask(a, "garbage") == "ERR4");     // 'g' is a get: no such channel
  CHECK(g_wire.usb_out.empty());
}

// A valid command on any transport keeps the IOC timeout from firing (E1)
static void test_ioc_timeout_any_transport()
{
  net::start(1000);
  const int a = net::connect_now();
  const int b = net::connect_now();
  CHECK(ask(a, "Sr11") == "ok");
  CHECK(ask(b, "Ss21") == "ok");
  for (int k = 0; k < 10; ++k) {        // 6 s of commands, each source in turn, 600 ms apart
    net::run_ms(600);
    const int which = k % 3;
    CHECK(ask(which == 0 ? USB : which == 1 ? a : b, "A") != "(none)");
  }
  CHECK(box::g_board.relay[0] && box::g_board.module.relays == 0x02);
  net::run_ms(1100);                     // silence on all of them
  CHECK(!box::g_board.relay[0] && box::g_board.module.relays == 0);
}

// ---- E4: places, replacement, failed writes ----------------------------------------------------

static void test_third_connection_replaces_silent_longest()
{
  net::start();
  const int ioc = net::connect_now();
  const int probe = net::connect_now();
  CHECK(ask(probe, "I") == IDENT);
  for (int k = 0; k < 6; ++k) {          // the IOC polls twice a second, the probe is silent
    net::run_ms(500);
    CHECK(ask(ioc, "A") == ALL_OFF_E1);
  }
  const int c = net::connect_now();
  CHECK(g_wire.conns[probe].closed);
  CHECK(!g_wire.conns[ioc].closed);
  CHECK(g_wire.conns[c].accepted && !g_wire.conns[c].closed);
  CHECK(ask(ioc, "A") == ALL_OFF_E1);
  CHECK(ask(c, "I") == IDENT);
  CHECK(g_lines.replaced == 1);

  // The IOC's socket dies silently (the IOC restarts); its new connection replaces it, not c
  net::run_ms(200);
  CHECK(ask(c, "A") == ALL_OFF_E1);       // c spoke last
  const int ioc2 = net::connect_now();
  CHECK(g_wire.conns[ioc].closed && !g_wire.conns[c].closed);
  CHECK(ask(ioc2, "A") == ALL_OFF_E1);

  // Five connections at once: one accepted per pass, one close per pass, two places in the end
  std::vector<int> many;
  for (int k = 0; k < 5; ++k)
    many.push_back(g_wire.connect());
  for (int k = 0; k < 5; ++k) {
    net::g_now += 2;
    net::pass();
    CHECK(g_wire.n.close <= 1 && g_wire.n.accept <= 1);
  }
  CHECK(g_wire.waiting.empty());
  int open_now = 0;
  for (size_t id = 0; id < g_wire.conns.size(); ++id)
    open_now += (g_wire.conns[id].accepted && !g_wire.conns[id].closed);
  CHECK(open_now == TCP_CLIENTS);
  CHECK(!g_wire.conns[many[4]].closed && !g_wire.conns[many[3]].closed);
}

// A new connection does not inherit the half line of the client it replaces
static void test_new_client_starts_clean()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  g_wire.conns[a].arrived += "Ss1";      // half a line, then a goes silent
  net::run_ms(10);
  CHECK(ask(b, "I") == IDENT);
  const int c = net::connect_now();      // replaces a
  CHECK(g_wire.conns[a].closed);
  CHECK(ask(c, "1") == "ERR0");          // "1", not "Ss11"
  CHECK(box::g_board.module.relays == 0);
}

static void test_failed_write_closes_client()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  CHECK(ask(a, "Ss31") == "ok");
  CHECK(ask(b, "Sr41") == "ok");
  g_wire.conns[a].room = 10;             // takes 10 more bytes, then nothing
  g_wire.conns[a].arrived += "A\n";
  net::g_now += 2;
  net::pass();                           // the reply does not fit: dropped, place marked
  CHECK(g_wire.conns[a].write_failed && !g_wire.conns[a].closed);
  CHECK(g_lines.closing(g_wire.conns[a].place));
  net::g_now += 2;
  net::pass();                           // closed now
  CHECK(g_wire.conns[a].closed);
  CHECK(g_lines.failed_writes == 1);
  CHECK(box::g_board.module.relays == 0x04 && opta_relays_now() == 0x08);   // E4, E5
  CHECK(ask(b, "A") != "(none)");
  CHECK(ask(USB, "gs3") == "o1");
}

// A client that sends but never reads: its replies fill what it takes, then it is closed
static void test_client_never_reads()
{
  net::start();
  const int a = net::connect_now();
  CHECK(ask(a, "Sr11") == "ok");
  g_wire.conns[a].room = 500;
  for (int k = 0; k < 40; ++k)
    g_wire.conns[a].arrived += "A\n";
  net::run_ms(200);
  CHECK(g_wire.conns[a].closed);
  CHECK(box::g_board.relay[0]);
  CHECK(ask(USB, "A") != "(none)");
  const int b = net::connect_now();
  CHECK(ask(b, "gr1") == "o1");
}

// ---- E5: clients gone, link lost: no relay changes ---------------------------------------------

static void test_link_lost_relays_stay()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  CHECK(ask(a, "Ss11") == "ok");
  CHECK(ask(a, "Sr11") == "ok");
  CHECK(ask(b, "Ss21") == "ok");
  // The cable is pulled: the library reports both connections gone
  g_wire.conns[a].alive = false;
  g_wire.conns[b].alive = false;
  net::g_now += 2;
  net::pass();
  CHECK(g_wire.n.close == 1);            // one per pass
  net::g_now += 2;
  net::pass();
  CHECK(g_wire.conns[a].closed && g_wire.conns[b].closed);
  net::run_ms(10000);
  CHECK(box::g_board.module.relays == 0x03 && opta_relays_now() == 0x01);
  CHECK(vacuum_opta::expansion_in_use());                    // e1 stays 1 (P82)
  CHECK(ask(USB, "ge1") == "o1");
  // The cable back: a new connection works
  const int c = net::connect_now();
  CHECK(ask(c, "A") == "o1:1:0:0:0:0:0:0:1:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:0:1");
}

// A place marked for closing is not read: its client is known to be gone (or its write failed),
// so a complete command still buffered from it is not carried out, in that pass or later.
// Only one place is closed per pass, so with two marked the second stays open for one read().
static void test_marked_place_not_read()
{
  // Both clients gone in one pass, each with a complete set still unread
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  g_wire.conns[a].arrived += "Ss11\n";
  g_wire.conns[b].arrived += "Ss21\n";
  g_wire.conns[a].alive = false;
  g_wire.conns[b].alive = false;
  net::g_now += 2;
  net::pass();
  CHECK(g_wire.conns[a].closed && !g_wire.conns[b].closed);   // one close per pass
  CHECK(g_wire.conns[b].pos == 0);                             // b was not read
  net::run_ms(100);
  CHECK(g_wire.conns[a].closed && g_wire.conns[b].closed);
  CHECK_MSG(box::g_board.module.relays == 0, "relays %02x", box::g_board.module.relays);

  // A place marked by a failed write, with a set still buffered, while another place is closed
  // first in the next pass
  net::start();
  const int c = net::connect_now();      // place 0
  const int d = net::connect_now();      // place 1
  CHECK(g_wire.conns[c].place == 0 && g_wire.conns[d].place == 1);
  g_wire.conns[d].room = 5;              // the reply to "A" does not fit
  g_wire.conns[d].arrived += "A\nSs31\n";
  net::g_now += 2;
  net::pass();                           // "A" read, its reply fails: place 1 marked
  CHECK(g_lines.closing(1) && !g_wire.conns[d].closed);
  g_wire.conns[c].alive = false;         // place 0 gone: closed first in the next pass
  net::g_now += 2;
  net::pass();
  CHECK(g_wire.conns[c].closed && !g_wire.conns[d].closed);
  net::run_ms(100);
  CHECK(g_wire.conns[d].closed);
  CHECK_MSG(box::g_board.module.relays == 0, "relays %02x", box::g_board.module.relays);
}

// ---- E3: bounds a fake can show -------------------------------------------------------------------

// A source that floods without a line end: every pass reads at most READ_LIMIT of it
static void test_flood_is_bounded()
{
  net::start();
  const int a = net::connect_now();
  g_wire.usb_in += std::string(100000, 'x');
  g_wire.conns[a].arrived += std::string(100000, 'y');
  net::g_now += 2;
  net::pass();
  CHECK(g_wire.n.usb_read == (int)READ_LIMIT && g_wire.n.read == (int)READ_LIMIT);
  int passes = 1;
  while (g_wire.usb_pos < g_wire.usb_in.size() && passes < 1000) {
    net::g_now += 2;
    net::pass();
    ++passes;
  }
  CHECK(passes == (int)(100000 / READ_LIMIT) + 1);
  g_wire.usb_in += "\n";
  g_wire.conns[a].arrived += "\n";
  net::run_ms(1000);
  CHECK(net::last_usb() == "ERR0" && net::last_received(a) == "ERR0");
}

// ---- Streaming ("P"): frames to the source that asked --------------------------------------------

static void test_stream_goes_to_its_source()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  CHECK(ask(a, "P100") == "ok");
  net::run_ms(1000);
  const size_t frames = net::received(a).size();
  CHECK_MSG(frames >= 9 && frames <= 12, "%d", (int)frames);
  CHECK(ask(b, "I") == IDENT);
  CHECK(net::received(b).size() == 1);
  CHECK(g_wire.usb_out.empty());
  // a goes: the frames are dropped, nothing changes
  g_wire.conns[a].alive = false;
  net::run_ms(500);
  CHECK(g_wire.conns[a].closed);
  CHECK(net::received(b).size() == 1 && g_wire.usb_out.empty());
  CHECK(g_lines.stream_to() == NO_SOURCE);
  // USB asks: the frames go to USB
  CHECK(ask(USB, "P50") == "ok");
  net::run_ms(500);
  CHECK(g_wire.usb_out.size() >= 9 && net::received(b).size() == 1);
  CHECK(ask(b, "P0") == "ok");
  const size_t usb = g_wire.usb_out.size();
  net::run_ms(500);
  CHECK(g_wire.usb_out.size() == usb);
}

// No reply of this device looks like a stream frame (net_lines.hpp tells them apart by that)
static void test_no_reply_looks_like_a_frame()
{
  box::power_on(0);
  char line[200];
  uint32_t x = 12345u;
  uint32_t now = 0;
  const char* starts = "AIgqsSPt0123456789!";
  int replies = 0;
  for (int n = 0; n < 50000; ++n) {
    x = x * 1103515245u + 12345u;
    size_t len = 1 + (x >> 16) % 12;
    for (size_t k = 0; k < len; ++k) {
      x = x * 1103515245u + 12345u;
      const uint32_t r = (x >> 16) % 40;
      line[k] = r < 19 ? starts[r] : (char)(' ' + (x >> 20) % 95);
    }
    line[len] = '\0';
    if (line[0] == 'P')
      line[0] = 'I';                       // no stream here
    if (n % 7 == 0) {                      // a valid command now and then
      static const char* valid[] = { "I", "A", "gs1", "ge1", "qe1", "Ss11", "Sr10", "si11",
                                     "q01s12", "q01e13" };
      strcpy(line, valid[(x >> 16) % 10]);
    }
    const int k = box::step(now += 2, line);
    for (int j = 0; j < k && j < 8; ++j) {
      ++replies;
      CHECK_MSG(!net::is_frame(box::g_replies[j]), "\"%s\" answered \"%s\"", line,
                box::g_replies[j]);
    }
  }
  printf("  %d replies, none looks like a stream frame\n", replies);
}

// ---- Lines alone: its rules for writes, without the device -------------------------------------

static void test_lines_write_rules()
{
  net::start();
  const int a = net::connect_now();
  const int b = net::connect_now();
  char ok[] = "ok", frame[] = "t1:2:0", err[] = "ERR7";
  // No line: a write goes nowhere
  const uint32_t dropped = g_lines.dropped;
  g_lines.write(ok);
  CHECK(g_lines.dropped == dropped + 1 && g_wire.usb_out.empty() &&
        g_wire.conns[a].written.empty() && g_wire.conns[b].written.empty());
  // One line, two replies: only the first goes out
  g_wire.conns[a].arrived += "I\n";
  CHECK(strcmp(g_lines.read(), "I") == 0);
  g_lines.write(ok);
  g_lines.write(err);
  CHECK(g_wire.conns[a].written == "ok\n" && g_lines.dropped == dropped + 2);
  // A frame without a stream: nowhere
  g_lines.write(frame);
  CHECK(g_wire.conns[a].written == "ok\n" && g_lines.dropped == dropped + 3);
  // b asks for the stream ("P" answered "ok"); then both connections are reported gone: one
  // close per pass, so b waits a pass, marked; a frame must not be written to it meanwhile
  g_wire.conns[b].arrived += "P10\n";
  CHECK(strcmp(g_lines.read(), "P10") == 0);
  g_lines.write(ok);
  CHECK(g_lines.stream_to() == 1 + g_wire.conns[b].place);
  g_lines.write(frame);
  CHECK(g_wire.conns[b].written == "ok\nt1:2:0\n");
  g_wire.conns[a].alive = false;
  g_wire.conns[b].alive = false;
  g_lines.service(net::g_now += 2);
  CHECK(g_wire.conns[a].closed && !g_wire.conns[b].closed);
  CHECK(g_lines.closing(1));
  g_lines.write(frame);
  CHECK(g_wire.conns[b].written == "ok\nt1:2:0\n");
  g_lines.service(net::g_now += 2);
  CHECK(g_wire.conns[b].closed && g_lines.stream_to() == NO_SOURCE);
}

// ---- Everything at once, at random ---------------------------------------------------------------

struct Pass {
  uint32_t now;
  std::string line;            // "" none
  std::vector<std::string> emitted;
};

// Random bytes, lines and garbage on USB and on up to five connections at once, connections
// that come, go, stop reading; streams. Checked in every pass by the harness: routing, one write
// per reply, bounds. Then the same lines, at the same times, through the T33 transport alone:
// libcom1 must have said the same, pass by pass (the device's rules unchanged, E1).
static void test_random_all_at_once()
{
  net::start();
  std::vector<Pass> passes;
  uint32_t x = 2718u;
  auto rnd = [&x](uint32_t n) {
    x = x * 1103515245u + 12345u;
    return (x >> 16) % n;
  };
  static const char* words[] = { "I", "A", "gs1", "gs2", "gr1", "ge1", "gi3", "qe1", "Ss11",
                                 "Ss10", "Ss21", "Ss20", "Sr11", "Sr10", "Sr31", "ss81",
                                 "ss80", "si11", "Si11", "P0", "P30", "P0", "x", "!", "",
                                 "q01s12", "g", "S", "Ssx1" };
  const int n_words = sizeof(words) / sizeof(words[0]);
  std::vector<int> live;          // connections the test treats as connected
  int lines_given = 0;
  for (int n = 0; n < 60000; ++n) {
    // events
    const uint32_t e = rnd(1000);
    if (e < 8) {
      live.push_back(g_wire.connect());
    } else if (e < 12 && !live.empty()) {
      const int id = live[rnd((uint32_t)live.size())];
      g_wire.conns[id].alive = false;            // the client goes, or the cable
    } else if (e < 14 && !live.empty()) {
      const int id = live[rnd((uint32_t)live.size())];
      g_wire.conns[id].room = rnd(200);          // stops reading after a while
    } else if (e < 18 && live.size() >= 2) {
      // two clients gone in the same pass (the cable), each with a set still unread: one
      // close per pass, so one place stays marked through a read()
      for (int k = 0; k < 2; ++k) {
        const int id = live[live.size() - 1 - k];
        g_wire.conns[id].arrived += "Ss81\n";
        g_wire.conns[id].alive = false;
      }
    }
    // bytes: a word, maybe with CR, maybe split, on a random source
    if (rnd(3) == 0) {
      std::string text = words[rnd(n_words)];
      if (rnd(10) == 0)
        text = std::string(130 + rnd(100), 'z');  // overlong
      if (rnd(4) == 0)
        text += "\r";
      text += "\n";
      if (rnd(20) == 0) {
        for (size_t k = 0; k < 3; ++k)
          text += (char)(1 + rnd(255));           // random bytes after it
      }
      const uint32_t src = rnd((uint32_t)live.size() + 1);
      if (src == live.size())
        g_wire.usb_in += text;
      else
        g_wire.conns[live[src]].arrived += text;
    }
    net::g_now += 1 + rnd(5);
    net::pass();
    Pass p;
    p.now = net::g_now;
    p.line = net::g_delivered;
    p.emitted = net::g_emitted;
    if (!p.line.empty())
      ++lines_given;
    passes.push_back(p);
    // forget connections that are closed
    std::vector<int> still;
    for (int id : live) {
      if (!g_wire.conns[id].closed || !g_wire.conns[id].accepted)
        still.push_back(id);
    }
    live.swap(still);
  }
  printf("  %d passes, %d lines from %d connections and USB, %u accepted, %u replaced, "
         "%u closed, %u failed writes, %u dropped\n",
         (int)passes.size(), lines_given, (int)g_wire.conns.size(), g_lines.accepted,
         g_lines.replaced, g_lines.closed, g_lines.failed_writes, g_lines.dropped);
  CHECK(g_lines.replaced > 0 && g_lines.failed_writes > 0 && lines_given > 10000);

  // The same lines through the T33 transport, at the same times
  box::power_on(0);
  int differ = 0;
  for (size_t k = 0; k < passes.size() && differ < 5; ++k) {
    const Pass& p = passes[k];
    const int r = box::step(p.now, p.line.empty() ? nullptr : p.line.c_str());
    bool same = r == (int)p.emitted.size();
    for (int j = 0; same && j < r && j < 8; ++j)
      same = p.emitted[j] == box::g_replies[j];
    if (!same) {
      ++differ;
      CHECK_MSG(false, "pass %d (\"%s\"): %d replies over Lines, %d over the T33 transport",
                (int)k, p.line.c_str(), (int)p.emitted.size(), r);
    }
  }
}

int main()
{
  test_usb_alone();
  test_tcp_identity_one_write();
  test_cr_and_split_lines();
  test_interleaved_byte_by_byte();
  test_sources_take_turns();
  test_refusal_to_source();
  test_ioc_timeout_any_transport();
  test_third_connection_replaces_silent_longest();
  test_new_client_starts_clean();
  test_failed_write_closes_client();
  test_client_never_reads();
  test_link_lost_relays_stay();
  test_marked_place_not_read();
  test_flood_is_bounded();
  test_stream_goes_to_its_source();
  test_no_reply_looks_like_a_frame();
  test_lines_write_rules();
  test_random_all_at_once();
  return finish("lines");
}
