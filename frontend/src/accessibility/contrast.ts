export const WCAG_AA_TEXT_CONTRAST = 4.5

type Rgb = readonly [number, number, number]

function parseHexColor(color: string): Rgb | null {
  const trimmed = color.trim()
  const shortMatch = /^#([0-9a-f]{3})$/i.exec(trimmed)
  if (shortMatch) {
    const [r, g, b] = shortMatch[1]
    return [
      Number.parseInt(r + r, 16),
      Number.parseInt(g + g, 16),
      Number.parseInt(b + b, 16),
    ]
  }
  const fullMatch = /^#([0-9a-f]{6})$/i.exec(trimmed)
  if (fullMatch) {
    const hex = fullMatch[1]
    return [
      Number.parseInt(hex.slice(0, 2), 16),
      Number.parseInt(hex.slice(2, 4), 16),
      Number.parseInt(hex.slice(4, 6), 16),
    ]
  }
  return null
}

function toHex(rgb: Rgb): string {
  return `#${rgb.map((channel) => channel.toString(16).padStart(2, '0')).join('')}`
}

function relativeLuminance(rgb: Rgb): number {
  const linear = rgb.map((channel) => {
    const srgb = channel / 255
    return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
}

function rgbContrastRatio(fg: Rgb, bg: Rgb): number {
  const l1 = relativeLuminance(fg)
  const l2 = relativeLuminance(bg)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}

function scaleRgb(rgb: Rgb, factor: number): Rgb {
  return [
    Math.max(0, Math.min(255, Math.round(rgb[0] * factor))),
    Math.max(0, Math.min(255, Math.round(rgb[1] * factor))),
    Math.max(0, Math.min(255, Math.round(rgb[2] * factor))),
  ]
}

export function contrastRatio(foreground: string, background: string): number | null {
  const fg = parseHexColor(foreground)
  const bg = parseHexColor(background)
  if (!fg || !bg) return null
  return rgbContrastRatio(fg, bg)
}

/**
 * Return a readable text colour for `backgrounds`, darkening hex profile colours
 * toward black until WCAG contrast meets `minRatio`. Non-hex inputs return
 * `undefined` so callers fall back to the default neutral text colour.
 */
export function ensureTextContrast(
  color: string,
  backgrounds: readonly string[],
  minRatio: number = WCAG_AA_TEXT_CONTRAST,
): string | undefined {
  const fg = parseHexColor(color)
  if (!fg) return undefined

  const parsedBackgrounds = backgrounds
    .map(parseHexColor)
    .filter((bg): bg is Rgb => bg !== null)
  if (parsedBackgrounds.length === 0) return toHex(fg)

  const passesAll = (candidate: Rgb) =>
    parsedBackgrounds.every((bg) => rgbContrastRatio(candidate, bg) >= minRatio)

  if (passesAll(fg)) return toHex(fg)

  let low = 0
  let high = 1
  for (let i = 0; i < 16; i += 1) {
    const mid = (low + high) / 2
    if (passesAll(scaleRgb(fg, mid))) {
      low = mid
    } else {
      high = mid
    }
  }

  return toHex(scaleRgb(fg, low))
}
