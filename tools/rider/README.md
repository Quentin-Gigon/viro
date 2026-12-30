# The rider

`build.py` models the rider and the bike and writes `studio/rider.bin` (560 kB). `studio/figure.mjs` reads that file, moves the figure and lights it. Until it has loaded, and where it cannot be loaded, `studio/rider.mjs` shows its own simple rider.

```sh
python tools/rider/build.py --makehuman DIR      # about 75 seconds
```

It was run with Python 3.13, `numpy`, `scipy` and `meshoptimizer`.

## What comes from where

- **The body** is the base mesh of [MakeHuman](https://github.com/makehumancommunity/makehuman), whose data is in the public domain (CC0). `DIR` holds `base.obj`, `default.mhskel`, `default_weights.mhw` and the `.target` files that `figure.py` names. It is the mean of the three young men in that data, a little leaner and stronger than average, and 1.78 m tall. It shows no real person.
- **Clothes, helmet, glasses, gloves and shoes** are made here from the shape of the body (`kit.py`, `gear.py`).
- **The bike** is made here too (`bike.py`): a road bike with disc brakes, without a brand.

The rider's colour comes from the app. `PAINT` in `build.py` holds all the others.

## How it moves

The legs follow the pedals. Hip and pedal are given, and the knee is where thigh and shin meet. The feet tip a little with each turn, and the shoulders rock with the pedals. The head looks into the bends and stays upright while the bike leans.

`tests/camera.test.mjs` tests where the tyres stand, how the bike leans, and that legs and wheels stop when you do.
