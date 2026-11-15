// Control box — two analog joysticks on an Arduino Nano (step CB.1).
//
// A DIFFERENT PHYSICAL BOARD from everything else in this folder: an ATmega328P Nano on
// the operator's desk, not the rover's ESP32. It is an input device for the console and
// never talks to the rover. Wiring and the whole chain are in docs/control-box.md.
//
// The Nano is deliberately dumb. It prints raw ADC counts and nothing else; the centre,
// the dead zone, the scaling and the axis directions all live in tools/control_box.py,
// so none of them ever needs a reflash.
//
// One line, 50 times a second, 115200 baud:
//
//     J,<steer>,<throttle>,<pan>,<tilt>
//
// The four axes are 0..1023 (about 512 at rest). The joysticks' push switches are not
// used: STOP and CENTRE stay on the console's screen and keyboard.
// Lines starting with '#' are comments for a human watching the monitor.
//
//   python -m platformio run -e controlbox -t upload -t monitor

#include <Arduino.h>

namespace {

const uint8_t PIN_STEER = A0;     // drive stick X
const uint8_t PIN_THROTTLE = A1;  // drive stick Y
const uint8_t PIN_PAN = A2;       // camera stick X
const uint8_t PIN_TILT = A3;      // camera stick Y

const unsigned long BAUD = 115200;
const unsigned long PERIOD_MS = 20;  // 50 lines a second

// Samples averaged per axis per line. The ADC takes ~0.1 ms a sample, so 8 x 4 axes is
// about 3.5 ms of the 20 ms period.
const uint8_t SAMPLES = 8;

// The ADC has one sample-and-hold capacitor shared by every channel. Reading an axis
// straight after a different one carries a little of the previous voltage over, so the
// first conversion after each channel change is thrown away.
uint16_t readAxis(uint8_t pin) {
  analogRead(pin);
  uint16_t sum = 0;
  for (uint8_t i = 0; i < SAMPLES; i++) {
    sum += analogRead(pin);
  }
  return sum / SAMPLES;
}

unsigned long g_next_ms = 0;

}  // namespace

void setup() {
  Serial.begin(BAUD);
  Serial.println(F("# control-box 1"));
  Serial.println(F("# J,steer,throttle,pan,tilt"));
  g_next_ms = millis();
}

void loop() {
  const unsigned long now = millis();
  // Signed difference, so the comparison survives millis() wrapping at 49 days.
  if ((long)(now - g_next_ms) < 0) {
    return;
  }
  g_next_ms += PERIOD_MS;
  // After a stall, restart the schedule instead of sending a burst to catch up.
  if ((long)(now - g_next_ms) > (long)PERIOD_MS) {
    g_next_ms = now + PERIOD_MS;
  }

  const uint16_t steer = readAxis(PIN_STEER);
  const uint16_t throttle = readAxis(PIN_THROTTLE);
  const uint16_t pan = readAxis(PIN_PAN);
  const uint16_t tilt = readAxis(PIN_TILT);

  Serial.print(F("J,"));
  Serial.print(steer);
  Serial.print(',');
  Serial.print(throttle);
  Serial.print(',');
  Serial.print(pan);
  Serial.print(',');
  Serial.println(tilt);
}
