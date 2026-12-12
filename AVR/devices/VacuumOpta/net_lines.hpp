#ifndef vacuum_opta_net_lines_hpp
#define vacuum_opta_net_lines_hpp

// The lines of VacuumOpta when it has more than one transport (task T35): USB serial and up to
// TCP_CLIENTS clients of a TCP server, all at the same time. Without Arduino types, tested on a
// PC (tests/test_lines.cpp); the sketch gives the byte level through the interface Wire below.
//
// What is decided here (E1, E4, E5, E6 of T35):
//  - Each source (USB, and each client place) has its own LineBuffer: a line ends with LF, a CR
//    is dropped, an overlong line becomes "!" (libcom1's LineBuffer). Lines of different sources
//    never mix, however their bytes arrive.
//  - read() hands libcom1 at most one complete line per call, taking the sources in turn, and
//    remembers where the line came from. The reply to that line goes back to that source only.
//  - A stream frame of libcom1 ("t<seq>:<ms>:...", after "P<ms>") goes to the source that sent
//    the last "P" answered "ok". A write that is neither (no line is waiting for its reply) is
//    dropped.
//  - Over TCP a reply and its LF go out in one write. A reply that cannot be written whole is
//    dropped, and that client is closed. USB replies go to the sketch as one line, which sends
//    them as T33's firmware did.
//  - TCP_CLIENTS places. A new connection while all places are taken replaces the client that
//    has been silent longest (no byte received for the longest time).
//  - Nothing here touches a relay. A client that goes, a failed write, a lost link only close
//    places; the device (vacuum_device.hpp) does not hear of it.
//
// Bounds of one pass (E3), what the sketch's calls of Wire are allowed to cost:
//  - service(): at most TCP_CLIENTS calls of net_open(), at most ONE net_close() and at most one
//    net_accept() with one net_place().
//  - read(): at most READ_LIMIT bytes from each source, so at most SOURCES * READ_LIMIT calls
//    of usb_read() / net_read(), and none of them may wait.
//  - write(): at most one usb_write() or one net_write(); a failed net_write() only marks the
//    place, its net_close() comes in a later service().

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <libcom1.hpp>

namespace vacuum_opta {

constexpr uint8_t TCP_CLIENTS = 2;           // E4: the IOC and one probe
constexpr uint8_t SOURCE_USB = 0;            // source 0 is USB, source 1 + p is client place p
constexpr uint8_t SOURCES = 1 + TCP_CLIENTS;
constexpr uint8_t NO_SOURCE = 0xFF;
constexpr size_t READ_LIMIT = 256;           // bytes taken from one source in one read()

// The byte level of the transports, as the sketch gives it. No function may wait.
class Wire {
public:
  virtual ~Wire() {}
  // USB: the next received byte, or -1 when there is none.
  virtual int usb_read() = 0;
  // USB: one reply line, without its line end.
  virtual void usb_write(const char* line) = 0;
  // TCP: take a waiting new connection, if there is one, and hold it. True if one was taken.
  virtual bool net_accept() = 0;
  // TCP: the connection taken by the last net_accept() becomes the client in place `place`
  // (a free place).
  virtual void net_place(uint8_t place) = 0;
  // TCP: false when the client in `place` is known to be gone.
  virtual bool net_open(uint8_t place) = 0;
  // TCP: the next received byte of the client in `place`, or -1 when there is none.
  virtual int net_read(uint8_t place) = 0;
  // TCP: write n bytes to the client in `place`; returns how many were taken.
  virtual size_t net_write(uint8_t place, const char* data, size_t n) = 0;
  // TCP: close the client in `place`; the place is free afterwards.
  virtual void net_close(uint8_t place) = 0;
};

// IN: the longest line + 1 (as LineBuffer). OUT: libcom1's output buffer.
template <size_t IN, size_t OUT>
class Lines {
public:
  // Counters, for the tests
  uint32_t accepted = 0, replaced = 0, closed = 0, dropped = 0, failed_writes = 0;

  void begin(Wire& wire, uint32_t now_ms)
  {
    *this = Lines();
    m_wire = &wire;
    m_now = now_ms;
  }

  // Once per pass of loop(), before the device reads: places whose client is gone, at most one
  // close, at most one new connection.
  void service(uint32_t now_ms)
  {
    m_now = now_ms;
    if (m_wire == nullptr)
      return;
    for (uint8_t p = 0; p < TCP_CLIENTS; ++p) {
      if (m_open[p] && !m_closing[p] && !m_wire->net_open(p))
        m_closing[p] = true;
    }
    bool closed_one = false;
    for (uint8_t p = 0; p < TCP_CLIENTS && !closed_one; ++p) {
      if (m_open[p] && m_closing[p]) {
        close(p);
        closed_one = true;
      }
    }
    // A new connection. After a close above a place is free, so a replacement (the second
    // close) happens only in a pass without one.
    uint8_t place = free_place();
    if (!m_wire->net_accept())
      return;
    if (place == NO_SOURCE) {
      place = silent_longest();
      close(place);
      ++replaced;
    }
    m_wire->net_place(place);
    m_open[place] = true;
    m_closing[place] = false;
    m_heard[place] = m_now;
    m_rx[1 + place].reset();
    ++accepted;
  }

  // libcom1's read function: one complete line, or "" when no source has one.
  char* read()
  {
    m_current = NO_SOURCE;
    m_reply_due = false;
    if (m_wire == nullptr)
      return m_rx[0].none();
    for (uint8_t k = 0; k < SOURCES; ++k) {
      const uint8_t s = static_cast<uint8_t>((m_next + k) % SOURCES);
      if (s != SOURCE_USB && !usable(s - 1))
        continue;
      for (size_t n = 0; n < READ_LIMIT; ++n) {
        const int c = (s == SOURCE_USB) ? m_wire->usb_read() : m_wire->net_read(s - 1);
        if (c < 0)
          break;
        if (s != SOURCE_USB)
          m_heard[s - 1] = m_now;
        if (m_rx[s].feed(static_cast<char>(c))) {
          char* line = m_rx[s].take();
          m_current = s;
          m_reply_due = true;
          m_current_is_period = (line[0] == 'P');
          m_next = static_cast<uint8_t>((s + 1) % SOURCES);
          return line;
        }
      }
    }
    return m_rx[0].none();
  }

  // libcom1's write function: the reply goes to the source of the line, a stream frame to the
  // source that asked for the stream.
  void write(const char* text)
  {
    uint8_t to = NO_SOURCE;
    if (is_stream_frame(text)) {
      to = m_stream_to;
    } else if (m_reply_due) {
      to = m_current;
      m_reply_due = false;
      if (m_current_is_period && strcmp(text, "ok") == 0)
        m_stream_to = m_current;
    }
    send(to, text);
  }

  // Where the line of this pass came from (NO_SOURCE: none), and where the stream goes
  uint8_t current() const { return m_current; }
  uint8_t stream_to() const { return m_stream_to; }
  bool open(uint8_t place) const { return place < TCP_CLIENTS && m_open[place]; }
  bool closing(uint8_t place) const { return place < TCP_CLIENTS && m_closing[place]; }

private:
  Wire* m_wire = nullptr;
  uint32_t m_now = 0;
  mist1::com1::LineBuffer<IN> m_rx[SOURCES];
  bool m_open[TCP_CLIENTS] = {};
  bool m_closing[TCP_CLIENTS] = {};   // to be closed in the next service(); not read, not written
  uint32_t m_heard[TCP_CLIENTS] = {}; // when the client's last byte arrived (or it connected)
  uint8_t m_next = 0;                 // the source read() looks at first
  uint8_t m_current = NO_SOURCE;
  bool m_reply_due = false;
  bool m_current_is_period = false;
  uint8_t m_stream_to = NO_SOURCE;
  char m_out[OUT + 2] = {};

  bool usable(uint8_t place) const { return m_open[place] && !m_closing[place]; }

  uint8_t free_place() const
  {
    for (uint8_t p = 0; p < TCP_CLIENTS; ++p) {
      if (!m_open[p])
        return p;
    }
    return NO_SOURCE;
  }

  // The open place whose client has been silent longest; the first of equals.
  uint8_t silent_longest() const
  {
    uint8_t best = 0;
    for (uint8_t p = 1; p < TCP_CLIENTS; ++p) {
      if (static_cast<uint32_t>(m_now - m_heard[p]) > static_cast<uint32_t>(m_now - m_heard[best]))
        best = p;
    }
    return best;
  }

  void close(uint8_t place)
  {
    m_wire->net_close(place);
    m_open[place] = false;
    m_closing[place] = false;
    m_rx[1 + place].reset();
    if (m_current == 1 + place) {
      m_current = NO_SOURCE;
      m_reply_due = false;
    }
    if (m_stream_to == 1 + place)
      m_stream_to = NO_SOURCE;
    ++closed;
  }

  // libcom1's stream frame: "t<seq>:<ms>:<values>". No reply of this device starts with 't'
  // ("ok", "ERR<n>", "o<values>", "oID=..."; tests/test_lines.cpp checks it on random lines).
  static bool is_stream_frame(const char* text)
  {
    return text[0] == 't' && text[1] >= '0' && text[1] <= '9';
  }

  void send(uint8_t to, const char* text)
  {
    if (to == SOURCE_USB) {
      m_wire->usb_write(text);
      return;
    }
    if (to == NO_SOURCE || !usable(to - 1)) {
      ++dropped;
      return;
    }
    size_t n = strlen(text);
    if (n > OUT)
      n = OUT;
    memcpy(m_out, text, n);
    m_out[n] = '\n';
    if (m_wire->net_write(to - 1, m_out, n + 1) != n + 1) {
      // E4: dropped, and the client is closed (in the next service(): one close per pass).
      // Until then nothing more is written to it (usable() above); close() ends its stream.
      ++dropped;
      ++failed_writes;
      m_closing[to - 1] = true;
    }
  }
};

} // namespace vacuum_opta

#endif // vacuum_opta_net_lines_hpp
