"""What the rider wears, and the skin that shows. Clothes are the figure's own tight layer, smoothed, folded and hemmed.

Every part is (paint, sheet). A sheet's columns: place and normal as the rider sits on the bike, `rest` where the point is
while the figure stands with its arms out, and `hold`, how much each of the BONES moves it.
"""

import numpy as np
import shapes as s

BONES = ("still", "chest", "head", "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R")
SPINE = {"spine05": 0.0, "spine04": 0.12, "spine03": 0.4, "spine02": 0.75, "spine01": 1.0}  # how much of the chest's sway they take
NECK = {"neck01": 0.2, "neck02": 0.5, "neck03": 0.85}  # of the head's turn


def holds(body):
    """For every point of the figure, how much each of the BONES moves it."""
    out = np.zeros((len(body.points), len(BONES)))
    parents = {k: b[2] for k, b in body.bones.items()}

    def under(name, root):
        while name is not None:
            if name == root:
                return True
            name = parents[name]
        return False

    for name, rows in body.weights.items():
        i, w = rows[:, 0].astype(int), rows[:, 1]
        side = name[-1]
        if name.startswith("upperleg"):
            out[i, BONES.index(f"thigh.{side}")] += w
        elif name.startswith("lowerleg"):
            out[i, BONES.index(f"shin.{side}")] += w
        elif name.startswith(("foot", "toe")):
            out[i, BONES.index(f"foot.{side}")] += w
        elif under(name, "head"):
            out[i, 2] += w
        elif name in NECK:
            out[i, 2] += w * NECK[name]
            out[i, 1] += w * (1 - NECK[name])
        else:
            share = SPINE.get(name)
            if share is None:
                share = 1.0 if name.startswith(("clavicle", "shoulder", "breast")) else 0.0
                if name.startswith("upperarm01"):
                    share = 0.85
                elif name.startswith("upperarm02"):
                    share = 0.55
                elif name.startswith("lowerarm01"):
                    share = 0.2
            out[i, 1] += w * share
            out[i, 0] += w * (1 - share)
    total = out.sum(1)
    out[total == 0, 0] = 1
    return out / np.maximum(out.sum(1, keepdims=True), 1e-9)


def noise(p, seed=0):
    """Smooth random numbers from -1 to 1 for points in units of one cell."""
    p = np.asarray(p, float)
    i = np.floor(p).astype(np.int64)
    f = p - i
    f = f * f * (3 - 2 * f)
    out = 0.0
    for c in range(8):
        o = np.array([c & 1, c >> 1 & 1, c >> 2 & 1])
        q = i + o
        h = (q[:, 0] * 374761393 + q[:, 1] * 668265263 + q[:, 2] * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
        h = ((h ^ (h >> 13)) * 1103515245) & 0xFFFFFFFF
        w = np.prod(np.where(o, f, 1 - f), 1)
        out = out + w * (((h ^ (h >> 16)) & 0xFFFF) / 32767.5 - 1)
    return out


def ramp(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Wardrobe:
    def __init__(self, body):
        """body: a figure.Body that sits on the bike."""
        self.body = body
        place = body.skinned()
        arms = body.share("upperarm", "lowerarm", "wrist", "metacarpal", "finger")
        columns = {"place": place, "rest": body.points, "hold": holds(body), "arm": arms}
        tri = lambda name: np.vstack([body.faces[name][:, [0, 1, 2]], body.faces[name][:, [0, 2, 3]]])  # noqa: E731
        self.skin = s.Sheet(tri("body"), **columns).of(tri("body"))
        self.tight = s.Sheet(tri("helper-tights"), **columns).of(tri("helper-tights"))
        j = lambda name: body.bones[name][0]  # noqa: E731
        self.shoulder, self.elbow, self.wrist = j("upperarm01.R"), j("lowerarm01.R"), j("wrist.R")
        self.hip, self.knee, self.ankle = j("upperleg01.R"), j("lowerleg01.R"), j("foot.R")

    # Where a point is on the body, from where it is while the figure stands. Both sides are the same.
    def down_arm(self, q):
        """0 at the shoulder, 1 at the elbow, 2 at the wrist. Far below 0 for points that are not on an arm."""
        p = q.rest * np.where(q.rest[:, :1] < 0, -1, 1) * (1, 0, 0) + q.rest * (0, 1, 1)
        a, b = self.elbow - self.shoulder, self.wrist - self.elbow
        up = (p - self.shoulder) @ a / (a @ a)
        low = (p - self.elbow) @ b / (b @ b)
        t = np.where(low > 0, 1 + low, np.minimum(up, 1))
        return np.where(q.arm > 0.4, t, np.minimum(t, 0) - (0.4 - q.arm))

    def down_leg(self, q):
        """0 at the hip, 1 at the knee, 2 at the ankle."""
        y = q.rest[:, 1]
        return np.where(y > self.knee[1], (self.hip[1] - y) / (self.hip[1] - self.knee[1]), 1 + (self.knee[1] - y) / (self.knee[1] - self.ankle[1]))

    def cloth(self, rounds, off, smooth_):
        """The tight layer, finer, softer and `off` metres off the skin."""
        x, y, z = self.tight.rest.T
        # Cloth goes straight across the hollows of the back, the seat and the chest.
        seat = np.exp(-((x / 0.055) ** 2)) * ramp(y, 0.76, 0.82) * (1 - ramp(y, 1.12, 1.25)) * ramp(z, -0.01, 0.02)
        flat = self.tight.put(place=self.tight.rest).relaxed(60, seat).place
        q = self.tight.relaxed(60, seat).put(rest=flat).finer(rounds)
        q = q.relaxed(smooth_)
        n = s.normals(q.place, q.faces)
        return q.put(place=q.place + n * off)

    # The clothes ------------------------------------------------------------------------------------------------

    HEM = 0.985  # height of the jersey's lower end at the front of the standing figure
    SLEEVE = 0.80  # end of the sleeve, down the arm
    SHORTS = 0.70  # end of the shorts, down the leg
    SOCK = 1.52  # top of the sock

    def jersey(self):
        q = self.cloth(3, 0.0055, 26)
        x, y, z = q.rest.T
        t = self.down_arm(q)
        # Only the part that is needed, with some to spare for clean cuts.
        q = q.where((y > self.HEM - 0.06) & (y < 1.60) & (t < self.SLEEVE + 0.12))
        x, y, z = q.rest.T
        t, side = self.down_arm(q), np.abs(x)
        n = s.normals(q.place, q.faces)
        back = ramp(z, 0.005, 0.035) * (q.arm < 0.2)
        out = np.zeros(len(x))
        # Three pockets low on the back, with something in them, and a seam between them.
        low, high = 1.000, 1.128
        inside = ramp(y, low - 0.006, low + 0.010) * (1 - ramp(y, high - 0.004, high + 0.001)) * (1 - ramp(side, 0.118, 0.130)) * back
        full = 0.007 + 0.011 * np.exp(-(((side - 0.082) / 0.030) ** 2) - (((y - 1.055) / 0.040) ** 2)) + 0.007 * np.exp(-((x / 0.028) ** 2) - (((y - 1.05) / 0.04) ** 2))
        seam = 1 - 0.75 * np.exp(-(((side - 0.043) / 0.0045) ** 2))
        out += inside * full * seam
        # Folds: across the belly and the waist, round the armpits, and a few on the sleeves.
        belly = ramp(y, 0.97, 1.05) * (1 - ramp(y, 1.20, 1.31)) * (1 - back) * (q.arm < 0.3)
        across = noise(np.column_stack([x / 0.11, y / 0.030 + 0.6 * noise(q.rest / 0.09, 5), z / 0.09]), 1)
        out += belly * 0.0075 * ((1 - np.abs(across)) ** 2 - 0.35)
        pit = np.exp(-(((side - 0.172) / 0.045) ** 2) - (((y - 1.335) / 0.075) ** 2))
        way = (side - 0.172) * 0.55 + (y - 1.335) * 0.83
        rays = noise(np.column_stack([way / 0.021, (side + y) / 0.10, z / 0.07]), 2)
        out += pit * 0.0062 * ((1 - np.abs(rays)) ** 2 - 0.35)
        flank = np.exp(-(((side - 0.150) / 0.035) ** 2)) * ramp(y, 1.0, 1.06) * (1 - ramp(y, 1.22, 1.30))
        out += flank * 0.0035 * ((1 - np.abs(noise(np.column_stack([side / 0.05, y / 0.024 + z / 0.05, z / 0.06]), 3))) ** 2 - 0.35)
        sleeve = ramp(t, 0.18, 0.35) * (1 - ramp(t, 0.55, 0.70))
        out += sleeve * 0.0030 * ((1 - np.abs(noise(np.column_stack([t / 0.12 + z / 0.09, x / 0.06, z / 0.07]), 4))) ** 2 - 0.35)
        out += 0.0012 * noise(q.rest / 0.045, 7)
        # The hems lie closer.
        ends = np.minimum(np.abs(t - self.SLEEVE) / 0.10, np.minimum(np.abs(y - self.hem(z)) / 0.03, 1))
        out *= np.clip(ends, 0, 1)
        out -= 0.0022 * (1 - np.clip(ends * 1.5, 0, 1))
        q = q.put(place=q.place + n * out[:, None])
        q = q.cut(self.hem(q.rest[:, 2]) - q.rest[:, 1])[0]
        q = q.cut(self.down_arm(q), self.SLEEVE)[0]
        q = q.cut(self.collar(q), 0.030)[0]
        q = q.with_normals()
        yield from self.painted(q)

    @staticmethod
    def hem(z):
        """The jersey reaches lower at the back."""
        return Wardrobe.HEM - 0.028 * ramp(z, -0.04, 0.06)

    def collar(self, q):
        """Metres up the neck from where the collar starts."""
        foot, way = self.body.bones["neck01"][0], np.array([0, 0.93, -0.36])
        lean = np.where(q.arm > 0.05, -1, (q.rest - foot) @ (way / np.linalg.norm(way)))
        return lean

    def painted(self, q):
        """The jersey in its colours, every edge a clean cut."""
        t = self.down_arm(q)
        cuff, rest = q.cut(self.SLEEVE - 0.085 - t)
        yield "grip", cuff
        y = rest.rest[:, 1]
        chest = np.maximum(np.maximum(1.262 - y, y - 1.318), rest.arm - 0.55 + 0.35 * ramp(np.abs(rest.rest[:, 0]), 0.2, 0.3))
        hoop, rest = rest.cut(np.where(rest.arm > 0.5, 0.05, chest))
        yield "band", hoop
        x, y, z = rest.rest.T
        zip_ = np.maximum(np.abs(x) - 0.0028, np.where(z < -0.02, -0.01, 0.01))
        teeth, rest = rest.cut(np.where(rest.arm > 0.02, 0.05, zip_))
        yield "grip", teeth
        word, rest = rest.cut(self.name_on_back(rest))
        yield "band", word
        yield "jersey", rest

    @staticmethod
    def name_on_back(q):
        """Distance to the letters across the upper back, in letter heights."""
        x, y, z = q.rest.T
        tall, w = 0.058, s.wide("VIRO")
        u, v = x / tall + w / 2, (y - 1.170) / tall
        on = (z > 0.0) & (q.arm < 0.05) & (v > -0.2) & (v < 1.2) & (np.abs(x) < 0.12)
        return np.where(on, s.letters("VIRO", u, v), 0.5)

    def shorts(self):
        q = self.cloth(2, 0.0030, 10)
        u = self.down_leg(q)
        q = q.where((u < self.SHORTS + 0.10) & (q.rest[:, 1] < 1.09) & (q.arm < 0.01))
        x, y, z = q.rest.T
        u = self.down_leg(q)
        n = s.normals(q.place, q.faces)
        crease = np.exp(-(((y - 0.90) / 0.05) ** 2)) * ramp(-z, 0.02, 0.07)
        out = crease * 0.004 * ((1 - np.abs(noise(np.column_stack([x / 0.05, (y + 0.5 * np.abs(x)) / 0.024, z / 0.05]), 11))) ** 2 - 0.35)
        out -= 0.0012 * ramp(u, self.SHORTS - 0.10, self.SHORTS)
        out -= 0.007 * ramp(y, self.hem(z) + 0.002, self.hem(z) + 0.030)  # under the jersey
        q = q.put(place=q.place + n * out[:, None])
        q = q.cut(self.down_leg(q), self.SHORTS)[0].with_normals()
        band, rest = q.cut(self.SHORTS - 0.105 - self.down_leg(q))
        line, band = band.cut(self.down_leg(band), self.SHORTS - 0.090)
        yield "accentcloth", line
        yield "grip", band
        yield "shorts", rest

    def socks(self):
        q = self.skin.finer(1).relaxed(3)
        u = self.down_leg(q)
        q = q.where((u > self.SOCK - 0.1) & (u < 2.25) & (q.arm < 0.01))
        u = self.down_leg(q)
        n = s.normals(q.place, q.faces)
        ribs = 0.0005 * np.sin(u * 260)
        q = q.put(place=q.place + n * (0.0022 + ribs)[:, None])
        q = q.cut(self.SOCK - self.down_leg(q))[0]
        q = q.cut(self.down_leg(q), 1.965)[0].with_normals()
        band, rest = q.cut(self.down_leg(q), self.SOCK + 0.035)
        yield "accentcloth", band
        yield "sock", rest

    # Skin -------------------------------------------------------------------------------------------------------

    def bare(self):
        """The skin that is not covered: arms, knees, neck and face."""
        q = self.skin.finer(1)
        t, u, y = self.down_arm(q), self.down_leg(q), q.rest[:, 1]
        arms = q.where(t > self.SLEEVE - 0.12)
        arms = arms.cut(self.SLEEVE - 0.05 - self.down_arm(arms))[0].with_normals()
        legs = q.where((q.arm < 0.01) & (u > self.SHORTS - 0.09) & (u < self.SOCK + 0.08) & (y < 0.9))
        legs = legs.cut(self.SHORTS - 0.04 - self.down_leg(legs))[0]
        legs = legs.cut(self.down_leg(legs), self.SOCK + 0.04)[0].with_normals()
        return arms, legs

    KNUCKLES = 0.42  # where the glove's fingers end, along the first joint

    def hands(self, arms):
        """The arms' skin, and the gloves cut from it."""
        body = self.body
        along = np.full(len(arms.place), -9.0)  # how far beyond the end of the glove a point is
        p = arms.rest * np.where(arms.rest[:, :1] < 0, -1, 1) * (1, 0, 0) + arms.rest * (0, 1, 1)
        nearest = np.full(len(p), 9.0)
        for finger in range(1, 6):
            joints = [body.bones[f"finger{finger}-{k}.R"][0] for k in (1, 2, 3)] + [body.bones[f"finger{finger}-3.R"][1]]
            line = np.array(joints)
            stop = line[1] if finger == 1 else line[0] + (line[1] - line[0]) * 0.75
            way = s.unit((line[1] - line[0]) if finger > 1 else (line[2] - line[0]))
            for a, b in zip(line[:-1], line[1:]):
                f = np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
                far = np.linalg.norm(p - a - f[:, None] * (b - a), axis=1)
                on = far < nearest
                nearest = np.where(on, far, nearest)
                along = np.where(on, (p - stop) @ way, along)
        t = self.down_arm(arms)
        value = np.where(t > 1.9, along, -0.05)
        covered, tips = arms.cut(value)
        skin, glove = covered.cut(self.down_arm(covered), 1.93)
        out = glove.place + glove.normal * 0.0012
        glove = glove.put(place=out).with_normals()
        cuff, glove = glove.cut(self.down_arm(glove), 2.02)
        yield "skin", skin
        yield "skin", tips
        yield "grip", cuff.put(place=cuff.place + cuff.normal * 0.0012)
        yield "glove", glove

    def head(self):
        """Face, ears, neck and hair, down to below the collar."""
        q = self.skin.where((self.skin.arm < 0.02) & (self.skin.rest[:, 1] > 1.44))
        q = q.finer(1)
        q = q.cut(-self.collar(q), 0.004)[0]
        y, z = q.rest[:, 1], q.rest[:, 2]
        # Where hair grows: down to the nape at the back, round the ears, and in front of them a little.
        line = np.interp(z, [-0.16, -0.105, -0.085, -0.070, -0.058, -0.045, -0.020, 0.000, 0.02, 0.06], [1.745, 1.735, 1.700, 1.655, 1.655, 1.705, 1.700, 1.645, 1.612, 1.600])
        ear = np.abs(q.rest[:, 0]) > 0.0795
        value = np.where(ear, -0.02, y - line)
        skin, hair = q.cut(value)
        n = s.normals(hair.place, hair.faces)
        grow = 0.0045 * ramp(hair.rest[:, 1] - np.interp(hair.rest[:, 2], [-0.07, 0.0, 0.06], [1.66, 1.645, 1.60]), 0, 0.03)
        hair = hair.put(place=hair.place + n * (grow * (1 + 0.5 * noise(hair.rest / (0.004, 0.012, 0.006), 21)))[:, None])
        yield "hair", hair.with_normals()
        skin = skin.with_normals()
        red, skin = skin.cut(self.lips(skin))
        yield "lips", red
        yield "skin", skin

    @staticmethod
    def lips(q):
        x, y, z = q.rest.T
        middle = 1.5985
        half = 0.0235
        up = 0.0052 * np.sqrt(np.clip(1 - (x / half) ** 2, 0, 1)) - 0.0016 * np.exp(-((x / 0.004) ** 2))
        down = 0.0068 * np.sqrt(np.clip(1 - (x / half) ** 2, 0, 1))
        value = np.maximum(np.maximum(y - middle - up, middle - down - y), np.abs(x) - half)
        return np.where(z < -0.10, value, 0.02)
