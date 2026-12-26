"""Theme palette normalization; explicit choices kept."""
import re

THEME_PRESETS = ('beef', 'dark', 'light', 'paper', 'contrast', 'terminal', 'gpt', 'claude',
                 'cyberpunk', 'blueprint', 'cute')

# Preset naming as static/js/ui/theme/presets.js; never replaces built-in, 'custom' slot or other preset.
PRESET_NAME_MAX = 32
MAX_PRESETS = 24
RESERVED_PRESET_NAMES = ('custom',)


def preset_slug(name):
    slug = re.sub(r'\s+', '-', str(name or '').strip().lower())
    slug = re.sub(r'-+', '-', re.sub(r'[^a-z0-9-]', '', slug)).strip('-')
    return slug[:PRESET_NAME_MAX]


def unique_preset_name(name, presets):
    base = preset_slug(name) or 'preset'
    def taken(n):
        return n in (presets or {}) or n in THEME_PRESETS or n in RESERVED_PRESET_NAMES
    if not taken(base):
        return base
    i = 2
    while True:
        tail = f'-{i}'
        candidate = base[:PRESET_NAME_MAX - len(tail)] + tail
        if not taken(candidate):
            return candidate
        i += 1


def new_preset_id():
    """Stable preset id (CSS key, ``outis-theme-<id>``); survives rename."""
    import secrets
    return 'p-' + secrets.token_hex(5)


BACKGROUND_PATTERNS = ('none', 'dots', 'synapse', 'rain', 'constellations',
                       'perlin-flow', 'petals', 'sparkles', 'embers',
                       'starfield-depth', 'ascii-fireflies')


def normalize_theme_background(background, accent):
    if background is None:
        background = {'pattern': 'none'}
    if not isinstance(background, dict):
        raise ValueError('background must be an object with a pattern name.')
    pattern = background.get('pattern', 'none')
    if pattern == 'random':
        import random
        pattern = random.choice(BACKGROUND_PATTERNS[1:])
    if pattern not in BACKGROUND_PATTERNS:
        raise ValueError('Unknown background.pattern. Choose: ' + ', '.join(BACKGROUND_PATTERNS) + ', random.')
    result = {'bgPattern': pattern, 'bgEffectColor': accent}
    for key, low, high in (('intensity', 0, 1), ('size', .2, 3), ('speed', .05, 2.5)):
        value = background.get(key, 1)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not low <= value <= high:
            raise ValueError(f'background.{key} must be a number between {low} and {high}.')
        result['bgEffect' + key.title()] = value
    return result


def normalize_theme_colors(colors):
    if not isinstance(colors, dict):
        raise ValueError('colors must be an object with bg and accent hex colors.')
    result = {}
    for key, value in colors.items():
        if not isinstance(value, str):
            raise ValueError(f'colors.{key} must be a hex color, for example #d93025.')
        value = value.strip()
        if re.fullmatch(r'#?[0-9a-fA-F]{3}|#?[0-9a-fA-F]{6}', value) is None:
            raise ValueError(f'colors.{key}={value!r} is invalid. Use #RGB or #RRGGBB.')
        value = value.lstrip('#')
        if len(value) == 3:
            value = ''.join(c * 2 for c in value)
        result[key] = '#' + value.lower()
    if 'accent' not in result and 'red' in result:
        result['accent'] = result.pop('red')
    missing = {'bg', 'accent'} - result.keys()
    if missing:
        raise ValueError('Missing colors: ' + ', '.join(sorted(missing)) + '. Other colors are optional.')
    rgb = [int(result['bg'][i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in rgb]
    luminance = sum(c * w for c, w in zip(linear, (.2126, .7152, .0722)))
    light_text = (1.05 / (luminance + .05)) >= ((luminance + .05) / .05)
    result.setdefault('fg', '#ffffff' if light_text else '#000000')
    target = 255 if light_text else 0
    def surface(amount):
        return '#' + ''.join(f'{round(c * 255 * (1 - amount) + target * amount):02x}' for c in rgb)
    result.setdefault('panel', surface(.06))
    result.setdefault('border', surface(.20))
    return result
