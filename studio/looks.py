"""The Looks: the named styles a picture can be drawn in, each as the words added to a prompt. Names only and their
text: presets.py adds them to prompts, models.py says which Looks each Model can draw."""
STYLES = {
    "photo": "photograph, photorealistic, natural light, true-to-life colors, sharp realistic detail",
    "cinematic": "cinematic film still, photorealistic, natural film lighting",
    "modern-anime": "modern TV anime style, clean cel shading, crisp line art, vivid backgrounds",
    "retro-cel": "1990s retro cel anime style, hand-painted backgrounds, soft film grain",
    "shoujo": "shoujo anime style, soft sparkling highlights, delicate expressive features, floral accents",
    "shounen": "shounen action anime style, dynamic poses, bold speed lines, dramatic impact frames",
    "dark-sakuga": "dark sakuga anime style, intense high-contrast lighting, fluid dramatic animation",
    "dark-fantasy": "dark fantasy anime style, gothic architecture, moody atmospheric lighting",
    "3d-animation": "3D animated feature film style, soft global illumination, stylized characters",
    "watercolor": "watercolor painting, soft washes, visible paper texture",
    "oil-painting": "oil painting, visible brushstrokes, rich texture",
    "comic": "western comic book style, bold ink outlines, halftone shading",
    "pixel-art": "pixel art, limited palette, crisp pixels",
}
