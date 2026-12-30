"""Create small seamless, neutrally tinted texture swatches for facade materials."""
from argparse import ArgumentParser
from math import cos, exp, pi, sin
from pathlib import Path
from random import Random

from PIL import Image, ImageFilter


SIZE = 256


def smooth(distance, edge):
    t = min(1.0, max(0.0, distance / edge))
    return t * t * (3 - 2*t)


def clay(bricks, courses, seed, mortar):
    random = Random(seed)
    shade = [random.uniform(-7.5, 6.2) for _ in range(bricks*courses)]
    img = Image.new('RGB', (SIZE, SIZE))
    values = []
    for y in range(SIZE):
        v = (y + .5)*courses/SIZE
        course = int(v)
        row = v-course
        for x in range(SIZE):
            u = (x + .5)*bricks/SIZE + .5*(course%2)
            col = int(u)
            pos = u-col
            border = min(row, 1-row)*.061
            join = min(pos, 1-pos)*.207
            joint = 1 - smooth(min(border, join) - .0021, .0038)
            tooth = random.gauss(0, 2.65)
            dense = 2.7*sin(2*pi*x/64 + sin(2*pi*y/32)) - 1.7*cos(2*pi*y/28)*sin(2*pi*x/64)
            base = 235 + shade[course*bricks+col%bricks] + tooth + dense
            value = base*(1-joint) + (mortar+tooth*.45)*joint
            # The neutral map multiplies the calibrated wall colour; cooler joints remain subdued.
            values.append(tuple(round(min(255,c)) for c in (value, value+joint*3, value+joint*6)))
    img.putdata(values)
    return img


def aggregate(seed, shade, variation, coarse):
    random = Random(seed)
    kernels = [(random.uniform(0, SIZE), random.uniform(0, SIZE), random.uniform(2, 15),
                random.uniform(-1, 1)) for _ in range(24)]
    out = Image.new('L', (SIZE, SIZE))
    pixels = []
    for y in range(SIZE):
        for x in range(SIZE):
            broad = sin(2*pi*(x/64+y/128))*.42 + cos(2*pi*(x/128-y/64))*.28
            d = random.gauss(0, variation)
            if random.random() < coarse:
                d += random.uniform(-12, 9)
            for a,b,r,w in kernels:
                dx,dy = abs(x-a),abs(y-b)
                dd = min(dx,SIZE-dx)**2 + min(dy,SIZE-dy)**2
                if dd < 4*r*r:
                    broad += w * exp(-dd/(r*r))
            pixels.append(round(max(0, min(255, shade + broad*3.5 + d))))
    out.putdata(pixels)
    return out.convert('RGB')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    path = parser.parse_args().directory
    path.mkdir(parents=True, exist_ok=True)
    swatches = {
        'clay':clay(4,12,438,247),
        'historic_clay':clay(4,12,301,248),
        'fine_clay':clay(4,12,513,246),
        'mineral':aggregate(782,241,2.9,.043),
        'render':aggregate(525,242,1.92,.011).filter(ImageFilter.GaussianBlur(.23)),
        'roof_felt':aggregate(826,242,3.15,.042),
    }
    for name, image in swatches.items():
        image.save(path/(name+'.jpg'),quality=91,subsampling=0,optimize=True)


if __name__ == '__main__':
    main()
