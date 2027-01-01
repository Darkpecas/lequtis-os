# REA Mousebot

A small ESP32 (MicroPython) wheeled robot that cruises, sees obstacles with an
HC-SR04 ultrasonic sensor, backs off, spins, and goes again.

## Bill of materials (approx.)
- ESP32 DevKit v1 (x1)
- 2WD chassis with TT motors (x2)
- TB6612FNG or L298N driver (x1) - TB6612 runs cooler and is the better buy
- HC-SR04 ultrasonic sensor (x1)
- 1k + 2k resistors for the ECHO divider (5 V -> 3.3 V)
- 18650 / LiPo pack with a 5 V regulator (x1)

## Wiring
| Function | ESP32 GPIO |
| --- | --- |
| Left motor IN1 / IN2 / PWM | 26 / 27 / 25 |
| Right motor IN3 / IN4 / PWM | 32 / 33 / 16 |
| HC-SR04 TRIG / ECHO | 5 / 18 (ECHO via divider) |
| TB6612 STBY | 4 (driven high at start; skip on L298N) |

The TB6612 stays in standby unless STBY is pulled high, so it must be wired
(or tied to 3.3 V). L298N boards have no STBY pin.

Avoid GPIO 0, 2, 12, 15 (boot strapping pins).

## Run (manual flash, no auto-flash)
```sh
pip install mpremote
mpremote connect auto fs cp main.py :main.py
mpremote connect auto reset
```

## Safety
- Lift the wheels before first power-up.
- Sensor fault for 5 cycles = motors stop.
- Ctrl-C in the REPL stops the motors.

## Next steps (roadmap)
1. Add a phone web page (Safari on iPhone) served by the ESP32 for start/stop.
2. Add a second sensor for wall-following.
3. LED status ring (WLED-style) for state.

## Learn more (videos & docs)
- Random Nerd Tutorials, HC-SR04 with ESP32 MicroPython: https://randomnerdtutorials.com/micropython-hc-sr04-ultrasonic-esp32-esp8266/
- Makerfabs, MicroPython ESP32 ultrasonic tutorial: https://makerfabs.com/blog/post/micropython-esp32-tutorial-interfacing-ultrasonic-sensor
- Ralph Bacon, HC-SR04 on a 2WD buggy (GitHub): https://github.com/RalphBacon/HC-SR04-Ultrasonic-Sensor
- YouTube channels for this kind of build: DroneBot Workshop (https://www.youtube.com/@DroneBotWorkshop), Dave's Garage (https://www.youtube.com/@DavesGarage)
