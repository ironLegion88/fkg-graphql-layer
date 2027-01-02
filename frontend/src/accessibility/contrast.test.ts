import { describe, it, expect } from 'vitest'
import {
  WCAG_AA_TEXT_CONTRAST,
  contrastRatio,
  ensureTextContrast,
} from './contrast'

const TABLE_ROW_BACKGROUNDS = ['#ffffff', '#f8fafc', '#f0f9ff', '#e0f2fe'] as const

describe('contrast helpers (AX-002)', () => {
  it('computes WCAG contrast ratios accurately', () => {
    const ratio = contrastRatio('#287b73', '#e0f2fe')
    expect(ratio).not.toBeNull()
    expect(ratio!).toBeCloseTo(4.38, 1)
    expect(ratio!).toBeLessThan(WCAG_AA_TEXT_CONTRAST)
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 1)
  })

  it('keeps dark colours that already meet 4.5:1 on every background', () => {
    expect(ensureTextContrast('#1e293b', TABLE_ROW_BACKGROUNDS)).toBe('#1e293b')
    expect(ensureTextContrast('#0f766e', TABLE_ROW_BACKGROUNDS)).toBe('#0f766e')
  })

  it('darkens failing profile colours until they meet 4.5:1 on all backgrounds', () => {
    const failing = ['#287b73', '#d7972f', '#fde047', '#e2e8f0', '#ffffff', '#0f0']
    for (const input of failing) {
      const adjusted = ensureTextContrast(input, TABLE_ROW_BACKGROUNDS)
      expect(adjusted, `expected hex output for ${input}`).toMatch(/^#[0-9a-f]{6}$/)
      for (const bg of TABLE_ROW_BACKGROUNDS) {
        const ratio = contrastRatio(adjusted!, bg)
        expect(ratio, `${input} -> ${adjusted} on ${bg}`).toBeGreaterThanOrEqual(
          WCAG_AA_TEXT_CONTRAST,
        )
      }
    }
  })

  it('returns undefined for non-hex colour strings', () => {
    expect(ensureTextContrast('teal', TABLE_ROW_BACKGROUNDS)).toBeUndefined()
    expect(ensureTextContrast('rgb(40, 123, 115)', TABLE_ROW_BACKGROUNDS)).toBeUndefined()
    expect(ensureTextContrast('', TABLE_ROW_BACKGROUNDS)).toBeUndefined()
  })
})
