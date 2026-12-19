// VacuumOpta - the vacuum's Opta: an Arduino Opta Lite (AFX00003) with one relay expansion
// Opta Ext D1608E (AFX00005). It takes the place of the valve box (AVR/devices/SolenoidValveBox),
// reads the valves' position switches and switches and reads the big turbopump's controller.
// Plain channels: which relay is a valve and which input a switch is the IOC's business.
// See README.md.
//
// Board: "Opta" of the package "Arduino Mbed OS Opta Boards" (fqbn arduino:mbed_opta:opta, the
// same for all three variants), main core (M7). Libraries: AVR/libcom1 and AVR/libutil of this
// repository, and Arduino_Opta_Blueprint 0.2.9 (Arduino's library for the expansions).
//
// This file holds only what touches the board: pins, Serial, the watchdog, the lamps and the
// calls into the expansions' library. The channels and everything they decide are in
// vacuum_device.hpp, tested on a PC (tests/). Pin names: variants/OPTA/pins_arduino.h of the
// core 4.6.0. The library's calls: its sources of version 0.2.9 (src/OptaController.*,
// src/DigitalExpansion.*, src/OptaMsgCommon.h).
//
// Two builds from this one file (task T35, E2):
//  - without network_local.h beside this file: USB serial only, the firmware of task T33;
//  - with network_local.h (made from network_local.h.example; git ignores it): USB serial and a
//    TCP server on the Opta's Ethernet port, both at the same time. Which transport and which
//    client a line came from, the client places and dropped replies are decided in
//    net_lines.hpp, tested on a PC. The identity's FW field ends in " tcp" in this build.
//
// Status: compiled only. It has NOT been run on an Opta.

#include <mbed.h>          // mbed::Watchdog (cores/arduino/mbed/drivers/include/drivers/Watchdog.h)
#include <OptaBlue.h>
#include <libcom1.hpp>
#include "vacuum_device.hpp"

#if __has_include("network_local.h")
#include "network_local.h"
#define VACUUM_OPTA_TCP 1
#else
#define VACUUM_OPTA_TCP 0
#endif

#if VACUUM_OPTA_TCP
#include <Ethernet.h>
#include "net_lines.hpp"
#ifndef VACUUM_OPTA_PORT
#define VACUUM_OPTA_PORT 5025
#endif
#endif

// ---- Constants ----------------------------------------------------------------------------------

// D4: hardware watchdog time in ms, 0 = no watchdog. Started at the end of setup(), after the
// library's start-up of the expansion (OptaController.begin(), about 5.5 s by the library's
// delays), served in every pass of loop(). Limited to Watchdog::get_max_timeout().
// An address assignment in loop() (an expansion restarted) blocks for about 3.5 s, within it.
const uint32_t WATCHDOG_MS = 8000;

const uint8_t INPUT_PINS[vacuum_opta::OPTA_INPUTS] = { I1, I2, I3, I4, I5, I6, I7, I8 };
const uint8_t RELAY_PINS[vacuum_opta::OPTA_RELAYS] = { RELAY1, RELAY2, RELAY3, RELAY4 };
const uint8_t RELAY_LAMPS[vacuum_opta::OPTA_RELAYS] = { LED_RELAY1, LED_RELAY2, LED_RELAY3,
                                                       LED_RELAY4 };
const uint8_t LAMP_EXPANSION_IN_USE = LEDG;   // green lamp of the RESET button: e1 = 1
const uint8_t LAMP_NO_EXPANSION = LEDR;       // red lamp of the RESET button: e1 = 0

// ---- Transport ----------------------------------------------------------------------------------

#if !VACUUM_OPTA_TCP

// USB serial only (D8 of T33)
const char* const FIRMWARE = __DATE__;

mist1::com1::LineBuffer<vacuum_opta::IN_BUFFER> rx;

char* transport_read()          // one complete line, or "" when there is none yet; never waits
{
  while (Serial.available() > 0) {
    if (rx.feed((char)Serial.read()))
      return rx.take();
  }
  return rx.none();
}

void transport_write(char* line)
{
  Serial.println(line);
}

#else // VACUUM_OPTA_TCP

// USB serial and TCP (T35). The FW field of the identity tells this build from the other one;
// the identity's format and the channel list stay as they are.
const char* const FIRMWARE = __DATE__ " tcp";

// Sockets: the listening one, the clients, and a new connection while it replaces a client.
// The core's network stack has MBED_CONF_LWIP_SOCKET_MAX of them (variants/OPTA/mbed_config.h).
static_assert(1 + vacuum_opta::TCP_CLIENTS + 1 <= MBED_CONF_LWIP_SOCKET_MAX,
              "more TCP clients than the network stack has sockets");

EthernetServer server(VACUUM_OPTA_PORT);
EthernetClient clients[vacuum_opta::TCP_CLIENTS];
EthernetClient held;          // a new connection between net_accept() and net_place()
bool server_started = false;

// The byte level for net_lines.hpp. Every call returns without waiting for the network (E3):
// see README.md, "Ethernet", for each call and the line of the core's source it relies on.
class OptaWire : public vacuum_opta::Wire {
public:
  int usb_read() override
  {
    return Serial.available() > 0 ? Serial.read() : -1;
  }

  void usb_write(const char* line) override
  {
    Serial.println(line);     // as T33's firmware
  }

  bool net_accept() override
  {
    if (!server_started) {
      // The listening socket is opened once the link is up with the address, so that a cable
      // plugged in after the start works without a restart.
      if (Ethernet.linkStatus() != LinkON)
        return false;
      server.begin();
      server_started = true;
    }
    held = server.accept();   // the listening socket is non-blocking (MbedServer.cpp:23)
    if (!held)
      return false;
    held.setSocketTimeout(0); // write() then sets timeout 0 = non-blocking (MbedClient.cpp:204)
    return true;
  }

  // `held` keeps sharing the connection until the next accept() replaces it; the client object
  // is a shared pointer to the connection (AClient.h:62), stop() ends it for both.
  void net_place(uint8_t place) override
  {
    clients[place] = held;
  }

  bool net_open(uint8_t place) override
  {
    return clients[place].connected();
  }

  int net_read(uint8_t place) override
  {
    return clients[place].read();
  }

  size_t net_write(uint8_t place, const char* data, size_t n) override
  {
    return clients[place].write(reinterpret_cast<const uint8_t*>(data), n);
  }

  void net_close(uint8_t place) override
  {
    clients[place].stop();    // afterwards read() gives -1 and connected() false
  }
};

OptaWire wire;
vacuum_opta::Lines<vacuum_opta::IN_BUFFER, vacuum_opta::OUT_BUFFER> lines;

char* transport_read()          // one complete line of any source, or ""; never waits
{
  return lines.read();
}

void transport_write(char* line)  // to the source of the line (net_lines.hpp)
{
  lines.write(line);
}

// Fixed address, no DHCP; the MAC address stays the board's own (nullptr: Ethernet.cpp:12).
// Timeout 0: begin() does not wait for the link (the loop in Ethernet.cpp:20 is not entered),
// the interface connects in the background (non-blocking, Ethernet.cpp:17-18).
void network_begin()
{
  const IPAddress address(VACUUM_OPTA_ADDRESS);
  const IPAddress mask(VACUUM_OPTA_MASK);
#ifdef VACUUM_OPTA_GATEWAY
  const IPAddress gateway(VACUUM_OPTA_GATEWAY);
#else
  const IPAddress gateway(0, 0, 0, 0);
#endif
  Ethernet.begin(nullptr, address, gateway, gateway, mask, 0, 0);
  lines.begin(wire, millis());
}

#endif // VACUUM_OPTA_TCP

// ---- The hardware as vacuum_device.hpp sees it --------------------------------------------------

class OptaBoard : public vacuum_opta::Board {
public:
  uint8_t opta_inputs() override
  {
    uint8_t bits = 0;
    for (uint8_t k = 0; k < vacuum_opta::OPTA_INPUTS; ++k) {
      if (digitalRead(INPUT_PINS[k]) == HIGH)
        bits |= (uint8_t)(1u << k);
    }
    return bits;
  }

  void opta_relay(uint8_t relay, bool on) override
  {
    if (relay >= vacuum_opta::OPTA_RELAYS)
      return;
    digitalWrite(RELAY_PINS[relay], on ? HIGH : LOW);
    digitalWrite(RELAY_LAMPS[relay], on ? HIGH : LOW);
  }

  void expansion_lamp(bool in_use) override
  {
    digitalWrite(LAMP_EXPANSION_IN_USE, in_use ? HIGH : LOW);
    digitalWrite(LAMP_NO_EXPANSION, in_use ? LOW : HIGH);
  }

  // The expansion pulls the DETECT line low while it has no address (Module::reset() of the
  // library: after its power-on, a reset, or a reset message). The library reads the same pin
  // in Controller::checkForExpansions().
  bool expansion_restarted() override
  {
    return digitalRead(OPTA_CONTROLLER_DETECT_PIN) == LOW;
  }

  void expansion_discover() override
  {
    OptaController.checkForExpansions();
  }

  uint8_t expansion_count() override
  {
    return OptaController.getExpansionNum();
  }

  vacuum_opta::Kind expansion_kind(uint8_t index) override
  {
    switch (OptaController.getExpansionType(index)) {
      case EXPANSION_OPTA_DIGITAL_MEC:
        return vacuum_opta::Kind::RELAYS;
      case EXPANSION_OPTA_DIGITAL_STS:
        return vacuum_opta::Kind::SOLID_STATE;
      case EXPANSION_DIGITAL_INVALID:
        return vacuum_opta::Kind::DIGITAL_UNKNOWN;
      default:
        return vacuum_opta::Kind::OTHER;
    }
  }

  // DigitalExpansion::updateDigitalOutputs() throws away the result of its transfer, so the
  // transfer is called directly (execute(SET_DIGITAL_OUTPUT)). execute() also reports success
  // when an answer arrived but did not parse (Expansion::i2c_transaction() overwrites
  // EXECUTE_ERR_PROTOCOL with EXECUTE_OK), so the answer in the controller's receive buffer is
  // checked here once more.
  bool expansion_write(uint8_t index, uint8_t relays) override
  {
    Opta::DigitalExpansion* exp = digital(index);
    if (exp == nullptr)
      return false;
    for (uint8_t k = 0; k < vacuum_opta::EXP_RELAYS; ++k)
      exp->digitalWrite(k, (relays & (1u << k)) ? HIGH : LOW, false);
    if (exp->execute(SET_DIGITAL_OUTPUT) != EXECUTE_OK)
      return false;
    return checkAnsSetReceived(OptaController.getRxBuffer(), ANS_ARG_OD_SET_DIGITAL_OUTPUTS,
                               ANS_LEN_OD_SET_DIGITAL_OUTPUTS);
  }

  bool expansion_read(uint8_t index, uint16_t& inputs) override
  {
    Opta::DigitalExpansion* exp = digital(index);
    if (exp == nullptr)
      return false;
    if (exp->execute(GET_DIGITAL_INPUT) != EXECUTE_OK)
      return false;
    if (!checkAnsGetReceived(OptaController.getRxBuffer(), ANS_ARG_OD_GET_DIGITAL_INPUTS,
                             ANS_LEN_OD_GET_DIGITAL_INPUTS))
      return false;
    uint16_t bits = 0;
    for (uint8_t k = 0; k < vacuum_opta::EXP_INPUTS; ++k) {
      if (exp->digitalRead(k, false) == HIGH)
        bits |= (uint16_t)(1u << k);
    }
    inputs = bits;
    return true;
  }

private:
  // The library's object for expansion `index`, only if it is the kind with electromechanical
  // relays (for that kind the library allocates a DigitalMechExpansion, a DigitalExpansion:
  // Controller::getExpansionPtr(), init_exp_type_list()).
  static Opta::DigitalExpansion* digital(uint8_t index)
  {
    if (index >= OptaController.getExpansionNum() ||
        OptaController.getExpansionType(index) != EXPANSION_OPTA_DIGITAL_MEC)
      return nullptr;
    return static_cast<Opta::DigitalExpansion*>(OptaController.getExpansionPtr(index));
  }
};

OptaBoard board;

// ---- Arduino ------------------------------------------------------------------------------------

void setup()
{
  // D1: the Opta's relays and lamps off first. digitalWrite() on a pin without a mode makes it an
  // output with that level in one step (cores/arduino/wiring_digital.cpp).
  for (uint8_t r = 0; r < vacuum_opta::OPTA_RELAYS; ++r) {
    digitalWrite(RELAY_PINS[r], LOW);
    digitalWrite(RELAY_LAMPS[r], LOW);
  }
  digitalWrite(LAMP_EXPANSION_IN_USE, LOW);
  digitalWrite(LAMP_NO_EXPANSION, HIGH);

  for (uint8_t k = 0; k < vacuum_opta::OPTA_INPUTS; ++k)
    pinMode(INPUT_PINS[k], INPUT);

  Serial.begin(115200);     // USB CDC: the baud rate is not used, see README.md

  // D3: default state "all off" and the timeout for every expansion position. Before begin()
  // nothing is sent (no expansion is known yet, Controller::send() refuses); the library sends
  // both to each expansion at every address assignment (DigitalExpansion::startUp()), followed
  // by the last outputs it sent, which are "all off" after a restart.
  for (uint8_t d = 0; d < OPTA_CONTROLLER_MAX_EXPANSION_NUM; ++d)
    Opta::DigitalExpansion::setDefault(OptaController, d, 0x00,
                                       vacuum_opta::EXPANSION_TIMEOUT_MS);

  // Resets the expansions and gives them their addresses. Blocks for about 5.5 s (the library's
  // delays: 2 s after the first reset message, 2 s after the second, 0.3 s and 1 s at the end).
  OptaController.begin();

  // D1: every relay off, on the Opta and on the expansion, before the first command is read.
  vacuum_opta::begin(board, &transport_read, &transport_write, FIRMWARE,
                     vacuum_opta::IOC_TIMEOUT_MS, millis());

#if VACUUM_OPTA_TCP
  // T35: the network starts with every relay off, and before the watchdog
  network_begin();
#endif

  // D4, after the expansion's start-up, which the watchdog must not cut short
  if (WATCHDOG_MS != 0) {
    mbed::Watchdog& watchdog = mbed::Watchdog::get_instance();
    uint32_t max_ms = watchdog.get_max_timeout();
    watchdog.start(WATCHDOG_MS < max_ms ? WATCHDOG_MS : max_ms);
  }
}

void loop()
{
#if VACUUM_OPTA_TCP
  lines.service(millis());       // clients gone, at most one close, at most one new connection
#endif
  vacuum_opta::step(millis());   // inputs, expansion, at most one command; never waits for input
  if (WATCHDOG_MS != 0)
    mbed::Watchdog::get_instance().kick();
}
