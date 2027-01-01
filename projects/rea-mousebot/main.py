# REA Mousebot - ESP32 MicroPython obstacle-avoiding 2-wheel robot
# Flash manually with mpremote (never auto-flash). Stops on any sensor fault.
from machine import Pin, PWM, time_pulse_us
import time
import urandom

# ---- Pin map (avoid strapping pins 0, 2, 12, 15) ----
LEFT_IN1, LEFT_IN2, LEFT_EN = 26, 27, 25
RIGHT_IN3, RIGHT_IN4, RIGHT_EN = 32, 33, 16
TRIG_PIN, ECHO_PIN = 5, 18      # HC-SR04; ECHO is 5 V -> use a 1k/2k divider
STBY_PIN = 4          # TB6612 standby: must be high to run. Set None for L298N.

STOP_CM = 20          # turn-around threshold
CRUISE = 0.6          # 0..1 duty
MAX_DIST_CM = 400

class Motor:
    def __init__(self, in1, in2, en, inverted=False):
        self.a = Pin(in1, Pin.OUT)
        self.b = Pin(in2, Pin.OUT)
        self.pwm = PWM(Pin(en), freq=1000, duty=0)
        self.inv = inverted

    def drive(self, speed):
        speed = max(-1.0, min(1.0, speed))
        duty = int(abs(speed) * 1023)
        forward = (speed >= 0) != self.inv
        self.a.value(1 if forward else 0)
        self.b.value(0 if forward else 1)
        self.pwm.duty(duty)

    def stop(self):
        self.a.off(); self.b.off(); self.pwm.duty(0)

# TB6612 standby: hold high so the driver runs (left unset on L298N).
stby = Pin(STBY_PIN, Pin.OUT, value=1) if STBY_PIN is not None else None

left = Motor(LEFT_IN1, LEFT_IN2, LEFT_EN)
right = Motor(RIGHT_IN3, RIGHT_IN4, RIGHT_EN, inverted=True)

trig = Pin(TRIG_PIN, Pin.OUT, value=0)
echo = Pin(ECHO_PIN, Pin.IN)

def distance_cm():
    """Return distance in cm, or None on timeout/fault."""
    trig.off(); time.sleep_us(2)
    trig.on(); time.sleep_us(10); trig.off()
    t = time_pulse_us(echo, 1, 30000)   # 30 ms ~ 5 m max
    if t < 0:
        return None
    d = t / 58.0
    return d if d <= MAX_DIST_CM else MAX_DIST_CM

def drive(l, r):
    left.drive(l); right.drive(r)

def stop():
    left.stop(); right.stop()

def run():
    fails = 0
    while True:
        d = distance_cm()
        if d is None:
            fails += 1
            stop()
            if fails > 5:          # sensor dead: halt for safety
                print("Sensor fault - halted")
                return
            time.sleep_ms(50)
            continue
        fails = 0
        if d > STOP_CM:
            drive(CRUISE, CRUISE)
            time.sleep_ms(60)
        else:
            stop()
            drive(-CRUISE, -CRUISE)          # back off
            time.sleep_ms(400)
            turn = 1 if urandom.getrandbits(1) else -1
            drive(CRUISE * turn, -CRUISE * turn)   # spin on the spot
            time.sleep_ms(500)
            stop()

try:
    print("REA Mousebot starting in 3 s - Ctrl-C to stop")
    time.sleep(3)
    run()
except KeyboardInterrupt:
    pass
finally:
    stop()
