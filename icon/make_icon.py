from PIL import Image, ImageDraw, ImageFilter
S = 4096  # draw at 4x then downsample for smooth edges
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

def sc(v): return int(v * S / 1024)

# background tile (macOS icon grid: 824px body centered in 1024)
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([sc(100), sc(100), sc(924), sc(924)], radius=sc(185), fill=255)
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
top, bot = (38, 43, 50), (14, 16, 20)
for y in range(S):
    t = y / S
    gd.line([(0, y), (S, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)) + (255,))
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(shadow).rounded_rectangle([sc(100), sc(112), sc(924), sc(936)], radius=sc(185), fill=(0, 0, 0, 110))
img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(sc(14))))
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)

amber, amber_dark, cream = (232, 162, 58, 255), (176, 110, 30, 255), (245, 233, 214, 255)

# picture frame
fx0, fy0, fx1, fy1 = sc(230), sc(270), sc(794), sc(714)
d.rounded_rectangle([fx0, fy0, fx1, fy1], radius=sc(48), outline=cream, width=sc(30))

# inside: sun and two mountains, clipped to frame interior
inner = Image.new("RGBA", (S, S), (0, 0, 0, 0))
idr = ImageDraw.Draw(inner)
idr.ellipse([sc(560), sc(340), sc(680), sc(460)], fill=amber)
idr.polygon([(sc(250), sc(700)), (sc(420), sc(470)), (sc(590), sc(700))], fill=amber_dark)
idr.polygon([(sc(430), sc(700)), (sc(600), sc(520)), (sc(780), sc(700))], fill=amber)
clip = Image.new("L", (S, S), 0)
ImageDraw.Draw(clip).rounded_rectangle([fx0 + sc(30), fy0 + sc(30), fx1 - sc(30), fy1 - sc(30)], radius=sc(34), fill=255)
img.paste(inner, (0, 0), Image.composite(inner.split()[3], Image.new("L", (S, S), 0), clip))

# play badge, lower right, overlapping the frame
cx, cy, r = sc(748), sc(728), sc(118)
d.ellipse([cx - r - sc(18), cy - r - sc(18), cx + r + sc(18), cy + r + sc(18)], fill=(20, 22, 27, 255))
d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=amber)
t = sc(52)
d.polygon([(cx - t * 0.75, cy - t), (cx - t * 0.75, cy + t), (cx + t * 1.05, cy)], fill=(26, 19, 5, 255))

img.resize((1024, 1024), Image.LANCZOS).save("icon_1024.png")
print("ok")
