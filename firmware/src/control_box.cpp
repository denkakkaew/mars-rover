// Control box — two analog joysticks and four push buttons on an Arduino Nano
// (steps CB.1 and CB.4a).
//
// A DIFFERENT PHYSICAL BOARD from everything else in this folder: an ATmega328P Nano on
// the operator's desk, not the rover's ESP32. It is an input device for the console and
// never talks to the rover. Wiring and the whole chain are in docs/control-box.md.
//
// The Nano is deliberately dumb. It prints raw ADC counts and raw button levels and
// nothing else; the centre, the dead zone, the scaling, the axis directions and the
// button debouncing all live in tools/control_box.py, so none of them ever needs a
// reflash.
//
// One line, 50 times a second, 115200 baud:
//
//     J,<steer>,<throttle>,<pan>,<tilt>,<buttons>
//     J,512,498,510,505,0000
//
// The four axes are 0..1023 (about 512 at rest). <buttons> is four characters, '1' for
// pressed, in the order STOP, ANALYSE, SPEED, CENTRE. The joysticks' own push switches
// are not used. Lines starting with '#' are comments for a human watching the monitor.
//
//   python -m platformio run -e controlbox -t upload -t monitor

#include <Arduino.h>

namespace {

const uint8_t PIN_STEER = A0;     // drive stick X
const uint8_t PIN_THROTTLE = A1;  // drive stick Y
const uint8_t PIN_PAN = A2;       // camera stick X
const uint8_t PIN_TILT = A3;      // camera stick Y

// Momentary, normally-open buttons, each between its pin and GND. The internal pull-up
// holds the pin HIGH at rest; pressed reads LOW. In the order they are printed. D0/D1
// are the USB serial link and D13's LED defeats a pull-up, so neither is used.
const uint8_t PIN_BUTTONS[] = {
    2,  // STOP     (red)
    3,  // ANALYSE  (green)
    4,  // SPEED    (green)
    5,  // CENTRE   (green)
};
const uint8_t BUTTON_COUNT = sizeof(PIN_BUTTONS) / sizeof(PIN_BUTTONS[0]);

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
  for (uint8_t i = 0; i < BUTTON_COUNT; i++) {
    pinMode(PIN_BUTTONS[i], INPUT_PULLUP);
  }
  Serial.begin(BAUD);
  Serial.println(F("# control-box 2"));
  Serial.println(F("# J,steer,throttle,pan,tilt,buttons (stop analyse speed centre)"));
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
  Serial.print(tilt);
  Serial.print(',');
  // Raw levels, no debouncing: that is the bridge's job.
  for (uint8_t i = 0; i < BUTTON_COUNT; i++) {
    Serial.print(digitalRead(PIN_BUTTONS[i]) == LOW ? '1' : '0');
  }
  Serial.println();
}
