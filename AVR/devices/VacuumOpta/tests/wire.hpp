#ifndef vacuum_opta_tests_wire_hpp
#define vacuum_opta_tests_wire_hpp

// The PC build of VacuumOpta with the lines of net_lines.hpp (task T35): the device of box.hpp,
// its transport replaced by vacuum_opta::Lines over FakeWire, a fake of USB and of the TCP
// server with its connections.
//
// FakeWire keeps, for every connection (by id, not by place) and for USB, the bytes the network
// delivered, the bytes the Opta wrote, and a model line buffer fed with exactly the bytes Lines
// took. So the tests know, independent of Lines, which source and which connection a line
// came from. The harness checks on every write (where it went, in how many writes) and after
// every pass (how many calls of each kind the pass made: the bounds of E3).

#include <deque>
#include <string>
#include <vector>
#include "box.hpp"
#include "check.hpp"
#include "../net_lines.hpp"

namespace net {

using namespace vacuum_opta;

static const int NONE = -2;     // no sink (in the model of the stream's owner)
static const int USB = -1;      // the sink "USB"; connections are 0, 1, 2, ...

struct Conn {
  std::string arrived;          // bytes the network delivered to the Opta
  size_t pos = 0;               // how many of them the Opta has read
  std::string written;          // bytes the Opta wrote to it
  std::vector<size_t> write_sizes;  // the size of each write call
  size_t room = (size_t)-1;     // bytes it still takes (a client that stops reading: small)
  bool alive = true;            // false: the library reports it gone (connected() false)
  bool accepted = false;
  bool closed = false;          // closed by the Opta
  bool write_failed = false;    // a write did not fit
  int place = -1;
  mist1::com1::LineBuffer<IN_BUFFER> model;
};

struct Counts {
  int open = 0, close = 0, accept = 0, place = 0, read = 0, write = 0, usb_read = 0,
      usb_write = 0;
};

static Lines<IN_BUFFER, OUT_BUFFER> g_lines;   // the lines under test (FakeWire checks them)

class FakeWire : public Wire {
public:
  std::vector<Conn> conns;
  std::deque<int> waiting;      // connected, not yet accepted
  int place_conn[TCP_CLIENTS];
  int held = -1;
  std::string usb_in;
  size_t usb_pos = 0;
  std::vector<std::string> usb_out;
  mist1::com1::LineBuffer<IN_BUFFER> usb_model;
  Counts n;
  // The line the model saw completed during the current read(): its sink and text
  int completed_sink = NONE;
  std::string completed_line;
  int completed_count = 0;

  FakeWire()
  {
    for (uint8_t p = 0; p < TCP_CLIENTS; ++p)
      place_conn[p] = -1;
  }

  int connect()
  {
    conns.push_back(Conn());
    const int id = static_cast<int>(conns.size()) - 1;
    waiting.push_back(id);
    return id;
  }

  Conn* at(uint8_t place)
  {
    const int id = place_conn[place];
    return id < 0 ? nullptr : &conns[id];
  }

  void model_feed(int sink, mist1::com1::LineBuffer<IN_BUFFER>& model, char c)
  {
    if (model.feed(c)) {
      completed_sink = sink;
      completed_line = model.take();
      ++completed_count;
    }
  }

  // ---- Wire ----------------------------------------------------------------------------------

  int usb_read() override
  {
    ++n.usb_read;
    if (usb_pos >= usb_in.size())
      return -1;
    const char c = usb_in[usb_pos++];
    model_feed(USB, usb_model, c);
    return static_cast<unsigned char>(c);
  }

  void usb_write(const char* line) override
  {
    ++n.usb_write;
    usb_out.push_back(line);
  }

  bool net_accept() override
  {
    ++n.accept;
    if (waiting.empty())
      return false;
    held = waiting.front();
    waiting.pop_front();
    return true;
  }

  void net_place(uint8_t place) override
  {
    ++n.place;
    CHECK_MSG(held >= 0, "net_place without a connection");
    CHECK_MSG(place < TCP_CLIENTS && place_conn[place] < 0, "place %u is not free", place);
    if (held < 0 || place >= TCP_CLIENTS)
      return;
    place_conn[place] = held;
    conns[held].accepted = true;
    conns[held].place = place;
    held = -1;
  }

  bool net_open(uint8_t place) override
  {
    ++n.open;
    Conn* c = at(place);
    return c != nullptr && c->alive;
  }

  int net_read(uint8_t place) override
  {
    ++n.read;
    // A place marked for closing is never read (its client is gone or its write failed)
    CHECK_MSG(!g_lines.closing(place), "read of place %u, marked for closing", place);
    Conn* c = at(place);
    CHECK_MSG(c != nullptr, "read of the empty place %u", place);
    if (c == nullptr || c->pos >= c->arrived.size())
      return -1;
    const char ch = c->arrived[c->pos++];
    model_feed(place_conn[place], c->model, ch);
    return static_cast<unsigned char>(ch);
  }

  size_t net_write(uint8_t place, const char* data, size_t len) override
  {
    ++n.write;
    Conn* c = at(place);
    CHECK_MSG(c != nullptr, "write to the empty place %u", place);
    if (c == nullptr)
      return 0;
    const size_t take = len < c->room ? len : c->room;
    c->room -= take;
    if (take < len)
      c->write_failed = true;
    c->written.append(data, take);
    c->write_sizes.push_back(len);
    return take;
  }

  void net_close(uint8_t place) override
  {
    ++n.close;
    Conn* c = at(place);
    CHECK_MSG(c != nullptr, "close of the empty place %u", place);
    if (c != nullptr) {
      c->closed = true;
      c->place = -1;
    }
    place_conn[place] = -1;
  }
};

// ---- The device over Lines ------------------------------------------------------------------

static FakeWire g_wire;

// The model of the routing, kept by the harness from what it saw, not from Lines
static int g_line_sink = NONE;       // the sink of this pass's line, until its reply
static bool g_line_is_period = false;
static int g_stream_owner = NONE;    // where stream frames must go
static std::vector<std::string> g_emitted;   // what libcom1 wrote in this pass, in order
static std::string g_delivered;      // the line of this pass ("" none)
static int g_delivered_sink = NONE;
static bool g_check_routing = true;
static uint32_t g_pass_count = 0;

static bool is_frame(const std::string& t)
{
  return t.size() >= 2 && t[0] == 't' && t[1] >= '0' && t[1] <= '9';
}

static char* lines_read()
{
  g_wire.completed_sink = NONE;
  g_wire.completed_line.clear();
  const int before = g_wire.completed_count;
  char* line = g_lines.read();
  const int completed = g_wire.completed_count - before;
  if (line[0] != '\0') {
    // E6: no CR reaches libcom1
    CHECK_MSG(strchr(line, '\r') == nullptr, "read() gave a line with a CR");
    // Exactly one source completed exactly this line during this read(), and it is the one
    CHECK_MSG(completed == 1 && g_wire.completed_line == line,
              "read() gave \"%s\", the model completed %d line(s), last \"%s\"", line,
              completed, g_wire.completed_line.c_str());
    g_line_sink = g_wire.completed_sink;
    g_delivered = line;
    g_delivered_sink = g_wire.completed_sink;
    g_line_is_period = (line[0] == 'P');
  } else {
    CHECK_MSG(completed == 0, "a line completed but read() gave none");
    g_line_sink = NONE;
  }
  return line;
}

static size_t written_size(int id) { return g_wire.conns[id].written.size(); }

static void lines_write(char* text)
{
  const std::string t = text;
  g_emitted.push_back(t);
  const size_t usb_before = g_wire.usb_out.size();
  std::vector<size_t> before, calls_before;
  for (size_t id = 0; id < g_wire.conns.size(); ++id) {
    before.push_back(g_wire.conns[id].written.size());
    calls_before.push_back(g_wire.conns[id].write_sizes.size());
  }
  const int wire_calls = g_wire.n.write + g_wire.n.usb_write;

  int expect = NONE;
  const bool frame = is_frame(t);
  if (frame) {
    expect = g_stream_owner;
    // A client known to be gone, or whose write failed, gets nothing more
    if (expect >= 0 && (!g_wire.conns[expect].alive || g_wire.conns[expect].write_failed))
      expect = NONE;
  } else if (g_line_sink != NONE) {
    expect = g_line_sink;
    g_line_sink = NONE;
  }

  g_lines.write(text);

  if (!g_check_routing)
    return;
  CHECK_MSG(g_wire.n.write + g_wire.n.usb_write - wire_calls <= 1,
            "one write of libcom1 became %d writes", g_wire.n.write + g_wire.n.usb_write -
                                                         wire_calls);
  // Nothing went anywhere else
  CHECK_MSG(g_wire.usb_out.size() == usb_before + (expect == USB ? 1u : 0u),
            "\"%s\": USB got %d lines, expected %d (sink %d)", text,
            (int)(g_wire.usb_out.size() - usb_before), expect == USB ? 1 : 0, expect);
  if (expect == USB && g_wire.usb_out.size() == usb_before + 1)
    CHECK_MSG(g_wire.usb_out.back() == t, "USB got \"%s\" for \"%s\"",
              g_wire.usb_out.back().c_str(), text);
  bool failed = false;
  for (size_t id = 0; id < g_wire.conns.size(); ++id) {
    Conn& c = g_wire.conns[id];
    const size_t grew = c.written.size() - before[id];
    const size_t calls = c.write_sizes.size() - calls_before[id];
    if (static_cast<int>(id) != expect) {
      CHECK_MSG(grew == 0 && calls == 0, "\"%s\" reached connection %d, expected sink %d", text,
                (int)id, expect);
      continue;
    }
    if (c.closed) {        // closed before the reply: nothing may arrive
      CHECK_MSG(calls == 0, "write to closed connection %d", (int)id);
      continue;
    }
    // E6: the reply and its LF in one write
    CHECK_MSG(calls == 1 && c.write_sizes.back() == t.size() + 1,
              "\"%s\" to connection %d: %d writes", text, (int)id, (int)calls);
    const std::string want = t + "\n";
    if (grew == want.size()) {
      CHECK(c.written.compare(before[id], grew, want) == 0);
    } else {
      failed = true;       // E4: did not fit; the client must be closed (checked by the pass)
      CHECK(c.written.compare(before[id], grew, want, 0, grew) == 0);
    }
  }
  if (failed && expect == g_stream_owner)
    g_stream_owner = NONE;
  if (!frame && !failed && g_line_is_period && t == "ok" && expect != NONE)
    g_stream_owner = expect;
}

// The stream's owner is gone when its connection is closed
static void forget_closed_owner()
{
  if (g_stream_owner >= 0 && g_wire.conns[g_stream_owner].closed)
    g_stream_owner = NONE;
}

static uint32_t g_now = 0;

// A board as new, with Lines as its transport
static void start(uint32_t ioc_timeout_ms = IOC_TIMEOUT_MS)
{
  g_wire = FakeWire();
  g_now = 0;
  box::power_on(g_now, ioc_timeout_ms, &lines_read, &lines_write);
  g_lines.begin(g_wire, g_now);
  g_stream_owner = NONE;
  g_line_sink = NONE;
  g_check_routing = true;
}

// One pass of loop() at g_now: service(), then the device's step (the sketch's loop()).
// Checks the bounds of one pass (E3) and that a failed write closes its client in the next
// pass (E4).
static void pass()
{
  std::vector<bool> failed_before;
  for (size_t id = 0; id < g_wire.conns.size(); ++id) {
    const Conn& c = g_wire.conns[id];
    failed_before.push_back(c.accepted && !c.closed && c.write_failed);
  }
  g_wire.n = Counts();
  g_emitted.clear();
  g_delivered.clear();
  g_delivered_sink = NONE;
  box::g_board.tick(g_now);
  g_lines.service(g_now);
  forget_closed_owner();
  vacuum_opta::step(g_now);
  forget_closed_owner();
  ++g_pass_count;

  const Counts& n = g_wire.n;
  CHECK_MSG(n.close <= 1, "pass with %d closes", n.close);
  CHECK_MSG(n.accept <= 1 && n.place <= n.accept, "pass with %d accepts, %d placed", n.accept,
            n.place);
  CHECK_MSG(n.open <= TCP_CLIENTS, "pass with %d open checks", n.open);
  CHECK_MSG(n.read + n.usb_read <= static_cast<int>(SOURCES * READ_LIMIT),
            "pass with %d byte reads", n.read + n.usb_read);
  CHECK_MSG(n.write + n.usb_write <= 2, "pass with %d writes", n.write + n.usb_write);
  // A client whose write failed in an earlier pass is closed by now, unless the one close of
  // this pass went elsewhere (then it is next): at most TCP_CLIENTS passes.
  for (size_t id = 0; id < failed_before.size(); ++id) {
    if (failed_before[id])
      CHECK_MSG(g_wire.conns[id].closed || n.close == 1,
                "connection %d: write failed, not closed, and no close in this pass", (int)id);
  }
}

static void run_ms(uint32_t ms, uint32_t pass_ms = 2)
{
  const uint32_t end = g_now + ms;
  while (static_cast<int32_t>(end - g_now) > 0) {
    g_now += pass_ms;
    pass();
  }
}

// The lines a connection received, in order
static std::vector<std::string> received(int id)
{
  std::vector<std::string> out;
  const std::string& w = g_wire.conns[id].written;
  size_t start = 0;
  for (size_t k = 0; k < w.size(); ++k) {
    if (w[k] == '\n') {
      out.push_back(w.substr(start, k - start));
      start = k + 1;
    }
  }
  return out;
}

static std::string last_received(int id)
{
  const std::vector<std::string> r = received(id);
  return r.empty() ? std::string("(none)") : r.back();
}

static std::string last_usb()
{
  return g_wire.usb_out.empty() ? std::string("(none)") : g_wire.usb_out.back();
}

// Sends a line (with LF) on a connection or on USB (sink USB) and runs passes until a reply
// came on that sink or 50 passes went by. Returns the reply or "(none)".
static std::string ask(int sink, const std::string& line, const char* end = "\n")
{
  const size_t before = sink == USB ? g_wire.usb_out.size() : received(sink).size();
  if (sink == USB)
    g_wire.usb_in += line + end;
  else
    g_wire.conns[sink].arrived += line + end;
  for (int k = 0; k < 50; ++k) {
    g_now += 2;
    pass();
    if (sink == USB && g_wire.usb_out.size() > before)
      return g_wire.usb_out[before];
    if (sink != USB) {
      const std::vector<std::string> r = received(sink);
      if (r.size() > before)
        return r[before];
    }
  }
  return "(none)";
}

// A new connection, accepted in the next pass
static int connect_now()
{
  const int id = g_wire.connect();
  g_now += 2;
  pass();
  return id;
}

// ---- For replay_device: the conversation through one transport ----------------------------

enum class Via { DIRECT, USB, TCP };
static Via g_via = Via::DIRECT;
static int g_replay_conn = -1;
static int g_idle_conn = -1;

static void via_restart(uint32_t now_ms)
{
  if (g_via == Via::DIRECT) {
    box::restart(now_ms);
    return;
  }
  // The Opta restarts: its connections are gone; the clients connect again
  g_wire = FakeWire();
  g_now = now_ms;
  box::restart(now_ms, IOC_TIMEOUT_MS, &lines_read, &lines_write);
  g_lines.begin(g_wire, now_ms);
  g_stream_owner = NONE;
  g_line_sink = NONE;
  g_idle_conn = g_wire.connect();       // a silent client (a probe) in the other place
  g_replay_conn = g_wire.connect();
}

static void via_power_on()
{
  if (g_via == Via::DIRECT) {
    box::power_on(0);
    return;
  }
  start();
  g_idle_conn = g_wire.connect();
  g_replay_conn = g_wire.connect();
}

// One pass with a line on the chosen transport; its replies go into box::g_replies as
// box::step() puts them. Replies on any other sink are an error.
static int via_step(uint32_t now_ms, const char* line)
{
  if (g_via == Via::DIRECT)
    return box::step(now_ms, line);
  const int sink = g_via == Via::USB ? USB : g_replay_conn;
  const size_t usb_before = g_wire.usb_out.size();
  const size_t idle_before = g_wire.conns[g_idle_conn].written.size();
  const size_t before = sink == USB ? g_wire.usb_out.size() : received(sink).size();
  if (line != nullptr) {
    if (sink == USB)
      g_wire.usb_in += std::string(line) + "\n";
    else
      g_wire.conns[sink].arrived += std::string(line) + "\n";
  }
  g_now = now_ms;
  pass();
  std::vector<std::string> got;
  if (sink == USB) {
    got.assign(g_wire.usb_out.begin() + before, g_wire.usb_out.end());
  } else {
    const std::vector<std::string> r = received(sink);
    got.assign(r.begin() + before, r.end());
    CHECK_MSG(g_wire.usb_out.size() == usb_before, "a reply went to USB");
  }
  CHECK_MSG(g_wire.conns[g_idle_conn].written.size() == idle_before,
            "a reply went to the idle client");
  box::g_reply_count = static_cast<int>(got.size());
  for (size_t k = 0; k < got.size() && k < 8; ++k) {
    strncpy(box::g_replies[k], got[k].c_str(), OUT_BUFFER);
    box::g_replies[k][OUT_BUFFER] = '\0';
  }
  return box::g_reply_count;
}

} // namespace net

#endif
