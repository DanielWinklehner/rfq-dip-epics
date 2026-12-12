// R2 of task T33, part b: replays conversation.txt through the PC build of VacuumOpta and
// compares every reply with the one the file expects.
//
//   replay_device conversation.txt [direct|usb|tcp]
//
// The transport (T35): direct = T33's transport alone (the default); usb = through the lines of
// net_lines.hpp on USB, with a silent TCP client connected; tcp = through net_lines.hpp on a TCP
// client, with a second, silent one in the other place and USB idle. The same file, the same
// replies; a reply on any other transport is an error. After "opta-restart" the clients
// connect again.
//
// Prints the transcript ("> <ms> <line>", "< <reply>", "! <event>"); exit code 1 at the first
// reply that differs (or a missing or extra reply), 2 for a file it cannot read.
//
// The file, one item per line, fields separated by one space:
//   <ms> <line>      one pass of loop() at time <ms> with the received line ("-": nothing).
//                    Between two such passes the board runs passes without a line every
//                    IDLE_MS, as loop() does (it talks to the expansion in each one).
//   = <reply>        a reply of the pass above, in order. A pass without "=" lines must have
//                    no reply.
//   ! <event>        before the next pass, at the fake board:
//                      inputs <opta hex> <expansion hex>   levels of I1..I8 and of I1..I16
//                      unplug, plug                        the plug between the modules
//                      module-restart                      the module's power off and on
//                      fail-writes <n>, lose-acks <n>, fail-reads <n>
//                      opta-restart <ms>                   the Opta restarts (setup()) at <ms>
//   # ...            a comment

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "wire.hpp"

static const uint32_t IDLE_MS = 10;
static uint32_t g_last_ms = 0;

// Passes without a line up to (not including) ms
static void idle_until(uint32_t ms)
{
  for (uint32_t t = g_last_ms + IDLE_MS; static_cast<int32_t>(ms - t) > 0; t += IDLE_MS)
    net::via_step(t, nullptr);
}

static int g_line_number = 0;
static const char* g_file = "";

static int fail(const char* what, const char* expected, const char* got)
{
  printf("MISMATCH %s:%d: %s: expected \"%s\", got \"%s\"\n", g_file, g_line_number, what,
         expected, got);
  return 1;
}

int main(int argc, char** argv)
{
  if (argc != 2 && argc != 3) {
    fprintf(stderr, "usage: %s conversation.txt [direct|usb|tcp]\n", argv[0]);
    return 2;
  }
  const char* via = argc == 3 ? argv[2] : "direct";
  if (strcmp(via, "direct") == 0) {
    net::g_via = net::Via::DIRECT;
  } else if (strcmp(via, "usb") == 0) {
    net::g_via = net::Via::USB;
  } else if (strcmp(via, "tcp") == 0) {
    net::g_via = net::Via::TCP;
  } else {
    fprintf(stderr, "unknown transport \"%s\"\n", via);
    return 2;
  }
  g_file = argv[1];
  FILE* f = fopen(argv[1], "r");
  if (f == nullptr) {
    perror(argv[1]);
    return 2;
  }
  net::via_power_on();
  char text[300];
  int passes = 0, replies_checked = 0;
  int replies = 0;          // replies of the last pass
  int expected_next = 0;    // index of the next expected reply of the last pass
  int pass_line = 0;
  while (fgets(text, sizeof(text), f) != nullptr) {
    ++g_line_number;
    text[strcspn(text, "\r\n")] = '\0';
    if (text[0] == '#' || text[0] == '\0')
      continue;

    if (text[0] == '=') {
      const char* want = text[1] == ' ' ? text + 2 : text + 1;
      if (expected_next >= replies)
        return fail("reply", want, "(none)");
      const char* got = box::g_replies[expected_next++];
      if (strcmp(got, want) != 0)
        return fail("reply", want, got);
      ++replies_checked;
      continue;
    }

    // Anything else closes the previous pass: all its replies must have been expected
    if (expected_next < replies) {
      g_line_number = pass_line;
      return fail("extra reply", "(none)", box::g_replies[expected_next]);
    }
    replies = 0;
    expected_next = 0;

    if (text[0] == '!') {
      printf("%s\n", text);
      char event[32] = "";
      unsigned long a = 0, b = 0;
      const int n = sscanf(text + 1, " %31s %lx %lx", event, &a, &b);
      box::FakeBoard& board = box::g_board;
      if (n >= 3 && strcmp(event, "inputs") == 0) {
        board.inputs = (uint8_t)a;
        board.module.inputs = (uint16_t)b;
      } else if (strcmp(event, "unplug") == 0) {
        board.module.plugged = false;
      } else if (strcmp(event, "plug") == 0) {
        board.module.plugged = true;
      } else if (strcmp(event, "module-restart") == 0) {
        board.power_cycle_module();
      } else if (n >= 2 && strcmp(event, "fail-writes") == 0) {
        board.fail_writes = (int)a;
      } else if (n >= 2 && strcmp(event, "lose-acks") == 0) {
        board.lose_acks = (int)a;
      } else if (n >= 2 && strcmp(event, "fail-reads") == 0) {
        board.fail_reads = (int)a;
      } else if (sscanf(text + 1, " opta-restart %lu", &a) == 1) {
        idle_until((uint32_t)a);
        net::via_restart((uint32_t)a);
        g_last_ms = (uint32_t)a;
      } else {
        fprintf(stderr, "%s:%d: unknown event \"%s\"\n", g_file, g_line_number, text);
        return 2;
      }
      continue;
    }

    unsigned long ms = 0;
    int consumed = 0;
    if (sscanf(text, "%lu %n", &ms, &consumed) != 1 || consumed == 0) {
      fprintf(stderr, "%s:%d: cannot parse \"%s\"\n", g_file, g_line_number, text);
      return 2;
    }
    const char* line = text + consumed;
    const bool none = strcmp(line, "-") == 0;
    idle_until((uint32_t)ms);
    replies = net::via_step((uint32_t)ms, none ? nullptr : line);
    g_last_ms = (uint32_t)ms;
    pass_line = g_line_number;
    ++passes;
    printf("> %lu %s\n", ms, none ? "(nothing)" : line);
    for (int i = 0; i < replies && i < 8; ++i)
      printf("< %s\n", box::g_replies[i]);
  }
  fclose(f);
  if (expected_next < replies) {
    g_line_number = pass_line;
    return fail("extra reply", "(none)", box::g_replies[expected_next]);
  }
  if (g_failures != 0) {
    printf("%d checks of the transport FAILED\n", g_failures);
    return 1;
  }
  printf("%d passes, %d replies, every one as expected (%s)\n", passes, replies_checked, via);
  return 0;
}
